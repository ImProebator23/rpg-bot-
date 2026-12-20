from flask import Blueprint

import config
import stories

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_boolean,
    require_string,
    require_uuid,
    validate_query_fields,
)

from api_story_data import (
    STORY_CREATE_FIELDS,
    check_new_achievements,
    get_story_bookmarks,
    get_story_details,
    get_story_history,
    get_story_listing,
    parse_history_page,
    parse_message_id,
    parse_story_folder,
    parse_story_page,
    parse_story_search,
    validate_story_creation,
)


STORIES_API_VERSION = 1


stories_api = Blueprint(
    "stories_api",
    __name__,
    url_prefix="/api/stories",
)


STORY_ROUTES = (
    ("GET", "/api/stories"),
    ("POST", "/api/stories"),
    ("GET", "/api/stories/<story_id>"),
    ("PATCH", "/api/stories/<story_id>/title"),
    ("PATCH", "/api/stories/<story_id>/favorite"),
    ("PATCH", "/api/stories/<story_id>/archive"),
    ("DELETE", "/api/stories/<story_id>"),
    ("POST", "/api/stories/<story_id>/restore"),
    ("DELETE", "/api/stories/<story_id>/permanent"),
    ("GET", "/api/stories/<story_id>/messages"),
    ("GET", "/api/stories/<story_id>/bookmarks"),
    (
        "PATCH",
        "/api/stories/<story_id>/messages/<message_id>/bookmark",
    ),
)


def require_stories_enabled():
    if not config.FEATURE_CLOUD_SAVES:
        raise APIError(
            "CLOUD_SAVES_DISABLED",
            "Облачные истории временно отключены.",
            403,
        )


def require_story_request(story_id):
    require_stories_enabled()

    return (
        current_user_id(),
        require_uuid(story_id),
    )


def read_boolean_setting():
    data = read_json_body(
        allowed_fields={"enabled"},
        required_fields={"enabled"},
        maximum_bytes=512,
    )

    return require_boolean(data["enabled"])


@stories_api.get("")
@protected()
def list_player_stories():
    require_stories_enabled()

    validate_query_fields({
        "folder",
        "limit",
        "offset",
        "search",
    })

    folder = parse_story_folder()
    search = parse_story_search()
    limit, offset = parse_story_page()

    result = get_story_listing(
        current_user_id(),
        folder,
        limit,
        offset,
        search,
    )

    return api_response(result)


@stories_api.post("")
@protected()
def create_player_story():
    require_stories_enabled()
    validate_query_fields()

    data = read_json_body(
        allowed_fields=STORY_CREATE_FIELDS,
    )

    settings = validate_story_creation(data)
    user_id = current_user_id()

    story = stories.create_story(
        user_id,
        **settings,
    )

    details = get_story_details(
        user_id,
        story["id"],
    )

    awards = check_new_achievements(user_id)

    return api_response({
        "created": True,
        "story": details,
        "achievements": awards,
    }, status=201)


@stories_api.get("/<story_id>")
@protected()
def get_player_story(story_id):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    result = get_story_details(
        user_id,
        identifier,
    )

    return api_response({
        "story": result,
    })


@stories_api.patch("/<story_id>/title")
@protected()
def rename_player_story(story_id):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    data = read_json_body(
        allowed_fields={"title"},
        required_fields={"title"},
        maximum_bytes=2048,
    )

    title = require_string(
        data["title"],
        maximum=config.MAX_STORY_TITLE_LENGTH,
    )

    stories.rename_story(
        user_id,
        identifier,
        title,
    )

    return api_response({
        "renamed": True,
        "story": get_story_details(
            user_id,
            identifier,
        ),
    })


@stories_api.patch("/<story_id>/favorite")
@protected()
def favorite_player_story(story_id):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    enabled = read_boolean_setting()

    stories.set_favorite(
        user_id,
        identifier,
        enabled,
    )

    return api_response({
        "updated": True,
        "story": get_story_details(
            user_id,
            identifier,
        ),
    })


