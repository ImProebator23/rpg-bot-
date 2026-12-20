from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb

import config
import events
import quests

from game_clock import calculate_deadline
from stories import StoryError


class TimelineChangeError(StoryError):
    pass


QUEST_OPERATIONS = frozenset({
    "add_quest",
    "quest_progress",
    "complete_quest",
    "fail_quest",
})

EVENT_OPERATIONS = frozenset({
    "schedule_event",
})

TIMELINE_OPERATIONS = QUEST_OPERATIONS | EVENT_OPERATIONS

TIMELINE_UNDO_OPERATIONS = frozenset({
    "remove_quest",
    "restore_quest",
    "remove_event",
})


def normalize_name(value):
    return " ".join(value.strip().casefold().split())


def invalid_journal():
    return TimelineChangeError(
        "INVALID_TIMELINE_JOURNAL",
        "Не удалось восстановить состояние игрового мира.",
        409,
    )


def parse_identifier(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise invalid_journal() from None


def find_active_quests(conn, story_id, title):
    rows = conn.execute(
        """
        SELECT *
        FROM rpg_quests
        WHERE story_id = %s
          AND status IN ('active', 'available')
        ORDER BY created_at, id
        FOR UPDATE
        """,
        (story_id,),
    ).fetchall()

    target = normalize_name(title)

    return [
        row for row in rows
        if normalize_name(row["title"]) == target
    ]


def get_active_quest_count(conn, story_id):
    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM rpg_quests
        WHERE story_id = %s
          AND status IN ('active', 'available')
        """,
        (story_id,),
    ).fetchone()

    return row["total"]


def get_pending_events(conn, story_id):
    return conn.execute(
        """
        SELECT id, title, scheduled_game_minutes
        FROM rpg_events
        WHERE story_id = %s
          AND status = 'pending'
        ORDER BY scheduled_game_minutes, id
        FOR UPDATE
        """,
        (story_id,),
    ).fetchall()


def make_quest_snapshot(quest):
    return {
        "type": "restore_quest",
        "quest_id": str(quest["id"]),
        "status": quest["status"],
        "progress": quest["progress"],
        "objectives": quest["objectives"],
        "started_turn": quest["started_turn"],
        "completed_turn": quest["completed_turn"],
        "updated_at": quest["updated_at"].isoformat(),
    }


def add_quest(conn, story, change, turn_number):
    if not config.FEATURE_QUESTS:
        return None

    story_id = story["id"]

    if find_active_quests(conn, story_id, change.name):
        return None

    count = get_active_quest_count(conn, story_id)

    if count >= config.MEMORY_MAX_ACTIVE_QUESTS:
        return None

    deadline = None

    if change.amount > 0:
        deadline = calculate_deadline(
            story["game_minutes"],
            change.amount,
        )

    quest = quests.create_quest(
        conn,
        story,
        title=change.name,
        description=change.description,
        quest_type="side",
        deadline_game_minutes=deadline,
        active=True,
        turn_number=turn_number,
    )

    return {
        "type": "remove_quest",
        "quest_id": str(quest["id"]),
        "turn": turn_number,
    }


def change_existing_quest(conn, story, change, turn_number):
    if not config.FEATURE_QUESTS:
        return None

    story_id = story["id"]

    matches = find_active_quests(
        conn,
        story_id,
        change.name,
    )

    if len(matches) != 1:
        return None

    quest = matches[0]

    if quest["status"] != "active":
        return None

    undo = make_quest_snapshot(quest)

    if change.type == "quest_progress":
        if change.amount <= quest["progress"]:
            return None

        quests.update_progress(
            conn,
            story_id,
            quest["id"],
            change.amount,
            turn_number,
        )

    elif change.type == "complete_quest":
        quests.change_quest_status(
            conn,
            story_id,
            quest["id"],
            "completed",
            turn_number,
        )

    elif change.type == "fail_quest":
        quests.change_quest_status(
            conn,
            story_id,
            quest["id"],
            "failed",
            turn_number,
        )

    else:
        raise TimelineChangeError(
            "INVALID_QUEST_OPERATION",
            "Неизвестное изменение задания.",
            400,
        )

    return undo


def add_scheduled_event(conn, story, change, turn_number):
    if not config.FEATURE_GAME_TIME:
        return None

    story_id = story["id"]
    pending = get_pending_events(conn, story_id)

    if len(pending) >= events.MAX_PENDING_EVENTS:
        return None

    target_name = normalize_name(change.name)

    target_time = calculate_deadline(
        story["game_minutes"],
        change.amount,
    )

    for event in pending:
        if (
            normalize_name(event["title"]) == target_name
            and event["scheduled_game_minutes"] == target_time
        ):
            return None

    event = events.schedule_event(
        conn,
        story,
        title=change.name,
        delay_minutes=change.amount,
        description=change.description,
        event_type="world",
        turn_number=turn_number,
    )

    return {
        "type": "remove_event",
        "event_id": str(event["id"]),
        "turn": turn_number,
    }


def apply_timeline_change(conn, story, change, turn_number):
    if change.type == "add_quest":
        return add_quest(
            conn, story, change, turn_number
        )

    if change.type in {
        "quest_progress",
        "complete_quest",
        "fail_quest",
    }:
        return change_existing_quest(
            conn, story, change, turn_number
        )

    if change.type == "schedule_event":
        return add_scheduled_event(
            conn, story, change, turn_number
        )

    raise TimelineChangeError(
        "UNKNOWN_TIMELINE_OPERATION",
        "Неизвестная операция игрового времени.",
        400,
    )


def remove_created_quest(conn, story_id, entry, turn_number):
    if entry.get("turn") != turn_number:
        raise invalid_journal()

    quest_id = parse_identifier(entry.get("quest_id"))

    row = conn.execute(
        """
        DELETE FROM rpg_quests
        WHERE id = %s
          AND story_id = %s
          AND started_turn = %s
        RETURNING id
        """,
        (quest_id, story_id, turn_number),
    ).fetchone()

    if row is None:
        raise invalid_journal()


def restore_quest(conn, story_id, entry):
    quest_id = parse_identifier(entry.get("quest_id"))

    status = entry.get("status")
    progress = entry.get("progress")
    objectives = entry.get("objectives")

    if status not in {"active", "available"}:
        raise invalid_journal()

    if type(progress) is not int or not 0 <= progress <= 100:
        raise invalid_journal()

    if not isinstance(objectives, list):
        raise invalid_journal()

    try:
        updated_at = datetime.fromisoformat(
            entry["updated_at"]
        )
    except (KeyError, TypeError, ValueError):
        raise invalid_journal() from None

    row = conn.execute(
        """
        UPDATE rpg_quests
        SET status = %s,
            progress = %s,
            objectives = %s,
            started_turn = %s,
            completed_turn = %s,
            updated_at = %s
        WHERE id = %s
          AND story_id = %s
        RETURNING id
        """,
        (
            status,
            progress,
            Jsonb(objectives),
            entry.get("started_turn"),
            entry.get("completed_turn"),
            updated_at,
            quest_id,
            story_id,
        ),
    ).fetchone()

    if row is None:
        raise invalid_journal()


def remove_created_event(conn, story_id, entry, turn_number):
    if entry.get("turn") != turn_number:
        raise invalid_journal()

    event_id = parse_identifier(entry.get("event_id"))

    row = conn.execute(
        """
        DELETE FROM rpg_events
        WHERE id = %s
          AND story_id = %s
          AND event_data ->> 'created_turn' = %s
        RETURNING id
        """,
        (event_id, story_id, str(turn_number)),
    ).fetchone()

    if row is None:
        raise invalid_journal()


def undo_timeline_change(conn, story_id, entry, turn_number):
    if not isinstance(entry, dict):
        raise invalid_journal()

    operation = entry.get("type")

    if operation == "remove_quest":
        remove_created_quest(
            conn, story_id, entry, turn_number
        )
        return

    if operation == "restore_quest":
        restore_quest(
            conn, story_id, entry
        )
        return

    if operation == "remove_event":
        remove_created_event(
            conn, story_id, entry, turn_number
        )
        return

    raise invalid_journal()
