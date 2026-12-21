from flask import Blueprint

import config
import savepoints
import savepoint_restore

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_boolean,
    require_integer,
    require_string,
    require_uuid,
    validate_query_fields,
)

from api_story_data import check_new_achievements


SAVEPOINT_API_VERSION = 1

savepoints_api = Blueprint(
    "savepoints_api",
    __name__,
    url_prefix="/api/stories",
)

SAVEPOINT_ROUTES = (
    ("GET", "/api/stories/<story_id>/savepoints"),
    ("POST", "/api/stories/<story_id>/savepoints"),
    ("GET", "/api/stories/<story_id>/savepoints/<savepoint_id>"),
    ("PATCH", "/api/stories/<story_id>/savepoints/<savepoint_id>"),
    ("DELETE", "/api/stories/<story_id>/savepoints/<savepoint_id>"),
    ("GET", "/api/stories/<story_id>/savepoints/<savepoint_id>/preview"),
    ("POST", "/api/stories/<story_id>/savepoints/<savepoint_id>/restore"),
    ("GET", "/api/stories/<story_id>/recovery"),
    ("POST", "/api/stories/<story_id>/recovery/undo"),
)

MAX_TITLE_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 1000


def require_savepoint_features():
    if not config.FEATURE_CLOUD_SAVES:
        raise APIError(
            "CLOUD_SAVES_DISABLED",
            "Облачные сохранения отключены.",
            403,
        )

    if not config.FEATURE_SAVEPOINTS:
        raise APIError(
            "SAVEPOINTS_DISABLED",
            "Ручные сохранения отключены.",
            403,
        )


def savepoint_request(story_id):
    validate_query_fields()
    require_savepoint_features()

    return current_user_id(), require_uuid(story_id)


def savepoint_title(value):
    return require_string(
        value,
        maximum=MAX_TITLE_LENGTH,
        minimum=1,
    )


def savepoint_description(value):
    return require_string(
        value,
        maximum=MAX_DESCRIPTION_LENGTH,
        minimum=0,
    )


def expected_revision(value):
    return require_integer(
        value,
        minimum=0,
        maximum=9_223_372_036_854_775_807,
    )


def require_confirmation(value):
    confirmed = require_boolean(value)

    if confirmed is not True:
        raise APIError(
            "CONFIRMATION_REQUIRED",
            "Необходимо подтвердить действие.",
            400,
        )

    return True


@savepoints_api.get("/<story_id>/savepoints")
@protected()
def list_savepoints_route(story_id):
    user_id, story_uuid = savepoint_request(story_id)

    result = savepoints.list_savepoints(
        user_id,
        story_uuid,
    )

    return api_response(result)


@savepoints_api.post("/<story_id>/savepoints")
@protected()
def create_savepoint_route(story_id):
    user_id, story_uuid = savepoint_request(story_id)

    body = read_json_body(
        allowed_fields={
            "title",
            "description",
            "expected_revision",
        },
        required_fields={
            "title",
            "expected_revision",
        },
        maximum_bytes=8192,
    )

    title = savepoint_title(body["title"])

    description = savepoint_description(
        body.get("description", "")
    )

    revision = expected_revision(
        body["expected_revision"]
    )

    result = savepoints.create_savepoint(
        user_id,
        story_uuid,
        title,
        description=description,
        expected_revision=revision,
    )

    return api_response(
        {
            "created": True,
            "savepoint": result,
            "achievements": check_new_achievements(user_id),
        },
        status=201,
    )


@savepoints_api.get("/<story_id>/savepoints/<savepoint_id>")
@protected()
def get_savepoint_route(story_id, savepoint_id):
    user_id, story_uuid = savepoint_request(story_id)
    savepoint_uuid = require_uuid(savepoint_id)

    result = savepoints.get_savepoint(
        user_id,
        story_uuid,
        savepoint_uuid,
    )

    return api_response(result)


@savepoints_api.patch("/<story_id>/savepoints/<savepoint_id>")
@protected()
def rename_savepoint_route(story_id, savepoint_id):
    user_id, story_uuid = savepoint_request(story_id)
    savepoint_uuid = require_uuid(savepoint_id)

    body = read_json_body(
        allowed_fields={
            "title",
            "description",
        },
        required_fields={"title"},
        maximum_bytes=8192,
    )

    title = savepoint_title(body["title"])

    description = None

    if "description" in body:
        description = savepoint_description(
            body["description"]
        )

    result = savepoints.rename_savepoint(
        user_id,
        story_uuid,
        savepoint_uuid,
        title,
        description=description,
    )

    return api_response({
        "updated": True,
        "savepoint": result,
    })


