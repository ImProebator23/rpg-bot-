import config
import stories

from database import db

from api_core import (
    APIError,
    require_integer,
    require_string,
    require_uuid,
)

from api_story_data import check_new_achievements


GAME_DATA_VERSION = 1


PUBLIC_SCENE_FIELDS = (
    "content",
    "paragraphs",
    "choices",
    "location",
    "game_time",
    "elapsed_minutes",
    "elapsed_text",
    "next_event",
    "minutes_to_event",
    "countdown_text",
)


PUBLIC_TIMELINE_FIELDS = (
    "calendar_enabled",
    "game_time",
    "game_minutes",
    "elapsed_minutes",
    "calendar",
    "transition",
    "effects",
    "nearest_event",
)


PRIVATE_TIMELINE_FIELDS = frozenset({
    "undo",
    "world_undo",
    "timeline_undo",
    "before_turn",
    "metadata",
    "snapshot",
    "context",
    "memory_summary",
    "world_state",
    "player_state",
    "world_settings",
    "event_data",
    "important_facts",
    "scene_summary",
    "request_hash",
    "owner_id",
    "user_id",
    "telegram_id",
})


def require_game_features():
    if not config.FEATURE_CLOUD_SAVES:
        raise APIError(
            "CLOUD_SAVES_DISABLED",
            "Облачные истории временно отключены.",
            403,
        )


def validate_revision(value):
    return require_integer(
        value,
        minimum=0,
        maximum=9223372036854775807,
    )


def validate_request_identifier(value):
    return require_uuid(value)


def validate_player_action(user_id, value):
    from auth import get_user_limits

    limits = get_user_limits(user_id)

    return require_string(
        value,
        minimum=1,
        maximum=limits["max_action_length"],
    )


def validate_choice_index(value):
    return require_integer(
        value,
        minimum=1,
        maximum=4,
    )


def get_choice_action(
    user_id,
    story_id,
    choice_index,
    expected_revision,
):
    index = validate_choice_index(choice_index)

    with db() as conn:
        story = stories.require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        if story["revision"] != expected_revision:
            raise APIError(
                "STATE_CONFLICT",
                "История изменилась. Обновите чат.",
                409,
            )

        if story["is_archived"]:
            raise APIError(
                "STORY_ARCHIVED",
                "Сначала верните историю из архива.",
                409,
            )

        if story["total_turns"] < 1:
            raise APIError(
                "STORY_NOT_STARTED",
                "Сначала начните историю.",
                409,
            )

        row = conn.execute(
            """
            SELECT choices
            FROM rpg_messages
            WHERE story_id = %s
              AND turn_number = %s
              AND role = 'assistant'
            ORDER BY id DESC
            LIMIT 1
            """,
            (
                story_id,
                story["total_turns"],
            ),
        ).fetchone()

        if row is None:
            raise APIError(
                "SCENE_NOT_FOUND",
                "Последняя игровая сцена не найдена.",
                409,
            )

        choices = row["choices"]

        if (
            not isinstance(choices, list)
            or len(choices) != 4
            or not all(
                isinstance(item, str) and item.strip()
                for item in choices
            )
        ):
            raise APIError(
                "CHOICES_UNAVAILABLE",
                "Варианты действий недоступны.",
                409,
            )

        return choices[index - 1].strip()


def public_scene(scene):
    if not isinstance(scene, dict):
        raise APIError(
            "INVALID_GAME_SCENE",
            "Некорректная игровая сцена.",
            500,
        )

    result = {
        key: scene[key]
        for key in PUBLIC_SCENE_FIELDS
        if key in scene
    }

    paragraphs = result.get("paragraphs")
    choices = result.get("choices")

    if (
        not isinstance(paragraphs, list)
        or not 3 <= len(paragraphs) <= 5
        or not all(
            isinstance(item, str) and item.strip()
            for item in paragraphs
        )
    ):
        raise APIError(
            "INVALID_GAME_PARAGRAPHS",
            "Некорректный текст игровой сцены.",
            500,
        )

    if (
        not isinstance(choices, list)
        or len(choices) != 4
        or not all(
            isinstance(item, str) and item.strip()
            for item in choices
        )
    ):
        raise APIError(
            "INVALID_GAME_CHOICES",
            "Некорректные варианты действий.",
            500,
        )

    return result


def clean_timeline_value(value, depth=0):
    if depth > 16:
        raise APIError(
            "INVALID_TIMELINE_DATA",
            "Некорректные данные игрового времени.",
            500,
        )

    if isinstance(value, dict):
        return {
            key: clean_timeline_value(
                item,
                depth + 1,
            )
            for key, item in value.items()
            if key not in PRIVATE_TIMELINE_FIELDS
        }

    if isinstance(value, (list, tuple)):
        return [
            clean_timeline_value(item, depth + 1)
            for item in value
        ]

    return value


def public_timeline(timeline):
    if timeline is None:
        return None

    if not isinstance(timeline, dict):
        raise APIError(
            "INVALID_TIMELINE",
            "Некорректные данные игрового времени.",
            500,
        )

    result = {
        key: timeline[key]
        for key in PUBLIC_TIMELINE_FIELDS
        if key in timeline
    }

    return clean_timeline_value(result)


