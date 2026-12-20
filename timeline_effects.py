from datetime import datetime
from uuid import UUID

from psycopg.types.json import Jsonb

import calendar_engine
import config
import events
import quests

from stories import StoryError


TIMELINE_EFFECTS_VERSION = 1
MAX_TIMELINE_EFFECTS = 200
MAX_CONTEXT_EFFECTS = 12
MAX_EFFECT_DESCRIPTION = 350


class TimelineEffectsError(StoryError):
    pass


def invalid_effects():
    return TimelineEffectsError(
        "INVALID_TIMELINE_EFFECTS",
        "Некорректные данные последствий игрового времени.",
        409,
    )


def invalid_undo():
    return TimelineEffectsError(
        "INVALID_TIMELINE_UNDO",
        "Не удалось восстановить состояние временной шкалы.",
        409,
    )


def validate_uuid(value):
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise invalid_undo() from exc


def validate_turn(turn_number):
    if type(turn_number) is not int or turn_number < 1:
        raise invalid_effects()

    return turn_number


def parse_timestamp(value):
    if not isinstance(value, str):
        raise invalid_undo()

    try:
        result = datetime.fromisoformat(value)
    except ValueError as exc:
        raise invalid_undo() from exc

    if result.tzinfo is None:
        raise invalid_undo()

    return result


def normalize_description(value):
    if not isinstance(value, str):
        return ""

    return " ".join(value.split())[:MAX_EFFECT_DESCRIPTION]


def get_due_events_locked(conn, story_id, game_minutes):
    return conn.execute(
        "SELECT * FROM rpg_events "
        "WHERE story_id = %s "
        "AND status = 'pending' "
        "AND scheduled_game_minutes <= %s "
        "ORDER BY scheduled_game_minutes, id "
        "LIMIT %s "
        "FOR UPDATE",
        (
            story_id,
            game_minutes,
            MAX_TIMELINE_EFFECTS + 1,
        ),
    ).fetchall()


def get_expired_quests_locked(conn, story_id, game_minutes):
    return conn.execute(
        "SELECT * FROM rpg_quests "
        "WHERE story_id = %s "
        "AND status IN ('active', 'available') "
        "AND deadline_game_minutes IS NOT NULL "
        "AND deadline_game_minutes <= %s "
        "ORDER BY deadline_game_minutes, id "
        "LIMIT %s "
        "FOR UPDATE",
        (
            story_id,
            game_minutes,
            MAX_TIMELINE_EFFECTS + 1,
        ),
    ).fetchall()


def capture_event(event, turn_number):
    processed_at = event["processed_at"]

    return {
        "type": "restore_timed_event",
        "story_id": str(event["story_id"]),
        "event_id": str(event["id"]),
        "turn": turn_number,
        "status": event["status"],
        "scheduled_game_minutes": event["scheduled_game_minutes"],
        "event_data": event["event_data"],
        "processed_at": (
            processed_at.isoformat()
            if processed_at is not None
            else None
        ),
    }


def capture_quest(quest, turn_number):
    return {
        "type": "restore_expired_quest",
        "story_id": str(quest["story_id"]),
        "quest_id": str(quest["id"]),
        "turn": turn_number,
        "status": quest["status"],
        "progress": quest["progress"],
        "objectives": quest["objectives"],
        "started_turn": quest["started_turn"],
        "completed_turn": quest["completed_turn"],
        "deadline_game_minutes": quest["deadline_game_minutes"],
        "updated_at": quest["updated_at"].isoformat(),
    }


def describe_event(event, game_minutes):
    scheduled = event["scheduled_game_minutes"]

    return {
        "type": "event_occurred",
        "title": event["title"],
        "description": normalize_description(
            event.get("description")
        ),
        "event_type": event["event_type"],
        "scheduled_game_minutes": scheduled,
        "processed_game_minutes": game_minutes,
        "overdue_minutes": max(0, game_minutes - scheduled),
        "status": "completed",
    }


