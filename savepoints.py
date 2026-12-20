import json

from uuid import uuid4

from psycopg import sql
from psycopg.types.json import Jsonb

import config

from auth import (
    get_user,
    get_user_limits,
    require_game_available,
)
from database import db
from stories import (
    StoryError,
    require_story,
    require_story_idle,
    validate_text,
    validate_uuid,
)


SAVEPOINT_VERSION = 1

MAX_SAVEPOINT_TITLE = 100
MAX_SAVEPOINT_DESCRIPTION = 1000
MAX_SNAPSHOT_BYTES = 2 * 1024 * 1024

SNAPSHOT_TABLES = {
    "messages": "rpg_messages",
    "characters": "rpg_characters",
    "relationships": "rpg_relationships",
    "inventory": "rpg_inventory",
    "quests": "rpg_quests",
    "events": "rpg_events",
    "memories": "rpg_memories",
}

STORY_FIELDS = (
    "title",
    "description",
    "genre",
    "difficulty",
    "world_settings",
    "player_state",
    "world_state",
    "memory_summary",
    "current_location",
    "game_time",
    "game_minutes",
    "total_turns",
    "revision",
)


class SavepointError(StoryError):
    pass


def require_savepoint_access(user_id):
    if not config.FEATURE_SAVEPOINTS:
        raise SavepointError(
            "SAVEPOINTS_DISABLED",
            "Ручные сохранения временно отключены.",
            403,
        )

    if type(user_id) is not int or user_id <= 0:
        raise SavepointError(
            "INVALID_USER",
            "Некорректный пользователь.",
            401,
        )

    user = get_user(user_id)

    if not user:
        raise SavepointError(
            "USER_NOT_FOUND",
            "Пользователь не найден.",
            404,
        )

    require_game_available(user)

    return user


def invalid_snapshot():
    return SavepointError(
        "INVALID_SAVEPOINT",
        "Данные сохранения повреждены или несовместимы.",
        409,
    )


def snapshot_too_large():
    return SavepointError(
        "SAVEPOINT_TOO_LARGE",
        "История слишком большая для ручного сохранения.",
        413,
    )


def validate_revision(story, expected_revision):
    if expected_revision is None:
        return

    if (
        type(expected_revision) is not int
        or expected_revision < 0
    ):
        raise SavepointError(
            "INVALID_REVISION",
            "Некорректная версия истории.",
            400,
        )

    if story["revision"] != expected_revision:
        raise SavepointError(
            "STATE_CONFLICT",
            "История изменилась. Обновите страницу.",
            409,
        )


def validate_savepoint_title(title):
    return validate_text(
        title,
        MAX_SAVEPOINT_TITLE,
    )


def validate_savepoint_description(description):
    if description is None:
        return ""

    return validate_text(
        description,
        MAX_SAVEPOINT_DESCRIPTION,
        required=False,
    )


def get_snapshot_size(snapshot):
    try:
        serialized = json.dumps(
            snapshot,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )

        return len(serialized.encode("utf-8"))

    except (ValueError, TypeError, OverflowError) as exc:
        raise invalid_snapshot() from exc


def validate_snapshot_size(snapshot):
    size = get_snapshot_size(snapshot)

    if size > MAX_SNAPSHOT_BYTES:
        raise snapshot_too_large()

    return size


def capture_story_state(story):
    result = {}

    for field in STORY_FIELDS:
        if field not in story:
            raise invalid_snapshot()

        result[field] = story[field]

    return result


def capture_table_rows(conn, story_id, table_name):
    if table_name not in SNAPSHOT_TABLES.values():
        raise invalid_snapshot()

    query = sql.SQL(
        "SELECT COALESCE("
        "jsonb_agg(to_jsonb(t) ORDER BY t.id), "
        "'[]'::jsonb"
        ") AS rows "
        "FROM {} AS t "
        "WHERE t.story_id = %s"
    ).format(
        sql.Identifier(table_name)
    )

    row = conn.execute(
        query,
        (story_id,),
    ).fetchone()

    if row is None:
        raise invalid_snapshot()

    return row["rows"]


