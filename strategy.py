"""Стратегия стран: секретные приказы, разведка, депеши и общий расчёт."""

import json
import logging
import threading

from google.genai import types

import coop
import gemini
import openrouter
import progress
import war_orgs
import war_reforms
import war_world
from database import db
from stories import StoryError
from war_data import (
    GENRE_THEMES, MASTER_PROMPT, SECTIONS, STATS, THEMES,
)

logger = logging.getLogger(__name__)

MAX_ORDER = 800
MAX_STATEMENT = 500
MAX_DISPATCH = 500
MAX_DISPATCHES_PER_TURN = 10
MAX_TURNS_PER_DAY = 20
LEAK_WINDOW = 40

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS rpg_wars (
        story_id UUID PRIMARY KEY
            REFERENCES rpg_rooms(story_id) ON DELETE CASCADE,
        status TEXT NOT NULL DEFAULT 'lobby'
            CHECK (status IN ('lobby', 'active')),
        turn INTEGER NOT NULL DEFAULT 1,
        scenario TEXT NOT NULL DEFAULT '',
        game_date TEXT NOT NULL DEFAULT '',
        resolving_at TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rpg_war_players (
        story_id UUID NOT NULL
            REFERENCES rpg_wars(story_id) ON DELETE CASCADE,
        user_id BIGINT NOT NULL,
        country TEXT NOT NULL,
        name TEXT NOT NULL,
        state TEXT NOT NULL,
        orders TEXT NOT NULL DEFAULT '{}',
        orders_turn INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (story_id, user_id),
        UNIQUE (story_id, country),
        FOREIGN KEY (story_id, user_id)
            REFERENCES rpg_room_members(story_id, user_id)
            ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rpg_war_turns (
        story_id UUID NOT NULL
            REFERENCES rpg_wars(story_id) ON DELETE CASCADE,
        turn INTEGER NOT NULL,
        game_date TEXT NOT NULL,
        news TEXT NOT NULL,
        reports TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (story_id, turn)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rpg_war_dispatches (
        id BIGSERIAL PRIMARY KEY,
        story_id UUID NOT NULL
            REFERENCES rpg_wars(story_id) ON DELETE CASCADE,
        turn INTEGER NOT NULL,
        sender BIGINT NOT NULL,
        recipient BIGINT,
        text TEXT NOT NULL
    )
    """,
    "ALTER TABLE rpg_wars ADD COLUMN IF NOT EXISTS "
    "theme TEXT NOT NULL DEFAULT 'politics'",
    "ALTER TABLE rpg_wars ADD COLUMN IF NOT EXISTS "
    "world TEXT NOT NULL DEFAULT '{}'",
)

_schema_lock = threading.Lock()
_schema_ready = False


def ensure_schema():
    global _schema_ready

    coop.ensure_schema()

    with _schema_lock:
        if not _schema_ready:
            with db() as conn:
                for statement in SCHEMA:
                    conn.execute(statement)

            _schema_ready = True


def fail(code, message, status=409):
    raise StoryError(code, message, status)


def has_war(story_id):
    ensure_schema()

    with db() as conn:
        return conn.execute(
            "SELECT 1 FROM rpg_wars WHERE story_id = %s", (story_id,)
        ).fetchone() is not None


def read_war(conn, story_id, lock=False):
    return conn.execute(
        "SELECT * FROM rpg_wars WHERE story_id = %s"
        + (" FOR UPDATE" if lock else ""),
        (story_id,),
    ).fetchone()


def read_players(conn, story_id):
    rows = conn.execute(
        "SELECT * FROM rpg_war_players WHERE story_id = %s "
        "ORDER BY country",
        (story_id,),
    ).fetchall()

    return [
        {
            **row,
            "state": json.loads(row["state"]),
            "orders": json.loads(row["orders"]),
        }
        for row in rows
    ]


def require_player(conn, user_id, story_id):
    for player in read_players(conn, story_id):
        if player["user_id"] == user_id:
            return player

    fail("COUNTRY_NOT_CHOSEN", "Сначала выбери страну.")


def scenario_text(conn, story_id):
    """Открытая вводная из истории владельца."""

    story = conn.execute(
        "SELECT title, description FROM rpg_stories WHERE id = %s",
        (story_id,),
    ).fetchone()
    last = conn.execute(
        "SELECT content FROM rpg_messages WHERE story_id = %s "
        "AND role = 'assistant' ORDER BY turn_number DESC LIMIT 1",
        (story_id,),
    ).fetchone()
    parts = [story["title"], story["description"] or ""]

    if last:
        parts.append(last["content"])

    return "\n".join(part for part in parts if part)[:3000]


def story_genre(conn, story_id):
    row = conn.execute(
        "SELECT genre FROM rpg_stories WHERE id = %s", (story_id,)
    ).fetchone()

    return row["genre"] if row else "custom"


def title_for(story_id):
    """Название режима для кнопки в комнате."""

    ensure_schema()

    with db() as conn:
        war = read_war(conn, story_id)
        theme = war["theme"] if war else GENRE_THEMES.get(
            story_genre(conn, story_id)
        )

    return THEMES[theme]["title"] if theme else "⚔️ Партия сторон"


def load_world(war, theme):
    return json.loads(war["world"]) or war_world.empty_world(theme)


def save_world(conn, story_id, world):
    conn.execute(
        "UPDATE rpg_wars SET world = %s WHERE story_id = %s",
        (json.dumps(world, ensure_ascii=False), story_id),
    )


def require_idle(war):
    if not war:
        fail("NO_GAME", "Партия не создана.")
    if war["resolving_at"]:
        fail("TURN_CHANGED", "Мастер считает ход, подожди немного.")


def create(user_id, story_id, theme):
    """Партию создаёт владелец; жанр истории задаёт набор."""

    ensure_schema()

    with db() as conn:
        room = coop.require_member(conn, user_id, story_id)

        if room["owner_id"] != user_id:
            fail("OWNER_ONLY", "Партию создаёт владелец комнаты.", 403)

        # Свободный выбор только у историй без «своего» жанра.
        theme = GENRE_THEMES.get(story_genre(conn, story_id), theme)

        if theme not in THEMES:
            fail("UNKNOWN_THEME", "Неизвестный режим.", 400)

        conn.execute(
            "INSERT INTO rpg_wars (story_id, scenario, theme, world) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (story_id) DO NOTHING",
            (story_id, scenario_text(conn, story_id), theme,
             json.dumps(war_world.empty_world(THEMES[theme]))),
        )


def choose_country(user_id, story_id, country, name):
    ensure_schema()

    with db() as conn:
        coop.require_member(conn, user_id, story_id)
        war = read_war(conn, story_id, lock=True)
        require_idle(war)
        theme = THEMES[war["theme"]]

        if country not in theme["roles"]:
            fail("UNKNOWN_COUNTRY", "Неизвестная сторона.", 400)

        title = theme["roles"][country]["name"]

        if country == "custom":
            title = " ".join(name.split())[:30]

            if len(title) < 2:
                fail("NAME_REQUIRED", "Придумай название.", 400)

        players = read_players(conn, story_id)
        mine = next((p for p in players if p["user_id"] == user_id), None)

        if mine and war["status"] != "lobby":
            fail("GAME_STARTED", "Партия уже идёт.")

        if any(
            row["country"] == country and row["user_id"] != user_id
            for row in players
        ):
            fail("COUNTRY_TAKEN", "Эта сторона уже занята.")

        world = load_world(war, theme)

        if mine:
            war_world.remove_player(world, mine["country"])

        war_world.add_player(world, country)
        war_orgs.ensure(world, theme, [
            *(p["country"] for p in players if p["user_id"] != user_id),
            country,
        ])
        state = war_world.prepare_state(
            dict(theme["roles"][country]["stats"]), theme
        )
        conn.execute(
            "INSERT INTO rpg_war_players "
            "(story_id, user_id, country, name, state) "
            "VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (story_id, user_id) DO UPDATE SET "
            "country = EXCLUDED.country, name = EXCLUDED.name, "
            "state = EXCLUDED.state",
            (story_id, user_id, country, title, json.dumps(state)),
        )
        save_world(conn, story_id, world)


def diplomacy(user_id, story_id, action, country, kind):
    """Договоры, санкции и голосование действуют между ходами."""

    ensure_schema()

    with db() as conn:
        coop.require_member(conn, user_id, story_id)
        war = read_war(conn, story_id, lock=True)
        require_idle(war)

        if war["status"] != "active":
            fail("NOT_STARTED", "Партия ещё не началась.")

        me = require_player(conn, user_id, story_id)["country"]
        theme = THEMES[war["theme"]]
        world = load_world(war, theme)
        players = {
            p["country"]: p for p in read_players(conn, story_id)
        }

        war_orgs.ensure(world, theme, players)

        try:
            if action in war_reforms.ACTIONS:
                news = war_reforms.act(
                    theme, players[me], action, kind, war["turn"]
                )
                war_orgs.announce(world, news)
            elif action in war_orgs.ACTIONS:
                war_orgs.act(
                    world, theme, me, action, country, kind, players
                )
            else:
                war_world.diplomacy(
                    world, me, action, country, kind, players, war["turn"]
                )
        except (
            war_world.RuleError, war_orgs.OrgError, war_reforms.ReformError
        ) as error:
            fail(error.code, error.message)

        save_states(conn, story_id, players.values())
        save_world(conn, story_id, world)


def found_org(user_id, story_id, name, bonus, about, pact):
    """Игрок основывает собственную организацию."""

    ensure_schema()

    with db() as conn:
        coop.require_member(conn, user_id, story_id)
        war = read_war(conn, story_id, lock=True)
        require_idle(war)

        if war["status"] != "active":
            fail("NOT_STARTED", "Партия ещё не началась.")

        me = require_player(conn, user_id, story_id)["country"]
        theme = THEMES[war["theme"]]
        world = load_world(war, theme)
        players = {p["country"]: p for p in read_players(conn, story_id)}
        war_orgs.ensure(world, theme, players)

        try:
            war_orgs.create(
                world, theme, me, name, bonus, about, pact, players
            )
        except war_orgs.OrgError as error:
            fail(error.code, error.message)

        save_states(conn, story_id, players.values())
        save_world(conn, story_id, world)


def save_states(conn, story_id, rows):
    for row in rows:
        conn.execute(
            "UPDATE rpg_war_players SET state = %s "
            "WHERE story_id = %s AND user_id = %s",
            (json.dumps(row["state"]), story_id, row["user_id"]),
        )


def start(user_id, story_id):
    ensure_schema()

    with db() as conn:
        room = coop.require_member(conn, user_id, story_id)
        war = read_war(conn, story_id, lock=True)

        if room["owner_id"] != user_id:
            fail("OWNER_ONLY", "Партию начинает владелец комнаты.", 403)

        if not war or len(read_players(conn, story_id)) < 2:
            fail("NEED_PLAYERS", "Нужны хотя бы две страны.")

        conn.execute(
            "UPDATE rpg_wars SET status = 'active' WHERE story_id = %s",
            (story_id,),
        )


def view(user_id, story_id):
    """Всё, что вправе видеть именно этот игрок, и ничего больше."""

    ensure_schema()

    with db() as conn:
        room = coop.require_member(conn, user_id, story_id)
        war = read_war(conn, story_id)
        data = {
            "story_id": str(story_id),
            "title": room["title"],
            "is_owner": room["owner_id"] == user_id,
            "status": war["status"] if war else "none",
            "turn": war["turn"] if war else 0,
            "game_date": war["game_date"] if war else "",
            "scenario": war["scenario"] if war else "",
            "resolving": bool(war and war["resolving_at"]),
            "players": [],
            "me": None,
            "history": [],
            "dispatches": [],
            "setting": None,
            "themes": [],
            "world": None,
        }

        if not war:
            preset = GENRE_THEMES.get(story_genre(conn, story_id))
            data["themes"] = [
                {"code": code, "title": theme["title"]}
                for code, theme in THEMES.items()
                if not preset or code == preset
            ]
            return data

        theme = THEMES[war["theme"]]
        world = load_world(war, theme)
        data["setting"] = {
            key: value for key, value in theme.items()
            if key not in ("orgs", "laws", "glossary")
        }

        players = read_players(conn, story_id)
        names = {row["user_id"]: row["name"] for row in players}
        war_orgs.ensure(world, theme, [row["country"] for row in players])

        for row in players:
            data["players"].append({
                "country": row["country"],
                "name": row["name"],
                "flag": theme["roles"][row["country"]]["flag"],
                "you": row["user_id"] == user_id,
                "ready": row["orders_turn"] == war["turn"],
            })

            if row["user_id"] == user_id:
                data["me"] = {
                    "country": row["country"],
                    "name": row["name"],
                    "state": row["state"],
                    "orders": (
                        row["orders"]
                        if row["orders_turn"] == war["turn"] else {}
                    ),
                }

        me = data["me"]["country"] if data["me"] else None
        data["world"] = {
            "regions": world["regions"],
            "sanctions": world["sanctions"],
            "ceasefire_until": world["ceasefire_until"],
            "resolution": world["resolution"],
            # Договоры и предложения видят только их участники.
            "treaties": [t for t in world["treaties"] if me in t["sides"]],
            "offers": [t for t in world["offers"] if me in t["sides"]],
        }

        if not data["me"]:
            return data

        if theme.get("orgs"):
            data["world"].update(
                law_view(world, theme, me, data["me"]["state"])
            )

        data["me"]["income"] = war_world.income(
            me, data["me"]["state"], world, war["turn"], theme
        )

        turns = conn.execute(
            "SELECT turn, game_date, news, reports FROM rpg_war_turns "
            "WHERE story_id = %s ORDER BY turn DESC LIMIT 8",
            (story_id,),
        ).fetchall()
        data["history"] = [
            {
                "turn": row["turn"],
                "game_date": row["game_date"],
                "news": row["news"],
                "report": json.loads(row["reports"]).get(str(user_id), ""),
            }
            for row in turns
        ]
        rows = conn.execute(
            "SELECT turn, sender, recipient, text FROM rpg_war_dispatches "
            "WHERE story_id = %s AND (sender = %s OR recipient = %s "
            "OR recipient IS NULL) ORDER BY id DESC LIMIT 30",
            (story_id, user_id, user_id),
        ).fetchall()
        data["dispatches"] = [
            {
                "turn": row["turn"],
                "from": names.get(row["sender"], "—"),
                "to": names.get(row["recipient"], "все"),
                "mine": row["sender"] == user_id,
                "text": row["text"],
            }
            for row in reversed(rows)
        ]

    return data


def law_view(world, theme, me, state):
    """Организации, договоры и суд: это открытые сведения."""

    orgs = []

    for key, org in war_orgs.catalogue(world, theme).items():
        names = war_orgs.members(world, key)
        level = war_orgs.level(world, key)
        orgs.append({
            "code": key,
            "name": org["name"],
            "group": org["group"],
            "about": org["about"],
            "bonus": war_orgs.BONUSES[org["bonus"]],
            "pact": org["pact"],
            "members": names,
            "level": level,
            "cost": 40 * level if level < war_orgs.MAX_LEVEL else 0,
            "leave": org["leave"],
            "head": org.get("head"),
            "allowed": not org["only"] or me in org["only"],
            "applicants": [
                a["by"] for a in world["applications"] if a["org"] == key
            ],
            "approved": [
                a["by"] for a in world["applications"]
                if a["org"] == key
                and me in world.get("approvals", {}).get(f"{key}:{a['by']}", [])
            ],
        })

    return {
        "orgs": orgs,
        "laws": [
            {
                "code": key, "name": law["name"], "about": law["about"],
                "parties": world["laws"].get(key, []),
            }
            for key, law in theme["laws"].items()
        ],
        "cases": world["cases"],
        "grounds": [
            v["by"] for v in world["violations"] if v["against"] == me
        ],
        "bulletin": world["bulletin"][-8:],
        "bonuses": war_orgs.BONUSES,
        "create_cost": war_orgs.CREATE_COST,
        "glossary": theme["glossary"],
        "reforms": [
            {
                "code": code, "name": name,
                "level": state.get("reforms", {}).get(code, 0),
                "cost": war_reforms.cost(state, code),
            }
            for code, name in theme["labels"]["reforms"].items()
        ],
        "reform": state.get("reform"),
        "referendum": state.get("referendum"),
        "question_cost": war_reforms.QUESTION_COST,
    }


def send_dispatch(user_id, story_id, country, text):
    ensure_schema()
    text = " ".join(text.split())

    if not text or len(text) > MAX_DISPATCH:
        fail("INVALID_TEXT", f"Депеша: от 1 до {MAX_DISPATCH} знаков.", 400)

    with db() as conn:
        coop.require_member(conn, user_id, story_id)
        war = read_war(conn, story_id, lock=True)

        if not war:
            fail("NO_GAME", "Партия не создана.")

        require_player(conn, user_id, story_id)
        recipient = None

        if country != "all":
            match = [
                row for row in read_players(conn, story_id)
                if row["country"] == country and row["user_id"] != user_id
            ]

            if not match:
                fail("UNKNOWN_COUNTRY", "Такой страны в партии нет.", 400)

            recipient = match[0]["user_id"]

        sent = conn.execute(
            "SELECT COUNT(*) AS total FROM rpg_war_dispatches "
            "WHERE story_id = %s AND sender = %s AND turn = %s",
            (story_id, user_id, war["turn"]),
        ).fetchone()["total"]

        if sent >= MAX_DISPATCHES_PER_TURN:
            fail("TOO_MANY", "Лимит депеш на этот ход исчерпан.", 429)

        conn.execute(
            "INSERT INTO rpg_war_dispatches "
            "(story_id, turn, sender, recipient, text) "
            "VALUES (%s, %s, %s, %s, %s)",
            (story_id, war["turn"], user_id, recipient, text),
        )


def clean_orders(orders, statement, target, build, attack, force, theme):
    if not isinstance(orders, dict) or set(orders) - set(SECTIONS):
        fail("INVALID_ORDERS", "Некорректные приказы.", 400)

    result = {}

    for key, value in [*orders.items(), ("statement", statement)]:
        if not isinstance(value, str):
            fail("INVALID_ORDERS", "Некорректные приказы.", 400)

        limit = MAX_STATEMENT if key == "statement" else MAX_ORDER

        if len(value) > limit:
            fail("ORDER_TOO_LONG", f"Не длиннее {limit} знаков.", 400)

        if value.strip():
            result[key] = value.strip()

    if not isinstance(target, str):
        fail("INVALID_ORDERS", "Некорректная цель разведки.", 400)

    if target:
        result["target"] = target

    if not isinstance(build, dict) or set(build) - set(theme["units"]):
        fail("INVALID_BUILD", "Неизвестный вид войск.", 400)

    if any(
        type(count) is not int or not 0 <= count <= war_world.MAX_BUILD
        for count in build.values()
    ):
        fail("INVALID_BUILD", "Заказ: от 0 до 10 единиц.", 400)

    ordered = {unit: count for unit, count in build.items() if count}

    if ordered:
        result["build"] = ordered

    if attack:
        if attack not in theme["regions"] or force not in (1, 2, 3):
            fail("INVALID_ATTACK", "Некорректная цель наступления.", 400)

        result["attack"] = {"region": attack, "force": force}

    if not result:
        fail("EMPTY_ORDERS", "Отдай хотя бы один приказ.", 400)

    return result


def submit_orders(user_id, story_id, turn, orders, statement, target,
                  build=None, attack="", force=1):
    """Сохраняет приказы. True, если все страны готовы."""

    ensure_schema()

    with db() as conn:
        coop.require_member(conn, user_id, story_id)
        war = read_war(conn, story_id, lock=True)

        if not war or war["status"] != "active":
            fail("NOT_STARTED", "Партия ещё не началась.")

        if war["turn"] != turn or war["resolving_at"]:
            fail("TURN_CHANGED", "Этот ход уже рассчитывается.")

        player = require_player(conn, user_id, story_id)
        cleaned = clean_orders(
            orders, statement, target, build or {}, attack, force,
            THEMES[war["theme"]],
        )

        if cleaned.get("attack") and load_world(
            war, THEMES[war["theme"]]
        )["regions"].get(attack) == player["country"]:
            fail("OWN_REGION", "Эта земля уже твоя.", 400)

        others = {
            row["country"] for row in read_players(conn, story_id)
        } - {player["country"]}

        if cleaned.get("target") and cleaned["target"] not in others:
            fail("UNKNOWN_COUNTRY", "Такой цели в партии нет.", 400)

        conn.execute(
            "UPDATE rpg_war_players SET orders = %s, orders_turn = %s "
            "WHERE story_id = %s AND user_id = %s",
            (json.dumps(cleaned, ensure_ascii=False), turn,
             story_id, user_id),
        )
        players = read_players(conn, story_id)

    return len(players) > 1 and all(
        row["orders_turn"] == turn for row in players
    )


# ------------------------------------------------------------
# Разведка: решает сервер, а не ИИ
# ------------------------------------------------------------

def spy_outcome(die, spy_state, target_state, bonus=0):
    total = (
        die + bonus
        + (spy_state["intel"] - 50) // 10
        - (target_state["counter"] - 50) // 10
    )

    if die == 1 or total <= 3:
        return "caught"
    if die == 20 or total >= 15:
        return "success"
    if total >= 10:
        return "partial"
    return "nothing"


def order_lines(orders, theme):
    return [
        f"{theme['sections'][key]}: {orders[key]}"
        for key in SECTIONS if orders.get(key)
    ]


def run_intel(story_id, turn, players, theme, world=None):
    """Возвращает добавки к закрытым докладам: {user_id: [строки]}."""

    extra = {row["user_id"]: [] for row in players}
    by_country = {row["country"]: row for row in players}

    for spy in players:
        target = by_country.get(spy["orders"].get("target"))

        # Цель прошлого хода не действует без новых приказов.
        if spy["orders_turn"] != turn or not target or target is spy:
            continue

        die = progress.server_die(
            spy["user_id"], f"{story_id}:{target['country']}", turn
        )
        world = world or {}
        outcome = spy_outcome(
            die, spy["state"], target["state"],
            war_orgs.bonus(world, theme, spy["country"], "intel") // 2,
        )
        lines = order_lines(
            target["orders"] if target["orders_turn"] == turn else {},
            theme,
        )
        head = f"🕵️ Разведка против: {target['name']} (D20 = {die})."
        mine = extra[spy["user_id"]]

        if outcome == "success":
            state = target["state"]
            forces = ", ".join(
                f"{theme['units'][unit]['name']} ×{count}"
                for unit, count in state.get("units", {}).items()
            )
            plan = (
                target["orders"].get("attack")
                if target["orders_turn"] == turn else None
            )

            if plan:
                lines.append(
                    f"{theme['attack']}: "
                    f"«{theme['regions'][plan['region']]}»"
                )

            mine.append(
                f"{head} Перехвачено:\n"
                + ("\n".join(lines) or "Новых приказов не обнаружено.")
                + f"\nСилы: {forces or 'не обнаружены'}. "
                f"{theme['money']}: {state.get('funds', 0)}."
            )
        elif outcome == "partial":
            piece = (
                lines[die % len(lines)][:160] + "…"
                if lines else "ничего определённого"
            )
            mine.append(f"{head} Обрывочные сведения: {piece}")
        elif outcome == "nothing":
            mine.append(f"{head} Ничего достоверного добыть не удалось.")
        else:
            mine.append(f"{head} Агентура раскрыта!")
            extra[target["user_id"]].append(
                f"🛡 Контрразведка поймала агентов страны {spy['name']}."
            )

    return extra


def scrub(text, secrets_list):
    """Убирает абзацы, дословно повторяющие чужие секреты."""

    windows = {
        secret[start:start + LEAK_WINDOW].lower()
        for secret in secrets_list
        for start in range(0, max(0, len(secret) - LEAK_WINDOW) + 1, 8)
        if len(secret) >= LEAK_WINDOW
    }

    return "\n".join(
        line for line in text.split("\n")
        if not any(window in line.lower() for window in windows)
    )


# ------------------------------------------------------------
# Расчёт хода
# ------------------------------------------------------------

def parse_verdict(text):
    data = json.loads(openrouter.strip_fence(text))

    if (
        not isinstance(data, dict)
        or not isinstance(data.get("news"), str)
        or not isinstance(data.get("reports"), dict)
    ):
        raise ValueError("verdict")

    return data


def ask_master(prompt):
    """Вердикт мастера: Gemini, запасные модели, затем OpenRouter."""

    models = [gemini.get_model_name()]
    models += [m for m in gemini.FALLBACK_MODELS if m not in models]

    for model in models:
        try:
            response = gemini.get_client().models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=MASTER_PROMPT,
                    response_mime_type="application/json",
                    max_output_tokens=8192,
                ),
            )

            return parse_verdict(response.text or "")
        except Exception as error:
            logger.warning(
                "Мастер стратегии %s: %s", model, type(error).__name__
            )

    if openrouter.configured():
        result = openrouter.request_scene(MASTER_PROMPT, prompt, {})

        if result:
            try:
                return parse_verdict(result[0])
            except ValueError:
                logger.warning("OpenRouter: неверный вердикт")

    fail(
        "AI_UNAVAILABLE",
        "Мастер сейчас недоступен. Приказы сохранены, рассчитай ход позже.",
        503,
    )


def claim(user_id, story_id, turn, forced):
    """Занимает ход, чтобы его не рассчитали дважды."""

    with db() as conn:
        room = coop.require_member(conn, user_id, story_id)

        if forced and room["owner_id"] != user_id:
            fail("OWNER_ONLY", "Рассчитать ход может только владелец.", 403)

        today = conn.execute(
            "SELECT COUNT(*) AS total FROM rpg_war_turns "
            "WHERE story_id = %s AND created_at > NOW() - INTERVAL '1 day'",
            (story_id,),
        ).fetchone()["total"]

        if today >= MAX_TURNS_PER_DAY:
            fail("DAILY_LIMIT", "Лимит ходов на сутки исчерпан.", 429)

        claimed = conn.execute(
            "UPDATE rpg_wars SET resolving_at = NOW() "
            "WHERE story_id = %s AND turn = %s AND status = 'active' "
            "AND (resolving_at IS NULL "
            "OR resolving_at < NOW() - INTERVAL '5 minutes') "
            "RETURNING scenario, game_date, theme, world",
            (story_id, turn),
        ).fetchone()

        if not claimed:
            fail("TURN_CHANGED", "Этот ход уже рассчитывается.")

        players = read_players(conn, story_id)

        if not any(row["orders_turn"] == turn for row in players):
            fail("NO_ORDERS", "Ни одна страна не отдала приказов.")

        news = conn.execute(
            "SELECT turn, news FROM rpg_war_turns WHERE story_id = %s "
            "ORDER BY turn DESC LIMIT 4",
            (story_id,),
        ).fetchall()
        dispatches = conn.execute(
            "SELECT sender, recipient, text FROM rpg_war_dispatches "
            "WHERE story_id = %s AND turn = %s ORDER BY id LIMIT 40",
            (story_id, turn),
        ).fetchall()

    return claimed, players, news, dispatches


def build_prompt(war, turn, players, news, dispatches, facts):
    codes = {row["user_id"]: row["country"] for row in players}
    parts = [
        f"РЕЖИМ: {THEMES[war['theme']]['title']}",
        f"ВВОДНАЯ:\n{war['scenario']}",
        f"Текущая дата в игре: {war['game_date'] or 'по вводной'}",
        "ПРОШЛЫЕ НОВОСТИ:\n" + "\n".join(
            f"Ход {row['turn']}: {row['news'][:700]}"
            for row in reversed(news)
        ),
        f"ХОД {turn}. Приказы стран (секретные):",
    ]

    for row in players:
        orders = row["orders"] if row["orders_turn"] == turn else {}
        lines = order_lines(orders, THEMES[war['theme']])

        if orders.get("statement"):
            lines.append(f"Публичное заявление: {orders['statement']}")

        parts.append(
            f"[{row['country']}] {row['name']}, показатели "
            f"{json.dumps(row['state'])}:\n"
            + ("\n".join(lines) or "Приказов нет.")
        )

    parts.append("ДЕПЕШИ ХОДА:\n" + "\n".join(
        f"{codes.get(row['sender'], '?')} → "
        f"{codes.get(row['recipient'], 'все')}: {row['text']}"
        for row in dispatches
    ))

    theme = THEMES[war["theme"]]

    if theme.get("orgs"):
        world = load_world(war, theme)
        war_orgs.ensure(world, theme, codes.values())
        catalogue = war_orgs.catalogue(world, theme)
        lines = []

        for row in players:
            joined = [
                org["name"] for key, org in catalogue.items()
                if row["country"] in war_orgs.members(world, key)
            ]
            signed = [
                law["name"] for key, law in theme["laws"].items()
                if row["country"] in world["laws"].get(key, [])
            ]
            lines.append(
                f"[{row['country']}] организации: {', '.join(joined)}. "
                f"Договоры: {', '.join(signed)}."
            )

        parts.append("ОРГАНИЗАЦИИ И ЗАКОНЫ МИРА:\n" + "\n".join(lines))

    parts.append("ФАКТЫ СЕРВЕРА:\n" + ("\n".join(facts) or "Нет."))

    return "\n\n".join(parts)


def simulate(story_id, turn, war, players):
    """Считает деньги, производство, бои и совет до обращения к ИИ."""

    theme = THEMES[war["theme"]]
    world = load_world(war, theme)
    active = {row["country"] for row in players}

    for code in set(world["regions"].values()) - active - {""}:
        war_world.remove_player(world, code)

    sides = {}

    for row in players:
        war_world.add_player(world, row["country"])
        sides[row["country"]] = {
            "name": row["name"],
            "state": war_world.prepare_state(
                json.loads(json.dumps(row["state"])), theme
            ),
            "orders": row["orders"] if row["orders_turn"] == turn else {},
        }

    events, notes = war_world.process(
        world, theme, turn, sides,
        lambda key: progress.server_die(0, f"{story_id}:{key}", turn),
    )

    return theme, world, sides, events, notes


def secrets_hidden_from(user_id, turn, players, dispatches):
    hidden = [
        value
        for row in players
        if row["user_id"] != user_id and row["orders_turn"] == turn
        for key, value in row["orders"].items() if key in SECTIONS
    ]
    hidden += [
        row["text"] for row in dispatches
        if row["recipient"] is not None
        and user_id not in (row["sender"], row["recipient"])
    ]

    return hidden


def apply_effects(state, effects):
    result = dict(state)

    for key in STATS:
        delta = effects.get(key) if isinstance(effects, dict) else 0

        if type(delta) is int:
            delta = max(-10, min(10, delta))
            result[key] = max(0, min(100, result[key] + delta))

    return result


def resolve(user_id, story_id, turn, forced=False):
    ensure_schema()
    war, players, news, dispatches = claim(user_id, story_id, turn, forced)

    try:
        outcome = simulate(story_id, turn, war, players)
        verdict = ask_master(
            build_prompt(war, turn, players, news, dispatches, outcome[3])
        )
        save_turn(story_id, turn, war, players, dispatches, verdict, outcome)
    except Exception:
        with db() as conn:
            conn.execute(
                "UPDATE rpg_wars SET resolving_at = NULL "
                "WHERE story_id = %s AND turn = %s",
                (story_id, turn),
            )

        raise


def save_turn(story_id, turn, war, players, dispatches, verdict, outcome):
    theme, world, sides, events, notes = outcome
    game_date = str(verdict.get("game_date") or war["game_date"])[:80]
    public = scrub(
        verdict["news"][:4000],
        secrets_hidden_from(None, turn, players, dispatches),
    )
    statements = [
        f"📢 {row['name']}: {row['orders']['statement']}"
        for row in players
        if row["orders_turn"] == turn and row["orders"].get("statement")
    ]
    public = "\n\n".join(
        part for part in [public, "\n".join(events), *statements] if part
    )
    intel = run_intel(story_id, turn, players, theme, world)
    reports = {}

    for row in players:
        own = verdict["reports"].get(row["country"])
        own = scrub(
            own[:4000] if isinstance(own, str) else "Изменений нет.",
            secrets_hidden_from(row["user_id"], turn, players, dispatches),
        )
        reports[str(row["user_id"])] = "\n\n".join(
            [own, "\n".join(notes[row["country"]]), *intel[row["user_id"]]]
        )

    effects = verdict.get("effects")
    effects = effects if isinstance(effects, dict) else {}

    with db() as conn:
        conn.execute(
            "INSERT INTO rpg_war_turns "
            "(story_id, turn, game_date, news, reports) "
            "VALUES (%s, %s, %s, %s, %s)",
            (story_id, turn, game_date, public,
             json.dumps(reports, ensure_ascii=False)),
        )

        for row in players:
            conn.execute(
                "UPDATE rpg_war_players SET state = %s "
                "WHERE story_id = %s AND user_id = %s",
                (
                    json.dumps(apply_effects(
                        sides[row["country"]]["state"],
                        effects.get(row["country"]),
                    )),
                    story_id,
                    row["user_id"],
                ),
            )

        save_world(conn, story_id, world)
        conn.execute(
            "UPDATE rpg_wars SET turn = turn + 1, game_date = %s, "
            "resolving_at = NULL WHERE story_id = %s",
            (game_date, story_id),
        )