def public_turn_result(result, user_id):
    if not isinstance(result, dict):
        raise APIError(
            "INVALID_TURN_RESULT",
            "Не удалось получить результат хода.",
            500,
        )

    duplicate = bool(result.get("duplicate", False))

    response = {
        "request_id": str(result["request_id"]),
        "story_id": str(result["story_id"]),
        "status": result["status"],
        "revision": result.get("revision"),
        "duplicate": duplicate,
        "error_code": result.get("error_code"),
        "reload_required": duplicate,
    }

    if duplicate:
        return response

    if result["status"] != "completed":
        return response

    response.update({
        "mode": result.get("mode"),
        "turn_number": result.get("turn_number"),
        "regenerated": bool(
            result.get("regenerated", False)
        ),
        "generation_attempts": result.get(
            "generation_attempts"
        ),
        "scene": public_scene(result["scene"]),
        "timeline": public_timeline(
            result.get("timeline")
        ),
        "game_minutes": result.get("game_minutes"),
        "created_at": result.get("created_at"),
        "updated_at": result.get("updated_at"),
        "message_id": (
            str(result["message_id"])
            if result.get("message_id") is not None
            else None
        ),
        "user_message_id": (
            str(result["user_message_id"])
            if result.get("user_message_id") is not None
            else None
        ),
        "achievements": check_new_achievements(
            user_id
        ),
    })

    return response


def get_request_status(
    user_id,
    story_id,
    request_id,
):
    with db() as conn:
        story = stories.require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        conn.execute(
            """
            UPDATE rpg_turn_requests
            SET
                status = 'failed',
                error_code = 'TURN_EXPIRED',
                completed_at = NOW()
            WHERE id = %s
              AND story_id = %s
              AND user_id = %s
              AND status = 'processing'
              AND lease_until <= NOW()
            """,
            (
                request_id,
                story_id,
                user_id,
            ),
        )

        row = conn.execute(
            """
            SELECT
                id,
                story_id,
                expected_revision,
                status,
                result_revision,
                error_code,
                created_at,
                completed_at
            FROM rpg_turn_requests
            WHERE id = %s
              AND story_id = %s
              AND user_id = %s
            """,
            (
                request_id,
                story_id,
                user_id,
            ),
        ).fetchone()

        if row is None:
            raise APIError(
                "TURN_REQUEST_NOT_FOUND",
                "Игровой запрос не найден.",
                404,
            )

        return {
            "request_id": str(row["id"]),
            "story_id": str(row["story_id"]),
            "status": row["status"],
            "expected_revision": row["expected_revision"],
            "result_revision": row["result_revision"],
            "current_revision": story["revision"],
            "error_code": row["error_code"],
            "created_at": row["created_at"],
            "completed_at": row["completed_at"],
            "processing": row["status"] == "processing",
            "completed": row["status"] == "completed",
            "failed": row["status"] == "failed",
            "cancelled": row["status"] == "cancelled",
            "reload_required": (
                row["status"] == "completed"
            ),
        }


def get_game_state(user_id, story_id):
    with db() as conn:
        story = stories.require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        processing = conn.execute(
            """
            SELECT
                id,
                created_at
            FROM rpg_turn_requests
            WHERE story_id = %s
              AND user_id = %s
              AND status = 'processing'
              AND lease_until > NOW()
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (
                story_id,
                user_id,
            ),
        ).fetchone()

        last_scene = conn.execute(
            """
            SELECT
                id,
                turn_number,
                choices,
                created_at,
                (
                    metadata ? 'before_turn'
                ) AS has_snapshot
            FROM rpg_messages
            WHERE story_id = %s
              AND role = 'assistant'
              AND turn_number = %s
            ORDER BY id DESC
            LIMIT 1
            """,
            (
                story_id,
                story["total_turns"],
            ),
        ).fetchone()

        started = story["total_turns"] > 0
        busy = processing is not None
        archived = bool(story["is_archived"])

        available = not busy and not archived

        choices = []

        if last_scene:
            raw_choices = last_scene["choices"]

            if (
                isinstance(raw_choices, list)
                and len(raw_choices) == 4
                and all(
                    isinstance(item, str) and item.strip()
                    for item in raw_choices
                )
            ):
                choices = list(raw_choices)

        can_regenerate = bool(
            available
            and started
            and config.FEATURE_REGENERATION
            and last_scene
            and last_scene["has_snapshot"]
        )

        return {
            "story_id": str(story["id"]),
            "title": story["title"],
            "genre": story.get("genre"),
            "started": started,
            "archived": archived,
            "processing": busy,
            "revision": story["revision"],
            "turn_number": story["total_turns"],
            "location": story["current_location"],
            "game_time": story["game_time"],
            "game_minutes": story["game_minutes"],
            "updated_at": story["updated_at"],
            "can_start": available and not started,
            "can_continue": available and started,
            "can_choose": bool(
                available and started and choices
            ),
            "can_custom_action": bool(
                available
                and started
                and config.FEATURE_CUSTOM_ACTIONS
            ),
            "can_regenerate": can_regenerate,
            "choices": choices,
            "last_message_id": (
                str(last_scene["id"])
                if last_scene
                else None
            ),
            "active_request": (
                {
                    "request_id": str(processing["id"]),
                    "created_at": processing["created_at"],
                }
                if processing
                else None
            ),
        }


def get_game_data_info():
    return {
        "version": GAME_DATA_VERSION,
        "choice_count": 4,
        "minimum_paragraphs": 3,
        "maximum_paragraphs": 5,
        "owner_validation": True,
        "revision_validation": True,
        "server_choice_validation": True,
        "request_status": True,
        "game_state": True,
        "private_snapshots_excluded": True,
        "achievement_integration": True,
    }
