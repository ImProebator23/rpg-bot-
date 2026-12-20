from copy import deepcopy

import calendar_engine
import config
import timeline_effects
import world_changes

from stories import StoryError


GAME_TIMELINE_VERSION = 1
MAX_CONTEXT_EVENTS = 10
MAX_CONTEXT_CONSEQUENCES = 6


class GameTimelineError(StoryError):
    pass


def invalid_timeline():
    return GameTimelineError(
        "INVALID_GAME_TIMELINE",
        "Не удалось обработать игровую временную шкалу.",
        409,
    )


def validate_story(story):
    if not isinstance(story, dict):
        raise invalid_timeline()

    if not story.get("id"):
        raise invalid_timeline()

    if type(story.get("total_turns")) is not int:
        raise invalid_timeline()

    calendar_engine.validate_total_minutes(
        story.get("game_minutes")
    )


def validate_snapshot(story, snapshot):
    if not isinstance(snapshot, dict):
        raise invalid_timeline()

    if str(snapshot.get("story_id")) != str(story["id"]):
        raise invalid_timeline()

    calendar_engine.validate_total_minutes(
        snapshot.get("game_minutes")
    )


def resolve_settings(story, action, first_turn):
    validate_story(story)

    settings = story.get("world_settings") or {}

    if not isinstance(settings, dict):
        raise invalid_timeline()

    if not config.FEATURE_GAME_TIME:
        return deepcopy(settings)

    return calendar_engine.resolve_calendar_settings(
        settings=deepcopy(settings),
        action=action,
        first_turn=first_turn,
    )


def load_pending_events(conn, story_id):
    return conn.execute(
        "SELECT id, title, description, "
        "event_type, scheduled_game_minutes, status "
        "FROM rpg_events "
        "WHERE story_id = %s "
        "AND status = 'pending' "
        "ORDER BY scheduled_game_minutes, id "
        "LIMIT %s",
        (story_id, MAX_CONTEXT_EVENTS),
    ).fetchall()


def load_active_deadlines(conn, story_id):
    return conn.execute(
        "SELECT id, title, progress, status, "
        "deadline_game_minutes "
        "FROM rpg_quests "
        "WHERE story_id = %s "
        "AND status IN ('active', 'available') "
        "AND deadline_game_minutes IS NOT NULL "
        "ORDER BY deadline_game_minutes, id "
        "LIMIT %s",
        (story_id, MAX_CONTEXT_EVENTS),
    ).fetchall()


def build_deadline_context(rows, game_minutes):
    result = []

    for row in rows:
        deadline = row["deadline_game_minutes"]

        countdown = calendar_engine.build_event_countdown(
            current_minutes=game_minutes,
            target_minutes=deadline,
            title=row["title"],
        )

        result.append({
            "title": row["title"],
            "progress": row["progress"],
            "status": row["status"],
            "deadline_game_minutes": deadline,
            "remaining_minutes": countdown["remaining_minutes"],
            "is_due": countdown["is_due"],
        })

    return result


def build_event_context(rows, game_minutes):
    result = []

    for row in rows:
        countdown = calendar_engine.build_event_countdown(
            current_minutes=game_minutes,
            target_minutes=row["scheduled_game_minutes"],
            title=row["title"],
        )

        result.append({
            "title": row["title"],
            "description": (
                row.get("description") or ""
            )[:200],
            "event_type": row["event_type"],
            "scheduled_game_minutes": row[
                "scheduled_game_minutes"
            ],
            "remaining_minutes": countdown["remaining_minutes"],
            "is_due": countdown["is_due"],
        })

    return result


def get_previous_consequences(story):
    state = story.get("world_state") or {}

    if not isinstance(state, dict):
        return []

    consequences = state.get("timeline_consequences", [])

    if not isinstance(consequences, list):
        return []

    result = []

    for item in consequences[-MAX_CONTEXT_CONSEQUENCES:]:
        if not isinstance(item, dict):
            continue

        if item.get("type") not in (
            "event_occurred",
            "quest_expired",
        ):
            continue

        title = item.get("title")

        if not isinstance(title, str):
            continue

        description = item.get("description", "")

        if not isinstance(description, str):
            description = ""

        result.append({
            "type": item["type"],
            "title": title[:250],
            "description": description[:200],
            "status": item.get("status"),
            "game_minutes": item.get("game_minutes"),
        })

    return result


