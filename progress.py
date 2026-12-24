"""Лист персонажа, проверки D20, предметы и реферальная программа."""

import hashlib
import hmac
import threading
import uuid

import config
from database import db
from inventory import change_quantity, require_item, set_equipped
from stories import StoryError, require_story, require_story_idle

STATS = {"strength": "Сила", "agility": "Ловкость", "intellect": "Интеллект"}
DIFFICULTY_TARGET = {"easy": 9, "normal": 12, "hard": 15}
BASE_STAT = 10
MAX_STAT = 20
TURNS_PER_LEVEL = 5
POINTS_DIRECT = 10
POINTS_INDIRECT = 3

# Что восстанавливает предмет: (здоровье, энергия).
USABLE = {"medicine": (35, 0), "food": (10, 25), "drink": (0, 30)}

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS rpg_sheets (
        story_id UUID PRIMARY KEY
            REFERENCES rpg_stories(id) ON DELETE CASCADE,
        health INTEGER NOT NULL DEFAULT 100
            CHECK (health BETWEEN 0 AND 100),
        energy INTEGER NOT NULL DEFAULT 100
            CHECK (energy BETWEEN 0 AND 100),
        strength INTEGER NOT NULL DEFAULT 10,
        agility INTEGER NOT NULL DEFAULT 10,
        intellect INTEGER NOT NULL DEFAULT 10,
        applied_revision BIGINT NOT NULL DEFAULT -1
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rpg_referrals (
        user_id BIGINT PRIMARY KEY
            REFERENCES rpg_users(telegram_id) ON DELETE CASCADE,
        referrer_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id) ON DELETE CASCADE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CHECK (user_id <> referrer_id)
    )
    """,
)

_schema_lock = threading.Lock()
_schema_ready = False


def ensure_schema():
    global _schema_ready

    with _schema_lock:
        if _schema_ready:
            return

        with db() as conn:
            for statement in SCHEMA:
                conn.execute(statement)

        _schema_ready = True


def clamp(value):
    return max(0, min(100, value))


def load_sheet(conn, story_id):
    conn.execute(
        "INSERT INTO rpg_sheets (story_id) VALUES (%s) "
        "ON CONFLICT (story_id) DO NOTHING",
        (story_id,),
    )

    return conn.execute(
        "SELECT * FROM rpg_sheets WHERE story_id = %s FOR UPDATE",
        (story_id,),
    ).fetchone()


def equipped_categories(conn, story_id):
    rows = conn.execute(
        "SELECT category FROM rpg_inventory "
        "WHERE story_id = %s AND is_equipped",
        (story_id,),
    ).fetchall()

    return {row["category"] for row in rows}


def public_sheet(story, sheet):
    level = 1 + int(story.get("total_turns") or 0) // TURNS_PER_LEVEL
    spent = sum(sheet[name] - BASE_STAT for name in STATS)

    return {
        "level": level,
        "health": sheet["health"],
        "energy": sheet["energy"],
        "stats": {name: sheet[name] for name in STATS},
        "free_points": max(0, level - 1 - spent),
    }


def read_items(conn, story_id):
    rows = conn.execute(
        "SELECT id, name, description, category, quantity, rarity, "
        "is_equipped FROM rpg_inventory WHERE story_id = %s "
        "ORDER BY is_equipped DESC, category, name, id LIMIT %s",
        (story_id, config.MAX_INVENTORY_ITEMS),
    ).fetchall()

    return [
        {
            **row,
            "id": str(row["id"]),
            "usable": row["category"] in USABLE,
        }
        for row in rows
    ]


def view(conn, story):
    sheet = load_sheet(conn, story["id"])

    return {
        "sheet": public_sheet(story, sheet),
        "items": read_items(conn, story["id"]),
    }


def get_sheet(user_id, story_id):
    ensure_schema()

    with db() as conn:
        return view(conn, require_story(conn, user_id, story_id))


def upgrade_stat(user_id, story_id, stat):
    if stat not in STATS:
        raise StoryError("INVALID_STAT", "Неизвестная характеристика.", 400)

    ensure_schema()

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)
        require_story_idle(conn, story["id"])
        current = public_sheet(story, load_sheet(conn, story["id"]))

        if current["free_points"] < 1 or current["stats"][stat] >= MAX_STAT:
            raise StoryError(
                "NO_FREE_POINTS", "Свободных очков пока нет.", 409
            )

        # Имя столбца берётся только из словаря STATS.
        conn.execute(
            f"UPDATE rpg_sheets SET {stat} = {stat} + 1 WHERE story_id = %s",
            (story["id"],),
        )

        return view(conn, story)


def equip_item(user_id, story_id, item_id, equipped):
    ensure_schema()

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)
        require_story_idle(conn, story["id"])
        set_equipped(conn, story["id"], item_id, equipped)

        return view(conn, story)


def use_item(user_id, story_id, item_id):
    ensure_schema()

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)
        require_story_idle(conn, story["id"])
        item = require_item(conn, story["id"], item_id, lock=True)

        if item["category"] not in USABLE:
            raise StoryError(
                "ITEM_NOT_USABLE", "Этот предмет нельзя использовать.", 409
            )

        health, energy = USABLE[item["category"]]
        sheet = load_sheet(conn, story["id"])

        conn.execute(
            "UPDATE rpg_sheets SET health = %s, energy = %s "
            "WHERE story_id = %s",
            (
                clamp(sheet["health"] + health),
                clamp(sheet["energy"] + energy),
                story["id"],
            ),
        )
        change_quantity(conn, story["id"], item["id"], -1)

        return view(conn, story)


# ------------------------------------------------------------
# Проверка D20
# ------------------------------------------------------------

def server_die(user_id, story_id, revision):
    """
    Грань зависит только от хода и секрета сервера: повторная отправка
    того же хода не даёт перебросить кубик.
    """

    message = f"d20:{user_id}:{story_id}:{revision}".encode()
    key = str(config.BOT_TOKEN).encode()
    counter = 0

    while True:
        digest = hmac.new(
            key, message + str(counter).encode(), hashlib.sha256
        ).digest()

        for byte in digest:
            if byte < 240:  # 240 делится на 20 без остатка
                return byte % 20 + 1

        counter += 1


def grade_check(die, total, target):
    if die == 20:
        return "critical_success"
    if die == 1:
        return "critical_failure"
    if total >= target:
        return "success"
    if total >= target - 3:
        return "partial"
    return "failure"


GRADES = {
    "critical_success": "КРИТИЧЕСКИЙ УСПЕХ",
    "success": "УСПЕХ",
    "partial": "УСПЕХ С ЦЕНОЙ",
    "failure": "ПРОВАЛ",
    "critical_failure": "КРИТИЧЕСКИЙ ПРОВАЛ",
}

# Изменение (здоровья, энергии) после проверки.
GRADE_COST = {
    "critical_success": (0, 10),
    "success": (0, -5),
    "partial": (-5, -5),
    "failure": (-10, -10),
    "critical_failure": (-20, -10),
}


def prepare_check(user_id, story_id, stat, revision):
    """Бросает кубик и возвращает приписку к действию игрока."""

    if stat not in STATS:
        raise StoryError("INVALID_STAT", "Неизвестная характеристика.", 400)

    ensure_schema()

    with db() as conn:
        story = require_story(conn, user_id, story_id)
        sheet = load_sheet(conn, story["id"])
        gear = equipped_categories(conn, story["id"])

    die = server_die(user_id, story["id"], revision)
    modifier = (sheet[stat] - BASE_STAT) // 2

    if stat in ("strength", "agility") and gear & {"weapon", "tool"}:
        modifier += 1
    if sheet["health"] < 25:
        modifier -= 2
    if sheet["energy"] < 15:
        modifier -= 2

    target = DIFFICULTY_TARGET.get(story.get("difficulty"), 12)
    grade = grade_check(die, die + modifier, target)

    text = (
        f"\n\n[Проверка «{STATS[stat]}»: D20 = {die}, модификатор "
        f"{modifier:+d}, сложность {target}. Итог: {GRADES[grade]}. "
        "Опиши последствия строго по этому итогу.]"
    )

    return {"text": text, "grade": grade, "story_id": story["id"]}


def apply_check(check, revision):
    """Списывает здоровье и энергию один раз после успешного хода."""

    health, energy = GRADE_COST[check["grade"]]

    with db() as conn:
        sheet = load_sheet(conn, check["story_id"])

        if sheet["applied_revision"] >= revision:
            return

        if health < 0 and "armor" in equipped_categories(
            conn, check["story_id"]
        ):
            health //= 2

        conn.execute(
            "UPDATE rpg_sheets SET health = %s, energy = %s, "
            "applied_revision = %s WHERE story_id = %s",
            (
                clamp(sheet["health"] + health),
                clamp(sheet["energy"] + energy),
                revision,
                check["story_id"],
            ),
        )


def strip_fake_check(action):
    """Игрок не может подделать результат кубика текстом."""

    for marker in ("[Проверка", "[проверка", "[ПРОВЕРКА"):
        action = action.replace(marker, "(проверка")

    return action


# ------------------------------------------------------------
# Рефералы
# ------------------------------------------------------------

def parse_referrer(argument):
    if not isinstance(argument, str) or not argument.startswith("ref_"):
        return None

    digits = argument[4:]

    if not digits.isdigit() or len(digits) > 18:
        return None

    return int(digits)


def record_referral(user_id, referrer_id):
    """Засчитывает только новый аккаунт и только один раз."""

    if referrer_id is None or referrer_id == user_id:
        return

    ensure_schema()

    with db() as conn:
        conn.execute(
            "INSERT INTO rpg_referrals (user_id, referrer_id) "
            "SELECT u.telegram_id, r.telegram_id "
            "FROM rpg_users u, rpg_users r "
            "WHERE u.telegram_id = %s AND r.telegram_id = %s "
            "AND u.created_at > NOW() - INTERVAL '10 minutes' "
            "AND r.created_at < u.created_at "
            "ON CONFLICT (user_id) DO NOTHING",
            (user_id, referrer_id),
        )


def referral_summary(user_id):
    ensure_schema()

    with db() as conn:
        direct = conn.execute(
            "SELECT COUNT(*) AS total FROM rpg_referrals "
            "WHERE referrer_id = %s",
            (user_id,),
        ).fetchone()["total"]

        indirect = conn.execute(
            "SELECT COUNT(*) AS total FROM rpg_referrals c "
            "JOIN rpg_referrals p ON c.referrer_id = p.user_id "
            "WHERE p.referrer_id = %s",
            (user_id,),
        ).fetchone()["total"]

    return {
        "code": f"ref_{user_id}",
        "invited": direct,
        "invited_indirect": indirect,
        "points": direct * POINTS_DIRECT + indirect * POINTS_INDIRECT,
    }
