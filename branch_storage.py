from copy import deepcopy
from uuid import uuid4

from psycopg import sql
from psycopg.types.json import Jsonb

import restore_storage
import savepoints

from stories import StoryError


BRANCH_STORAGE_VERSION = 1

UUID_TABLES = (
    "characters",
    "inventory",
    "quests",
    "events",
    "memories",
)

IDENTITY_TABLES = (
    "relationships",
    "messages",
)


class BranchStorageError(StoryError):
    pass


def invalid_branch_data():
    return BranchStorageError(
        "INVALID_BRANCH_DATA",
        "Не удалось подготовить данные сюжетной ветки.",
        409,
    )


def allocate_identity_ids(conn, key, count):
    if key not in IDENTITY_TABLES:
        raise invalid_branch_data()

    if type(count) is not int or count < 0:
        raise invalid_branch_data()

    if count == 0:
        return []

    table_name = savepoints.SNAPSHOT_TABLES[key]

    rows = conn.execute(
        "SELECT nextval("
        "pg_get_serial_sequence(%s, 'id')::regclass"
        ") AS id "
        "FROM generate_series(1, %s)",
        (
            table_name,
            count,
        ),
    ).fetchall()

    if len(rows) != count:
        raise invalid_branch_data()

    identifiers = [
        row["id"]
        for row in rows
    ]

    if any(
        type(identifier) is not int
        for identifier in identifiers
    ):
        raise invalid_branch_data()

    return sorted(identifiers)


def build_identifier_maps(conn, snapshot):
    mappings = {}

    for key in UUID_TABLES:
        mapping = {}

        for row in snapshot[key]:
            mapping[str(row["id"])] = str(uuid4())

        mappings[key] = mapping

    for key in IDENTITY_TABLES:
        rows = sorted(
            snapshot[key],
            key=lambda row: row["id"],
        )

        identifiers = allocate_identity_ids(
            conn,
            key,
            len(rows),
        )

        mappings[key] = {
            str(row["id"]): identifier
            for row, identifier in zip(rows, identifiers)
        }

    return mappings


def get_mapped_identifier(mappings, key, original_id):
    mapping = mappings.get(key)

    if not isinstance(mapping, dict):
        raise invalid_branch_data()

    result = mapping.get(str(original_id))

    if result is None:
        raise invalid_branch_data()

    return result


def remap_known_references(value, mappings, story_id):
    reference_fields = {
        "character_id": "characters",
        "npc_id": "characters",
        "item_id": "inventory",
        "quest_id": "quests",
        "event_id": "events",
        "memory_id": "memories",
        "message_id": "messages",
        "relationship_id": "relationships",
    }

    if isinstance(value, list):
        return [
            remap_known_references(
                item,
                mappings,
                story_id,
            )
            for item in value
        ]

    if not isinstance(value, dict):
        return value

    result = {}

    for key, item in value.items():
        if key == "story_id":
            result[key] = str(story_id)
            continue

        table_key = reference_fields.get(key)

        if (
            table_key is not None
            and isinstance(item, (str, int))
            and not isinstance(item, bool)
        ):
            mapped = mappings[table_key].get(str(item))

            result[key] = (
                mapped if mapped is not None else None
            )

            continue

        result[key] = remap_known_references(
            item,
            mappings,
            story_id,
        )

    return result


def copy_message_row(row, mappings, branch_id):
    result = deepcopy(row)

    result["id"] = get_mapped_identifier(
        mappings,
        "messages",
        row["id"],
    )

    result["story_id"] = str(branch_id)

    metadata = result.get("metadata") or {}

    if not isinstance(metadata, dict):
        raise invalid_branch_data()

    metadata.pop("before_turn", None)
    metadata.pop("world_undo", None)
    metadata.pop("timeline_undo", None)

    metadata["inherited_from_branch"] = True

    result["metadata"] = remap_known_references(
        metadata,
        mappings,
        branch_id,
    )

    result["scene_data"] = remap_known_references(
        result.get("scene_data") or {},
        mappings,
        branch_id,
    )

    return result


def copy_regular_row(key, row, mappings, branch_id):
    result = remap_known_references(
        deepcopy(row),
        mappings,
        branch_id,
    )

    result["id"] = get_mapped_identifier(
        mappings,
        key,
        row["id"],
    )

    result["story_id"] = str(branch_id)

    if key == "relationships":
        result["character_id"] = get_mapped_identifier(
            mappings,
            "characters",
            row["character_id"],
        )

    return result


