"""Личные надбавки к дневному лимиту ИИ: VIP и настройка владельца."""

import logging

from database import db

logger = logging.getLogger(__name__)

VIP_ITEM = "vip_pass"
VIP_BONUS = 30
MAX_LIMIT = 1000

SCHEMA = """
    CREATE TABLE IF NOT EXISTS rpg_limits (
        user_id BIGINT PRIMARY KEY,
        daily_limit INTEGER NOT NULL CHECK (daily_limit >= 0)
    )
"""


def ensure_schema(conn):
    conn.execute(SCHEMA)


def set_limit(user_id, value):
    """Личный лимит; None возвращает обычный."""

    with db() as conn:
        ensure_schema(conn)

        if value is None:
            conn.execute(
                "DELETE FROM rpg_limits WHERE user_id = %s", (user_id,)
            )
        else:
            conn.execute(
                "INSERT INTO rpg_limits (user_id, daily_limit) "
                "VALUES (%s, %s) ON CONFLICT (user_id) DO UPDATE SET "
                "daily_limit = EXCLUDED.daily_limit",
                (user_id, min(MAX_LIMIT, value)),
            )


def daily_limit(user_id, base):
    """Не мешает игре: при любой ошибке остаётся обычный лимит."""

    try:
        import shop

        shop.ensure_schema()

        with db() as conn:
            ensure_schema(conn)
            row = conn.execute(
                "SELECT daily_limit FROM rpg_limits WHERE user_id = %s",
                (user_id,),
            ).fetchone()

            if row:
                return int(row["daily_limit"])

            if VIP_ITEM in shop.owned_items(conn, user_id):
                return base + VIP_BONUS
    except Exception as error:
        logger.warning("Личный лимит: %s", type(error).__name__)

    return base
