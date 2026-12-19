from psycopg.types.json import Jsonb

import config
from characters import require_character, require_initial_setup
from database import db
from stories import StoryError, require_story, validate_text


METRICS = (
    "trust",
    "respect",
    "sympathy",
    "affection",
    "hostility",
    "jealousy",
)

RELATIONSHIP_TYPES = {
    "stranger",
    "acquaintance",
    "friend",
    "close_friend",
    "family",
    "partner",
    "spouse",
    "colleague",
    "companion",
    "mentor",
    "student",
    "leader",
    "subordinate",
    "ally",
    "rival",
    "enemy",
    "neutral",
    "custom",
}


class RelationshipError(StoryError):
    pass


def validate_type(value: str) -> str:
    if (
        not isinstance(value, str)
        or value not in RELATIONSHIP_TYPES
    ):
        raise RelationshipError(
            "INVALID_RELATIONSHIP",
            "Неизвестный тип отношений.",
        )

    return value


def validate_metrics(values: dict, delta=False) -> dict:
    if not isinstance(values, dict):
        raise RelationshipError(
            "INVALID_METRICS",
            "Некорректные показатели отношений.",
        )

    if set(values) - set(METRICS):
        raise RelationshipError(
            "UNKNOWN_METRIC",
            "Неизвестный показатель отношений.",
        )

    minimum = -100 if delta else 0
    result = {}

    for key, value in values.items():
        if type(value) is not int or not minimum <= value <= 100:
            raise RelationshipError(
                "INVALID_METRIC_VALUE",
                "Недопустимое значение показателя.",
            )

        result[key] = value

    return result


def clamp(value: int) -> int:
    return max(0, min(100, value))


def require_relationship(conn, story_id, character_id, lock=False):
    character = require_character(
        conn,
        story_id,
        character_id,
        lock=lock,
    )

    if character["character_type"] == "player":
        raise RelationshipError(
            "SELF_RELATIONSHIP",
            "Нельзя создать отношения героя с самим собой.",
        )

    query = """
        SELECT *
        FROM rpg_relationships
        WHERE story_id = %s AND character_id = %s
    """

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (story_id, character["id"]),
    ).fetchone()

    if not row:
        raise RelationshipError(
            "RELATIONSHIP_NOT_FOUND",
            "Отношения не найдены.",
            404,
        )

    return row


def calculate_changes(current: dict, changes: dict) -> dict:
    changes = validate_metrics(changes, delta=True)

    return {
        key: clamp(current[key] + changes.get(key, 0))
        for key in METRICS
    }


def save_relationship(
    conn,
    relationship: dict,
    values: dict,
    relationship_type: str,
    notes: str,
    events: list,
) -> dict:
    return conn.execute(
        """
        UPDATE rpg_relationships
        SET relationship_type = %s,
            trust = %s,
            respect = %s,
            sympathy = %s,
            affection = %s,
            hostility = %s,
            jealousy = %s,
            relationship_notes = %s,
            important_events = %s,
            updated_at = NOW()
        WHERE id = %s
        RETURNING *
        """,
        (
            relationship_type,
            values["trust"],
            values["respect"],
            values["sympathy"],
            values["affection"],
            values["hostility"],
            values["jealousy"],
            notes,
            Jsonb(events[-30:]),
            relationship["id"],
        ),
    ).fetchone()


def set_initial_relationship(
    user_id: int,
    story_id,
    character_id,
    relationship_type: str = "stranger",
    metrics=None,
    notes: str = "",
) -> dict:
    if not config.FEATURE_RELATIONSHIPS:
        raise RelationshipError(
            "RELATIONSHIPS_DISABLED",
            "Система отношений отключена.",
            403,
        )

    relationship_type = validate_type(relationship_type)
    notes = validate_text(notes, 1500, required=False)

    if metrics is None:
        metrics = {}

    metrics = validate_metrics(metrics)

    with db() as conn:
        story = require_initial_setup(
            conn, user_id, story_id
        )

        relationship = require_relationship(
            conn,
            story["id"],
            character_id,
            lock=True,
        )

        values = {
            name: metrics.get(name, relationship[name])
            for name in METRICS
        }

        return save_relationship(
            conn,
            relationship,
            values,
            relationship_type,
            notes,
            [],
        )


def apply_relationship_change(
    conn,
    story_id,
    character_id,
    changes: dict,
    turn_number: int,
    event: str = "",
    relationship_type=None,
) -> dict:
    if not config.FEATURE_RELATIONSHIPS:
        raise RelationshipError(
            "RELATIONSHIPS_DISABLED",
            "Система отношений отключена.",
            403,
        )

    if type(turn_number) is not int or turn_number < 0:
        raise RelationshipError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    relationship = require_relationship(
        conn,
        story_id,
        character_id,
        lock=True,
    )

    values = calculate_changes(relationship, changes)

    current_type = relationship["relationship_type"]

    if relationship_type is not None:
        current_type = validate_type(relationship_type)

    events = list(relationship["important_events"] or [])
    event = validate_text(event, 500, required=False)

    if event:
        events.append({
            "turn": turn_number,
            "description": event,
            "changes": {
                name: values[name] - relationship[name]
                for name in METRICS
                if values[name] != relationship[name]
            },
        })

    return save_relationship(
        conn,
        relationship,
        values,
        current_type,
        relationship["relationship_notes"] or "",
        events,
    )


def get_relationship(user_id: int, story_id, character_id) -> dict:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        return require_relationship(
            conn,
            story["id"],
            character_id,
        )


def list_relationships(user_id: int, story_id) -> list[dict]:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        return conn.execute(
            """
            SELECT
                c.id AS character_id,
                c.name,
                c.character_type,
                c.is_alive,
                c.location,
                r.relationship_type,
                r.trust,
                r.respect,
                r.sympathy,
                r.affection,
                r.hostility,
                r.jealousy,
                r.relationship_notes,
                r.important_events,
                r.updated_at
            FROM rpg_relationships r
            JOIN rpg_characters c
              ON c.id = r.character_id
             AND c.story_id = r.story_id
            WHERE r.story_id = %s
            ORDER BY
                r.updated_at DESC,
                c.name ASC
            LIMIT %s
            """,
            (
                story["id"],
                config.MAX_CHARACTERS_PER_STORY,
            ),
        ).fetchall()
