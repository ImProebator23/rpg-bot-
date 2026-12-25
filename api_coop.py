"""API кооперативной игры."""

from flask import Blueprint

import coop
import game
import progress
import strategy
import telegram_bot
from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_uuid,
    validate_query_fields,
)
from api_game import execute_game_operation
from api_game_data import (
    require_game_features,
    validate_player_action,
    validate_revision,
)
from api_progress import bot_username

coop_api = Blueprint("coop_api", __name__, url_prefix="/api/coop")


def request_user():
    require_game_features()
    validate_query_fields()

    return current_user_id()


def body(*fields):
    return read_json_body(
        allowed_fields=set(fields), required_fields=set(fields)
    )


def view(user_id, story_id):
    data = coop.room_view(user_id, story_id)
    data["strategy"] = strategy.has_war(data["story_id"])
    data["war_title"] = strategy.title_for(data["story_id"])
    name = bot_username()
    data["link"] = (
        f"https://t.me/{name}?start=coop_{data['code']}" if name else None
    )

    return api_response(data)


@coop_api.get("")
@protected()
def rooms_route():
    return api_response({"items": coop.list_rooms(request_user())})


@coop_api.post("/open")
@protected()
def open_route():
    user_id = request_user()
    story_id = require_uuid(body("story_id")["story_id"])

    return view(user_id, coop.open_room(user_id, story_id))


@coop_api.post("/join")
@protected()
def join_route():
    user_id = request_user()
    code = coop.parse_code(f"coop_{body('code')['code']}")

    if not code:
        raise APIError("INVALID_CODE", "Некорректный код комнаты.", 400)

    return view(user_id, coop.join_room(user_id, code))


@coop_api.get("/<story_id>")
@protected()
def room_route(story_id):
    return view(request_user(), require_uuid(story_id))


def require_party_mode(story_id):
    # В стратегии общий ход раскрыл бы приказы через историю владельца.
    if strategy.has_war(story_id):
        raise APIError(
            "STRATEGY_MODE", "В этой комнате идёт стратегия стран.", 409
        )


def resolve(user_id, story_id, revision, forced):
    owner, story, request_id, action = coop.combined_turn(
        user_id, story_id, revision, forced=forced
    )
    execute_game_operation(
        game.continue_game, owner, story, request_id, action, revision
    )


@coop_api.post("/<story_id>/action")
@protected()
def action_route(story_id):
    user_id = request_user()
    identifier = require_uuid(story_id)
    require_party_mode(identifier)
    data = body("action", "revision")
    revision = validate_revision(data["revision"])
    action = progress.strip_fake_check(
        validate_player_action(user_id, data["action"])
    ).replace("\n", " ")

    if coop.submit_action(user_id, identifier, action, revision):
        resolve(user_id, identifier, revision, forced=False)

    return view(user_id, identifier)


@coop_api.post("/<story_id>/resolve")
@protected()
def resolve_route(story_id):
    user_id = request_user()
    identifier = require_uuid(story_id)
    require_party_mode(identifier)
    revision = validate_revision(body("revision")["revision"])
    resolve(user_id, identifier, revision, forced=True)

    return view(user_id, identifier)


@coop_api.post("/<story_id>/leave")
@protected()
def leave_route(story_id):
    user_id = request_user()
    read_json_body(allowed_fields=set(), required_fields=set())
    coop.leave_room(user_id, require_uuid(story_id))

    return api_response({"left": True})


def register_coop_routes(app):
    app.register_blueprint(coop_api)
