"""API стратегии стран."""

from flask import Blueprint

import strategy
from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_uuid,
    validate_query_fields,
)
from api_game_data import require_game_features
from war_data import COUNTRIES, SECTION_TITLES

war_api = Blueprint("war_api", __name__, url_prefix="/api/war")


def request_ids(story_id):
    require_game_features()
    validate_query_fields()

    return current_user_id(), require_uuid(story_id)


def body(**kinds):
    data = read_json_body(
        allowed_fields=set(kinds), required_fields=set(kinds)
    )

    for name, kind in kinds.items():
        if type(data[name]) is not kind:
            raise APIError("INVALID_FIELD", "Некорректное значение.", 400)

    return data


@war_api.get("/countries")
@protected()
def countries_route():
    validate_query_fields()

    return api_response({
        "countries": [
            {"code": code, **info} for code, info in COUNTRIES.items()
        ],
        "sections": SECTION_TITLES,
    })


@war_api.get("/<story_id>")
@protected()
def view_route(story_id):
    return api_response(strategy.view(*request_ids(story_id)))


@war_api.post("/<story_id>/country")
@protected()
def country_route(story_id):
    user_id, story = request_ids(story_id)
    data = body(country=str, name=str)
    strategy.choose_country(user_id, story, data["country"], data["name"])

    return api_response(strategy.view(user_id, story))


@war_api.post("/<story_id>/start")
@protected()
def start_route(story_id):
    user_id, story = request_ids(story_id)
    body()
    strategy.start(user_id, story)

    return api_response(strategy.view(user_id, story))


@war_api.post("/<story_id>/orders")
@protected()
def orders_route(story_id):
    user_id, story = request_ids(story_id)
    data = body(turn=int, orders=dict, statement=str, target=str)

    if strategy.submit_orders(
        user_id, story, data["turn"], data["orders"],
        data["statement"], data["target"],
    ):
        strategy.resolve(user_id, story, data["turn"])

    return api_response(strategy.view(user_id, story))


@war_api.post("/<story_id>/resolve")
@protected()
def resolve_route(story_id):
    user_id, story = request_ids(story_id)
    strategy.resolve(user_id, story, body(turn=int)["turn"], forced=True)

    return api_response(strategy.view(user_id, story))


@war_api.post("/<story_id>/message")
@protected()
def message_route(story_id):
    user_id, story = request_ids(story_id)
    data = body(country=str, text=str)
    strategy.send_dispatch(user_id, story, data["country"], data["text"])

    return api_response(strategy.view(user_id, story))


def register_war_routes(app):
    app.register_blueprint(war_api)
