"""API игры «Бункер»."""

from flask import Blueprint

import bunker
import bunker_live
import bunker_world
from api_core import (
    APIError,
    api_response,
    current_user_id,
    handle_api_exception,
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


def hero_of(data):
    return {"sex": data.get("sex"), "name": data.get("hero")}


@bunker_api.get("")
@protected()
def current_route():
    return answer(bunker.current(request_user()))


@bunker_api.post("/create")
@protected()
def create_route():
    user_id = request_user()
    data = body("scenario", "mode", "size", "solo", "view", "sex", "hero",
                required=("scenario", "mode", "size", "solo", "view"))

    if not all(isinstance(data[key], str) for key in ("scenario", "mode", "view")):
        raise APIError("INVALID_FIELD", "Неверные настройки стола.", 400)

    return answer(bunker.create(
        user_id, data["scenario"], data["mode"], data["size"], data["solo"] is True, data["view"],
        hero=hero_of(data)
    ))


@bunker_api.post("/join")
@protected()
def join_route():
    user_id = request_user()
    data = body("code", "sex", "hero", required=("code",))
    code = bunker.parse_code(f"bunker_{data['code']}")

    if not code:
        raise APIError("INVALID_CODE", "Некорректный код стола.", 400)

    return answer(bunker.enter(user_id, code, hero=hero_of(data)))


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


@bunker_api.post("/live/join")
@protected()
def live_join_route():
    user_id = request_user()
    read_json_body(allowed_fields=set(), required_fields=set())

    return api_response({"ticket": bunker.live_ticket(user_id), "map": bunker_world.MAP})


# Частые обращения идут по пропуску: без базы и общего лимита запросов.
@bunker_api.post("/live")
def live_route():
    try:
        validate_query_fields()
        data = read_json_body(
            allowed_fields={"ticket", "position", "voice", "signals"},
            required_fields={"ticket"},
        )
        signals = data.get("signals")

        return api_response(bunker_live.tick(
            data["ticket"], data.get("position"), data.get("voice"),
            signals if isinstance(signals, list) else (),
        ))
    except Exception as error:
        return handle_api_exception(error)


def register_bunker_routes(app):
    app.register_blueprint(bunker_api)
