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
        """
        SELECT id, name, character_type
        FROM rpg_characters
        WHERE story_id = %s
        ORDER BY created_at, id
        """,
        (story_id,),
    ).fetchall()

    return find_matching(rows, name)


def find_items(conn, story_id, name):
    rows = conn.execute(
        """
        SELECT id, name
        FROM rpg_inventory
        WHERE story_id = %s
        ORDER BY created_at, id
        """,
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

    if find_characters(conn, story["id"], change.name):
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

    if find_items(conn, story["id"], change.name):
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

    if change.type == "add_npc":
        return add_npc(
            conn,
            story,
            change,
            turn_number,
        )

    if change.type == "add_item":
        return add_item(
            conn,
            story,
            change,
            turn_number,
        )

    if change.type == "change_trust":
        return change_trust(
            conn,
            story,
            change,
            turn_number,
        )

    if change.type in extended_changes.EXTENDED_OPERATIONS:
        return extended_changes.apply_extended_change(
            conn,
            story,
            change,
            turn_number,
        )

    if change.type in timeline_changes.TIMELINE_OPERATIONS:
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


def apply_world_changes(
    conn,
    story,
    scene,
    turn_number,
):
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
        """
        DELETE FROM rpg_characters
        WHERE id = %s
          AND story_id = %s
          AND character_type = 'npc'
          AND first_met_turn = %s
        RETURNING id
        """,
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
        """
        DELETE FROM rpg_inventory
        WHERE id = %s
          AND story_id = %s
          AND acquired_turn = %s
        RETURNING id
        """,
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

    if type(trust) is not int or not 0 <= trust <= 100:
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
        """
        UPDATE 
