from uuid import uuid4

from psycopg import sql
from psycopg.types.json import Jsonb

import savepoints

from stories import StoryError


RESTORE_STORAGE_VERSION = 1

RECOVERY_KIND = "before_manual_restore"

DELETE_ORDER = (
    "relationships",
    "messages",
    "memories",
    "inventory",
    "quests",
    "events",
    "characters",
)

INSERT_ORDER = (
    "characters",
    "relationships",
    "inventory",
    "quests",
    "events",
    "memories",
    "messages",
)


class RestoreStorageError(StoryError):
    pass


def invalid_restore():
    return RestoreStorageError(
        "INVALID_RESTORE_DATA",
        "Не удалось восстановить данные сохранения.",
        409,
    )


def validate_restore_snapshot(snapshot, story):
    savepoints.validate_savepoint_snapshot(
        snapshot,
        story,
    )

    state = snapshot["story"]

    if state["total_turns"] < 1:
        raise invalid_restore()

    if state["revision"] > story["revision"]:
        raise invalid_restore()

    messages = snapshot["messages"]

    last_turn = state["total_turns"]

    last_roles = {
        message["role"]
        for message in messages
        if message["turn_number"] == last_turn
    }

    if not {"user", "assistant"}.issubset(last_roles):
        raise invalid_restore()

    for field in (
        "title",
        "description",
        "genre",
        "difficulty",
        "memory_summary",
        "current_location",
        "game_time",
    ):
        if not isinstance(state.get(field), str):
            raise invalid_restore()

    if not state["title"].strip():
        raise invalid_restore()

    if len(state["title"]) > 100:
        raise invalid_restore()

    return snapshot


def get_table_name(key):
    table_name = savepoints.SNAPSHOT_TABLES.get(key)

    if not table_name:
        raise invalid_restore()

    return table_name


def delete_story_rows(conn, story_id):
    deleted = {}

    for key in DELETE_ORDER:
        table_name = get_table_name(key)

        query = sql.SQL(
            "DELETE FROM {} WHERE story_id = %s"
        ).format(
            sql.Identifier(table_name)
        )

        cursor = conn.execute(
            query,
            (story_id,),
        )

        deleted[key] = cursor.rowcount

    return deleted


def insert_snapshot_rows(conn, story_id, key, rows):
    table_name = get_table_name(key)

    if not isinstance(rows, list):
        raise invalid_restore()

    if not rows:
        return 0

    for row in rows:
        if not isinstance(row, dict):
            raise invalid_restore()

        if row.get("story_id") != str(story_id):
            raise invalid_restore()

    table = sql.Identifier(table_name)

    query = sql.SQL(
        "INSERT INTO {} "
        "OVERRIDING SYSTEM VALUE "
        "SELECT restored.* "
        "FROM jsonb_populate_recordset("
        "NULL::{}, %s::jsonb"
        ") AS restored "
        "WHERE restored.story_id = %s"
    ).format(
        table,
        table,
    )

    cursor = conn.execute(
        query,
        (
            Jsonb(rows),
            story_id,
        ),
    )

    if cursor.rowcount != len(rows):
        raise invalid_restore()

    return cursor.rowcount


def restore_story_rows(conn, story_id, snapshot):
    restored = {}

    for key in INSERT_ORDER:
        restored[key] = insert_snapshot_rows(
            conn,
            story_id,
            key,
            snapshot[key],
        )

    return restored


def restore_story_state(conn, story, snapshot):
    state = snapshot["story"]

    new_revision = story["revision"] + 1

    restored = conn.execute(
        "UPDATE rpg_stories SET "
        "title = %s, "
        "description = %s, "
        "genre = %s, "
        "difficulty = %s, "
        "world_settings = %s, "
        "player_state = %s, "
        "world_state = %s, "
        "memory_summary = %s, "
        "current_location = %s, "
        "game_time = %s, "
        "game_minutes = %s, "
        "total_turns = %s, "
        "revision = %s, "
        "updated_at = NOW() "
        "WHERE id = %s "
        "AND owner_id = %s "
        "AND revision = %s "
        "AND deleted_at IS NULL "
        "RETURNING id, title, revision, "
        "total_turns, game_time, game_minutes, "
        "current_location, updated_at",
        (
            state["title"],
            state["description"],
            state["genre"],
            state["difficulty"],
            Jsonb(state["world_settings"]),
            Jsonb(state["player_state"]),
            Jsonb(state["world_state"]),
            state["memory_summary"],
            state["current_location"],
            state["game_time"],
            state["game_minutes"],
            state["total_turns"],
            new_revision,
            story["id"],
            story["owner_id"],
            story["revision"],
        ),
    ).fetchone()

    if restored is None:
        raise RestoreStorageError(
            "RESTORE_STATE_CONFLICT",
            "История изменилась во время загрузки.",
            409,
        )

    return restored


