"""Путь: Бесконечная RPG 4.0 — интеграционные тесты PostgreSQL."""

import os
import sys
import uuid

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

import auth
import config

from database import (
    db,
    open_database,
    close_database,
    initialize_database,
    database_health,
    get_database_statistics,
    cleanup_expired_records,
)


# ============================================================
# ЗАЩИТА ОТ ЗАПУСКА НА НАСТОЯЩЕЙ БАЗЕ
# ============================================================

def ensure_test_environment():
    address = urlsplit(config.DATABASE_URL)

    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise RuntimeError("Тест разрешён только в GitHub Actions")

    if os.environ.get("RPG_TEST_MODE") != "true":
        raise RuntimeError("Тестовый режим отключён")

    if address.hostname not in ("localhost", "127.0.0.1"):
        raise RuntimeError("Запрещено подключение к внешней базе")

    if address.path != "/rpg_test_db":
        raise RuntimeError("Некорректная тестовая база данных")

    if address.username != "rpg_test":
        raise RuntimeError("Некорректный тестовый пользователь")

    if address.query:
        raise RuntimeError("Дополнительные параметры запрещены")

    print("✅ Тестовое окружение подтверждено")


# ============================================================
# ТЕСТОВЫЕ ПОЛЬЗОВАТЕЛИ
# ============================================================

ADMIN_ID = config.ADMIN_ID

PLAYER_1 = 100000001
PLAYER_2 = 100000002
PLAYER_3 = 100000003
PLAYER_4 = 100000004
PLAYER_5 = 100000005
PLAYER_6 = 100000006
PLAYER_7 = 100000007


def create_test_user(user_id):
    return auth.register_user({
        "id": user_id,
        "first_name": f"Игрок {user_id}",
        "username": f"player_{user_id}",
        "language_code": "ru",
        "is_bot": False,
    })


def expect_auth_error(function, expected_code):
    try:
        function()
    except auth.AuthError as error:
        assert error.code == expected_code, (
            f"Ожидалась ошибка {expected_code}, "
            f"получена {error.code}"
        )
        return

    raise AssertionError(
        f"Ожидалась ошибка авторизации: {expected_code}"
    )


# ============================================================
# ПРОВЕРКА ТАБЛИЦ
# ============================================================

def test_database_structure():
    required_tables = {
        "rpg_users",
        "rpg_user_settings",
        "rpg_invites",
        "rpg_invite_uses",
        "rpg_stories",
        "rpg_messages",
        "rpg_characters",
        "rpg_relationships",
        "rpg_inventory",
        "rpg_quests",
        "rpg_memories",
        "rpg_events",
        "rpg_savepoints",
        "rpg_achievements",
        "rpg_media",
        "rpg_ai_usage",
        "rpg_rate_limits",
        "rpg_admin_logs",
        "rpg_server_settings",
        "rpg_telegram_updates",
        "rpg_turn_requests",
        "rpg_schema_migrations",
    }

    with db() as conn:
        rows = conn.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_type = 'BASE TABLE'
            """
        ).fetchall()

        available_tables = {
            row["table_name"]
            for row in rows
        }

        missing = required_tables - available_tables

        assert not missing, f"Отсутствуют таблицы: {missing}"

        migrations = conn.execute(
            """
            SELECT version
            FROM rpg_schema_migrations
            ORDER BY version
            """
        ).fetchall()

        assert any(row["version"] == 1 for row in migrations)

    print(f"✅ Все {len(required_tables)} таблицы созданы")
    print("✅ Миграции зарегистрированы")


# ============================================================
# ПРОВЕРКА ПОВТОРНОЙ ИНИЦИАЛИЗАЦИИ
# ============================================================

def test_repeated_initialization():
    initialize_database()
    initialize_database()

    with db() as conn:
        result = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_schema_migrations
            WHERE version = 1
            """
        ).fetchone()

        assert result["total"] == 1

    print("✅ Повторная инициализация базы работает корректно")


# ============================================================
# ПРОВЕРКА АДМИНИСТРАТОРА
# ============================================================

def test_administrator():
    admin = auth.get_user(ADMIN_ID)

    assert admin is not None
    assert auth.is_admin(ADMIN_ID)
    assert auth.has_access(admin)
    assert not auth.user_is_blocked(admin)

    expect_auth_error(
        lambda: auth.block_user(ADMIN_ID, ADMIN_ID),
        "ADMIN_PROTECTED",
    )

    expect_auth_error(
        lambda: auth.revoke_access(ADMIN_ID, ADMIN_ID),
        "ADMIN_PROTECTED",
    )

    print("✅ Аккаунт владельца создан")
    print("✅ Защита владельца работает")