def describe_expired_quest(quest, game_minutes):
    deadline = quest["deadline_game_minutes"]

    return {
        "type": "quest_expired",
        "title": quest["title"],
        "description": normalize_description(
            quest.get("description")
        ),
        "quest_type": quest["quest_type"],
        "deadline_game_minutes": deadline,
        "processed_game_minutes": game_minutes,
        "overdue_minutes": max(0, game_minutes - deadline),
        "previous_progress": quest["progress"],
        "status": "failed",
    }


def process_due_event(conn, story_id, event, game_minutes, turn_number):
    undo = capture_event(event, turn_number)

    events.complete_event(
        conn,
        story_id,
        event["id"],
        game_minutes,
        turn_number,
    )

    updated = conn.execute(
        "SELECT status, processed_at, event_data "
        "FROM rpg_events "
        "WHERE story_id = %s AND id = %s",
        (story_id, event["id"]),
    ).fetchone()

    if (
        updated is None
        or updated["status"] != "completed"
        or updated["processed_at"] is None
    ):
        raise invalid_effects()

    undo["result_processed_at"] = (
        updated["processed_at"].isoformat()
    )

    undo["result_event_data"] = updated["event_data"]

    return describe_event(event, game_minutes), undo


def process_expired_quest(
    conn,
    story_id,
    quest,
    game_minutes,
    turn_number,
):
    undo = capture_quest(quest, turn_number)

    quests.change_quest_status(
        conn,
        story_id,
        quest["id"],
        "failed",
        turn_number,
    )

    updated = conn.execute(
        "SELECT status, updated_at, completed_turn "
        "FROM rpg_quests "
        "WHERE story_id = %s AND id = %s",
        (story_id, quest["id"]),
    ).fetchone()

    if updated is None or updated["status"] != "failed":
        raise invalid_effects()

    undo["result_updated_at"] = updated["updated_at"].isoformat()
    undo["result_completed_turn"] = updated["completed_turn"]

    return describe_expired_quest(quest, game_minutes), undo


def get_effect_time(effect):
    if effect["type"] == "event_occurred":
        return effect["scheduled_game_minutes"]

    if effect["type"] == "quest_expired":
        return effect["deadline_game_minutes"]

    raise invalid_effects()


def build_effect_summary(effects):
    occurred_events = 0
    expired_quests = 0

    for effect in effects:
        if effect["type"] == "event_occurred":
            occurred_events += 1
        elif effect["type"] == "quest_expired":
            expired_quests += 1
        else:
            raise invalid_effects()

    return {
        "total": len(effects),
        "occurred_events": occurred_events,
        "expired_quests": expired_quests,
        "has_consequences": bool(effects),
    }


def get_next_pending_event(conn, story_id, game_minutes, settings):
    event = conn.execute(
        "SELECT id, title, scheduled_game_minutes, status "
        "FROM rpg_events "
        "WHERE story_id = %s AND status = 'pending' "
        "ORDER BY scheduled_game_minutes, id "
        "LIMIT 1",
        (story_id,),
    ).fetchone()

    if event is None:
        return None

    return calendar_engine.build_event_countdown(
        game_minutes,
        event["scheduled_game_minutes"],
        event["title"],
        settings,
    )