@stories_api.patch("/<story_id>/archive")
@protected()
def archive_player_story(story_id):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    enabled = read_boolean_setting()

    stories.set_archived(
        user_id,
        identifier,
        enabled,
    )

    return api_response({
        "updated": True,
        "story": get_story_details(
            user_id,
            identifier,
        ),
    })


@stories_api.delete("/<story_id>")
@protected()
def delete_player_story(story_id):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    stories.delete_story(
        user_id,
        identifier,
    )

    return api_response({
        "deleted": True,
        "permanent": False,
        "story_id": str(identifier),
        "retention_days": config.TRASH_RETENTION_DAYS,
    })


@stories_api.post("/<story_id>/restore")
@protected()
def restore_player_story(story_id):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    read_json_body(
        allowed_fields=set(),
        maximum_bytes=256,
    )

    stories.restore_story(
        user_id,
        identifier,
    )

    return api_response({
        "restored": True,
        "story": get_story_details(
            user_id,
            identifier,
        ),
    })


@stories_api.delete("/<story_id>/permanent")
@protected()
def permanently_delete_player_story(story_id):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    data = read_json_body(
        allowed_fields={"confirmed"},
        required_fields={"confirmed"},
        maximum_bytes=512,
    )

    confirmed = require_boolean(
        data["confirmed"]
    )

    if not confirmed:
        raise APIError(
            "CONFIRMATION_REQUIRED",
            "Подтвердите окончательное удаление истории.",
            400,
        )

    stories.permanently_delete_story(
        user_id,
        identifier,
        confirmed=True,
    )

    return api_response({
        "deleted": True,
        "permanent": True,
        "story_id": str(identifier),
    })


@stories_api.get("/<story_id>/messages")
@protected()
def get_player_history(story_id):
    validate_query_fields({
        "limit",
        "before_id",
    })

    user_id, identifier = require_story_request(
        story_id
    )

    limit, before_id = parse_history_page()

    result = get_story_history(
        user_id,
        identifier,
        limit,
        before_id,
    )

    return api_response(result)


@stories_api.get("/<story_id>/bookmarks")
@protected()
def get_player_bookmarks(story_id):
    validate_query_fields({
        "limit",
        "before_id",
    })

    user_id, identifier = require_story_request(
        story_id
    )

    limit, before_id = parse_history_page()

    result = get_story_bookmarks(
        user_id,
        identifier,
        limit,
        before_id,
    )

    return api_response(result)


@stories_api.patch(
    "/<story_id>/messages/<message_id>/bookmark"
)
@protected()
def update_player_bookmark(
    story_id,
    message_id,
):
    validate_query_fields()

    user_id, identifier = require_story_request(
        story_id
    )

    numeric_id = parse_message_id(message_id)
    enabled = read_boolean_setting()

    stories.set_bookmark(
        user_id,
        identifier,
        numeric_id,
        enabled,
    )

    result = {
        "story_id": str(identifier),
        "message_id": str(numeric_id),
        "is_bookmarked": enabled,
    }

    if enabled:
        result["achievements"] = (
            check_new_achievements(user_id)
        )

    return api_response(result)


def register_story_routes(app):
    app.register_blueprint(stories_api)


def get_stories_api_info():
    return {
        "version": STORIES_API_VERSION,
        "route_count": len(STORY_ROUTES),
        "routes": [
            {
                "method": method,
                "path": path,
            }
            for method, path in STORY_ROUTES
        ],
        "creation": True,
        "listing": True,
        "search": True,
        "rename": True,
        "favorites": True,
        "archive": True,
        "trash": True,
        "restore": True,
        "permanent_delete": True,
        "delete_confirmation": True,
        "message_history": True,
        "history_pagination": True,
        "bookmarks": True,
        "owner_validation": True,
        "automatic_achievements": True,
        "client_owner_allowed": False,
    }