@savepoints_api.delete("/<story_id>/savepoints/<savepoint_id>")
@protected()
def delete_savepoint_route(story_id, savepoint_id):
    user_id, story_uuid = savepoint_request(story_id)
    savepoint_uuid = require_uuid(savepoint_id)

    body = read_json_body(
        allowed_fields={"confirmed"},
        required_fields={"confirmed"},
        maximum_bytes=1024,
    )

    confirmed = require_confirmation(body["confirmed"])

    result = savepoints.delete_savepoint(
        user_id,
        story_uuid,
        savepoint_uuid,
        confirmed=confirmed,
    )

    return api_response(result)


@savepoints_api.get(
    "/<story_id>/savepoints/<savepoint_id>/preview"
)
@protected()
def preview_savepoint_route(story_id, savepoint_id):
    user_id, story_uuid = savepoint_request(story_id)
    savepoint_uuid = require_uuid(savepoint_id)

    result = savepoint_restore.preview_savepoint_restore(
        user_id,
        story_uuid,
        savepoint_uuid,
    )

    return api_response(result)


@savepoints_api.post(
    "/<story_id>/savepoints/<savepoint_id>/restore"
)
@protected()
def restore_savepoint_route(story_id, savepoint_id):
    user_id, story_uuid = savepoint_request(story_id)
    savepoint_uuid = require_uuid(savepoint_id)

    body = read_json_body(
        allowed_fields={
            "expected_revision",
            "confirmed",
        },
        required_fields={
            "expected_revision",
            "confirmed",
        },
        maximum_bytes=2048,
    )

    revision = expected_revision(
        body["expected_revision"]
    )

    confirmed = require_confirmation(body["confirmed"])

    result = savepoint_restore.restore_savepoint(
        user_id,
        story_uuid,
        savepoint_uuid,
        expected_revision=revision,
        confirmed=confirmed,
    )

    return api_response({
        **result,
        "reload_required": True,
        "achievements": check_new_achievements(user_id),
    })


@savepoints_api.get("/<story_id>/recovery")
@protected()
def recovery_status_route(story_id):
    user_id, story_uuid = savepoint_request(story_id)

    result = savepoint_restore.get_recovery_status(
        user_id,
        story_uuid,
    )

    return api_response(result)


@savepoints_api.post("/<story_id>/recovery/undo")
@protected()
def undo_restore_route(story_id):
    user_id, story_uuid = savepoint_request(story_id)

    body = read_json_body(
        allowed_fields={
            "recovery_id",
            "expected_revision",
            "confirmed",
        },
        required_fields={
            "recovery_id",
            "expected_revision",
            "confirmed",
        },
        maximum_bytes=2048,
    )

    recovery_uuid = require_uuid(body["recovery_id"])

    revision = expected_revision(
        body["expected_revision"]
    )

    confirmed = require_confirmation(body["confirmed"])

    result = savepoint_restore.undo_last_restore(
        user_id,
        story_uuid,
        recovery_uuid,
        expected_revision=revision,
        confirmed=confirmed,
    )

    return api_response({
        **result,
        "reload_required": True,
        "achievements": check_new_achievements(user_id),
    })


def register_savepoint_routes(app):
    if savepoints_api.name not in app.blueprints:
        app.register_blueprint(savepoints_api)

    return app


def get_savepoints_api_info():
    return {
        "version": SAVEPOINT_API_VERSION,
        "route_count": len(SAVEPOINT_ROUTES),
        "manual_savepoints": True,
        "savepoint_details": True,
        "savepoint_rename": True,
        "savepoint_delete": True,
        "restore_preview": True,
        "restore_enabled": True,
        "automatic_backup": True,
        "undo_last_restore": True,
        "confirmation_required": True,
        "revision_validation": True,
        "owner_validation": True,
        "achievement_integration": True,
        "client_snapshots_allowed": False,
        "private_snapshots_exposed": False,
        "maximum_title_length": MAX_TITLE_LENGTH,
        "maximum_description_length": MAX_DESCRIPTION_LENGTH,
    }
