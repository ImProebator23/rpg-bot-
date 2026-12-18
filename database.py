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
            ON DELETE CASCADE,

        user_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id)
            ON DELETE CASCADE,

        used_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        UNIQUE (invite_id, user_id)

    )
    """,

    # ========================================================
    # 5. ИГРОВЫЕ ИСТОРИИ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_stories (

        id UUID PRIMARY KEY,

        owner_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id)
            ON DELETE CASCADE,

        parent_story_id UUID
            REFERENCES rpg_stories(id)
            ON DELETE SET NULL,

        title TEXT NOT NULL DEFAULT 'Новая история'
            CHECK (char_length(title) BETWEEN 1 AND 100),

        description TEXT NOT NULL DEFAULT '',

        genre TEXT NOT NULL DEFAULT 'custom',

        difficulty TEXT NOT NULL DEFAULT 'normal',

        world_settings JSONB NOT NULL DEFAULT '{}'::jsonb,

        player_state JSONB NOT NULL DEFAULT '{}'::jsonb,

        world_state JSONB NOT NULL DEFAULT '{}'::jsonb,

        memory_summary TEXT NOT NULL DEFAULT '',

        current_location TEXT NOT NULL DEFAULT '',

        game_time TEXT NOT NULL DEFAULT '',

        game_minutes BIGINT NOT NULL DEFAULT 0
            CHECK (game_minutes >= 0),

        total_turns BIGINT NOT NULL DEFAULT 0
            CHECK (total_turns >= 0),

        revision BIGINT NOT NULL DEFAULT 0
            CHECK (revision >= 0),

        is_archived BOOLEAN NOT NULL DEFAULT FALSE,

        is_favorite BOOLEAN NOT NULL DEFAULT FALSE,

        deleted_at TIMESTAMPTZ,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 6. СООБЩЕНИЯ И ИГРОВЫЕ ХОДЫ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_messages (

        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        turn_number BIGINT NOT NULL
            CHECK (turn_number >= 0),

        role TEXT NOT NULL
            CHECK (
                role IN (
                    'user',
                    'assistant',
                    'event'
                )
            ),

        content TEXT NOT NULL
            CHECK (char_length(content) > 0),

        choices JSONB NOT NULL DEFAULT '[]'::jsonb,

        scene_data JSONB NOT NULL DEFAULT '{}'::jsonb,

        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

        is_bookmarked BOOLEAN NOT NULL DEFAULT FALSE,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        UNIQUE (story_id, turn_number, role)

    )
    """,

    # ========================================================
    # 7. ПЕРСОНАЖИ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_characters (

        id UUID PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        name TEXT NOT NULL,

        character_type TEXT NOT NULL DEFAULT 'npc'
            CHECK (
                character_type IN (
                    'player',
                    'npc',
                    'companion'
                )
            ),

        age INTEGER
            CHECK (age IS NULL OR age >= 0),

        gender TEXT,

        occupation TEXT,

        description TEXT NOT NULL DEFAULT '',

        appearance JSONB NOT NULL DEFAULT '{}'::jsonb,

        personality JSONB NOT NULL DEFAULT '{}'::jsonb,

        biography TEXT NOT NULL DEFAULT '',

        attributes JSONB NOT NULL DEFAULT '{}'::jsonb,

        knowledge JSONB NOT NULL DEFAULT '{}'::jsonb,

        location TEXT,

        mood TEXT,

        is_alive BOOLEAN NOT NULL DEFAULT TRUE,

        is_active BOOLEAN NOT NULL DEFAULT TRUE,

        first_met_turn BIGINT NOT NULL DEFAULT 0,

        last_seen_turn BIGINT NOT NULL DEFAULT 0,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        UNIQUE (story_id, id)

    )
    """,

    # ========================================================
    # 8. ОТНОШЕНИЯ С ПЕРСОНАЖАМИ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_relationships (

        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        story_id UUID NOT NULL,

        character_id UUID NOT NULL,

        relationship_type TEXT NOT NULL DEFAULT 'stranger',

        trust INTEGER NOT NULL DEFAULT 0
            CHECK (trust BETWEEN 0 AND 100),

        respect INTEGER NOT NULL DEFAULT 0
            CHECK (respect BETWEEN 0 AND 100),

        sympathy INTEGER NOT NULL DEFAULT 0
            CHECK (sympathy BETWEEN 0 AND 100),

        affection INTEGER NOT NULL DEFAULT 0
            CHECK (affection BETWEEN 0 AND 100),

        hostility INTEGER NOT NULL DEFAULT 0
            CHECK (hostility BETWEEN 0 AND 100),

        jealousy INTEGER NOT NULL DEFAULT 0
            CHECK (jealousy BETWEEN 0 AND 100),

        relationship_notes TEXT NOT NULL DEFAULT '',

        important_events JSONB NOT NULL DEFAULT '[]'::jsonb,

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        FOREIGN KEY (story_id, character_id)
            REFERENCES rpg_characters(story_id, id)
            ON DELETE CASCADE,

        UNIQUE (story_id, character_id)

    )
    """,

    # ========================================================
    # 9. ИНВЕНТАРЬ И ЭКИПИРОВКА
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_inventory (

        id UUID PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        name TEXT NOT NULL,

        description TEXT NOT NULL DEFAULT '',

        category TEXT NOT NULL DEFAULT 'other',

        quantity INTEGER NOT NULL DEFAULT 1
            CHECK (quantity > 0),

        rarity TEXT NOT NULL DEFAULT 'common',

        weight NUMERIC(12, 3)
            CHECK (weight IS NULL OR weight >= 0),

        price NUMERIC(18, 2)
            CHECK (price IS NULL OR price >= 0),

        durability INTEGER
            CHECK (
                durability IS NULL OR
                durability BETWEEN 0 AND 100
            ),

        is_equipped BOOLEAN NOT NULL DEFAULT FALSE,

        properties JSONB NOT NULL DEFAULT '{}'::jsonb,

        acquired_turn BIGINT NOT NULL DEFAULT 0,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 10. ЗАДАНИЯ И КВЕСТЫ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_quests (

        id UUID PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        title TEXT NOT NULL,

        description TEXT NOT NULL DEFAULT '',

        quest_type TEXT NOT NULL DEFAULT 'side',

        status TEXT NOT NULL DEFAULT 'available'
            CHECK (
                status IN (
                    'available',
                    'active',
                    'completed',
                    'failed',
                    'abandoned'
                )
            ),

        objectives JSONB NOT NULL DEFAULT '[]'::jsonb,

        rewards JSONB NOT NULL DEFAULT '{}'::jsonb,

        progress INTEGER NOT NULL DEFAULT 0
            CHECK (progress BETWEEN 0 AND 100),

        started_turn BIGINT,

        completed_turn BIGINT,

        deadline_game_minutes BIGINT,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 11. ДОЛГОВРЕМЕННАЯ ПАМЯТЬ ИИ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_memories (

        id UUID PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        category TEXT NOT NULL DEFAULT 'event',

        content TEXT NOT NULL
            CHECK (char_length(content) > 0),

        importance INTEGER NOT NULL DEFAULT 5
            CHECK (importance BETWEEN 1 AND 10),

        tags JSONB NOT NULL DEFAULT '[]'::jsonb,

        source_turn BIGINT NOT NULL DEFAULT 0,

        is_active BOOLEAN NOT NULL DEFAULT TRUE,

        is_pinned BOOLEAN NOT NULL DEFAULT FALSE,

        last_used_at TIMESTAMPTZ,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 12. СОБЫТИЯ ИГРОВОГО МИРА
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_events (

        id UUID PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        title TEXT NOT NULL,

        description TEXT NOT NULL DEFAULT '',

        event_type TEXT NOT NULL DEFAULT 'world',

        scheduled_game_minutes BIGINT,

        status TEXT NOT NULL DEFAULT 'pending'
            CHECK (
                status IN (
                    'pending',
                    'completed',
                    'cancelled'
                )
            ),

        event_data JSONB NOT NULL DEFAULT '{}'::jsonb,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        processed_at TIMESTAMPTZ

    )
    """,

    # ========================================================
    # 13. ТОЧКИ СОХРАНЕНИЯ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_savepoints (

        id UUID PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        title TEXT NOT NULL,

        description TEXT NOT NULL DEFAULT '',

        turn_number BIGINT NOT NULL
            CHECK (turn_number >= 0),

        snapshot JSONB NOT NULL,

        is_automatic BOOLEAN NOT NULL DEFAULT FALSE,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 14. ДОСТИЖЕНИЯ ИГРОКОВ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_achievements (

        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        user_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id)
            ON DELETE CASCADE,

        achievement_code TEXT NOT NULL,

        title TEXT NOT NULL,

        description TEXT NOT NULL DEFAULT '',

        unlocked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        UNIQUE (user_id, achievement_code)

    )
    """,

    # ========================================================
    # 15. ГАЛЕРЕЯ И МЕДИАФАЙЛЫ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_media (

        id UUID PRIMARY KEY,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        media_type TEXT NOT NULL
            CHECK (
                media_type IN (
                    'image',
                    'video',
                    'audio'
                )
            ),

        title TEXT NOT NULL DEFAULT '',

        storage_key TEXT NOT NULL,

        provider TEXT,

        metadata JSONB NOT NULL DEFAULT '{}'::jsonb,

        is_favorite BOOLEAN NOT NULL DEFAULT FALSE,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 16. СТАТИСТИКА ИСПОЛЬЗОВАНИЯ ИИ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_ai_usage (

        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        user_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id)
            ON DELETE CASCADE,

        provider TEXT NOT NULL,

        model TEXT NOT NULL,

        request_type TEXT NOT NULL DEFAULT 'text',

        input_tokens INTEGER NOT NULL DEFAULT 0
            CHECK (input_tokens >= 0),

        output_tokens INTEGER NOT NULL DEFAULT 0
            CHECK (output_tokens >= 0),

        success BOOLEAN NOT NULL DEFAULT FALSE,

        duration_ms INTEGER NOT NULL DEFAULT 0
            CHECK (duration_ms >= 0),

        error_code TEXT,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 17. ОГРАНИЧЕНИЕ ЗАПРОСОВ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_rate_limits (

        scope_key TEXT NOT NULL,

        action TEXT NOT NULL,

        window_start TIMESTAMPTZ NOT NULL,

        request_count INTEGER NOT NULL DEFAULT 0
            CHECK (request_count >= 0),

        PRIMARY KEY (scope_key, action)

    )
    """,

    # ========================================================
    # 18. ЖУРНАЛ ДЕЙСТВИЙ АДМИНИСТРАТОРА
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_admin_logs (

        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

        admin_id BIGINT NOT NULL,

        action TEXT NOT NULL,

        target_user_id BIGINT,

        details JSONB NOT NULL DEFAULT '{}'::jsonb,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 19. ГЛОБАЛЬНЫЕ НАСТРОЙКИ СЕРВЕРА
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_server_settings (

        key TEXT PRIMARY KEY,

        value JSONB NOT NULL,

        updated_by BIGINT,

        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

    )
    """,

    # ========================================================
    # 20. ОБРАБОТКА ОБНОВЛЕНИЙ TELEGRAM
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_telegram_updates (

        update_id BIGINT PRIMARY KEY,

        status TEXT NOT NULL DEFAULT 'processing'
            CHECK (
                status IN (
                    'processing',
                    'completed',
                    'failed'
                )
            ),

        attempts INTEGER NOT NULL DEFAULT 1
            CHECK (attempts > 0),

        received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        processed_at TIMESTAMPTZ,

        lease_until TIMESTAMPTZ

    )
    """,

    # ========================================================
    # 21. ЗАПРОСЫ НА ИГРОВЫЕ ХОДЫ
    # ========================================================

    """
    CREATE TABLE IF NOT EXISTS rpg_turn_requests (

        id UUID PRIMARY KEY,

        user_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id)
            ON DELETE CASCADE,

        story_id UUID NOT NULL
            REFERENCES rpg_stories(id)
            ON DELETE CASCADE,

        expected_revision BIGINT NOT NULL
            CHECK (expected_revision >= 0),

        request_hash TEXT NOT NULL,

        status TEXT NOT NULL DEFAULT 'processing'
            CHECK (
                status IN (
                    'processing',
                    'completed',
                    'failed',
                    'cancelled'
                )
            ),

        result_revision BIGINT,

        error_code TEXT,

        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

        completed_at TIMESTAMPTZ,

        lease_until TIMESTAMPTZ

    )
    """,

    # ========================================================
    # ИНДЕКСЫ ДЛЯ УСКОРЕНИЯ РАБОТЫ
    # ========================================================

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_users_last_seen
    ON rpg_users(last_seen DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_users_access
    ON rpg_users(access_granted, is_blocked)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_invites_status
    ON rpg_invites(is_active, expires_at)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_invites_created
    ON rpg_invites(created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_invite_uses_user
    ON rpg_invite_uses(user_id)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_stories_owner
    ON rpg_stories(owner_id, updated_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_stories_active
    ON rpg_stories(owner_id, updated_at DESC)
    WHERE deleted_at IS NULL
    AND is_archived = FALSE
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_stories_deleted
    ON rpg_stories(deleted_at)
    WHERE deleted_at IS NOT NULL
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_stories_favorite
    ON rpg_stories(owner_id, updated_at DESC)
    WHERE is_favorite = TRUE
    AND deleted_at IS NULL
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_stories_parent
    ON rpg_stories(parent_story_id)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_messages_story
    ON rpg_messages(story_id, id DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_messages_bookmarks
    ON rpg_messages(story_id, id DESC)
    WHERE is_bookmarked = TRUE
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_characters_story
    ON rpg_characters(story_id, is_active)
    """,

    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_rpg_single_player
    ON rpg_characters(story_id)
    WHERE character_type = 'player'
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_inventory_story
    ON rpg_inventory(story_id, category)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_quests_story
    ON rpg_quests(story_id, status)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_memories_story
    ON rpg_memories(
        story_id,
        is_active,
        importance DESC,
        created_at DESC
    )
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_memories_pinned
    ON rpg_memories(story_id)
    WHERE is_pinned = TRUE
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_events_story
    ON rpg_events(
        story_id,
        status,
        scheduled_game_minutes
    )
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_savepoints_story
    ON rpg_savepoints(story_id, created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_media_story
    ON rpg_media(story_id, created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_ai_usage_user
    ON rpg_ai_usage(user_id, created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_ai_usage_date
    ON rpg_ai_usage(created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_rate_limits_date
    ON rpg_rate_limits(window_start)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_admin_logs_date
    ON rpg_admin_logs(created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_updates_status
    ON rpg_telegram_updates(status, received_at)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_turn_requests_user
    ON rpg_turn_requests(user_id, created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_turn_requests_story
    ON rpg_turn_requests(story_id, created_at DESC)
    """,

    """
    CREATE INDEX IF NOT EXISTS idx_rpg_turn_requests_status
    ON rpg_turn_requests(status, lease_until)
    """,

    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_rpg_one_active_turn
    ON rpg_turn_requests(story_id)
    WHERE status = 'processing'
    """,

]


# ============================================================
# РЕЕСТР МИГРАЦИЙ
# ============================================================

MIGRATIONS = {
    1: MIGRATION_001,
}


# ============================================================
# ИНИЦИАЛИЗАЦИЯ БАЗЫ ДАННЫХ
# ============================================================

def initialize_database():
    """
    Создаёт таблицы и применяет новые миграции.

    Уже выполненные миграции повторно не запускаются.
    """

    logger.info("Начало инициализации базы данных")

    with db() as conn:

        # Защита от одновременного запуска миграций.

        conn.execute(
            "SELECT pg_advisory_xact_lock(%s)",
            (741_004_001,),
        )

        # Таблица версий структуры базы данных.

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS rpg_schema_migrations (

                version INTEGER PRIMARY KEY,

                applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()

            )
            """
        )

        rows = conn.execute(
            """
            SELECT version
            FROM rpg_schema_migrations
            """
        ).fetchall()

        applied_versions = {
            row["version"]
            for row in rows
        }

        for version in sorted(MIGRATIONS):

            if version in applied_versions:
                continue

            logger.info(
                "Применение миграции базы данных: %s",
                version,
            )

            for statement in MIGRATIONS[version]:

                conn.execute(statement)

            conn.execute(
                """
                INSERT INTO rpg_schema_migrations (
                    version
                )
                VALUES (%s)
                """,
                (version,),
            )

            logger.info(
                "Миграция %s выполнена",
                version,
            )

        # ====================================================
        # СОЗДАНИЕ АККАУНТА ВЛАДЕЛЬЦА
        # ====================================================

        conn.execute(
            """
            INSERT INTO rpg_users (

                telegram_id,

                access_granted,

                is_blocked

            )
            VALUES (%s, TRUE, FALSE)

            ON CONFLICT (telegram_id)

            DO UPDATE SET

                access_granted = TRUE,

                is_blocked = FALSE,

                blocked_until = NULL,

                block_reason = NULL,

                updated_at = NOW()

            WHERE
                rpg_users.access_granted = FALSE
                OR rpg_users.is_blocked = TRUE
                OR rpg_users.blocked_until IS NOT NULL
                OR rpg_users.block_reason IS NOT NULL

            """,
            (config.ADMIN_ID,),
        )

        # ====================================================
        # НАСТРОЙКИ ВЛАДЕЛЬЦА
        # ====================================================

        conn.execute(
            """
            INSERT INTO rpg_user_settings (
                user_id
            )

            VALUES (%s)

            ON CONFLICT (user_id)
            DO NOTHING
            """,
            (config.ADMIN_ID,),
        )

        # ====================================================
        # НАСТРОЙКИ СЕРВЕРА ПО УМОЛЧАНИЮ
        # ====================================================

        conn.execute(
            """
            INSERT INTO rpg_server_settings (

                key,

                value,

                updated_by

            )
            VALUES (

                'maintenance_mode',

                to_jsonb(%s::boolean),

                %s

            )

            ON CONFLICT (key)
            DO NOTHING
            """,
            (
                config.MAINTENANCE_MODE,
                config.ADMIN_ID,
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_server_settings (

                key,

                value,

                updated_by

            )
            VALUES (

                'registration_open',

                to_jsonb(%s::boolean),

                %s

            )

            ON CONFLICT (key)
            DO NOTHING
            """,
            (
                config.REGISTRATION_OPEN,
                config.ADMIN_ID,
            ),
        )

    logger.info(
        "Инициализация базы данных RPG 4.0 завершена"
    )


# ============================================================
# ПРОВЕРКА ДОСТУПНОСТИ БАЗЫ ДАННЫХ
# ============================================================

def database_health():
    """
    Проверяет доступность PostgreSQL.

    Возвращает True или False.
    """

    try:

        with db() as conn:

            result = conn.execute(
                """
                SELECT 1 AS healthy
                """
            ).fetchone()

            return bool(
                result and result["healthy"] == 1
            )

    except Exception as exc:

        logger.error(
            "Ошибка подключения к PostgreSQL: %s",
            type(exc).__name__,
        )

        return False


# ============================================================
# СТАТИСТИКА БАЗЫ ДАННЫХ
# ============================================================

def get_database_statistics():
    """
    Получение общей статистики для администратора.

    Не возвращает пароли, ключи и содержимое историй.
    """

    with db() as conn:

        result = conn.execute(
            """
            SELECT

                (
                    SELECT COUNT(*)
                    FROM rpg_users
                ) AS total_users,

                (
                    SELECT COUNT(*)
                    FROM rpg_users
                    WHERE access_granted = TRUE
                    AND (
                        is_blocked = FALSE
                        OR blocked_until <= NOW()
                    )
                ) AS active_accounts,

                (
                    SELECT COUNT(*)
                    FROM rpg_users
                    WHERE last_seen >=
                        NOW() - INTERVAL '15 minutes'
                ) AS recently_active,

                (
                    SELECT COUNT(*)
                    FROM rpg_users
                    WHERE is_blocked = TRUE
                    AND (
                        blocked_until IS NULL
                        OR blocked_until > NOW()
                    )
                ) AS blocked_users,

                (
                    SELECT COUNT(*)
                    FROM rpg_stories
                    WHERE deleted_at IS NULL
                ) AS total_stories,

                (
                    SELECT COUNT(*)
                    FROM rpg_messages
                ) AS total_messages,

                (
                    SELECT COUNT(*)
                    FROM rpg_characters
                ) AS total_characters,

                (
                    SELECT COUNT(*)
                    FROM rpg_invites
                    WHERE is_active = TRUE
                    AND revoked_at IS NULL
                    AND used_count < max_uses
                    AND (
                        expires_at IS NULL
                        OR expires_at > NOW()
                    )
                ) AS active_invites,

                (
                    SELECT COUNT(*)
                    FROM rpg_ai_usage
                    WHERE created_at >= (
                        date_trunc(
                            'day',
                            NOW() AT TIME ZONE 'UTC'
                        ) AT TIME ZONE 'UTC'
                    )
                ) AS ai_requests_today,

                (
                    SELECT COUNT(*)
                    FROM rpg_media
                ) AS total_media
            """
        ).fetchone()

        return dict(result)


# ============================================================
# ОЧИСТКА ВРЕМЕННЫХ ДАННЫХ
# ============================================================

def cleanup_expired_records():
    """
    Очистка устаревших служебных данных.

    Игровые истории, сообщения, персонажи,
    предметы и сохранения не удаляются.
    """

    with db() as conn:

        # Старые записи ограничений запросов.

        rate_limits = conn.execute(
            """
            DELETE FROM rpg_rate_limits

            WHERE window_start <
                NOW() - INTERVAL '7 days'
            """
        ).rowcount

        # Уже обработанные обновления Telegram.

        telegram_updates = conn.execute(
            """
            DELETE FROM rpg_telegram_updates

            WHERE status = 'completed'

            AND processed_at <
                NOW() - INTERVAL '7 days'
            """
        ).rowcount

        # Зависшие запросы игровых ходов.

        expired_turns = conn.execute(
            """
            UPDATE rpg_turn_requests

            SET

                status = 'failed',

                error_code = 'REQUEST_EXPIRED',

                completed_at = NOW(),

                lease_until = NULL

            WHERE status = 'processing'

            AND lease_until IS NOT NULL

            AND lease_until < NOW()
            """
        ).rowcount

        # Старые служебные записи запросов.

        old_turn_requests = conn.execute(
            """
            DELETE FROM rpg_turn_requests

            WHERE status IN (
                'completed',
                'failed',
                'cancelled'
            )

            AND completed_at <
                NOW() - INTERVAL '30 days'
            """
        ).rowcount

        result = {

            "rate_limits": rate_limits,

            "telegram_updates": telegram_updates,

            "expired_turns": expired_turns,

            "old_turn_requests": old_turn_requests,

        }

    logger.info(
        "Очистка служебных данных завершена: %s",
        result,
    )

    return result


# ============================================================
# САМОСТОЯТЕЛЬНАЯ ПРОВЕРКА БАЗЫ ДАННЫХ
# ============================================================

if __name__ == "__main__":

    logging.basicConfig(
        level=getattr(
            logging,
            config.LOG_LEVEL,
            logging.INFO,
        ),
        format=(
            "%(asctime)s | "
            "%(levelname)s | "
            "%(name)s | "
            "%(message)s"
        ),
    )

    try:

        logger.info(
            "Запуск проверки базы данных RPG 4.0"
        )

        open_database()

        initialize_database()

        if not database_health():

            raise RuntimeError(
                "PostgreSQL недоступен"
            )

        logger.info(
            "Подключение к PostgreSQL успешно"
        )

        stats = get_database_statistics()

        logger.info(
            "Пользователей: %s",
            stats["total_users"],
        )

        logger.info(
            "Историй: %s",
            stats["total_stories"],
        )

        logger.info(
            "Сообщений: %s",
            stats["total_messages"],
        )

        logger.info(
            "Персонажей: %s",
            stats["total_characters"],
        )

        logger.info(
            "Проверка базы данных завершена успешно"
        )

    except Exception as exc:

        logger.error(
            "Ошибка инициализации базы данных: %s",
            type(exc).__name__,
        )

        raise

    finally:

        close_database()