def verify_restored_rows(conn, story_id, snapshot):
    expected = snapshot["statistics"]

    actual = {}

    for key in INSERT_ORDER:
        table = sql.Identifier(get_table_name(key))

        query = sql.SQL(
            "SELECT COUNT(*) AS total "
            "FROM {} WHERE story_id = %s"
        ).format(table)

        result = conn.execute(
            query,
            (story_id,),
        ).fetchone()

        actual[key] = result["total"]

        if actual[key] != expected[key]:
            raise invalid_restore()

    return actual


def apply_snapshot(conn, story, snapshot):
    validate_restore_snapshot(
        snapshot,
        story,
    )

    deleted = delete_story_rows(
        conn,
        story["id"],
    )

    restored = restore_story_rows(
        conn,
        story["id"],
        snapshot,
    )

    updated_story = restore_story_state(
        conn,
        story,
        snapshot,
    )

    verified = verify_restored_rows(
        conn,
        story["id"],
        snapshot,
    )

    return {
        "story": updated_story,
        "deleted": deleted,
        "restored": restored,
        "verified": verified,
    }


def get_recovery_row(conn, story_id, lock=False):
    query = (
        "SELECT * FROM rpg_savepoints "
        "WHERE story_id = %s "
        "AND is_automatic = TRUE "
        "AND snapshot->>'recovery_kind' = %s "
        "ORDER BY created_at DESC, id DESC "
        "LIMIT 1"
    )

    if lock:
        query += " FOR UPDATE"

    return conn.execute(
        query,
        (
            story_id,
            RECOVERY_KIND,
        ),
    ).fetchone()


def remove_recovery_rows(conn, story_id):
    cursor = conn.execute(
        "DELETE FROM rpg_savepoints "
        "WHERE story_id = %s "
        "AND is_automatic = TRUE "
        "AND snapshot->>'recovery_kind' = %s",
        (
            story_id,
            RECOVERY_KIND,
        ),
    )

    return cursor.rowcount


def create_recovery_copy(conn, story):
    if story["total_turns"] < 1:
        raise invalid_restore()

    snapshot = savepoints.build_savepoint_snapshot(
        conn,
        story,
    )

    snapshot["recovery_kind"] = RECOVERY_KIND
    snapshot["recovery_revision"] = story["revision"] + 1

    savepoints.validate_snapshot_size(snapshot)

    remove_recovery_rows(
        conn,
        story["id"],
    )

    recovery_id = uuid4()

    row = conn.execute(
        "INSERT INTO rpg_savepoints "
        "(id, story_id, title, description, "
        "turn_number, snapshot, is_automatic) "
        "VALUES (%s, %s, %s, %s, %s, %s, TRUE) "
        "RETURNING id, story_id, title, "
        "turn_number, created_at",
        (
            recovery_id,
            story["id"],
            "Перед загрузкой сохранения",
            "Автоматическая резервная копия истории.",
            story["total_turns"],
            Jsonb(snapshot),
        ),
    ).fetchone()

    return row


def delete_recovery_copy(conn, story_id, recovery_id):
    row = conn.execute(
        "DELETE FROM rpg_savepoints "
        "WHERE id = %s "
        "AND story_id = %s "
        "AND is_automatic = TRUE "
        "AND snapshot->>'recovery_kind' = %s "
        "RETURNING id",
        (
            recovery_id,
            story_id,
            RECOVERY_KIND,
        ),
    ).fetchone()

    if row is None:
        raise RestoreStorageError(
            "RECOVERY_NOT_FOUND",
            "Резервная копия не найдена.",
            404,
        )


def get_restore_storage_info():
    return {
        "version": RESTORE_STORAGE_VERSION,
        "restored_tables": list(INSERT_ORDER),
        "transaction_required": True,
        "automatic_recovery_copy": True,
        "preserve_story_identity": True,
        "restore_calendar": True,
        "restore_inventory": True,
        "restore_relationships": True,
        "restore_memories": True,
        "restore_messages": True,
    }
