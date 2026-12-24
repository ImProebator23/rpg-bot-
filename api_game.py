import logging

from flask import Blueprint

import config
import game
import gemini
import progress
import usage

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_uuid,
    validate_query_fields,
)

from api_game_data import (
    get_choice_action,
    get_game_state,
    get_request_status,
    public_turn_result,
    require_game_features,
    validate_choice_index,
    validate_player_action,
    validate_request_identifier,
    validate_revision,
)


GAME_API_VERSION = 1

logger = logging.getLogger(__name__)


game_api = Blueprint(
    "game_api",
    __name__,
    url_prefix="/api/stories",
)


GAME_ROUTES = (
    (
        "GET",
        "/api/stories/<story_id>/game",
    ),
    (
        "POST",
        "/api/stories/<story_id>/game/start",
    ),
    (
        "POST",
        "/api/stories/<story_id>/game/action",
    ),
    (
        "POST",
        "/api/stories/<story_id>/game/choice",
    ),
    (
        "POST",
        "/api/stories/<story_id>/game/regenerate",
    ),
    (
        "GET",
        "/api/stories/<story_id>/game/requests/<request_id>",
    ),
)


def require_game_request(story_id):
    require_game_features()
    validate_query_fields()

    return (
        current_user_id(),
        require_uuid(story_id),
    )


def read_game_body(fields):
    return read_json_body(
        allowed_fields=fields,
        required_fields=fields,
        maximum_bytes=config.MAX_REQUEST_SIZE,
    )


def read_turn_body(fields):
    """Как read_game_body, но допускает необязательную проверку D20."""

    return read_json_body(
        allowed_fields=fields | {"check"},
        required_fields=fields,
        maximum_bytes=config.MAX_REQUEST_SIZE,
    )


def run_turn(user_id, story_id, data, request_id, action, revision):
    stat = data.get("check")

    if stat is None:
        return execute_game_operation(
            game.continue_game,
            user_id,
            story_id,
            request_id,
            action,
            revision,
        )

    if not isinstance(stat, str):
        raise APIError("INVALID_STAT", "Неизвестная характеристика.", 400)

    check = progress.prepare_check(user_id, story_id, stat, revision)

    response = execute_game_operation(
        game.continue_game,
        user_id,
        story_id,
        request_id,
        action + check["text"],
        revision,
    )

    try:
        progress.apply_check(check, revision)
    except Exception as error:
        # Ход уже сохранён: ошибка листа персонажа не должна его скрыть.
        logger.error("Не удалось списать ресурсы: %s", type(error).__name__)

    return response


def execute_game_operation(operation, user_id, *args):
    try:
        result = operation(
            user_id,
            *args,
        )

    except gemini.AIError as error:
        status = getattr(error, "status", 503)

        if (
            type(status) is not int
            or not 400 <= status <= 599
        ):
            status = 503

        raise APIError(
            error.code,
            error.message,
            status,
        ) from None

    except usage.UsageError as error:
        status = getattr(error, "status", 429)

        if (
            type(status) is not int
            or not 400 <= status <= 599
        ):
            status = 429

        raise APIError(
            error.code,
            error.message,
            status,
        ) from None

    public = public_turn_result(
        result,
        user_id,
    )

    status = (
        202
        if public["status"] == "processing"
        else 200
    )

    return api_response(public, status=status)


@game_api.get("/<story_id>/game")
@protected()
def game_state(story_id):
    user_id, identifier = require_game_request(
        story_id
    )

    result = get_game_state(
        user_id,
        identifier,
    )

    return api_response(result)


@game_api.post("/<story_id>/game/start")
@protected()
def start_story_game(story_id):
    user_id, identifier = require_game_request(
        story_id
    )

    data = read_game_body({
        "request_id",
        "action",
    })

    request_id = validate_request_identifier(
        data["request_id"]
    )

    action = validate_player_action(
        user_id,
        data["action"],
    )

    return execute_game_operation(
        game.start_game,
        user_id,
        identifier,
        request_id,
        action,
    )


@game_api.post("/<story_id>/game/action")
@protected()
def continue_story_game(story_id):
    user_id, identifier = require_game_request(
        story_id
    )

    if not config.FEATURE_CUSTOM_ACTIONS:
        raise APIError(
            "CUSTOM_ACTIONS_DISABLED",
            "Свободные действия временно отключены.",
            403,
        )

    data = read_turn_body({
        "request_id",
        "action",
        "expected_revision",
    })

    request_id = validate_request_identifier(
        data["request_id"]
    )

    revision = validate_revision(
        data["expected_revision"]
    )

    action = validate_player_action(
        user_id,
        data["action"],
    )

    return run_turn(
        user_id,
        identifier,
        data,
        request_id,
        progress.strip_fake_check(action),
        revision,
    )


@game_api.post("/<story_id>/game/choice")
@protected()
def choose_story_action(story_id):
    user_id, identifier = require_game_request(
        story_id
    )

    data = read_turn_body({
        "request_id",
        "choice",
        "expected_revision",
    })

    request_id = validate_request_identifier(
        data["request_id"]
    )

    revision = validate_revision(
        data["expected_revision"]
    )

    choice_index = validate_choice_index(
        data["choice"]
    )

    action = get_choice_action(
        user_id,
        identifier,
        choice_index,
        revision,
    )

    action = validate_player_action(
        user_id,
        action,
    )

    return run_turn(
        user_id,
        identifier,
        data,
        request_id,
        action,
        revision,
    )


@game_api.post("/<story_id>/game/regenerate")
@protected()
def regenerate_story_scene(story_id):
    user_id, identifier = require_game_request(
        story_id
    )

    if not config.FEATURE_REGENERATION:
        raise APIError(
            "REGENERATION_DISABLED",
            "Регенерация временно отключена.",
            403,
        )

    data = read_game_body({
        "request_id",
        "expected_revision",
    })

    request_id = validate_request_identifier(
        data["request_id"]
    )

    revision = validate_revision(
        data["expected_revision"]
    )

    return execute_game_operation(
        game.regenerate_game,
        user_id,
        identifier,
        request_id,
        revision,
    )


@game_api.get(
    "/<story_id>/game/requests/<request_id>"
)
@protected()
def story_request_status(story_id, request_id):
    user_id, identifier = require_game_request(
        story_id
    )

    request_identifier = validate_request_identifier(
        request_id
    )

    result = get_request_status(
        user_id,
        identifier,
        request_identifier,
    )

    return api_response(result)


def register_game_routes(app):
    app.register_blueprint(game_api)


def get_game_api_info():
    return {
        "version": GAME_API_VERSION,
        "route_count": len(GAME_ROUTES),
        "routes": [
            {
                "method": method,
                "path": path,
            }
            for method, path in GAME_ROUTES
        ],
        "start_game": True,
        "continue_game": True,
        "custom_actions": True,
        "four_choices": True,
        "regeneration": True,
        "game_state": True,
        "request_status": True,
        "revision_control": True,
        "request_identifiers": True,
        "owner_validation": True,
        "achievement_integration": True,
        "timeline_integration": True,
        "client_scene_allowed": False,
        "client_world_changes_allowed": False,
        "client_ai_credentials_allowed": False,
    }
