"""
Путь: Бесконечная RPG 4.0
database.py

Работа с PostgreSQL (Neon).

Возможности:
- Облачные сохранения
- Аккаунты Telegram
- Истории и сообщения
- Персонажи и отношения
- Инвентарь и задания
- Долговременная память ИИ
- Игровые события
- Точки сохранения
- Достижения
- Пригласительные коды
- Администрирование
- Ограничения запросов
- Статистика
- Подготовка к генерации изображений и видео
"""

import logging

from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

import config


# ============================================================
# ЖУРНАЛИРОВАНИЕ
# ============================================================

logger = logging.getLogger(__name__)


# ============================================================
# ПОДКЛЮЧЕНИЕ К POSTGRESQL
# ============================================================

pool = ConnectionPool(
    conninfo=config.DATABASE_URL,
    min_size=config.DB_POOL_MIN,
    max_size=config.DB_POOL_MAX,
    timeout=config.DB_POOL_TIMEOUT,
    max_idle=config.DB_MAX_IDLE,
    max_lifetime=1800,
    open=False,
    check=ConnectionPool.check_connection,
    kwargs={
        "row_factory": dict_row,
        "connect_timeout": config.DB_CONNECT_TIMEOUT,
        "prepare_threshold": None,
    },
)


def open_database():
    """
    Открывает пул соединений с PostgreSQL.
    """

    pool.open()

    logger.info("Пул соединений PostgreSQL открыт")


def close_database():
    """
    Закрывает пул соединений.
    """

    pool.close()

    logger.info("Пул соединений PostgreSQL закрыт")


@contextmanager
def db():
    """
    Получение подключения к базе данных.

    При успешном выполнении изменения сохраняются.
    При возникновении ошибки выполняется откат.
    """

    with pool.connection() as conn:

        with conn.transaction():

            conn.execute(
                """
                SELECT set_config(
                    'statement_timeout',
                    %s,
                    true
                )
                """,
                (str(config.DB_STATEMENT_TIMEOUT_MS),),
            )

            yield conn


# ============================================================
# МИГРАЦИЯ 001
# ОСНОВНАЯ СТРУКТУРА RPG 4.0
# ============================================================

MIGRATION_001 = [

    # ========================================================
    # 1. АККАУНТЫ ПОЛЬЗОВАТЕЛЕЙ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_users (

        telegram_id BIGINT PRIMARY KEY
            CHECK (telegram_id > 0),

        username TEXT,

        first_name TEXT,

        last_name TEXT,

        language_code TEXT NOT NULL DEFAULT 'ru',

        access_granted BOOLEAN NOT NULL DEFAULT FALSE,

        is_blocked BOOLEAN NOT NULL DEFAULT FALSE,

        blocked_until TIMESTAMPTZ,

        block_reason TEXT,

        notifications_enabled BOOLEAN NOT NULL DEFAULT FALSE,

        total_turns BIGINT NOT NULL DEFAULT 0
            CHECK (total_turns >= 0),

        total_stories BIGINT NOT NULL DEFAULT 0
            CHECK (total_stories >= 0),

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        last_seen TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 2. ПЕРСОНАЛЬНЫЕ НАСТРОЙКИ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_user_settings (

        user_id BIGINT PRIMARY KEY
            REFERENCES rpg_users(telegram_id)
            ON DELETE CASCADE,

        theme TEXT NOT NULL DEFAULT 'midnight',

        font_size INTEGER NOT NULL DEFAULT 16
            CHECK (font_size BETWEEN 12 AND 32),

        animations BOOLEAN NOT NULL DEFAULT TRUE,

        haptic_feedback BOOLEAN NOT NULL DEFAULT TRUE,

        sound_enabled BOOLEAN NOT NULL DEFAULT FALSE,

        auto_scroll BOOLEAN NOT NULL DEFAULT TRUE,

        show_timestamps BOOLEAN NOT NULL DEFAULT TRUE,

        response_length TEXT NOT NULL DEFAULT 'medium',

        additional_settings JSONB NOT NULL DEFAULT '{}'::jsonb,

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 3. ПРИГЛАСИТЕЛЬНЫЕ КОДЫ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_invites (

        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        code_hash TEXT NOT NULL UNIQUE,

        code_hint TEXT,

        created_by BIGINT NOT NULL,

        max_uses INTEGER NOT NULL DEFAULT 1
            CHECK (max_uses > 0),

        used_count INTEGER NOT NULL DEFAULT 0
            CHECK (used_count >= 0),

        is_active BOOLEAN NOT NULL DEFAULT TRUE,

        expires_at TIMESTAMPTZ,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        revoked_at TIMESTAMPTZ,

        CHECK (used_count <= max_uses)

    )
    """,

    # ========================================================
    # 4. ИСТОРИЯ ИСПОЛЬЗОВАНИЯ КОДОВ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_invite_uses (

        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        invite_id BIGINT NOT NULL
            REFERENCES rpg_invites(id)
