import json
import logging
import time

from psycopg.types.json import Jsonb

import config
import game_timeline
import gemini
import memory
import realm
import turns
import usage
import world_changes

from auth import (
    AuthError,
    get_user,
    get_user_limits,
    require_game_available,
)
from database import db
from prompts import build_game_prompt
from regeneration import prepare_regeneration, replace_last_scene
from snapshots import (
    build_scene_metadata,
    create_turn_snapshot,
    remove_previous_snapshot,
)
from stories import (
    StoryError,
    require_story,
    validate_text,
    validate_uuid,
)


logger = logging.getLogger(__name__)

GAME_ENGINE_VERSION = 2
TIMELINE_INTEGRATION_ENABLED = True


class GameError(StoryError):
    pass


def require_player(user_id: int) -> dict:
    if type(user_id) is not int or user_id <= 0:
        raise GameError(
            "INVALID_USER",
            "Некорректный пользователь.",
            401,
        )

    user = get_user(user_id)

    if not user:
        raise GameError(
            "USER_NOT_FOUND",
            "Пользователь не зарегистрирован.",
            404,
        )

    require_game_available(user)

    return user


def validate_action(user_id: int, action: str) -> str:
    limits = get_user_limits(user_id)

    return validate_text(
        action,
        limits["max_action_length"],
    )


def get_generation_settings(story: dict) -> dict:
    settings = story.get("world_settings") or {}

    return {
        "genre": story.get("genre", "custom"),
        "difficulty": story.get("difficulty", "normal"),
        "style": settings.get("style", "balanced"),
        "perspective": settings.get("perspective", "second"),
        "response_length": settings.get(
            "response_length",
            "medium",
        ),
    }


def calculate_context_budget(action: str, mode: str) -> int:
    empty_prompt = build_game_prompt(
        action=action,
        context={},
        mode=mode,
    )

    available = (
        config.AI_MAX_CONTEXT_CHARACTERS
        - len(empty_prompt)
        - 500
    )

    if available < 1000:
        raise GameError(
            "CONTEXT_LIMIT",
            "Недостаточно места для игрового контекста.",
            422,
        )

    return min(available, 16000)


def fit_previous_scene(
    action: str,
    context: dict,
    previous_scene: str,
) -> str:
    limit = config.AI_MAX_CONTEXT_CHARACTERS

    text = previous_scene[:6000]

    while text:
        prompt = build_game_prompt(
            action=action,
            context=context,
            mode="regenerate",
            previous_scene=text,
        )

        if len(prompt) <= limit:
            return text

        text = text[:-500]

    return ""


def calculate_timeline_size(timeline: dict) -> int:
    if not timeline.get("enabled"):
        return 0

    content = timeline.get("context", {})

    return len(
        json.dumps(
            content,
            ensure_ascii=False,
            allow_nan=False,
        )
    ) + 100


def build_combined_context(
    user_id,
    story_id,
    action,
    mode,
    timeline,
):
    budget = calculate_context_budget(action, mode)

    timeline_size = calculate_timeline_size(timeline)

    memory_budget = max(
        1000,
        budget - timeline_size,
    )

    context = memory.get_game_context(
        story_id,
        user_id,
        budget=memory_budget,
    )

    combined = game_timeline.attach_timeline_context(
        context,
        timeline,
    )

    prompt = build_game_prompt(
        action=action,
        context=combined,
        mode=mode,
    )

    limit = config.AI_MAX_CONTEXT_CHARACTERS

    if len(prompt) <= limit:
        return combined

    timeline_context = combined.get("timeline")

    if isinstance(timeline_context, dict):
        for key in (
            "pending_events",
            "quest_deadlines",
            "recent_consequences",
        ):
            entries = timeline_context.get(key)

            if isinstance(entries, list):
                timeline_context[key] = entries[:3]

    prompt = build_game_prompt(
        action=action,
        context=combined,
        mode=mode,
    )

    if len(prompt) > limit:
        raise GameError(
            "CONTEXT_LIMIT",
            "Игровой контекст превышает допустимый размер.",
            422,
        )

    return combined


