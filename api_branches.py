from flask import Blueprint, request

import config
import story_branches

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_integer,
    require_string,
    require_uuid,
    validate_query_fields,
)

from api_story_data import check_new_achievements


BRANCH_API_VERSION = 1

branches_api = Blueprint(
    "branches_api",
    __name__,
    url_prefix="/api/stories",
)

BRANCH_ROUTES = (
    ("GET", "/api/stories/<story_id>/branches"),
    ("POST", "/api/stories/<story_id>/branches"),
    ("GET", "/api/stories/<story_id>/branches/preview"),
    ("GET", "/api/stories/<story_id>/branches/family"),
)

MAX_BRANCH_TITLE_LENGTH = 100


def require_branch_features():
    if not config.FEATURE_CLOUD_SAVES:
        raise APIError(
            "CLOUD_SAVES_DISABLED",
            "Облачные сохранения отключены.",
            403,
        )

    if not config.FEATURE_STORY_BRANCHES:
        raise APIError(
            "STORY_BRANCHES_DISABLED",
            "Альтернативные сюжетные линии отключены.",
            403,
        )


def branch_request(story_id):
    require_branch_features()

    return current_user_id(), require_uuid(story_id)


def branch_title(value):
    return require_string(
        value,
        maximum=MAX_BRANCH_TITLE_LENGTH,
        minimum=1,
    )


def branch_revision(value):
    return require_integer(
        value,
        minimum=0,
        maximum=9_223_372_036_854_775_807,
    )


def branch_savepoint(value):
    if not config.FEATURE_SAVEPOINTS:
        raise APIError(
            "SAVEPOINTS_DISABLED",
            "Создание ветки из сохранения отключено.",
            403,
        )

    return require_uuid(value)


def include_archived_value():
    value = request.args.get("include_archived")

    if value is None:
        return True

    if value == "true":
        return True

    if value == "false":
        return False

    raise APIError(
        "INVALID_BOOLEAN",
        "Допустимые значения: true или false.",
        400,
    )


@branches_api.get("/<story_id>/branches")
@protected()
def list_branches_route(story_id):
    validate_query_fields(("include_archived",))

    user_id, story_uuid = branch_request(story_id)

    include_archived = include_archived_value()

    result = story_branches.list_branches(
        user_id,
        story_uuid,
        include_archived=include_archived,
    )

    return api_response(result)


@branches_api.get("/<story_id>/branches/preview")
@protected()
def preview_branch_route(story_id):
    validate_query_fields(("savepoint_id",))

    user_id, story_uuid = branch_request(story_id)

    savepoint_uuid = None

    if "savepoint_id" in request.args:
        savepoint_uuid = branch_savepoint(
            request.args["savepoint_id"]
        )

    result = story_branches.preview_branch(
        user_id,
        story_uuid,
        savepoint_id=savepoint_uuid,
    )

    return api_response({
        **result,
        "independent_progress": True,
        "uses_story_slot": True,
        "copies_manual_savepoints": False,
        "uses_ai_generation": False,
    })


@branches_api.post("/<story_id>/branches")
@protected()
def create_branch_route(story_id):
    validate_query_fields()

    user_id, story_uuid = branch_request(story_id)

    body = read_json_body(
        allowed_fields={
            "title",
            "expected_revision",
            "savepoint_id",
        },
        required_fields={
            "title",
            "expected_revision",
        },
        maximum_bytes=4096,
    )

    title = branch_title(body["title"])

    revision = branch_revision(
        body["expected_revision"]
    )

    savepoint_uuid = None

    if "savepoint_id" in body:
        savepoint_uuid = branch_savepoint(
            body["savepoint_id"]
        )

    result = story_branches.create_branch(
        user_id,
        story_uuid,
        title,
        expected_revision=revision,
        savepoint_id=savepoint_uuid,
    )

    return api_response(
        {
            **result,
            "created": True,
            "independent_progress": True,
            "original_preserved": True,
            "reload_required": True,
            "achievements": check_new_achievements(user_id),
        },
        status=201,
    )


@branches_api.get("/<story_id>/branches/family")
@protected()
def branch_family_route(story_id):
    validate_query_fields()

    user_id, story_uuid = branch_request(story_id)

    result = story_branches.get_branch_family(
        user_id,
        story_uuid,
    )

    return api_response(result)


def register_branch_routes(app):
    if branches_api.name not in app.blueprints:
        app.register_blueprint(branches_api)

    return app


def get_branches_api_info():
    return {
        "version": BRANCH_API_VERSION,
        "route_count": len(BRANCH_ROUTES),
        "create_from_current_story": True,
        "create_from_savepoint": True,
        "preview_enabled": True,
        "branch_listing": True,
        "branch_family": True,
        "nested_branches": True,
        "independent_progress": True,
        "preserve_original": True,
        "owner_validation": True,
        "revision_validation": True,
        "story_slot_validation": True,
        "achievement_integration": True,
        "uses_ai_generation": False,
        "copy_private_undo_journals": False,
        "client_snapshots_allowed": False,
        "regenerate_inherited_turn": False,
        "maximum_title_length": MAX_BRANCH_TITLE_LENGTH,
    }
