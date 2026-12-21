from flask import Blueprint

import admin_operations as operations

from api_core import (
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_boolean,
    require_string,
    require_uuid,
    validate_query_fields,
)


ADMIN_OPERATIONS_API_VERSION = 1

operations_api = Blueprint(
    "admin_operations_api",
    __name__,
    url_prefix="/api/admin",
)

OPERATIONS_ROUTES = (
    ("GET", "/api/admin/controls"),
    ("POST", "/api/admin/controls/maintenance"),
    ("POST", "/api/admin/controls/registration"),
    ("GET", "/api/admin/broadcast/audience"),
    ("POST", "/api/admin/broadcast/preview"),
    ("GET", "/api/admin/broadcast/status"),
    ("POST", "/api/admin/broadcast/<broadcast_id>/confirm"),
    ("POST", "/api/admin/broadcast/<broadcast_id>/step"),
    ("POST", "/api/admin/broadcast/<broadcast_id>/cancel"),
)


def control_body():
    body = read_json_body(
        allowed_fields={
            "enabled",
            "confirmed",
        },
        required_fields={
            "enabled",
            "confirmed",
        },
        maximum_bytes=1024,
    )

    return (
        require_boolean(body["enabled"]),
        require_boolean(body["confirmed"]),
    )


def confirmation_body():
    body = read_json_body(
        allowed_fields={"confirmed"},
        required_fields={"confirmed"},
        maximum_bytes=1024,
    )

    return require_boolean(body["confirmed"])


@operations_api.get("/controls")
@protected(admin_only=True)
def controls_route():
    validate_query_fields()

    admin_id = current_user_id()

    result = operations.get_server_controls(
        admin_id
    )

    return api_response({
        **result,
        "options": operations.get_operations_info(),
    })


@operations_api.post("/controls/maintenance")
@protected(admin_only=True)
def maintenance_route():
    validate_query_fields()

    admin_id = current_user_id()
    enabled, confirmed = control_body()

    result = operations.change_maintenance(
        admin_id,
        enabled,
        confirmed=confirmed,
    )

    return api_response(result)


@operations_api.post("/controls/registration")
@protected(admin_only=True)
def registration_route():
    validate_query_fields()

    admin_id = current_user_id()
    enabled, confirmed = control_body()

    result = operations.change_registration(
        admin_id,
        enabled,
        confirmed=confirmed,
    )

    return api_response(result)


@operations_api.get("/broadcast/audience")
@protected(admin_only=True)
def broadcast_audience_route():
    validate_query_fields()

    admin_id = current_user_id()

    result = operations.get_broadcast_audience(
        admin_id
    )

    return api_response(result)


@operations_api.post("/broadcast/preview")
@protected(admin_only=True)
def broadcast_preview_route():
    validate_query_fields()

    admin_id = current_user_id()

    body = read_json_body(
        allowed_fields={"text"},
        required_fields={"text"},
        maximum_bytes=16384,
    )

    text = require_string(
        body["text"],
        maximum=operations.MAX_BROADCAST_LENGTH,
        minimum=1,
    )

    result = operations.preview_broadcast(
        admin_id,
        text,
    )

    return api_response(
        result,
        status=201,
    )


@operations_api.get("/broadcast/status")
@protected(admin_only=True)
def broadcast_status_route():
    validate_query_fields()

    admin_id = current_user_id()

    result = operations.get_broadcast_status(
        admin_id
    )

    return api_response(result)


@operations_api.post("/broadcast/<broadcast_id>/confirm")
@protected(admin_only=True)
def confirm_broadcast_route(broadcast_id):
    validate_query_fields()

    admin_id = current_user_id()
    identifier = require_uuid(broadcast_id)
    confirmed = confirmation_body()

    result = operations.confirm_broadcast(
        admin_id,
        identifier,
        confirmed=confirmed,
    )

    return api_response(result)


@operations_api.post("/broadcast/<broadcast_id>/step")
@protected(admin_only=True)
def broadcast_step_route(broadcast_id):
    validate_query_fields()

    admin_id = current_user_id()
    identifier = require_uuid(broadcast_id)

    read_json_body(
        allowed_fields=set(),
        maximum_bytes=1024,
    )

    result = operations.process_broadcast_step(
        admin_id,
        identifier,
    )

    return api_response(result)


@operations_api.post("/broadcast/<broadcast_id>/cancel")
@protected(admin_only=True)
def cancel_broadcast_route(broadcast_id):
    validate_query_fields()

    admin_id = current_user_id()
    identifier = require_uuid(broadcast_id)
    confirmed = confirmation_body()

    result = operations.cancel_broadcast(
        admin_id,
        identifier,
        confirmed=confirmed,
    )

    return api_response(result)


def register_admin_operations_routes(app):
    if operations_api.name not in app.blueprints:
        app.register_blueprint(operations_api)

    return app


def get_admin_operations_api_info():
    return {
        "version": ADMIN_OPERATIONS_API_VERSION,
        "route_count": len(OPERATIONS_ROUTES),
        "admin_only": True,
        "server_side_authorization": True,
        "maintenance_control": True,
        "registration_control": True,
        "broadcast_audience": True,
        "broadcast_preview": True,
        "broadcast_confirmation": True,
        "broadcast_progress": True,
        "broadcast_cancellation": True,
        "opt_in_only": True,
        "private_recipients_exposed": False,
        "credentials_exposed": False,
        "operations": operations.get_operations_info(),
    }