def estimate_snapshot_size(conn, story_id):
    total = 0

    for table_name in SNAPSHOT_TABLES.values():
        query = sql.SQL(
            "SELECT COALESCE("
            "SUM(octet_length(to_jsonb(t)::text)), "
            "0"
            ") AS total "
            "FROM {} AS t "
            "WHERE t.story_id = %s"
        ).format(
            sql.Identifier(table_name)
        )

        result = conn.execute(
            query,
            (story_id,),
        ).fetchone()

        total += int(result["total"])

        if total > MAX_SNAPSHOT_BYTES:
            raise snapshot_too_large()

    return total


def build_snapshot_statistics(snapshot):
    return {
        key: len(snapshot[key])
        for key in SNAPSHOT_TABLES
    }


def build_savepoint_snapshot(conn, story):
    story_id = story["id"]

    estimate_snapshot_size(
        conn,
        story_id,
    )

    snapshot = {
        "version": SAVEPOINT_VERSION,
        "story_id": str(story_id),
        "owner_id": story["owner_id"],
        "story": capture_story_state(story),
    }

    for key, table_name in SNAPSHOT_TABLES.items():
        snapshot[key] = capture_table_rows(
            conn,
            story_id,
            table_name,
        )

    snapshot["statistics"] = build_snapshot_statistics(
        snapshot
    )

    validate_savepoint_snapshot(
        snapshot,
        story,
    )

    return snapshot


def validate_savepoint_snapshot(snapshot, story):
    if not isinstance(snapshot, dict):
        raise invalid_snapshot()

    if (
        type(snapshot.get("version")) is not int
        or snapshot["version"] != SAVEPOINT_VERSION
    ):
        raise invalid_snapshot()

    if snapshot.get("story_id") != str(story["id"]):
        raise invalid_snapshot()

    if snapshot.get("owner_id") != story["owner_id"]:
        raise invalid_snapshot()

    state = snapshot.get("story")

    if not isinstance(state, dict):
        raise invalid_snapshot()

    if set(state) != set(STORY_FIELDS):
        raise invalid_snapshot()

    for key in (
        "game_minutes",
        "total_turns",
        "revision",
    ):
        if type(state.get(key)) is not int or state[key] < 0:
            raise invalid_snapshot()

    for key in (
        "world_settings",
        "player_state",
        "world_state",
    ):
        if not isinstance(state.get(key), dict):
            raise invalid_snapshot()

    for key in SNAPSHOT_TABLES:
        rows = snapshot.get(key)

        if not isinstance(rows, list):
            raise invalid_snapshot()

        identifiers = set()

        for row in rows:
            if not isinstance(row, dict):
                raise invalid_snapshot()

            if row.get("story_id") != str(story["id"]):
                raise invalid_snapshot()

            identifier = row.get("id")

            if not isinstance(identifier, (str, int)):
                raise invalid_snapshot()

            if isinstance(identifier, bool):
                raise invalid_snapshot()

            if identifier in identifiers:
                raise invalid_snapshot()

            identifiers.add(identifier)

    character_ids = {
        character["id"]
        for character in snapshot["characters"]
    }

    for relationship in snapshot["relationships"]:
        if relationship.get("character_id") not in character_ids:
            raise invalid_snapshot()

    message_keys = set()

    for message in snapshot["messages"]:
        turn = message.get("turn_number")
        role = message.get("role")

        if type(turn) is not int or turn < 0:
            raise invalid_snapshot()

        if turn > state["total_turns"]:
            raise invalid_snapshot()

        if role not in ("user", "assistant", "event"):
            raise invalid_snapshot()

        key = (turn, role)

        if key in message_keys:
            raise invalid_snapshot()

        message_keys.add(key)

    expected_statistics = build_snapshot_statistics(
        snapshot
    )

    if snapshot.get("statistics") != expected_statistics:
        raise invalid_snapshot()

    validate_snapshot_size(snapshot)

    return snapshot