def process_timeline_effects(
    conn,
    story,
    previous_minutes,
    game_minutes,
    turn_number,
):
    validate_turn(turn_number)

    calendar_engine.validate_total_minutes(previous_minutes)
    calendar_engine.validate_total_minutes(game_minutes)

    if game_minutes < previous_minutes:
        raise TimelineEffectsError(
            "TIMELINE_MOVED_BACKWARDS",
            "Игровое время не может двигаться назад.",
            409,
        )

    if not isinstance(story, dict) or not story.get("id"):
        raise invalid_effects()

    story_id = story["id"]
    settings = story.get("world_settings") or {}

    if not isinstance(settings, dict):
        raise invalid_effects()

    effects = []
    journal = []

    due_events = []
    expired_quests = []

    if config.FEATURE_GAME_TIME:
        due_events = get_due_events_locked(
            conn,
            story_id,
            game_minutes,
        )

        if config.FEATURE_QUESTS:
            expired_quests = get_expired_quests_locked(
                conn,
                story_id,
                game_minutes,
            )

    if len(due_events) + len(expired_quests) > MAX_TIMELINE_EFFECTS:
        raise TimelineEffectsError(
            "TOO_MANY_TIMELINE_EFFECTS",
            "Слишком много одновременных игровых последствий.",
            409,
        )

    pending = []

    for event in due_events:
        pending.append((
            event["scheduled_game_minutes"],
            0,
            str(event["id"]),
            "event",
            event,
        ))

    for quest in expired_quests:
        pending.append((
            quest["deadline_game_minutes"],
            1,
            str(quest["id"]),
            "quest",
            quest,
        ))

    pending.sort(key=lambda entry: entry[:3])

    for _, _, _, kind, row in pending:
        if kind == "event":
            effect, undo = process_due_event(
                conn,
                story_id,
                row,
                game_minutes,
                turn_number,
            )
        else:
            effect, undo = process_expired_quest(
                conn,
                story_id,
                row,
                game_minutes,
                turn_number,
            )

        effects.append(effect)
        journal.append(undo)

    nearest = None

    if config.FEATURE_GAME_TIME:
        nearest = get_next_pending_event(
            conn,
            story_id,
            game_minutes,
            settings,
        )

    return {
        "version": TIMELINE_EFFECTS_VERSION,
        "previous_minutes": previous_minutes,
        "game_minutes": game_minutes,
        "turn_number": turn_number,
        "effects": effects,
        "summary": build_effect_summary(effects),
        "nearest_event": nearest,
        "undo": journal,
    }


def validate_undo_entry(entry, story_id, turn_number):
    if not isinstance(entry, dict):
        raise invalid_undo()

    if entry.get("story_id") != str(story_id):
        raise invalid_undo()

    if (
        type(entry.get("turn")) is not int
        or entry["turn"] != turn_number
    ):
        raise invalid_undo()

    if entry.get("type") not in (
        "restore_timed_event",
        "restore_expired_quest",
    ):
        raise invalid_undo()


def restore_event(conn, story_id, entry):
    event_id = validate_uuid(entry.get("event_id"))

    if entry.get("status") != "pending":
        raise invalid_undo()

    if not isinstance(entry.get("event_data"), dict):
        raise invalid_undo()

    if not isinstance(entry.get("result_event_data"), dict):
        raise invalid_undo()

    scheduled = entry.get("scheduled_game_minutes")

    if type(scheduled) is not int or scheduled < 0:
        raise invalid_undo()

    previous_processed_at = entry.get("processed_at")

    if previous_processed_at is not None:
        previous_processed_at = parse_timestamp(
            previous_processed_at
        )

    result_processed_at = parse_timestamp(
        entry.get("result_processed_at")
    )

    restored = conn.execute(
        "UPDATE rpg_events SET "
        "status = 'pending', "
        "event_data = %s, "
        "processed_at = %s "
        "WHERE story_id = %s "
        "AND id = %s "
        "AND status = 'completed' "
        "AND scheduled_game_minutes = %s "
        "AND processed_at = %s "
        "AND event_data = %s "
        "RETURNING id",
        (
            Jsonb(entry["event_data"]),
            previous_processed_at,
            story_id,
            event_id,
            scheduled,
            result_processed_at,
            Jsonb(entry["result_event_data"]),
        ),
    ).fetchone()

    if restored is None:
        raise invalid_undo()


