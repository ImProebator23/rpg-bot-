from flask import Blueprint, request

import config
import api_world_data as world

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    require_uuid,
    validate_query_fields,
)

from api_story_data import parse_query_integer


WORLD_API_VERSION = 1

world_api = Blueprint(
    "world_api",
    __name__,
    url_prefix="/api/stories",
)

WORLD_ROUTES = (
    ("GET", "/api/stories/<story_id>/world/characters"),
    ("GET", "/api/stories/<story_id>/world/characters/<character_id>"),
    ("GET", "/api/stories/<story_id>/world/relationships"),
    ("GET", "/api/stories/<story_id>/world/inventory"),
    ("GET", "/api/stories/<story_id>/world/quests"),
    ("GET", "/api/stories/<story_id>/world/events"),
    ("GET", "/api/stories/<story_id>/world/memories"),
    ("GET", "/api/stories/<story_id>/world/calendar"),
)


def world_request(story_id):
    return current_user_id(), require_uuid(story_id)


def world_page():
    limit = parse_query_integer(
        "limit",
        default=config.DEFAULT_HISTORY_PAGE_SIZE,
        minimum=1,
        maximum=config.MAX_HISTORY_PAGE_SIZE,
    )

    offset = parse_query_integer(
        "offset",
        default=0,
        minimum=0,
        maximum=1_000_000,
    )

    return limit, offset


def world_boolean(name, default=False):
    value = request.args.get(name)

    if value is None:
        return default

    if value == "true":
        return True

    if value == "false":
        return False

    raise APIError(
        "INVALID_BOOLEAN",
        "Допустимые значения: true или false.",
        400,
    )


def world_status(default):
    value = request.args.get("status", default)

    if not isinstance(value, str) or len(value) > 30:
        raise APIError(
            "INVALID_STATUS",
            "Некорректный статус.",
            400,
        )

    return value


@world_api.get("/<story_id>/world/characters")
@protected()
def characters_route(story_id):
    validate_query_fields((
        "limit",
        "offset",
        "active_only",
    ))

    user_id, story_uuid = world_request(story_id)
    limit, offset = world_page()
    active_only = world_boolean("active_only")

    result = world.get_characters(
        user_id,
        story_uuid,
        limit,
        offset,
        active_only=active_only,
    )

    return api_response(result)


@world_api.get("/<story_id>/world/characters/<character_id>")
@protected()
def character_card_route(story_id, character_id):
    validate_query_fields()

    user_id, story_uuid = world_request(story_id)
    character_uuid = require_uuid(character_id)

    result = world.get_character_card(
        user_id,
        story_uuid,
        character_uuid,
    )

    return api_response(result)


@world_api.get("/<story_id>/world/relationships")
@protected()
def relationships_route(story_id):
    validate_query_fields(("limit", "offset"))

    user_id, story_uuid = world_request(story_id)
    limit, offset = world_page()

    result = world.get_relationships(
        user_id,
        story_uuid,
        limit,
        offset,
    )

    return api_response(result)


@world_api.get("/<story_id>/world/inventory")
@protected()
def inventory_route(story_id):
    validate_query_fields(("limit", "offset"))

    user_id, story_uuid = world_request(story_id)
    limit, offset = world_page()

    result = world.get_inventory(
        user_id,
        story_uuid,
        limit,
        offset,
    )

    return api_response(result)


@world_api.get("/<story_id>/world/quests")
@protected()
def quests_route(story_id):
    validate_query_fields((
        "limit",
        "offset",
        "status",
    ))

    user_id, story_uuid = world_request(story_id)
    limit, offset = world_page()
    status = world_status("all")

    result = world.get_quests(
        user_id,
        story_uuid,
        limit,
        offset,
        status=status,
    )

    return api_response(result)


@world_api.get("/<story_id>/world/events")
@protected()
def events_route(story_id):
    validate_query_fields((
        "limit",
        "offset",
        "status",
    ))

    user_id, story_uuid = world_request(story_id)
    limit, offset = world_page()
    status = world_status("pending")

    result = world.get_events(
        user_id,
        story_uuid,
        limit,
        offset,
        status=status,
    )

    return api_response(result)


@world_api.get("/<story_id>/world/memories")
@protected()
def memories_route(story_id):
    validate_query_fields((
        "limit",
        "offset",
        "pinned_only",
    ))

    user_id, story_uuid = world_request(story_id)
    limit, offset = world_page()
    pinned_only = world_boolean("pinned_only")

    result = world.get_memories(
        user_id,
        story_uuid,
        limit,
        offset,
        pinned_only=pinned_only,
    )

    return api_response(result)


@world_api.get("/<story_id>/world/calendar")
@protected()
def calendar_route(story_id):
    validate_query_fields()

    user_id, story_uuid = world_request(story_id)

    result = world.get_calendar(
        user_id,
        story_uuid,
    )

    return api_response(result)


def register_world_routes(app):
    if world_api.name not in app.blueprints:
        app.register_blueprint(world_api)

    return app


def get_world_api_info():
    return {
        "version": WORLD_API_VERSION,
        "route_count": len(WORLD_ROUTES),
        "characters": True,
        "character_cards": True,
        "relationships": True,
        "relationship_metrics": 6,
        "inventory": True,
        "quests": True,
        "events": True,
        "memories": True,
        "calendar": True,
        "pagination": True,
        "authentication_required": True,
        "ownership_required": True,
        "read_only": True,
        "client_world_changes_allowed": False,
        "data": world.get_world_data_info(),
    }
