from uuid import uuid4

from psycopg.types.json import Jsonb

import config
from database import db
from game_clock import (
    calculate_deadline,
    get_countdown,
    validate_minutes,
)
from stories import (
    StoryError,
    require_story,
    validate_text,
    validate_uuid,
)


EVENT_TYPES = {
    "world",
    "personal",
    "meeting",
    "travel",
    "historical",
    "weather",
    "relationship",
    "quest",
    "danger",
    "arrival",
    "departure",
    "reminder",
    "custom",
}

EVENT_STATUSES = {
    "pending",
    "completed",
    "cancelled",
}

MAX_PENDING_EVENTS = 50


class EventError(StoryError):
    pass


def require_event(conn, story_id, event_id, lock=False):
    event_id = validate_uuid(event_id)

    query = """
        SELECT *
        FROM rpg_events
        WHERE story_id = %s AND id = %s
    """

    if lock:
        query += " FOR UPDATE"

    event = conn.execute(
        query,
        (story_id, event_id),
    ).fetchone()

    if not event:
        raise EventError(
            "EVENT_NOT_FOUND",
            "Событие не найдено.",
            404,
        )

    return event


def schedule_event(
    conn,
    story: dict,
    title: str,
    delay_minutes: int,
    description: str = "",
    event_type: str = "world",
    turn_number: int = 0,
) -> dict:
    if not config.FEATURE_GAME_TIME:
        raise EventError(
            "EVENTS_DISABLED",
            "Система игровых событий отключена.",
            403,
        )

    title = validate_text(title, 200)

    description = validate_text(
        description,
        1500,
        required=False,
    )

    if (
        not isinstance(event_type, str)
        or event_type not in EVENT_TYPES
    ):
        raise EventError(
            "INVALID_EVENT_TYPE",
            "Неизвестный тип события.",
        )

    if type(turn_number) is not int or turn_number < 0:
        raise EventError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    delay_minutes = validate_minutes(delay_minutes)

    if delay_minutes == 0:
        raise EventError(
            "INVALID_DELAY",
            "Будущее событие требует положительной задержки.",
        )

    scheduled = calculate_deadline(
        story["game_minutes"],
        delay_minutes,
    )

    count = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM rpg_events
        WHERE story_id = %s
          AND status = 'pending'
        """,
        (story["id"],),
    ).fetchone()

    if count["total"] >= MAX_PENDING_EVENTS:
        raise EventError(
            "EVENT_LIMIT",
            "Достигнут лимит запланированных событий.",
            409,
        )

    duplicate = conn.execute(
        """
        SELECT id
        FROM rpg_events
        WHERE story_id = %s
          AND LOWER(title) = LOWER(%s)
          AND scheduled_game_minutes = %s
          AND status = 'pending'
        LIMIT 1
        """,
        (story["id"], title, scheduled),
    ).fetchone()

    if duplicate:
        raise EventError(
            "EVENT_ALREADY_EXISTS",
            "Такое событие уже запланировано.",
            409,
        )

    data = {
        "created_turn": turn_number,
        "created_game_minutes": story["game_minutes"],
    }

    return conn.execute(
        """
        INSERT INTO rpg_events (
            id, story_id, title, description,
            event_type, scheduled_game_minutes,
            status, event_data
        )
        VALUES (%s, %s, %s, %s, %s, %s, 'pending', %s)
        RETURNING *
        """,
        (
            uuid4(),
            story["id"],
            title,
            description,
            event_type,
            scheduled,
            Jsonb(data),
        ),
    ).fetchone()


def get_due_events(conn, story_id, game_minutes: int):
    game_minutes = validate_minutes(game_minutes)

    return conn.execute(
        """
        SELECT *
        FROM rpg_events
        WHERE story_id = %s
          AND status = 'pending'
          AND scheduled_game_minutes <= %s
        ORDER BY scheduled_game_minutes ASC, created_at ASC
        """,
        (story_id, game_minutes),
    ).fetchall()


def get_next_event(conn, story_id):
    return conn.execute(
        """
        SELECT *
        FROM rpg_events
        WHERE story_id = %s
          AND status = 'pending'
        ORDER BY scheduled_game_minutes ASC, created_at ASC
        LIMIT 1
        """,
        (story_id,),
    ).fetchone()


def complete_event(
    conn,
    story_id,
    event_id,
    game_minutes: int,
    turn_number: int,
) -> dict:
    game_minutes = validate_minutes(game_minutes)

    if type(turn_number) is not int or turn_number < 0:
        raise EventError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    event = require_event(
        conn,
        story_id,
        event_id,
        lock=True,
    )

    if event["status"] == "completed":
        return event

    if event["status"] != "pending":
        raise EventError(
            "EVENT_NOT_PENDING",
            "Событие уже отменено.",
            409,
        )

    if event["scheduled_game_minutes"] > game_minutes:
        raise EventError(
            "EVENT_NOT_DUE",
            "Время события ещё не наступило.",
            409,
        )

    data = dict(event["event_data"] or {})

    data["processed_turn"] = turn_number
    data["processed_game_minutes"] = game_minutes

    return conn.execute(
        """
        UPDATE rpg_events
        SET status = 'completed',
            processed_at = NOW(),
            event_data = %s
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (
            Jsonb(data),
            event["id"],
            story_id,
        ),
    ).fetchone()