def restore_quest(conn, story_id, entry):
    quest_id = validate_uuid(entry.get("quest_id"))

    status = entry.get("status")
    progress = entry.get("progress")
    objectives = entry.get("objectives")
    deadline = entry.get("deadline_game_minutes")

    if status not in ("active", "available"):
        raise invalid_undo()

    if type(progress) is not int or not 0 <= progress <= 100:
        raise invalid_undo()

    if not isinstance(objectives, list):
        raise invalid_undo()

    if type(deadline) is not int or deadline < 0:
        raise invalid_undo()

    for field in (
        "started_turn",
        "completed_turn",
        "result_completed_turn",
    ):
        value = entry.get(field)

        if value is not None and (
            type(value) is not int or value < 0
        ):
            raise invalid_undo()

    updated_at = parse_timestamp(entry.get("updated_at"))
    result_updated_at = parse_timestamp(
        entry.get("result_updated_at")
    )

    restored = conn.execute(
        "UPDATE rpg_quests SET "
        "status = %s, "
        "progress = %s, "
        "objectives = %s, "
        "started_turn = %s, "
        "completed_turn = %s, "
        "updated_at = %s "
        "WHERE story_id = %s "
        "AND id = %s "
        "AND status = 'failed' "
        "AND deadline_game_minutes = %s "
        "AND updated_at = %s "
        "AND completed_turn IS NOT DISTINCT FROM %s "
        "RETURNING id",
        (
            status,
            progress,
            Jsonb(objectives),
            entry.get("started_turn"),
            entry.get("completed_turn"),
            updated_at,
            story_id,
            quest_id,
            deadline,
            result_updated_at,
            entry.get("result_completed_turn"),
        ),
    ).fetchone()

    if restored is None:
        raise invalid_undo()


def undo_timeline_effects(conn, story_id, journal, turn_number):
    validate_turn(turn_number)

    if not isinstance(journal, list):
        raise invalid_undo()

    if len(journal) > MAX_TIMELINE_EFFECTS:
        raise invalid_undo()

    for entry in journal:
        validate_undo_entry(
            entry,
            story_id,
            turn_number,
        )

    for entry in reversed(journal):
        if entry["type"] == "restore_timed_event":
            restore_event(
                conn,
                story_id,
                entry,
            )

        elif entry["type"] == "restore_expired_quest":
            restore_quest(
                conn,
                story_id,
                entry,
            )

        else:
            raise invalid_undo()

    return len(journal)


def build_effect_context(effects, limit=MAX_CONTEXT_EFFECTS):
    if not isinstance(effects, list):
        raise invalid_effects()

    if type(limit) is not int or not 1 <= limit <= MAX_CONTEXT_EFFECTS:
        raise invalid_effects()

    ordered = sorted(effects, key=get_effect_time)

    selected = ordered[-limit:]

    result = []

    for effect in selected:
        result.append({
            "type": effect["type"],
            "title": effect["title"],
            "description": normalize_description(
                effect.get("description")
            ),
            "status": effect["status"],
            "game_minutes": get_effect_time(effect),
            "overdue_minutes": effect.get("overdue_minutes", 0),
        })

    return {
        "total": len(effects),
        "included": len(result),
        "omitted": len(effects) - len(result),
        "effects": result,
    }


def public_timeline_effects(result):
    return {
        "previous_minutes": result["previous_minutes"],
        "game_minutes": result["game_minutes"],
        "turn_number": result["turn_number"],
        "effects": [
            dict(effect)
            for effect in result["effects"]
        ],
        "summary": dict(result["summary"]),
        "nearest_event": result["nearest_event"],
    }


def get_timeline_effects_info():
    return {
        "version": TIMELINE_EFFECTS_VERSION,
        "max_effects": MAX_TIMELINE_EFFECTS,
        "max_context_effects": MAX_CONTEXT_EFFECTS,
        "automatic_events": True,
        "automatic_quest_expiration": True,
        "chronological_processing": True,
        "regeneration_rollback": True,
        "real_time_processing": False,
    }