def count_manual_savepoints(conn, story_id):
    row = conn.execute(
        "SELECT COUNT(*) AS total "
        "FROM rpg_savepoints "
        "WHERE story_id = %s "
        "AND is_automatic = FALSE",
        (story_id,),
    ).fetchone()

    return row["total"]


def require_savepoint(
    conn,
    story_id,
    savepoint_id,
    lock=False,
):
    savepoint_id = validate_uuid(savepoint_id)

    query = (
        "SELECT * FROM rpg_savepoints "
        "WHERE story_id = %s "
        "AND id = %s "
        "AND is_automatic = FALSE"
    )

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (story_id, savepoint_id),
    ).fetchone()

    if not row:
        raise SavepointError(
            "SAVEPOINT_NOT_FOUND",
            "Сохранение не найдено.",
            404,
        )

    return row


def public_savepoint(row):
    snapshot = row.get("snapshot") or {}

    state = snapshot.get("story") or {}

    statistics = snapshot.get("statistics") or {}

    return {
        "id": str(row["id"]),
        "story_id": str(row["story_id"]),
        "title": row["title"],
        "description": row["description"],
        "turn_number": row["turn_number"],
        "is_automatic": row["is_automatic"],
        "created_at": row["created_at"].isoformat(),
        "game_time": state.get("game_time", ""),
        "game_minutes": state.get("game_minutes", 0),
        "location": state.get("current_location", ""),
        "revision": state.get("revision"),
        "statistics": {
            key: statistics.get(key, 0)
            for key in SNAPSHOT_TABLES
        },
    }


def create_savepoint(
    user_id,
    story_id,
    title,
    description="",
    expected_revision=None,
):
    require_savepoint_access(user_id)

    story_id = validate_uuid(story_id)

    title = validate_savepoint_title(title)

    description = validate_savepoint_description(
        description
    )

    limits = get_user_limits(user_id)

    maximum = limits["max_savepoints"]

    with db() as conn:
        story = require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        require_story_idle(
            conn,
            story_id,
        )

        validate_revision(
            story,
            expected_revision,
        )

        if story["is_archived"]:
            raise SavepointError(
                "STORY_ARCHIVED",
                "Разархивируйте историю перед сохранением.",
                409,
            )

        if story["total_turns"] < 1:
            raise SavepointError(
                "EMPTY_STORY",
                "Сначала начните историю.",
                409,
            )

        count = count_manual_savepoints(
            conn,
            story_id,
        )

        if count >= maximum:
            raise SavepointError(
                "SAVEPOINT_LIMIT",
                f"Достигнут лимит сохранений: {maximum}.",
                409,
            )

        snapshot = build_savepoint_snapshot(
            conn,
            story,
        )

        savepoint_id = uuid4()

        row = conn.execute(
            "INSERT INTO rpg_savepoints "
            "(id, story_id, title, description, "
            "turn_number, snapshot, is_automatic) "
            "VALUES (%s, %s, %s, %s, %s, %s, FALSE) "
            "RETURNING *",
            (
                savepoint_id,
                story_id,
                title,
                description,
                story["total_turns"],
                Jsonb(snapshot),
            ),
        ).fetchone()

        result = public_savepoint(row)

        result["slots_used"] = count + 1
        result["slots_max"] = maximum

        return result