def prepare_branch_rows(
    conn,
    snapshot,
    branch_id,
):
    mappings = build_identifier_maps(
        conn,
        snapshot,
    )

    prepared = {}

    for key in restore_storage.INSERT_ORDER:
        rows = []

        for original in snapshot[key]:
            if key == "messages":
                copied = copy_message_row(
                    original,
                    mappings,
                    branch_id,
                )
            else:
                copied = copy_regular_row(
                    key,
                    original,
                    mappings,
                    branch_id,
                )

            rows.append(copied)

        prepared[key] = rows

    return prepared, mappings


def insert_branch_story(
    conn,
    owner_id,
    parent_story_id,
    branch_id,
    title,
    state,
    mappings,
):
    settings = remap_known_references(
        state["world_settings"],
        mappings,
        branch_id,
    )

    player_state = remap_known_references(
        state["player_state"],
        mappings,
        branch_id,
    )

    world_state = remap_known_references(
        state["world_state"],
        mappings,
        branch_id,
    )

    row = conn.execute(
        "INSERT INTO rpg_stories ("
        "id, owner_id, parent_story_id, "
        "title, description, genre, difficulty, "
        "world_settings, player_state, world_state, "
        "memory_summary, current_location, "
        "game_time, game_minutes, total_turns, "
        "revision, is_archived, is_favorite"
        ") VALUES ("
        "%s, %s, %s, "
        "%s, %s, %s, %s, "
        "%s, %s, %s, "
        "%s, %s, "
        "%s, %s, %s, "
        "1, FALSE, FALSE"
        ") RETURNING *",
        (
            branch_id,
            owner_id,
            parent_story_id,
            title,
            state["description"],
            state["genre"],
            state["difficulty"],
            Jsonb(settings),
            Jsonb(player_state),
            Jsonb(world_state),
            state["memory_summary"],
            state["current_location"],
            state["game_time"],
            state["game_minutes"],
            state["total_turns"],
        ),
    ).fetchone()

    if not row:
        raise invalid_branch_data()

    return row


def verify_branch_storage(
    conn,
    branch_id,
    snapshot,
):
    result = {}

    for key in restore_storage.INSERT_ORDER:
        table = sql.Identifier(
            savepoints.SNAPSHOT_TABLES[key]
        )

        query = sql.SQL(
            "SELECT COUNT(*) AS total "
            "FROM {} WHERE story_id = %s"
        ).format(table)

        row = conn.execute(
            query,
            (branch_id,),
        ).fetchone()

        total = row["total"]

        if total != len(snapshot[key]):
            raise invalid_branch_data()

        result[key] = total

    return result


def create_branch_storage(
    conn,
    source_story,
    snapshot,
    title,
):
    restore_storage.validate_restore_snapshot(
        snapshot,
        source_story,
    )

    branch_id = uuid4()

    prepared, mappings = prepare_branch_rows(
        conn,
        snapshot,
        branch_id,
    )

    branch = insert_branch_story(
        conn=conn,
        owner_id=source_story["owner_id"],
        parent_story_id=source_story["id"],
        branch_id=branch_id,
        title=title,
        state=snapshot["story"],
        mappings=mappings,
    )

    for key in restore_storage.INSERT_ORDER:
        restore_storage.insert_snapshot_rows(
            conn,
            branch_id,
            key,
            prepared[key],
        )

    statistics = verify_branch_storage(
        conn,
        branch_id,
        snapshot,
    )

    conn.execute(
        "UPDATE rpg_users SET "
        "total_stories = total_stories + 1, "
        "updated_at = NOW() "
        "WHERE telegram_id = %s",
        (source_story["owner_id"],),
    )

    return {
        "story": branch,
        "statistics": statistics,
    }


def get_branch_storage_info():
    return {
        "version": BRANCH_STORAGE_VERSION,
        "independent_identifiers": True,
        "preserve_original": True,
        "copy_messages": True,
        "copy_characters": True,
        "copy_relationships": True,
        "copy_inventory": True,
        "copy_quests": True,
        "copy_events": True,
        "copy_memories": True,
        "copy_calendar": True,
        "copy_savepoints": False,
        "copy_undo_journals": False,
    }
