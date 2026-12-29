"""API игры «Бункер»."""

from flask import Blueprint

import bunker
from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    validate_query_fields,
)
from api_progress import bot_username

bunker_api = Blueprint("bunker_api", __name__, url_prefix="/api/bunker")


def request_user():
    validate_query_fields()

    return current_user_id()


def body(*fields, required=None):
    return read_json_body(
        allowed_fields=set(fields),
        required_fields=set(fields if required is None else required),
    )


def answer(game):
    if game:
        name = bot_username()
        game["link"] = (
            f"https://t.me/{name}?start=bunker_{game['code']}" if name else None
        )

    return api_response({"game": game, "catalog": bunker.catalog()})


@bunker_api.get("")
@protected()
def current_route():
    return answer(bunker.current(request_user()))


@bunker_api.post("/create")
@protected()
def create_route():
    user_id = request_user()
    data = body("scenario", "mode", "size", "solo")

    if not all(isinstance(data[key], str) for key in ("scenario", "mode")):
        raise APIError("INVALID_FIELD", "Неверные настройки стола.", 400)

    return answer(bunker.create(
        user_id, data["scenario"], data["mode"], data["size"], data["solo"] is True
    ))


@bunker_api.post("/join")
@protected()
def join_route():
    user_id = request_user()
    code = bunker.parse_code(f"bunker_{body('code')['code']}")

    if not code:
        raise APIError("INVALID_CODE", "Некорректный код стола.", 400)

    return answer(bunker.enter(user_id, code))


@bunker_api.post("/act")
@protected()
def act_route():
    user_id = request_user()
    data = body("action", "value", required=("action",))

    return answer(bunker.act(user_id, data["action"], data.get("value")))


@bunker_api.post("/leave")
@protected()
def leave_route():
    user_id = request_user()
    read_json_body(allowed_fields=set(), required_fields=set())
    bunker.quit_game(user_id)

    return answer(None)


def register_bunker_routes(app):
    app.register_blueprint(bunker_api)