def list_savepoints(user_id, story_id):
    require_savepoint_access(user_id)

    story_id = validate_uuid(story_id)

    limits = get_user_limits(user_id)

    with db() as conn:
        require_story(
            conn,
            user_id,
            story_id,
        )

        rows = conn.execute(
            "SELECT id, story_id, title, description, "
            "turn_number, is_automatic, created_at, "
            "jsonb_build_object("
            "'story', jsonb_build_object("
            "'game_time', snapshot->'story'->'game_time', "
            "'game_minutes', snapshot->'story'->'game_minutes', "
            "'current_location', "
            "snapshot->'story'->'current_location', "
            "'revision', snapshot->'story'->'revision'"
            "), "
            "'statistics', snapshot->'statistics'"
            ") AS snapshot "
            "FROM rpg_savepoints "
            "WHERE story_id = %s "
            "AND is_automatic = FALSE "
            "ORDER BY created_at DESC, id DESC",
            (story_id,),
        ).fetchall()

        maximum = limits["max_savepoints"]

        return {
            "items": [
                public_savepoint(row)
                for row in rows
            ],
            "total": len(rows),
            "slots_used": len(rows),
            "slots_max": maximum,
            "slots_available": max(
                0,
                maximum - len(rows),
            ),
        }


def get_savepoint(user_id, story_id, savepoint_id):
    require_savepoint_access(user_id)

    story_id = validate_uuid(story_id)

    with db() as conn:
        story = require_story(
            conn,
            user_id,
            story_id,
        )

        row = require_savepoint(
            conn,
            story_id,
            savepoint_id,
        )

        snapshot = validate_savepoint_snapshot(
            row["snapshot"],
            story,
        )

        result = public_savepoint(row)

        result["size_bytes"] = get_snapshot_size(
            snapshot
        )

        result["current_turn"] = story["total_turns"]
        result["current_revision"] = story["revision"]

        result["turn_difference"] = (
            story["total_turns"] - row["turn_number"]
        )

        result["compatible"] = True

        return result


def rename_savepoint(
    user_id,
    story_id,
    savepoint_id,
    title,
    description=None,
):
    require_savepoint_access(user_id)

    story_id = validate_uuid(story_id)
    title = validate_savepoint_title(title)

    if description is not None:
        description = validate_savepoint_description(
            description
        )

    with db() as conn:
        require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        original = require_savepoint(
            conn,
            story_id,
            savepoint_id,
            lock=True,
        )

        if description is None:
            description = original["description"]

        row = conn.execute(
            "UPDATE rpg_savepoints SET "
            "title = %s, "
            "description = %s "
            "WHERE story_id = %s "
            "AND id = %s "
            "AND is_automatic = FALSE "
            "RETURNING *",
            (
                title,
                description,
                story_id,
                original["id"],
            ),
        ).fetchone()

        return public_savepoint(row)


def delete_savepoint(
    user_id,
    story_id,
    savepoint_id,
    confirmed=False,
):
    require_savepoint_access(user_id)

    if confirmed is not True:
        raise SavepointError(
            "CONFIRMATION_REQUIRED",
            "Подтвердите удаление сохранения.",
            400,
        )

    story_id = validate_uuid(story_id)

    with db() as conn:
        require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        original = require_savepoint(
            conn,
            story_id,
            savepoint_id,
            lock=True,
        )

        deleted = conn.execute(
            "DELETE FROM rpg_savepoints "
            "WHERE id = %s "
            "AND story_id = %s "
            "AND is_automatic = FALSE "
            "RETURNING id",
            (
                original["id"],
                story_id,
            ),
        ).fetchone()

        if deleted is None:
            raise SavepointError(
                "SAVEPOINT_DELETE_FAILED",
                "Не удалось удалить сохранение.",
                409,
            )

        return {
            "deleted": True,
            "savepoint_id": str(deleted["id"]),
            "story_id": str(story_id),
            "slots_used": count_manual_savepoints(
                conn,
                story_id,
            ),
        }


def get_savepoint_info():
    return {
        "version": SAVEPOINT_VERSION,
        "manual_savepoints": True,
        "maximum_snapshot_bytes": MAX_SNAPSHOT_BYTES,
        "maximum_title_length": MAX_SAVEPOINT_TITLE,
        "maximum_description_length": (
            MAX_SAVEPOINT_DESCRIPTION
        ),
        "snapshot_tables": sorted(SNAPSHOT_TABLES),
        "calendar_support": True,
        "ownership_validation": True,
        "restore_enabled": False,
    }
