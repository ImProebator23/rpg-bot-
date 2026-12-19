from uuid import uuid4

from psycopg.types.json import Jsonb

import config
from database import db
from stories import (
    StoryError,
    require_story,
    require_story_idle,
    validate_text,
    validate_uuid,
)


CHARACTER_TYPES = {"player", "npc", "companion"}


class CharacterError(StoryError):
    pass


def validate_age(age):
    if age is None:
        return None

    if type(age) is not int or not 0 <= age <= 1000000:
        raise CharacterError(
            "INVALID_AGE",
            "Некорректный возраст персонажа.",
        )

    return age


def validate_character_data(data, max_fields=30):
    if data is None:
        return {}

    if not isinstance(data, dict) or len(data) > max_fields:
        raise CharacterError(
            "INVALID_CHARACTER_DATA",
            "Некорректные данные персонажа.",
        )

    result = {}

    for key, value in data.items():
        key = validate_text(key, 80)

        if isinstance(value, str):
            result[key] = validate_text(
                value, 500, required=False
            )
        elif type(value) is int:
            if abs(value) > 1000000:
                raise CharacterError(
                    "INVALID_ATTRIBUTE",
                    "Слишком большое значение характеристики.",
                )
            result[key] = value
        elif type(value) is bool:
            result[key] = value
        else:
            raise CharacterError(
                "INVALID_ATTRIBUTE",
                "Недопустимый тип характеристики.",
            )

    return result


def require_character(conn, story_id, character_id, lock=False):
    character_id = validate_uuid(character_id)

    query = """
        SELECT *
        FROM rpg_characters
        WHERE id = %s AND story_id = %s
    """

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (character_id, story_id),
    ).fetchone()

    if not row:
        raise CharacterError(
            "CHARACTER_NOT_FOUND",
            "Персонаж не найден.",
            404,
        )

    return row


def require_initial_setup(conn, user_id, story_id):
    story = require_story(
        conn,
        user_id,
        story_id,
        lock=True,
    )

    require_story_idle(conn, story["id"])

    if story["is_archived"]:
        raise CharacterError(
            "STORY_ARCHIVED",
            "История находится в архиве.",
            409,
        )

    if story["total_turns"] != 0 or story["revision"] != 0:
        raise CharacterError(
            "INITIAL_SETUP_FINISHED",
            "Начальная настройка истории уже завершена.",
            409,
        )

    return story


