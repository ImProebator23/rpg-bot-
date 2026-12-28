"""API государства в обычной игре."""

from flask import Blueprint

import realm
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

realm_api = Blueprint("realm_api", __name__, url_prefix="/api/realm")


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


def answer(user_id, story_id):
    return api_response(realm.view(user_id, story_id))


@realm_api.get("/<story_id>")
@protected()
def view_route(story_id):
    return answer(*request_ids(story_id))


@realm_api.post("/<story_id>/setup")
@protected()
def setup_route(story_id):
    user_id, story = request_ids(story_id)
    data = body(setting=str, year=int, era=int, country=str, name=str)
    realm.setup(
        user_id, story, data["setting"], data["year"], data["era"],
        data["country"], data["name"],
    )

    return answer(user_id, story)


def apply(story_id, kinds, operation):
    user_id, story = request_ids(story_id)
    data = body(**kinds)
    realm.change(
        user_id, story, lambda state, die: operation(state, die, data)
    )

    return answer(user_id, story)


@realm_api.get("/<story_id>/front")
@protected()
def front_route(story_id):
    return api_response(realm.front_screen(*request_ids(story_id)))


@realm_api.post("/<story_id>/front")
@protected()
def front_act_route(story_id):
    user_id, story = request_ids(story_id)
    data = body(action=str, value=dict)

    return api_response(
        realm.front_screen(user_id, story, data["action"], data["value"])
    )


@realm_api.post("/<story_id>/act")
@protected()
def act_route(story_id):
    return apply(
        story_id, {"action": str, "target": str, "kind": str},
        lambda state, die, d: realm.act(
            state, die, d["action"], d["target"], d["kind"]
        ),
    )


@realm_api.post("/<story_id>/org")
@protected()
def org_route(story_id):
    return apply(
        story_id, {"name": str, "bonus": str, "about": str, "pact": bool},
        lambda state, die, d: realm.found(
            state, die, d["name"], d["bonus"], d["about"], d["pact"]
        ),
    )


@realm_api.post("/<story_id>/bill")
@protected()
def bill_route(story_id):
    return apply(
        story_id, {"type": str, "title": str, "text": str},
        lambda state, die, d: realm.bill(
            state, die, d["type"], d["title"], d["text"]
        ),
    )


@realm_api.post("/<story_id>/repeal")
@protected()
def repeal_route(story_id):
    return apply(
        story_id, {"title": str},
        lambda state, die, d: realm.repeal(state, d["title"]),
    )


@realm_api.post("/<story_id>/amend")
@protected()
def amend_route(story_id):
    return apply(
        story_id, {"ref": str, "text": str, "via": str},
        lambda state, die, d: realm.amend(
            state, die, d["ref"], d["text"], d["via"]
        ),
    )


@realm_api.post("/<story_id>/orders")
@protected()
def orders_route(story_id):
    return apply(
        story_id, {"build": dict, "attack": str, "force": int},
        lambda state, die, d: realm.set_orders(
            state, d["build"], d["attack"], d["force"]
        ),
    )


@realm_api.post("/<story_id>/next")
@protected()
def next_route(story_id):
    return apply(story_id, {}, lambda state, die, d: realm.step(state, die))


def register_realm_routes(app):
    app.register_blueprint(realm_api)