def prepare_generation(
    user_id: int,
    story_id,
    request_id,
    action: str,
    mode: str,
) -> dict:
    with db() as conn:
        story = turns.require_active_turn(
            conn,
            user_id,
            story_id,
            request_id,
        )

        if mode == "regenerate":
            preparation = prepare_regeneration(
                conn,
                story,
            )

            if preparation["action"] != action:
                raise GameError(
                    "ACTION_MISMATCH",
                    "Действие не соответствует последнему ходу.",
                    409,
                )

            preparation["story"] = story

            preparation["previous_scene"] = fit_previous_scene(
                action,
                preparation["context"],
                preparation["previous_scene"],
            )

            return preparation

        timeline = game_timeline.build_generation_timeline(
            conn=conn,
            story=story,
            action=action,
            first_turn=(
                mode == "start"
                and story["total_turns"] == 0
            ),
        )

    context = build_combined_context(
        user_id=user_id,
        story_id=story_id,
        action=action,
        mode=mode,
        timeline=timeline,
    )

    snapshot = create_turn_snapshot(
        story,
        context,
    )

    game_timeline.prepare_timeline_snapshot(
        story,
        snapshot,
        timeline,
    )

    return {
        "story": story,
        "action": action,
        "context": context,
        "snapshot": snapshot,
        "previous_scene": "",
        "regeneration_count": 0,
    }


def insert_new_messages(
    conn,
    story: dict,
    action: str,
    scene,
    snapshot: dict,
    revision: int,
) -> dict:
    turn_number = story["total_turns"] + 1

    remove_previous_snapshot(
        conn,
        story["id"],
        story["total_turns"],
    )

    user_message = conn.execute(
        "INSERT INTO rpg_messages "
        "(story_id, turn_number, role, content) "
        "VALUES (%s, %s, 'user', %s) "
        "RETURNING id, created_at",
        (
            story["id"],
            turn_number,
            action,
        ),
    ).fetchone()

    assistant_message = conn.execute(
        "INSERT INTO rpg_messages "
        "(story_id, turn_number, role, content, "
        "choices, scene_data, metadata) "
        "VALUES (%s, %s, 'assistant', %s, %s, %s, %s) "
        "RETURNING id, created_at, is_bookmarked",
        (
            story["id"],
            turn_number,
            scene.narrative,
            Jsonb(scene.choices),
            Jsonb(scene.storage_data()),
            build_scene_metadata(snapshot, revision),
        ),
    ).fetchone()

    return {
        "user": user_message,
        "assistant": assistant_message,
    }


def update_story_state(
    conn,
    story: dict,
    scene,
    snapshot: dict,
    turn_number: int,
    revision: int,
    timeline_result=None,
) -> dict:
    if timeline_result is not None:
        game_minutes = timeline_result["clock"]["game_minutes"]

        world_state = dict(
            timeline_result["world_state"]
        )

        world_settings = dict(
            timeline_result["world_settings"]
        )

    else:
        game_minutes = (
            snapshot["game_minutes"]
            + scene.elapsed_minutes
        )

        world_state = dict(
            story.get("world_state") or {}
        )

        world_settings = dict(
            story.get("world_settings") or {}
        )

    world_state["next_event"] = (
        scene.next_event or None
    )

    world_state["minutes_to_event"] = (
        scene.minutes_to_event
        if scene.minutes_to_event >= 0
        else None
    )

    row = conn.execute(
        "UPDATE rpg_stories SET "
        "current_location = %s, "
        "game_time = %s, "
        "game_minutes = %s, "
        "total_turns = %s, "
        "revision = %s, "
        "world_state = %s, "
        "world_settings = %s, "
        "updated_at = NOW() "
        "WHERE id = %s "
        "AND revision = %s "
        "AND deleted_at IS NULL "
        "RETURNING id, title, revision, "
        "total_turns, current_location, "
        "game_time, game_minutes, updated_at",
        (
            scene.location,
            scene.game_time,
            game_minutes,
            turn_number,
            revision,
            Jsonb(world_state),
            Jsonb(world_settings),
            story["id"],
            story["revision"],
        ),
    ).fetchone()

    if not row:
        raise GameError(
            "STATE_CONFLICT",
            "Состояние истории изменилось.",
            409,
        )

    return row


