"""Магазин оформлений и особых героев: Telegram Stars и бонусные звёзды."""

import os
import threading
import uuid

import progress
from database import db
from stories import StoryError

ITEMS = {
    "theme_gold": ("theme", "Тема «Золото»", "STARS_PRICE_THEME", 50),
    "theme_blood": ("theme", "Тема «Багровая луна»", "STARS_PRICE_THEME", 50),
    "hero_mage": ("hero", "Герой: изгнанный архимаг", "STARS_PRICE_HERO", 30),
    "hero_agent": ("hero", "Герой: агент без памяти", "STARS_PRICE_HERO", 30),
}

SCHEMA = """
    CREATE TABLE IF NOT EXISTS rpg_purchases (
        charge_id TEXT PRIMARY KEY,
        user_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id) ON DELETE CASCADE,
        item TEXT NOT NULL,
        stars INTEGER NOT NULL DEFAULT 0 CHECK (stars >= 0),
        bonus INTEGER NOT NULL DEFAULT 0 CHECK (bonus >= 0),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
"""

_schema_lock = threading.Lock()
_schema_ready = False


def ensure_schema():
    global _schema_ready

    with _schema_lock:
        if not _schema_ready:
            with db() as conn:
                conn.execute(SCHEMA)

            _schema_ready = True


def stars_enabled():
    # Настоящие платежи включает только владелец переменной в Render.
    value = os.getenv("STARS_ENABLED", "").strip().lower()

    return value in {"1", "true", "yes", "on"}


def price(item):
    _, _, variable, default = ITEMS[item]
    value = os.getenv(variable, "").strip()

    if value.isdigit() and 1 <= int(value) <= 10000:
        return int(value)

    return default


def require_item(item):
    if item not in ITEMS:
        raise StoryError("ITEM_NOT_FOUND", "Товар не найден.", 404)


def owned_items(conn, user_id):
    rows = conn.execute(
        "SELECT DISTINCT item FROM rpg_purchases WHERE user_id = %s",
        (user_id,),
    ).fetchall()

    return {row["item"] for row in rows}


def bonus_balance(conn, user_id, points):
    spent = conn.execute(
        "SELECT COALESCE(SUM(bonus), 0) AS total FROM rpg_purchases "
        "WHERE user_id = %s",
        (user_id,),
    ).fetchone()["total"]

    return max(0, points - int(spent))


def catalog(user_id):
    ensure_schema()
    points = progress.referral_summary(user_id)["points"]

    with db() as conn:
        owned = owned_items(conn, user_id)
        balance = bonus_balance(conn, user_id, points)

    return {
        "stars_enabled": stars_enabled(),
        "bonus": balance,
        "items": [
            {
                "id": item,
                "kind": kind,
                "title": title,
                "price": price(item),
                "owned": item in owned,
            }
            for item, (kind, title, _, _) in ITEMS.items()
        ],
    }


def redeem(user_id, item):
    """Покупка за бонусные звёзды, полученные за приглашения."""

    require_item(item)
    ensure_schema()
    points = progress.referral_summary(user_id)["points"]

    with db() as conn:
        # Блокировка строки игрока не даёт потратить баллы дважды.
        conn.execute(
            "SELECT 1 FROM rpg_users WHERE telegram_id = %s FOR UPDATE",
            (user_id,),
        )

        if item in owned_items(conn, user_id):
            raise StoryError("ALREADY_OWNED", "Уже куплено.", 409)

        if bonus_balance(conn, user_id, points) < price(item):
            raise StoryError(
                "NOT_ENOUGH_BONUS", "Не хватает бонусных звёзд.", 409
            )

        conn.execute(
            "INSERT INTO rpg_purchases (charge_id, user_id, item, bonus) "
            "VALUES (%s, %s, %s, %s)",
            (f"bonus:{uuid.uuid4().hex}", user_id, item, price(item)),
        )


def gift(user_id, item):
    """Подарок от администрации. False, если дарить некому или нечего."""

    require_item(item)
    ensure_schema()

    with db() as conn:
        user = conn.execute(
            "SELECT 1 FROM rpg_users WHERE telegram_id = %s FOR UPDATE",
            (user_id,),
        ).fetchone()

        if not user or item in owned_items(conn, user_id):
            return False

        conn.execute(
            "INSERT INTO rpg_purchases (charge_id, user_id, item) "
            "VALUES (%s, %s, %s)",
            (f"gift:{uuid.uuid4().hex}", user_id, item),
        )

    return True


def invoice(user_id, item):
    """Параметры createInvoiceLink для Telegram Stars."""

    require_item(item)

    if not stars_enabled():
        raise StoryError(
            "STARS_DISABLED", "Оплата звёздами пока выключена.", 409
        )

    ensure_schema()

    with db() as conn:
        if item in owned_items(conn, user_id):
            raise StoryError("ALREADY_OWNED", "Уже куплено.", 409)

    title = ITEMS[item][1]

    return {
        "title": title[:32],
        "description": f"{title}. Вопросы об оплате: команда /paysupport.",
        "payload": f"{item}:{user_id}",
        "provider_token": "",
        "currency": "XTR",
        "prices": [{"label": title[:32], "amount": price(item)}],
    }


def parse_payload(payload, user_id):
    item, _, owner = str(payload).partition(":")

    return item if item in ITEMS and owner == str(user_id) else None


def check_payment(user_id, payload, currency, amount):
    """Проверка перед списанием. Возвращает текст отказа или None."""

    item = parse_payload(payload, user_id)

    if not stars_enabled():
        return "Магазин временно закрыт."

    if not item or currency != "XTR" or amount != price(item):
        return "Счёт устарел. Открой магазин и создай новый."

    ensure_schema()

    with db() as conn:
        if item in owned_items(conn, user_id):
            return "Этот товар уже куплен."

    return None


def record_payment(user_id, payload, charge_id, amount):
    """Фиксирует оплаченную покупку. Повторный вызов безопасен."""

    item = parse_payload(payload, user_id)

    if not item or not charge_id:
        return False

    ensure_schema()

    with db() as conn:
        conn.execute(
            "INSERT INTO rpg_purchases (charge_id, user_id, item, stars) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (charge_id) DO NOTHING",
            (charge_id, user_id, item, amount),
        )

    return True


def find_payment(charge_id):
    ensure_schema()

    with db() as conn:
        return conn.execute(
            "SELECT user_id, item, stars FROM rpg_purchases "
            "WHERE charge_id = %s AND stars > 0",
            (charge_id,),
        ).fetchone()


def remove_payment(charge_id):
    with db() as conn:
        conn.execute(
            "DELETE FROM rpg_purchases WHERE charge_id = %s", (charge_id,)
        )
