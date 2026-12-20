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