def build_generation_timeline(
    conn,
    story,
    action,
    first_turn=False,
):
    validate_story(story)

    settings = resolve_settings(
        story,
        action,
        first_turn,
    )

    game_minutes = story["game_minutes"]

    if not config.FEATURE_GAME_TIME:
        return {
            "enabled": False,
            "settings": settings,
            "context": {},
        }

    pending = load_pending_events(
        conn,
        story["id"],
    )

    deadlines = []

    if config.FEATURE_QUESTS:
        deadlines = load_active_deadlines(
            conn,
            story["id"],
        )

    context = calendar_engine.build_calendar_context(
        settings,
        game_minutes,
        pending,
    )

    context["pending_events"] = build_event_context(
        pending,
        game_minutes,
    )

    context["quest_deadlines"] = build_deadline_context(
        deadlines,
        game_minutes,
    )

    context["recent_consequences"] = (
        get_previous_consequences(story)
    )

    return {
        "enabled": True,
        "settings": settings,
        "context": context,
    }


def attach_timeline_context(context, timeline):
    if not isinstance(context, dict):
        raise invalid_timeline()

    if not isinstance(timeline, dict):
        raise invalid_timeline()

    result = deepcopy(context)

    if timeline.get("enabled"):
        result["timeline"] = deepcopy(
            timeline.get("context", {})
        )

        current = result["timeline"].get("current")

        if current and isinstance(result.get("story"), dict):
            result["story"]["game_time"] = current["formatted"]

    return result


def prepare_timeline_snapshot(story, snapshot, timeline):
    validate_story(story)
    validate_snapshot(story, snapshot)

    if not isinstance(timeline, dict):
        raise invalid_timeline()

    settings = timeline.get("settings")

    if not isinstance(settings, dict):
        raise invalid_timeline()

    snapshot["timeline_version"] = GAME_TIMELINE_VERSION

    snapshot["timeline_settings"] = deepcopy(settings)

    snapshot["timeline_world_state"] = deepcopy(
        story.get("world_state") or {}
    )

    snapshot["timeline_undo"] = []

    return snapshot


def get_snapshot_settings(story, snapshot):
    settings = snapshot.get("timeline_settings")

    if settings is None:
        settings = story.get("world_settings") or {}

    if not isinstance(settings, dict):
        raise invalid_timeline()

    return deepcopy(settings)


def get_snapshot_world_state(story, snapshot):
    state = snapshot.get("timeline_world_state")

    if state is None:
        state = story.get("world_state") or {}

    if not isinstance(state, dict):
        raise invalid_timeline()

    return deepcopy(state)


def calculate_scene_timeline(story, snapshot, scene):
    validate_story(story)
    validate_snapshot(story, snapshot)

    settings = get_snapshot_settings(story, snapshot)

    clock_settings = (
        settings if config.FEATURE_GAME_TIME else {}
    )

    previous_minutes = snapshot["game_minutes"]
    elapsed_minutes = scene.elapsed_minutes

    clock = calendar_engine.calculate_scene_clock(
        settings=clock_settings,
        previous_minutes=previous_minutes,
        elapsed_minutes=elapsed_minutes,
        fallback_time=scene.game_time,
    )

    transition = calendar_engine.describe_time_transition(
        settings=clock_settings,
        previous_minutes=previous_minutes,
        elapsed_minutes=elapsed_minutes,
    )

    return {
        "settings": settings,
        "clock": clock,
        "transition": transition,
    }


def undo_previous_timeline(
    conn,
    story,
    snapshot,
    turn_number,
):
    validate_story(story)
    validate_snapshot(story, snapshot)

    world_journal = snapshot.get("world_undo", [])
    timeline_journal = snapshot.get("timeline_undo", [])

    if not isinstance(world_journal, list):
        raise invalid_timeline()

    if not isinstance(timeline_journal, list):
        raise invalid_timeline()

    world_changes.undo_world_changes(
        conn,
        story["id"],
        world_journal,
        turn_number,
    )

    timeline_effects.undo_timeline_effects(
        conn,
        story["id"],
        timeline_journal,
        turn_number,
    )


def resolve_nearest_event(
    conn,
    story_id,
    game_minutes,
    settings,
):
    if not config.FEATURE_GAME_TIME:
        return None

    return timeline_effects.get_next_pending_event(
        conn,
        story_id,
        game_minutes,
        settings,
    )


def synchronize_scene(scene, clock, nearest_event, effects):
    updates = {
        "game_time": clock["game_time"],
    }

    if nearest_event is not None:
        remaining = nearest_event["remaining_minutes"]

        if remaining <= calendar_engine.MAX_ELAPSED_MINUTES:
            updates["next_event"] = nearest_event["title"]
            updates["minutes_to_event"] = remaining
        else:
            updates["next_event"] = ""
            updates["minutes_to_event"] = -1

    elif any(
        item["type"] == "event_occurred"
        for item in effects
    ):
        updates["next_event"] = ""
        updates["minutes_to_event"] = -1

    return scene.model_copy(update=updates)