def save_generated_scene(
    user_id: int,
    story_id,
    request_id,
    mode: str,
    preparation: dict,
    result,
) -> dict:
    snapshot = preparation["snapshot"]

    with db() as conn:
        story = turns.require_active_turn(
            conn,
            user_id,
            story_id,
            request_id,
        )

        revision = story["revision"] + 1
        regenerated = mode == "regenerate"

        timeline_result = game_timeline.process_game_timeline(
            conn=conn,
            story=story,
            scene=result.scene,
            snapshot=snapshot,
            regenerated=regenerated,
        )

        scene = timeline_result["scene"]
        turn_number = timeline_result["turn_number"]

        if regenerated:
            assistant = replace_last_scene(
                conn,
                story,
                scene,
                preparation,
                revision,
            )

            messages = {
                "user": None,
                "assistant": assistant,
            }

        else:
            messages = insert_new_messages(
                conn,
                story,
                preparation["action"],
                scene,
                snapshot,
                revision,
            )

            conn.execute(
                "UPDATE rpg_users SET "
                "total_turns = total_turns + 1, "
                "updated_at = NOW() "
                "WHERE telegram_id = %s",
                (user_id,),
            )

        updated_story = update_story_state(
            conn,
            story,
            scene,
            snapshot,
            turn_number,
            revision,
            timeline_result=timeline_result,
        )

        if config.MEMORY_ENABLED:
            memory.save_scene_memories(
                conn,
                story["id"],
                turn_number,
                scene.important_facts,
            )

            memory.update_memory_summary(
                conn,
                story["id"],
                snapshot["memory_summary"],
                scene.scene_summary,
                turn_number,
            )

        turns.complete_turn(
            conn,
            user_id,
            story_id,
            request_id,
            revision,
        )

        public_timeline = game_timeline.public_game_timeline(
            timeline_result
        )

        response = {
            "request_id": str(request_id),
            "story_id": str(story_id),
            "status": "completed",
            "mode": mode,
            "revision": revision,
            "turn_number": turn_number,
            "regenerated": regenerated,
            "generation_attempts": result.attempts,
            "scene": scene.public_data(),
            "timeline": public_timeline,
            "message_id": messages["assistant"]["id"],
            "user_message_id": (
                messages["user"]["id"]
                if messages["user"]
                else None
            ),
            "created_at": (
                messages["assistant"]["created_at"].isoformat()
            ),
            "game_minutes": updated_story["game_minutes"],
            "updated_at": (
                updated_story["updated_at"].isoformat()
            ),
        }

    return response


def finish_usage_safely(
    usage_id,
    result=None,
    error_code=None,
    duration_ms=0,
) -> None:
    if usage_id is None:
        return

    try:
        if result is not None:
            usage.finish_generation(
                usage_id,
                True,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                duration_ms=result.duration_ms,
            )

        else:
            usage.finish_generation(
                usage_id,
                False,
                duration_ms=duration_ms,
                error_code=error_code or "GENERATION_FAILED",
            )

    except Exception as exc:
        logger.error(
            "Usage finalization error: %s",
            type(exc).__name__,
        )


def mark_failed_safely(
    user_id: int,
    story_id,
    request_id,
    error_code: str,
) -> None:
    try:
        turns.fail_turn(
            user_id,
            story_id,
            request_id,
            error_code,
        )

    except Exception as exc:
        logger.error(
            "Turn finalization error: %s",
            type(exc).__name__,
        )


def with_realm(preparation, story_id, mode):
    """Добавляет сводку государства, если она помещается в запрос."""

    context = preparation["context"]
    text = realm.summary(story_id)

    if not text:
        return context

    extended = {**context, "realm": text}
    size = len(build_game_prompt(
        action=preparation["action"],
        context=extended,
        mode=mode,
        previous_scene=preparation["previous_scene"],
    ))

    return extended if size <= config.AI_MAX_CONTEXT_CHARACTERS else context


