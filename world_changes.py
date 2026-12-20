from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb

import characters
import config
import extended_changes
import inventory
import timeline_changes

from game_clock import calculate_deadline
from stories import StoryError
from world_scene import WorldChange


class WorldChangeError(StoryError):
    pass


MAX_WORLD_CHANGES = 8


def normalize_name(value):
    return " ".join(value.strip().casefold().split())


def find_matching(rows, name):
    target = normalize_name(name)

    return [
        row for row in rows
        if normalize_name(row["name"]) == target
    ]


def find_characters(conn, story_id, name):
    rows = conn.execute(
        "SELECT id, name, character_type "
        "FROM rpg_characters "
        "WHERE story_id = %s "
        "ORDER BY created_at, id",
        (story_id,),
    ).fetchall()

    return find_matching(rows, name)


def find_items(conn, story_id, name):
    rows = conn.execute(
        "SELECT id, name "
        "FROM rpg_inventory "
        "WHERE story_id = %s "
        "ORDER BY created_at, id",
        (story_id,),
    ).fetchall()

    return find_matching(rows, name)


def invalid_journal():
    return WorldChangeError(
        "INVALID_WORLD_UNDO",
        "Не удалось восстановить изменения игрового мира.",
        409,
    )


def parse_identifier(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise invalid_journal() from None


def add_npc(conn, story, change, turn_number):
    if not config.FEATURE_CHARACTERS:
        return None

    existing = find_characters(
        conn,
        story["id"],
        change.name,
    )

    if existing:
        return None

    character = characters.insert_character(
        conn,
        story,
        name=change.name,
        character_type="npc",
        description=change.description,
        location=story.get("current_location", ""),
        turn_number=turn_number,
    )

    return {
        "type": "remove_npc",
        "character_id": str(character["id"]),
        "turn": turn_number,
    }


def add_item(conn, story, change, turn_number):
    if not config.FEATURE_INVENTORY:
        return None

    existing = find_items(
        conn,
        story["id"],
        change.name,
    )

    if existing:
        return None

    item = inventory.insert_item(
        conn,
        story,
        name=change.name,
        quantity=change.amount,
        description=change.description,
        acquired_turn=turn_number,
    )

    return {
        "type": "remove_item",
        "item_id": str(item["id"]),
        "turn": turn_number,
    }


def change_trust(conn, story, change, turn_number):
    return extended_changes.apply_extended_change(
        conn,
        story,
        change,
        turn_number,
    )


def apply_single_change(
    conn,
    story,
    change,
    turn_number,
):
    if not isinstance(change, WorldChange):
        raise WorldChangeError(
            "INVALID_WORLD_CHANGE",
            "Изменение мира не прошло проверку.",
            400,
        )

    operation = change.type

    if operation == "add_npc":
        return add_npc(
            conn,
            story,
            change,
            turn_number,
        )

    if operation == "add_item":
        return add_item(
            conn,
            story,
            change,
            turn_number,
        )

    if operation == "change_trust":
        return change_trust(
            conn,
            story,
            change,
            turn_number,
        )

    if operation in extended_changes.EXTENDED_OPERATIONS:
        return extended_changes.apply_extended_change(
            conn,
            story,
            change,
            turn_number,
        )

    if operation in timeline_changes.TIMELINE_OPERATIONS:
        return timeline_changes.apply_timeline_change(
            conn,
            story,
            change,
            turn_number,
        )

    raise WorldChangeError(
        "UNKNOWN_WORLD_CHANGE",
        "Неизвестное изменение игрового мира.",
        400,
    )


def apply_world_changes(conn, story, scene, turn_number):
    changes = getattr(scene, "world_changes", [])

    if not isinstance(changes, list):
        raise WorldChangeError(
            "INVALID_WORLD_CHANGES",
            "Неверный формат изменений игрового мира.",
            400,
        )

    if len(changes) > MAX_WORLD_CHANGES:
        raise WorldChangeError(
            "TOO_MANY_WORLD_CHANGES",
            "Слишком много изменений за один ход.",
            400,
        )

    current_story = dict(story)
    current_story["current_location"] = scene.location

    journal = []

    for change in changes:
        undo = apply_single_change(
            conn,
            current_story,
            change,
            turn_number,
        )

        if undo is not None:
            journal.append(undo)

    return journal


def undo_npc(conn, story_id, entry, turn_number):
    if entry.get("turn") != turn_number:
        raise invalid_journal()

    character_id = parse_identifier(
        entry.get("character_id")
    )

    row = conn.execute(
        "DELETE FROM rpg_characters "
        "WHERE id = %s "
        "AND story_id = %s "
        "AND character_type = 'npc' "
        "AND first_met_turn = %s "
        "RETURNING id",
        (character_id, story_id, turn_number),
    ).fetchone()

    if row is None:
        raise invalid_journal()


def undo_item(conn, story_id, entry, turn_number):
    if entry.get("turn") != turn_number:
        raise invalid_journal()

    item_id = parse_identifier(
        entry.get("item_id")
    )

    row = conn.execute(
        "DELETE FROM rpg_inventory "
        "WHERE id = %s "
        "AND story_id = %s "
        "AND acquired_turn = %s "
        "RETURNING id",
        (item_id, story_id, turn_number),
    ).fetchone()

    if row is None:
        raise invalid_journal()


def undo_relationship(conn, story_id, entry):
    character_id = parse_identifier(
        entry.get("character_id")
    )

    trust = entry.get("trust")
    important_events = entry.get("important_events")

    if type(trust) is not int:
        raise invalid_journal()

    if not 0 <= trust <= 100:
        raise invalid_journal()

    if not isinstance(important_events, list):
        raise invalid_journal()

    try:
        updated_at = datetime.fromisoformat(
            entry["updated_at"]
        )
    except (KeyError, ValueError, TypeError):
        raise invalid_journal() from None

    row = conn.execute(
        "UPDATE rpg_relationships "
        "SET trust = %s, "
        "important_events = %s, "
        "updated_at = %s "
        "WHERE story_id = %s "
        "AND character_id = %s "
        "RETURNING id",
        (
            trust,
            Jsonb(important_events),
            updated_at,
            story_id,
            character_id,
        ),
    ).fetchone()

    if row is None:
        raise invalid_journal()


def undo_world_changes(
    conn,
    story_id,
    journal,
    turn_number,
):
    if not isinstance(journal, list):
        raise invalid_journal()

    if len(journal) > MAX_WORLD_CHANGES:
        raise invalid_journal()

    for entry in reversed(journal):
        if not isinstance(entry, dict):
            raise invalid_journal()

        operation = entry.get("type")

        if not isinstance(operation, str):
            raise invalid_journal()

        if operation == "remove_npc":
            undo_npc(
                conn,
                story_id,
                entry,
                turn_number,
            )

        elif operation == "remove_item":
            undo_item(
                conn,
                story_id,
                entry,
                turn_number,
            )

        elif operation == "restore_relationship":
            undo_relationship(
                conn,
                story_id,
                entry,
            )

        elif operation in extended_changes.EXTENDED_UNDO_OPERATIONS:
            extended_changes.undo_extended_change(
                conn,
                story_id,
                entry,
                turn_number,
            )

        elif operation in timeline_changes.TIMELINE_UNDO_OPERATIONS:
            timeline_changes.undo_timeline_change(
                conn,
                story_id,
                entry,
                turn_number,
            )

        else:
            raise invalid_journal()


def process_world_changes(
    conn,
    story,
    scene,
    snapshot,
    regenerated,
):
    if regenerated:
        undo_world_changes(
            conn,
            story["id"],
            snapshot.get("world_undo", []),
            story["total_turns"],
        )

    if regenerated:
        turn_number = story["total_turns"]
    else:
        turn_number = story["total_turns"] + 1

    current_story = dict(story)

    if scene.elapsed_minutes > 0:
        current_story["game_minutes"] = calculate_deadline(
            snapshot["game_minutes"],
            scene.elapsed_minutes,
        )
    else:
        current_story["game_minutes"] = snapshot["game_minutes"]

    journal = apply_world_changes(
        conn,
        current_story,
        scene,
        turn_number,
    )

    snapshot["world_undo"] = journal

    return journal


def get_supported_operations():
    operations = {
        "add_npc",
        "add_item",
    }

    operations.update(
        extended_changes.EXTENDED_OPERATIONS
    )

    operations.update(
        timeline_changes.TIMELINE_OPERATIONS
    )

    return sorted(operations)