def insert_character(
    conn,
    story: dict,
    name: str,
    character_type: str = "npc",
    age=None,
    gender: str = "",
    occupation: str = "",
    description: str = "",
    biography: str = "",
    appearance=None,
    personality=None,
    attributes=None,
    location: str = "",
    mood: str = "",
    turn_number: int = 0,
) -> dict:
    if not config.FEATURE_CHARACTERS:
        raise CharacterError(
            "CHARACTERS_DISABLED",
            "Система персонажей отключена.",
            403,
        )

    if (
        not isinstance(character_type, str)
        or character_type not in CHARACTER_TYPES
    ):
        raise CharacterError(
            "INVALID_CHARACTER_TYPE",
            "Неизвестный тип персонажа.",
        )

    name = validate_text(
        name,
        config.MAX_CHARACTER_NAME_LENGTH,
    )

    age = validate_age(age)
    gender = validate_text(gender, 80, required=False)
    occupation = validate_text(occupation, 150, required=False)
    location = validate_text(location, 250, required=False)
    mood = validate_text(mood, 100, required=False)

    description = validate_text(
        description,
        config.MAX_CHARACTER_DESCRIPTION_LENGTH,
        required=False,
    )

    biography = validate_text(
        biography,
        3000,
        required=False,
    )

    appearance = validate_character_data(appearance)
    personality = validate_character_data(personality)
    attributes = validate_character_data(attributes)

    if type(turn_number) is not int or turn_number < 0:
        raise CharacterError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    counts = conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (
                WHERE character_type = 'player'
            ) AS players
        FROM rpg_characters
        WHERE story_id = %s
        """,
        (story["id"],),
    ).fetchone()

    if counts["total"] >= config.MAX_CHARACTERS_PER_STORY:
        raise CharacterError(
            "CHARACTER_LIMIT",
            "Достигнут лимит персонажей.",
            409,
        )

    if character_type == "player" and counts["players"] > 0:
        raise CharacterError(
            "PLAYER_ALREADY_EXISTS",
            "Главный герой уже создан.",
            409,
        )

    character = conn.execute(
        """
        INSERT INTO rpg_characters (
            id, story_id, name, character_type,
            age, gender, occupation, description,
            biography, appearance, personality,
            attributes, location, mood,
            first_met_turn, last_seen_turn
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s, %s
        )
        RETURNING *
        """,
        (
            uuid4(),
            story["id"],
            name,
            character_type,
            age,
            gender,
            occupation,
            description,
            biography,
            Jsonb(appearance),
            Jsonb(personality),
            Jsonb(attributes),
            location,
            mood,
            turn_number,
            turn_number,
        ),
    ).fetchone()

    if (
        character_type != "player"
        and config.FEATURE_RELATIONSHIPS
    ):
        conn.execute(
            """
            INSERT INTO rpg_relationships
                (story_id, character_id, relationship_type)
            VALUES (%s, %s, 'stranger')
            """,
            (story["id"], character["id"]),
        )

    return character


def create_initial_character(
    user_id: int,
    story_id,
    name: str,
    character_type: str = "player",
    **details,
) -> dict:
    allowed = {
        "age",
        "gender",
        "occupation",
        "description",
        "biography",
        "appearance",
        "personality",
        "attributes",
        "location",
        "mood",
    }

    if set(details) - allowed:
        raise CharacterError(
            "INVALID_CHARACTER_FIELDS",
            "Обнаружены неизвестные параметры персонажа.",
        )

    with db() as conn:
        story = require_initial_setup(
            conn, user_id, story_id
        )

        return insert_character(
            conn,
            story,
            name=name,
            character_type=character_type,
            **details,
        )


def get_character(user_id: int, story_id, character_id) -> dict:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        return require_character(
            conn,
            story["id"],
            character_id,
        )


def get_player(user_id: int, story_id):
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        return conn.execute(
            """
            SELECT *
            FROM rpg_characters
            WHERE story_id = %s
              AND character_type = 'player'
            """,
            (story["id"],),
        ).fetchone()


def list_characters(
    user_id: int,
    story_id,
    active_only: bool = False,
) -> list[dict]:
    if type(active_only) is not bool:
        raise CharacterError(
            "INVALID_FILTER",
            "Некорректный фильтр.",
        )

    with db() as conn:
        story = require_story(conn, user_id, story_id)

        return conn.execute(
            """
            SELECT
                c.id, c.name, c.character_type,
                c.age, c.gender, c.occupation,
                c.description, c.appearance,
                c.location, c.mood,
                c.is_alive, c.is_active,
                c.first_met_turn, c.last_seen_turn,
                r.relationship_type,
                r.trust, r.respect,
                r.sympathy, r.affection,
                r.hostility, r.jealousy
            FROM rpg_characters c
            LEFT JOIN rpg_relationships r
              ON r.story_id = c.story_id
             AND r.character_id = c.id
            WHERE c.story_id = %s
              AND (%s = FALSE OR c.is_active = TRUE)
            ORDER BY
                CASE c.character_type
                    WHEN 'player' THEN 0
                    WHEN 'companion' THEN 1
                    ELSE 2
                END,
                c.last_seen_turn DESC NULLS LAST,
                c.name ASC
            LIMIT %s
            """,
            (
                story["id"],
                active_only,
                config.MAX_CHARACTERS_PER_STORY,
            ),
        ).fetchall()


def update_character_state(
    conn,
    story_id,
    character_id,
    turn_number: int,
    location=None,
    mood=None,
    is_alive=None,
    is_active=None,
) -> dict:
    character = require_character(
        conn,
        story_id,
        character_id,
        lock=True,
    )

    if type(turn_number) is not int or turn_number < 0:
        raise CharacterError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    if location is not None:
        location = validate_text(location, 250, required=False)

    if mood is not None:
        mood = validate_text(mood, 100, required=False)

    for value in (is_alive, is_active):
        if value is not None and type(value) is not bool:
            raise CharacterError(
                "INVALID_STATE",
                "Некорректное состояние персонажа.",
            )

    return conn.execute(
        """
        UPDATE rpg_characters
        SET location = COALESCE(%s, location),
            mood = COALESCE(%s, mood),
            is_alive = COALESCE(%s, is_alive),
            is_active = COALESCE(%s, is_active),
            last_seen_turn = %s,
            updated_at = NOW()
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (
            location,
            mood,
            is_alive,
            is_active,
            turn_number,
            character["id"],
            story_id,
        ),
    ).fetchone()