def play_turn(
    user_id: int,
    story_id,
    request_id,
    action: str,
    expected_revision: int,
    mode: str = "continue",
) -> dict:
    require_player(user_id)

    story_id = validate_uuid(story_id)
    request_id = validate_uuid(request_id)

    action = validate_action(user_id, action)

    reservation = turns.reserve_turn(
        user_id=user_id,
        story_id=story_id,
        request_id=request_id,
        action=action,
        expected_revision=expected_revision,
        mode=mode,
    )

    if not reservation["created"]:
        return {
            "request_id": str(request_id),
            "story_id": str(story_id),
            "status": reservation["status"],
            "revision": reservation["result_revision"],
            "error_code": reservation["error_code"],
            "duplicate": True,
        }

    started = time.monotonic()

    usage_id = None
    result = None

    try:
        preparation = prepare_generation(
            user_id,
            story_id,
            request_id,
            action,
            mode,
        )

        settings = get_generation_settings(
            preparation["story"]
        )

        model = gemini.get_model_name()

        usage_id = usage.reserve_generation(
            user_id=user_id,
            model=model,
            request_type=(
                "regenerate"
                if mode == "regenerate"
                else "text"
            ),
        )

        result = gemini.generate_scene(
            action=preparation["action"],
            context=with_realm(preparation, story_id, mode),
            mode=mode,
            previous_scene=preparation["previous_scene"],
            **settings,
        )

        require_player(user_id)

        response = save_generated_scene(
            user_id,
            story_id,
            request_id,
            mode,
            preparation,
            result,
        )

    except Exception as exc:
        error_code = getattr(
            exc,
            "code",
            "GAME_INTERNAL_ERROR",
        )

        mark_failed_safely(
            user_id,
            story_id,
            request_id,
            error_code,
        )

        finish_usage_safely(
            usage_id,
            result=result,
            error_code=error_code,
            duration_ms=int(
                (time.monotonic() - started) * 1000
            ),
        )

        if isinstance(
            exc,
            (
                StoryError,
                gemini.AIError,
                usage.UsageError,
                AuthError,
            ),
        ):
            raise

        logger.error(
            "Game processing error: %s",
            type(exc).__name__,
        )

        raise GameError(
            "GAME_INTERNAL_ERROR",
            "Не удалось завершить ход. Обновите историю.",
            500,
        ) from exc

    finish_usage_safely(
        usage_id,
        result=result,
    )

    return response


def start_game(
    user_id: int,
    story_id,
    request_id,
    action: str,
) -> dict:
    return play_turn(
        user_id=user_id,
        story_id=story_id,
        request_id=request_id,
        action=action,
        expected_revision=0,
        mode="start",
    )


def continue_game(
    user_id: int,
    story_id,
    request_id,
    action: str,
    expected_revision: int,
) -> dict:
    return play_turn(
        user_id=user_id,
        story_id=story_id,
        request_id=request_id,
        action=action,
        expected_revision=expected_revision,
        mode="continue",
    )


def regenerate_game(
    user_id: int,
    story_id,
    request_id,
    expected_revision: int,
) -> dict:
    require_player(user_id)

    with db() as conn:
        story = require_story(
            conn,
            user_id,
            story_id,
        )

        row = conn.execute(
            "SELECT content FROM rpg_messages "
            "WHERE story_id = %s "
            "AND turn_number = %s "
            "AND role = 'user'",
            (
                story["id"],
                story["total_turns"],
            ),
        ).fetchone()

    if not row:
        raise GameError(
            "NO_PLAYER_ACTION",
            "Нет действия для перегенерации.",
            409,
        )

    return play_turn(
        user_id=user_id,
        story_id=story_id,
        request_id=request_id,
        action=row["content"],
        expected_revision=expected_revision,
        mode="regenerate",
    )


def get_game_engine_info():
    return {
        "version": GAME_ENGINE_VERSION,
        "timeline_integration": TIMELINE_INTEGRATION_ENABLED,
        "calendar": True,
        "automatic_events": True,
        "quest_expiration": True,
        "regeneration": True,
        "world_operations": len(
            world_changes.get_supported_operations()
        ),
        "offline_time_progression": False,
    }