# ============================================================
# ПРОВЕРКА РЕГИСТРАЦИИ
# ============================================================

def test_registration():
    auth.set_registration_open(ADMIN_ID, False)

    for user_id in (
        PLAYER_1,
        PLAYER_2,
        PLAYER_3,
        PLAYER_4,
        PLAYER_5,
        PLAYER_6,
        PLAYER_7,
    ):
        user = create_test_user(user_id)

        assert user["telegram_id"] == user_id
        assert not auth.has_access(user)
        assert not auth.is_admin(user_id)

    repeated = create_test_user(PLAYER_1)

    assert repeated["telegram_id"] == PLAYER_1

    with db() as conn:
        result = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_users
            WHERE telegram_id = %s
            """,
            (PLAYER_1,),
        ).fetchone()

        assert result["total"] == 1

    print("✅ Регистрация пользователей работает")
    print("✅ Повторная регистрация не создаёт дубликаты")


# ============================================================
# ПРОВЕРКА ОДНОРАЗОВОГО КОДА
# ============================================================

def test_single_invite():
    invite = auth.create_invite(
        ADMIN_ID,
        max_uses=1,
        expiration_days=7,
    )

    assert invite["max_uses"] == 1
    assert invite["used_count"] == 0

    result = auth.redeem_invite(
        PLAYER_1,
        invite["code"],
    )

    assert result["success"]
    assert not result["already_active"]

    player = auth.get_user(PLAYER_1)

    assert auth.has_access(player)

    repeated = auth.redeem_invite(
        PLAYER_1,
        invite["code"],
    )

    assert repeated["already_active"]

    expect_auth_error(
        lambda: auth.redeem_invite(PLAYER_2, invite["code"]),
        "INVALID_INVITE",
    )

    with db() as conn:
        row = conn.execute(
            """
            SELECT code_hash, used_count
            FROM rpg_invites
            WHERE id = %s
            """,
            (invite["id"],),
        ).fetchone()

        assert row["used_count"] == 1
        assert row["code_hash"] != invite["code"]
        assert row["code_hash"] == auth.hash_invite_code(
            invite["code"]
        )

    print("✅ Одноразовое приглашение работает")
    print("✅ Повторная активация другим игроком отклонена")
    print("✅ В базе хранится хеш приглашения")


# ============================================================
# ПРОВЕРКА МНОГОРАЗОВЫХ КОДОВ
# ============================================================

def test_multiple_invite():
    invite = auth.create_invite(
        ADMIN_ID,
        max_uses=2,
        expiration_days=30,
    )

    auth.redeem_invite(PLAYER_2, invite["code"])
    auth.redeem_invite(PLAYER_3, invite["code"])

    assert auth.has_access(auth.get_user(PLAYER_2))
    assert auth.has_access(auth.get_user(PLAYER_3))

    expect_auth_error(
        lambda: auth.redeem_invite(PLAYER_4, invite["code"]),
        "INVALID_INVITE",
    )

    print("✅ Многоразовые приглашения работают")
    print("✅ Ограничение количества активаций работает")


# ============================================================
# ПРОВЕРКА ОТОЗВАННОГО КОДА
# ============================================================

def test_revoked_invite():
    invite = auth.create_invite(
        ADMIN_ID,
        max_uses=5,
    )

    auth.revoke_invite(
        ADMIN_ID,
        invite["id"],
    )

    expect_auth_error(
        lambda: auth.redeem_invite(PLAYER_4, invite["code"]),
        "INVALID_INVITE",
    )

    print("✅ Отозванные приглашения недействительны")


# ============================================================
# ПРОВЕРКА ИСТЁКШЕГО КОДА
# ============================================================

def test_expired_invite():
    invite = auth.create_invite(
        ADMIN_ID,
        max_uses=1,
    )

    with db() as conn:
        conn.execute(
            """
            UPDATE rpg_invites
            SET expires_at = NOW() - INTERVAL '1 day'
            WHERE id = %s
            """,
            (invite["id"],),
        )

    expect_auth_error(
        lambda: auth.redeem_invite(PLAYER_4, invite["code"]),
        "INVALID_INVITE",
    )

    print("✅ Истёкшие приглашения недействительны")


# ============================================================
# ПРОВЕРКА ОДНОВРЕМЕННОЙ АКТИВАЦИИ
# ============================================================

def test_concurrent_invite():
    invite = auth.create_invite(
        ADMIN_ID,
        max_uses=1,
    )

    def activate(user_id):
        try:
            result = auth.redeem_invite(
                user_id,
                invite["code"],
            )

            return result["success"]

        except auth.AuthError as error:
            assert error.code == "INVALID_INVITE"
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                activate,
                [PLAYER_5, PLAYER_6],
            )
        )

    assert sum(results) == 1

    with db() as conn:
        result = conn.execute(
            """
            SELECT used_count
            FROM rpg_invites
            WHERE id = %s
            """,
            (invite["id"],),
        ).fetchone()

        assert result["used_count"] == 1

    print("✅ Одноразовый код получает только один игрок")


# ============================================================
# ПРОВЕРКА БЛОКИРОВОК
# ============================================================

def test_blocking():
    auth.block_user(
        ADMIN_ID,
        PLAYER_1,
        reason="Тестирование временной блокировки",
        duration_hours=24,
    )

    player = auth.get_user(PLAYER_1)

    assert auth.user_is_blocked(player)
    assert not auth.has_access(player)
    assert player["blocked_until"] is not None

    expect_auth_error(
        lambda: auth.require_access(player),
        "ACCOUNT_BLOCKED",
    )

    auth.unblock_user(ADMIN_ID, PLAYER_1)

    player = auth.get_user(PLAYER_1)

    assert not auth.user_is_blocked(player)
    assert auth.has_access(player)

    auth.block_user(ADMIN_ID, PLAYER_1)

    player = auth.get_user(PLAYER_1)

    assert auth.user_is_blocked(player)
    assert player["blocked_until"] is None

    auth.unblock_user(ADMIN_ID, PLAYER_1)

    print("✅ Временная блокировка работает")
    print("✅ Бессрочная блокировка работает")
    print("✅ Разблокировка работает")


# ============================================================
# ПРОВЕРКА ПРАВ АДМИНИСТРАТОРА
# ============================================================

def test_permissions():
    expect_auth_error(
        lambda: auth.create_invite(PLAYER_1),
        "ADMIN_REQUIRED",
    )

    expect_auth_error(
        lambda: auth.list_users(PLAYER_1),
        "ADMIN_REQUIRED",
    )

    expect_auth_error(
        lambda: auth.block_user(PLAYER_1, PLAYER_2),
        "ADMIN_REQUIRED",
    )

    auth.grant_access(ADMIN_ID, PLAYER_4)

    assert auth.has_access(auth.get_user(PLAYER_4))

    auth.revoke_access(ADMIN_ID, PLAYER_4)

    assert not auth.has_access(auth.get_user(PLAYER_4))

    print("✅ Ограничения административных прав работают")
    print("✅ Ручная выдача и отзыв доступа работают")


# ============================================================
# ПРОВЕРКА ОГРАНИЧЕНИЯ ЗАПРОСОВ
# ============================================================

def test_rate_limits():
    scope = "database_test_player"

    for _ in range(3):
        assert auth.check_rate_limit(
            scope,
            "test_action",
            limit=3,
            window_seconds=60,
        )

    assert not auth.check_rate_limit(
        scope,
        "test_action",
        limit=3,
        window_seconds=60,
    )

    with db() as conn:
        conn.execute(
            """
            UPDATE rpg_rate_limits
            SET window_start = NOW() - INTERVAL '5 minutes'
            WHERE scope_key = %s
              AND action = 'test_action'
            """,
            (scope,),
        )

    assert auth.check_rate_limit(
        scope,
        "test_action",
        limit=3,
        window_seconds=60,
    )

    print("✅ Ограничение количества запросов работает")
    print("✅ Обновление временного окна работает")


# ============================================================
# ПРОВЕРКА ТЕХНИЧЕСКИХ РАБОТ
# ============================================================

def test_server_settings():
    auth.set_maintenance_mode(ADMIN_ID, True)

    assert auth.maintenance_enabled()

    player = auth.get_user(PLAYER_1)
    admin = auth.get_user(ADMIN_ID)

    expect_auth_error(
        lambda: auth.require_game_available(player),
        "MAINTENANCE_MODE",
    )

    auth.require_game_available(admin)

    auth.set_maintenance_mode(ADMIN_ID, False)

    assert not auth.maintenance_enabled()

    auth.require_game_available(player)

    auth.set_registration_open(ADMIN_ID, True)

    assert auth.registration_is_open()

    player = create_test_user(PLAYER_7)

    assert auth.has_access(player)

    auth.set_registration_open(ADMIN_ID, False)

    assert not auth.registration_is_open()

    print("✅ Технические работы работают")
    print("✅ Управление регистрацией работает")


# ============================================================
# ПРОВЕРКА ИГРОВЫХ ИСТОРИЙ
# ============================================================

def test_story_storage():
    story_id = uuid.uuid4()
    character_id = uuid.uuid4()
    item_id = uuid.uuid4()
    quest_id = uuid.uuid4()
    memory_id = uuid.uuid4()
    savepoint_id = uuid.uuid4()

    with db() as conn:
        conn.execute(
            """
            INSERT INTO rpg_stories (
                id,
                owner_id,
                title,
                genre,
                world_settings,
                player_state,
                world_state,
                current_location,
                game_time,
                total_turns
            )
            VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s
            )
            """,
            (
                story_id,
                PLAYER_1,
                "Тестовая история",
                "historical",
                Jsonb({"realism": True}),
                Jsonb({"health": 100}),
                Jsonb({"weather": "rain"}),
                "Москва",
                "22.06.1941 04:00",
                1,
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_messages (
                story_id,
                turn_number,
                role,
                content
            )
            VALUES (%s, %s, %s, %s)
            """,
            (
                story_id,
                1,
                "user",
                "Я выглянул в окно.",
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_messages (
                story_id,
                turn_number,
                role,
                content,
                choices
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                story_id,
                1,
                "assistant",
                "За окном начинался новый день.",
                Jsonb([
                    "Выйти на улицу",
                    "Включить радио",
                    "Сесть за стол",
                    "Посмотреть на часы",
                ]),
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_characters (
                id,
                story_id,
                name,
                character_type,
                age,
                personality
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                character_id,
                story_id,
                "Алиса",
                "npc",
                24,
                Jsonb({"kind": True}),
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_relationships (
                story_id,
                character_id,
                trust,
                respect,
                sympathy
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                story_id,
                character_id,
                75,
                60,
                85,
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_inventory (
                id,
                story_id,
                name,
                quantity,
                category
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                item_id,
                story_id,
                "Карманные часы",
                1,
                "accessory",
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_quests (
                id,
                story_id,
                title,
                status,
                progress
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                quest_id,
                story_id,
                "Встретиться с другом",
                "active",
                25,
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_memories (
                id,
                story_id,
                content,
                importance,
                source_turn
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                memory_id,
                story_id,
                "Игрок пообещал встретиться с другом.",
                9,
                1,
            ),
        )

        conn.execute(
            """
            INSERT INTO rpg_savepoints (
                id,
                story_id,
                title,
                turn_number,
                snapshot
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                savepoint_id,
                story_id,
                "Начало истории",
                1,
                Jsonb({
                    "game_time": "22.06.1941 04:00",
                    "location": "Москва",
                    "health": 100,
                }),
            ),
        )

    with db() as conn:
        story = conn.execute(
            """
            SELECT *
            FROM rpg_stories
            WHERE id = %s
              AND owner_id = %s
            """,
            (story_id, PLAYER_1),
        ).fetchone()

        assert story is not None
        assert story["title"] == "Тестовая история"
        assert story["player_state"]["health"] == 100

        messages = conn.execute(
            """
            SELECT *
            FROM rpg_messages
            WHERE story_id = %s
            ORDER BY id
            """,
            (story_id,),
        ).fetchall()

        assert len(messages) == 2
        assert messages[0]["role"] == "user"
        assert messages[1]["role"] == "assistant"
        assert len(messages[1]["choices"]) == 4

        relationship = conn.execute(
            """
            SELECT *
            FROM rpg_relationships
            WHERE story_id = %s
              AND character_id = %s
            """,
            (story_id, character_id),
        ).fetchone()

        assert relationship["trust"] == 75
        assert relationship["sympathy"] == 85

        memory = conn.execute(
            """
            SELECT *
            FROM rpg_memories
            WHERE id = %s
            """,
            (memory_id,),
        ).fetchone()

        assert memory["importance"] == 9

        savepoint = conn.execute(
            """
            SELECT snapshot
            FROM rpg_savepoints
            WHERE id = %s
            """,
            (savepoint_id,),
        ).fetchone()

        assert savepoint["snapshot"]["health"] == 100

        item = conn.execute(
            """
            SELECT name
            FROM rpg_inventory
            WHERE id = %s
            """,
            (item_id,),
        ).fetchone()

        assert item["name"] == "Карманные часы"

        quest = conn.execute(
            """
            SELECT progress
            FROM rpg_quests
            WHERE id = %s
            """,
            (quest_id,),
        ).fetchone()

        assert quest["progress"] == 25

    print("✅ Сохранение игровых историй работает")
    print("✅ Сохранение сообщений работает")
    print("✅ Сохранение вариантов действий работает")
    print("✅ Сохранение персонажей и отношений работает")
    print("✅ Сохранение инвентаря работает")
    print("✅ Сохранение заданий работает")
    print("✅ Сохранение воспоминаний работает")
    print("✅ Точки сохранения записываются и читаются")


# ============================================================
# ПРОВЕРКА ОТКАТА ТРАНЗАКЦИЙ
# ============================================================

def test_transaction_rollback():
    story_id = uuid.uuid4()

    try:
        with db() as conn:
            conn.execute(
                """
                INSERT INTO rpg_stories (
                    id,
                    owner_id,
                    title
                )
                VALUES (%s, %s, %s)
                """,
                (
                    story_id,
                    PLAYER_1,
                    "История для проверки отката",
                ),
            )

            raise ValueError("TEST_ROLLBACK")

    except ValueError as error:
        assert str(error) == "TEST_ROLLBACK"

    with db() as conn:
        result = conn.execute(
            """
            SELECT id
            FROM rpg_stories
            WHERE id = %s
            """,
            (story_id,),
        ).fetchone()

        assert result is None

    print("✅ Откат незавершённых транзакций работает")


# ============================================================
# ПРОВЕРКА СТАТИСТИКИ
# ============================================================

def test_statistics():
    stats = get_database_statistics()

    assert stats["total_users"] >= 8
    assert stats["total_stories"] >= 1
    assert stats["total_messages"] >= 2
    assert stats["total_characters"] >= 1

    user_stats = auth.get_user_statistics(PLAYER_1)

    assert user_stats["stories"] >= 1
    assert user_stats["total_turns"] >= 1

    print("✅ Общая статистика работает")
    print("✅ Персональная статистика работает")


# ============================================================
# ПРОВЕРКА ОЧИСТКИ
# ============================================================

def test_cleanup():
    before = get_database_statistics()

    result = cleanup_expired_records()

    assert isinstance(result, dict)

    after = get_database_statistics()

    assert before["total_stories"] == after["total_stories"]
    assert before["total_messages"] == after["total_messages"]

    print("✅ Очистка служебных данных работает")
    print("✅ Игровые истории после очистки сохранены")


# ============================================================
# ЗАПУСК ВСЕХ ТЕСТОВ
# ============================================================

def main():
    print("=" * 60)
    print("ПУТЬ: БЕСКОНЕЧНАЯ RPG 4.0")
    print("ИНТЕГРАЦИОННАЯ ПРОВЕРКА POSTGRESQL")
    print("=" * 60)

    ensure_test_environment()

    open_database()

    try:
        assert database_health(), "PostgreSQL недоступна"

        print("✅ Подключение к PostgreSQL установлено")

        initialize_database()

        tests = [
            test_database_structure,
            test_repeated_initialization,
            test_administrator,
            test_registration,
            test_single_invite,
            test_multiple_invite,
            test_revoked_invite,
            test_expired_invite,
            test_concurrent_invite,
            test_blocking,
            test_permissions,
            test_rate_limits,
            test_server_settings,
            test_story_storage,
            test_transaction_rollback,
            test_statistics,
            test_cleanup,
        ]

        for index, test in enumerate(tests, start=1):
            print()
            print(f"[{index}/{len(tests)}] {test.__name__}")
            test()

        print()
        print("=" * 60)
        print("ВСЕ ПРОВЕРКИ POSTGRESQL УСПЕШНО ЗАВЕРШЕНЫ")
        print(f"Выполнено групп тестов: {len(tests)}")
        print("=" * 60)

        return 0

    finally:
        close_database()


if __name__ == "__main__":
    sys.exit(main())
