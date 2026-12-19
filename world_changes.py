from psycopg.types.json import Jsonb

import characters
import config
import inventory
import relationships

from stories import StoryError, validate_uuid
from world_scene import WorldChange


class WorldChangeError(StoryError):
    pass


def normalize_name(value: str) -> str:
    return " ".join(value.casefold().split())


def find_matching(rows, name):
    normalized = normalize_name(name)

    return [
        row for row in rows
        if normalize_name(row["name"]) == normalized
    ]


def find_characters(conn, story_id, name):
    rows = conn.execute(
        """
        SELECT id, name, character_type
        FROM rpg_characters
        WHERE story_id = %s
        ORDER BY id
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
        ORDER BY id
        """,
        (story_id,),
    ).fetchall()

    return find_matching(rows, name)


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
        conn=conn,
        story=story,
        name=change.name,
        character_type="npc",
        description=change.description,
        location=story["current_location"] or "",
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
        conn=conn,
        story=story,
        name=change.name,
        description=change.description,
        quantity=change.amount,
        acquired_turn=turn_number,
    )

    return {
        "type": "remove_item",
        "item_id": str(item["id"]),
        "turn": turn_number,
    }


def change_trust(conn, story, change, turn_number):
    if not config.FEATURE_RELATIONSHIPS:
        return None

    matches = find_characters(
        conn,
        story["id"],
        change.name,
    )

    if len(matches) != 1:
        return None

    character = matches[0]

    if character["character_type"] == "player":
        return None

    relation = relationships.require_relationship(
        conn,
        story["id"],
        character["id"],
        lock=True,
    )

    previous = {
        "type": "restore_relationship",
        "character_id": str(character["id"]),
        "trust": relation["trust"],
        "important_events": relation["important_events"] or [],
        "updated_at": relation["updated_at"].isoformat(),
    }

    relationships.apply_relationship_change(
        conn=conn,
        story_id=story["id"],
        character_id=character["id"],
        changes={"trust": change.amount},
        turn_number=turn_number,
        event=change.description,
    )

    return previous


def apply_world_changes(
    conn,
    story: dict,
    scene,
    turn_number: int,
) -> list[dict]:
    changes = getattr(scene, "world_changes", [])

    if not changes:
        return []

    if len(changes) > 8:
        raise WorldChangeError(
            "TOO_MANY_WORLD_CHANGES",
            "Слишком много изменений мира.",
            422,
        )

    operations = {
        "add_npc": add_npc,
        "add_item": add_item,
        "change_trust": change_trust,
    }

    current_story = dict(story)
    current_story["current_location"] = scene.location

    journal = []

    for change in changes:
        if not isinstance(change, WorldChange):
            raise WorldChangeError(
                "INVALID_WORLD_CHANGE",
                "Некорректная операция изменения мира.",
                422,
            )

        handler = operations.get(change.type)

        if handler is None:
            raise WorldChangeError(
                "UNKNOWN_WORLD_CHANGE",
                "Неизвестная операция изменения мира.",
                422,
            )

        undo = handler(
            conn,
            current_story,
            change,
            turn_number,
        )

        if undo is not None:
            journal.append(undo)

    return journal


def undo_world_changes(
    conn,
    story_id,
    journal: list,
    turn_number: int,
) -> None:
    if not isinstance(journal, list) or len(journal) > 8:
        raise WorldChangeError(
            "INVALID_WORLD_JOURNAL",
            "Повреждён журнал изменений мира.",
            409,
        )

    for operation in reversed(journal):
        if not isinstance(operation, dict):
            raise WorldChangeError(
                "INVALID_WORLD_JOURNAL",
                "Некорректная запись журнала.",
                409,
            )

        operation_type = operation.get("type")

        if operation_type == "remove_npc":
            character_id = validate_uuid(
                operation.get("character_id")
            )

            result = conn.execute(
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

        elif operation_type == "remove_item":
            item_id = validate_uuid(operation.get("item_id"))

            result = conn.execute(
                """
                DELETE FROM rpg_inventory
                WHERE id = %s
                  AND story_id = %s
                  AND acquired_turn = %s
                RETURNING id
                """,
                (item_id, story_id, turn_number),
            ).fetchone()

        elif operation_type == "restore_relationship":
            character_id = validate_uuid(
                operation.get("character_id")
            )

            trust = operation.get("trust")
            events = operation.get("important_events")

            if (
                type(trust) is not int
                or not 0 <= trust <= 100
                or not isinstance(events, list)
            ):
                raise WorldChangeError(
                    "INVALID_RELATIONSHIP_JOURNAL",
                    "Повреждены данные отношений.",
                    409,
                )

            result = conn.execute(
                """
                UPDATE rpg_relationships
                SET trust = %s,
                    important_events = %s,
                    updated_at = %s
                WHERE story_id = %s
                  AND character_id = %s
                RETURNING id
                """,
                (
                    trust,
                    Jsonb(events),
                    operation["updated_at"],
                    story_id,
                    character_id,
                ),
            ).fetchone()

        else:
            raise WorldChangeError(
                "UNKNOWN_UNDO_OPERATION",
                "Неизвестная операция восстановления.",
                409,
            )

        if not result:
            raise WorldChangeError(
                "WORLD_RESTORE_FAILED",
                "Не удалось восстановить состояние мира.",
                409,
            )


def process_world_changes(
    conn,
    story: dict,
    scene,
    snapshot: dict,
    regenerated: bool,
) -> None:
    if regenerated:
        undo_world_changes(
            conn,
            story["id"],
            snapshot.get("world_undo", []),
            story["total_turns"],
        )

    turn_number = (
        story["total_turns"]
        if regenerated
        else story["total_turns"] + 1
    )

    journal = apply_world_changes(
        conn,
        story,
        scene,
        turn_number,
    )

    snapshot["world_undo"] = journal