def cancel_event(
    conn,
    story_id,
    event_id,
    reason: str = "",
) -> dict:
    event = require_event(
        conn,
        story_id,
        event_id,
        lock=True,
    )

    if event["status"] != "pending":
        raise EventError(
            "EVENT_NOT_PENDING",
            "Это событие нельзя отменить.",
            409,
        )

    reason = validate_text(
        reason,
        500,
        required=False,
    )

    data = dict(event["event_data"] or {})
    data["cancel_reason"] = reason

    return conn.execute(
        """
        UPDATE rpg_events
        SET status = 'cancelled',
            processed_at = NOW(),
            event_data = %s
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (
            Jsonb(data),
            event["id"],
            story_id,
        ),
    ).fetchone()


def reschedule_event(
    conn,
    story: dict,
    event_id,
    delay_minutes: int,
) -> dict:
    event = require_event(
        conn,
        story["id"],
        event_id,
        lock=True,
    )

    if event["status"] != "pending":
        raise EventError(
            "EVENT_NOT_PENDING",
            "Событие нельзя перенести.",
            409,
        )

    delay_minutes = validate_minutes(delay_minutes)

    if delay_minutes == 0:
        raise EventError(
            "INVALID_DELAY",
            "Необходимо указать будущий момент.",
        )

    scheduled = calculate_deadline(
        story["game_minutes"],
        delay_minutes,
    )

    return conn.execute(
        """
        UPDATE rpg_events
        SET scheduled_game_minutes = %s
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (
            scheduled,
            event["id"],
            story["id"],
        ),
    ).fetchone()


def list_events(
    user_id: int,
    story_id,
    status: str = "pending",
) -> list[dict]:
    if (
        not isinstance(status, str)
        or (
            status != "all"
            and status not in EVENT_STATUSES
        )
    ):
        raise EventError(
            "INVALID_EVENT_STATUS",
            "Некорректный фильтр событий.",
        )

    with db() as conn:
        story = require_story(conn, user_id, story_id)

        query = """
            SELECT *
            FROM rpg_events
            WHERE story_id = %s
        """

        params = [story["id"]]

        if status != "all":
            query += " AND status = %s"
            params.append(status)

        query += """
            ORDER BY
                CASE WHEN status = 'pending' THEN 0 ELSE 1 END,
                scheduled_game_minutes ASC,
                created_at ASC
            LIMIT 100
        """

        rows = conn.execute(
            query,
            tuple(params),
        ).fetchall()

    result = []

    for row in rows:
        event = dict(row)

        event["countdown"] = None

        if event["status"] == "pending":
            event["countdown"] = get_countdown(
                story["game_minutes"],
                event["scheduled_game_minutes"],
            )

        result.append(event)

    return result