def build_world_state(
    story,
    snapshot,
    scene,
    clock,
    effects_result,
    nearest_event,
):
    state = get_snapshot_world_state(story, snapshot)

    state["next_event"] = scene.next_event
    state["minutes_to_event"] = scene.minutes_to_event

    state["timeline_version"] = GAME_TIMELINE_VERSION
    state["calendar_enabled"] = clock["calendar_enabled"]

    if clock["calendar"] is not None:
        current = clock["calendar"]["current"]

        state["calendar_current"] = {
            "iso": current["iso"],
            "weekday": current["weekday"],
            "period": current["period"],
            "season": current["season"],
        }
    else:
        state.pop("calendar_current", None)

    if nearest_event:
        state["nearest_scheduled_event"] = {
            "title": nearest_event["title"],
            "scheduled_game_minutes": (
                nearest_event["scheduled_game_minutes"]
            ),
            "remaining_minutes": (
                nearest_event["remaining_minutes"]
            ),
        }
    else:
        state.pop("nearest_scheduled_event", None)

    context = timeline_effects.build_effect_context(
        effects_result["effects"],
        limit=MAX_CONTEXT_CONSEQUENCES,
    )

    state["timeline_consequences"] = context["effects"]

    return state


def process_game_timeline(
    conn,
    story,
    scene,
    snapshot,
    regenerated=False,
):
    validate_story(story)
    validate_snapshot(story, snapshot)

    if type(regenerated) is not bool:
        raise invalid_timeline()

    expected_turns = (
        story["total_turns"] - 1
        if regenerated
        else story["total_turns"]
    )

    if snapshot.get("total_turns") != expected_turns:
        raise invalid_timeline()

    turn_number = (
        story["total_turns"]
        if regenerated
        else story["total_turns"] + 1
    )

    if turn_number < 1:
        raise invalid_timeline()

    timeline = calculate_scene_timeline(
        story,
        snapshot,
        scene,
    )

    clock = timeline["clock"]
    settings = timeline["settings"]

    if regenerated:
        undo_previous_timeline(
            conn,
            story,
            snapshot,
            turn_number,
        )

    current_story = dict(story)

    current_story["world_settings"] = settings
    current_story["world_state"] = get_snapshot_world_state(
        story,
        snapshot,
    )
    current_story["game_minutes"] = clock["game_minutes"]
    current_story["game_time"] = clock["game_time"]
    current_story["current_location"] = scene.location

    effects_result = timeline_effects.process_timeline_effects(
        conn=conn,
        story=current_story,
        previous_minutes=clock["previous_minutes"],
        game_minutes=clock["game_minutes"],
        turn_number=turn_number,
    )

    world_journal = world_changes.apply_world_changes(
        conn,
        current_story,
        scene,
        turn_number,
    )

    nearest_event = resolve_nearest_event(
        conn,
        story["id"],
        clock["game_minutes"],
        settings,
    )

    effects_result["nearest_event"] = nearest_event

    synchronized_scene = synchronize_scene(
        scene,
        clock,
        nearest_event,
        effects_result["effects"],
    )

    state = build_world_state(
        story,
        snapshot,
        synchronized_scene,
        clock,
        effects_result,
        nearest_event,
    )

    snapshot["world_undo"] = world_journal
    snapshot["timeline_undo"] = effects_result["undo"]

    return {
        "version": GAME_TIMELINE_VERSION,
        "turn_number": turn_number,
        "scene": synchronized_scene,
        "clock": clock,
        "transition": timeline["transition"],
        "world_settings": settings,
        "world_state": state,
        "effects": timeline_effects.public_timeline_effects(
            effects_result
        ),
        "nearest_event": nearest_event,
    }


def public_game_timeline(result):
    clock = result["clock"]

    return {
        "calendar_enabled": clock["calendar_enabled"],
        "game_time": clock["game_time"],
        "game_minutes": clock["game_minutes"],
        "elapsed_minutes": clock["elapsed_minutes"],
        "calendar": deepcopy(clock["calendar"]),
        "transition": deepcopy(result["transition"]),
        "effects": deepcopy(result["effects"]),
        "nearest_event": deepcopy(result["nearest_event"]),
    }


def get_game_timeline_info():
    return {
        "version": GAME_TIMELINE_VERSION,
        "calendar_integration": True,
        "automatic_events": True,
        "automatic_quest_expiration": True,
        "world_changes": True,
        "regeneration_rollback": True,
        "legacy_scene_support": True,
        "offline_time_progression": False,
    }
