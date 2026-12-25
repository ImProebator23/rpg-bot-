"""Помощники владельца: кто из пользователей тоже администратор."""

import logging
import threading
import time

import config
from database import db

logger = logging.getLogger(__name__)

CACHE_SECONDS = 30

SCHEMA = """
    CREATE TABLE IF NOT EXISTS rpg_staff (
        user_id BIGINT PRIMARY KEY,
        added_by BIGINT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
"""


class StaffError(Exception):
    pass


_lock = threading.RLock()
_cache = frozenset()
_loaded_at = None
_schema_ready = False


def ensure_schema(conn):
    global _schema_ready

    if not _schema_ready:
        conn.execute(SCHEMA)


def reset_cache():
    global _loaded_at

    with _lock:
        _loaded_at = None


def staff_ids():
    """Список помощников; при ошибке базы — никто, кроме владельца."""

    global _cache, _loaded_at, _schema_ready

    with _lock:
        now = time.monotonic()

        if _loaded_at is not None and now - _loaded_at < CACHE_SECONDS:
            return _cache

        try:
            with db() as conn:
                ensure_schema(conn)
                rows = conn.execute("SELECT user_id FROM rpg_staff").fetchall()

            _schema_ready = True
            _cache = frozenset(row["user_id"] for row in rows)
            _loaded_at = now
        except Exception as error:
            logger.warning("Список помощников: %s", type(error).__name__)
            return frozenset()

        return _cache


def is_owner(user_id):
    return type(user_id) is int and user_id == config.ADMIN_ID


def is_staff(user_id):
    return type(user_id) is int and user_id in staff_ids()


def require_owner(user_id):
    if not is_owner(user_id):
        raise StaffError("Это может только владелец бота.")


def add_admin(owner_id, user_id):
    require_owner(owner_id)

    if is_owner(user_id):
        raise StaffError("Ты и так владелец.")

    with db() as conn:
        ensure_schema(conn)
        user = conn.execute(
            "SELECT is_blocked FROM rpg_users WHERE telegram_id = %s",
            (user_id,),
        ).fetchone()

        if not user:
            raise StaffError("Сначала этот человек должен нажать /start.")
        if user["is_blocked"]:
            raise StaffError("Игрок заблокирован. Сначала разблокируй его.")

        conn.execute(
            "INSERT INTO rpg_staff (user_id, added_by) VALUES (%s, %s) "
            "ON CONFLICT (user_id) DO NOTHING",
            (user_id, owner_id),
        )
        conn.execute(
            "UPDATE rpg_users SET access_granted = TRUE "
            "WHERE telegram_id = %s",
            (user_id,),
        )

    reset_cache()


def remove_admin(owner_id, user_id):
    require_owner(owner_id)

    with db() as conn:
        ensure_schema(conn)
        removed = conn.execute(
            "DELETE FROM rpg_staff WHERE user_id = %s RETURNING user_id",
            (user_id,),
        ).fetchone()

    reset_cache()

    if not removed:
        raise StaffError("Этот пользователь не помощник.")


def list_admins():
    with db() as conn:
        ensure_schema(conn)

        return conn.execute(
            "SELECT s.user_id, u.first_name, u.username, s.created_at "
            "FROM rpg_staff s "
            "LEFT JOIN rpg_users u ON u.telegram_id = s.user_id "
            "ORDER BY s.created_at"
        ).fetchall()


def recent_actions(limit=15):
    with db() as conn:
        return conn.execute(
            "SELECT admin_id, action, target_user_id, created_at "
            "FROM rpg_admin_logs ORDER BY created_at DESC, id DESC LIMIT %s",
            (limit,),
        ).fetchall()
