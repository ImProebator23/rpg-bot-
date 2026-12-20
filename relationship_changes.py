from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb

import config
import relationships

from stories import StoryError


class RelationshipChangeError(StoryError):
    pass


METRICS = (
    "trust",
    "respect",
    "sympathy",
    "affection",
    "hostility",
    "jealousy",
)


RELATIONSHIP_OPERATIONS = {
    "change_trust": "trust",
    "change_respect": "respect",
    "change_sympathy": "sympathy",
    "change_affection": "affection",
    "change_hostility": "hostility",
    "change_jealousy": "jealousy",
}


METRIC_LABELS = {
    "trust": "Доверие",
    "respect": "Уважение",
    "sympathy": "Симпатия",
    "affection": "Привязанность",
    "hostility": "Враждебность",
    "jealousy": "Ревность",
}


def normalize_name(value):
    return " ".join(value.strip().casefold().split())


def invalid_change():
    return RelationshipChangeError(
        "INVALID_RELATIONSHIP_CHANGE",
        "Некорректное изменение отношений.",
        400,
    )


def invalid_undo():
    return RelationshipChangeError(
        "INVALID_RELATIONSHIP_UNDO",
        "Не удалось восстановить отношения персонажа.",
        409,
    )


def parse_identifier(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise invalid_undo() from None


def validate_metric(metric):
    if not isinstance(metric, str) or metric not in METRICS:
        raise invalid_change()

    return metric


def validate_amount(amount):
    if type(amount) is not int:
        raise invalid_change()

    if amount == 0 or not -10 <= amount <= 10:
        raise invalid_change()

    return amount


def validate_turn(turn_number):
    if type(turn_number) is not int or turn_number < 1:
        raise invalid_change()

    return turn_number


def validate_description(description):
    if not isinstance(description, str):
        raise invalid_change()

    description = description.strip()

    if not description or len(description) > 500:
        raise invalid_change()

    if "\x00" in description:
        raise invalid_change()

    return description


def find_character(conn, story_id, name):
    if not isinstance(name, str):
        raise invalid_change()

    name = name.strip()

    if not name or len(name) > 80:
        raise invalid_change()

    rows = conn.execute(
        """
        SELECT
            id,
            name,
            character_type,
            is_alive,
            is_active
        FROM rpg_characters
        WHERE story_id = %s
        ORDER BY created_at, id
        """,
        (story_id,),
    ).fetchall()

    target = normalize_name(name)

    matches = [
        row for row in rows
        if normalize_name(row["name"]) == target
    ]

    if len(matches) != 1:
        return None

    character = matches[0]

    if character["character_type"] == "player":
        return None

    if not character["is_alive"]:
        return None

    return character


def capture_relationship(relationship, turn_number):
    return {
        "type": "restore_full_relationship",
        "story_id": str(relationship["story_id"]),
        "character_id": str(relationship["character_id"]),
        "turn": turn_number,
        "metrics": {
            metric: relationship[metric]
            for metric in METRICS
        },
        "relationship_type": relationship["relationship_type"],
        "relationship_notes": relationship["relationship_notes"],
        "important_events": relationship["important_events"],
        "updated_at": relationship["updated_at"].isoformat(),
    }


def apply_metric_change(
    conn,
    story,
    name,
    metric,
    amount,
    description,
    turn_number,
):
    if not config.FEATURE_RELATIONSHIPS:
        return None

    validate_metric(metric)
    validate_amount(amount)
    validate_turn(turn_number)

    description = validate_description(description)

    character = find_character(
        conn,
        story["id"],
        name,
    )

    if character is None:
        return None

    relationship = relationships.require_relationship(
        conn,
        story["id"],
        character["id"],
        lock=True,
    )

    current_value = relationship[metric]

    new_value = max(
        0,
        min(100, current_value + amount),
    )

    if current_value == new_value:
        return None

    undo = capture_relationship(
        relationship,
        turn_number,
    )

    relationships.apply_relationship_change(
        conn,
        story["id"],
        character["id"],
        changes={metric: amount},
        turn_number=turn_number,
        event=description,
    )

    return undo


def apply_relationship_operation(
    conn,
    story,
    change,
    turn_number,
):
    metric = RELATIONSHIP_OPERATIONS.get(change.type)

    if metric is None:
        raise invalid_change()

    return apply_metric_change(
        conn=conn,
        story=story,
        name=change.name,
        metric=metric,
        amount=change.amount,
        description=change.description,
        turn_number=turn_number,
    )


def restore_relationship(
    conn,
    story_id,
    entry,
    turn_number,
):
    if not isinstance(entry, dict):
        raise invalid_undo()

    if entry.get("type") != "restore_full_relationship":
        raise invalid_undo()

    if entry.get("turn") != turn_number:
        raise invalid_undo()

    if entry.get("story_id") != str(story_id):
        raise invalid_undo()

    character_id = parse_identifier(
        entry.get("character_id")
    )

    metrics = entry.get("metrics")

    if not isinstance(metrics, dict):
        raise invalid_undo()

    if set(metrics) != set(METRICS):
        raise invalid_undo()

    for metric in METRICS:
        value = metrics[metric]

        if type(value) is not int or not 0 <= value <= 100:
            raise invalid_undo()

    important_events = entry.get("important_events")

    if not isinstance(important_events, list):
        raise invalid_undo()

    relationship_type = entry.get("relationship_type")

    if not isinstance(relationship_type, str):
        raise invalid_undo()

    notes = entry.get("relationship_notes")

    if notes is not None and not isinstance(notes, str):
        raise invalid_undo()

    try:
        updated_at = datetime.fromisoformat(
            entry["updated_at"]
        )
    except (KeyError, TypeError, ValueError):
        raise invalid_undo() from None

    if updated_at.tzinfo is None:
        raise invalid_undo()

    row = conn.execute(
        """
        UPDATE rpg_relationships
        SET trust = %s,
            respect = %s,
            sympathy = %s,
            affection = %s,
            hostility = %s,
            jealousy = %s,
            relationship_type = %s,
            relationship_notes = %s,
            important_events = %s,
            updated_at = %s
        WHERE story_id = %s
          AND character_id = %s
        RETURNING id
        """,
        (
            metrics["trust"],
            metrics["respect"],
            metrics["sympathy"],
            metrics["affection"],
            metrics["hostility"],
            metrics["jealousy"],
            relationship_type,
            notes,
            Jsonb(important_events),
            updated_at,
            story_id,
            character_id,
        ),
    ).fetchone()

    if row is None:
        raise invalid_undo()


def describe_relationship(relationship):
    result = {}

    for metric in METRICS:
        result[metric] = {
            "label": METRIC_LABELS[metric],
            "value": relationship[metric],
        }

    return result


def get_metric_label(metric):
    validate_metric(metric)
    return METRIC_LABELS[metric]
