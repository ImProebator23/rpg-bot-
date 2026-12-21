from flask import Blueprint, request

import config
import admin_management as management

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_boolean,
    require_integer,
    require_string,
    validate_query_fields,
)

from api_admin import (
    parse_admin_page,
    parse_admin_player_id,
)


ADMIN_MANAGEMENT_API_VERSION = 1

management_api = Blueprint(
    "admin_management_api",
    __name__,
    url_prefix="/api/admin",
)

MANAGEMENT_ROUTES = (
    ("GET", "/api/admin/management/options"),
    ("POST", "/api/admin/players/<target_user_id>/grant"),
    ("POST", "/api/admin/players/<target_user_id>/revoke"),
    ("POST", "/api/admin/players/<target_user_id>/block"),
    ("POST", "/api/admin/players/<target_user_id>/unblock"),
    ("GET", "/api/admin/invites"),
    ("POST", "/api/admin/invites"),
    ("GET", "/api/admin/invites/<invite_id>"),
    ("POST", "/api/admin/invites/<invite_id>/revoke"),
    ("GET", "/api/admin/invites/<invite_id>/activations"),
)


def parse_invite_id(value):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 19
        or not value.isascii()
        or not value.isdecimal()
    ):
        raise APIError(
            "INVALID_INVITE_ID",
            "Некорректный идентификатор приглашения.",
            400,
        )

    number = int(value)

    if number < 1 or number > 9_223_372_036_854_775_807:
        raise APIError(
            "INVALID_INVITE_ID",
            "Некорректный идентификатор приглашения.",
            400,
        )

    return number


def confirmed_body():
    body = read_json_body(
        allowed_fields={"confirmed"},
        required_fields={"confirmed"},
        maximum_bytes=1024,
    )

    return require_boolean(body["confirmed"])


def parse_invite_filter():
    status = request.args.get("status", "all")

    if status not in management.INVITE_FILTERS:
        raise APIError(
            "INVALID_INVITE_FILTER",
            "Неизвестный фильтр приглашений.",
            400,
        )

    return status


@management_api.get("/management/options")
@protected(admin_only=True)
def management_options_route():
    validate_query_fields()

    return api_response({
        **management.get_management_info(),
        "default_invite_uses": config.INVITE_DEFAULT_USES,
        "default_expiration_days": config.INVITE_EXPIRATION_DAYS,
        "block_presets_hours": [
            1,
            3,
            6,
            12,
            24,
            72,
            168,
            720,
        ],
    })


@management_api.post("/players/<target_user_id>/grant")
@protected(admin_only=True)
def grant_access_route(target_user_id):
    validate_query_fields()

    admin_id = current_user_id()
    player_id = parse_admin_player_id(target_user_id)

    result = management.grant_player_access(
        admin_id,
        player_id,
        confirmed=confirmed_body(),
    )

    return api_response(result)


@management_api.post("/players/<target_user_id>/revoke")
@protected(admin_only=True)
def revoke_access_route(target_user_id):
    validate_query_fields()

    admin_id = current_user_id()
    player_id = parse_admin_player_id(target_user_id)

    result = management.revoke_player_access(
        admin_id,
        player_id,
        confirmed=confirmed_body(),
    )

    return api_response(result)


@management_api.post("/players/<target_user_id>/block")
@protected(admin_only=True)
def block_player_route(target_user_id):
    validate_query_fields()

    admin_id = current_user_id()
    player_id = parse_admin_player_id(target_user_id)

    body = read_json_body(
        allowed_fields={
            "reason",
            "duration_hours",
            "confirmed",
        },
        required_fields={
            "reason",
            "confirmed",
        },
        maximum_bytes=4096,
    )

    reason = require_string(
        body["reason"],
        maximum=management.MAX_BLOCK_REASON,
        minimum=1,
    )

    duration_hours = None

    if "duration_hours" in body:
        duration_hours = require_integer(
            body["duration_hours"],
            minimum=1,
            maximum=management.MAX_BLOCK_HOURS,
        )

    confirmed = require_boolean(body["confirmed"])

    result = management.block_player(
        admin_id,
        player_id,
        reason=reason,
        duration_hours=duration_hours,
        confirmed=confirmed,
    )

    return api_response(result)


@management_api.post("/players/<target_user_id>/unblock")
@protected(admin_only=True)
def unblock_player_route(target_user_id):
    validate_query_fields()

    admin_id = current_user_id()
    player_id = parse_admin_player_id(target_user_id)

    result = management.unblock_player(
        admin_id,
        player_id,
        confirmed=confirmed_body(),
    )

    return api_response(result)


@management_api.get("/invites")
@protected(admin_only=True)
def list_invites_route():
    validate_query_fields((
        "limit",
        "offset",
        "status",
    ))

    admin_id = current_user_id()

    limit, offset = parse_admin_page()
    status = parse_invite_filter()

    result = management.list_admin_invites(
        admin_id,
        limit=limit,
        offset=offset,
        status=status,
    )

    return api_response(result)


@management_api.post("/invites")
@protected(admin_only=True)
def create_invite_route():
    validate_query_fields()

    admin_id = current_user_id()

    body = read_json_body(
        allowed_fields={
            "max_uses",
            "expiration_days",
            "confirmed",
        },
        required_fields={"confirmed"},
        maximum_bytes=2048,
    )

    max_uses = require_integer(
        body.get(
            "max_uses",
            config.INVITE_DEFAULT_USES,
        ),
        minimum=1,
        maximum=config.INVITE_MAX_USES,
    )

    expiration_days = require_integer(
        body.get(
            "expiration_days",
            config.INVITE_EXPIRATION_DAYS,
        ),
        minimum=1,
        maximum=management.MAX_INVITE_DAYS,
    )

    confirmed = require_boolean(
        body["confirmed"]
    )

    result = management.create_admin_invite(
        admin_id,
        max_uses=max_uses,
        expiration_days=expiration_days,
        confirmed=confirmed,
    )

    return api_response(
        result,
        status=201,
    )


@management_api.get("/invites/<invite_id>")
@protected(admin_only=True)
def invite_details_route(invite_id):
    validate_query_fields()

    admin_id = current_user_id()
    identifier = parse_invite_id(invite_id)

    result = management.get_admin_invite(
        admin_id,
        identifier,
    )

    return api_response(result)


@management_api.post("/invites/<invite_id>/revoke")
@protected(admin_only=True)
def revoke_invite_route(invite_id):
    validate_query_fields()

    admin_id = current_user_id()
    identifier = parse_invite_id(invite_id)

    result = management.revoke_admin_invite(
        admin_id,
        identifier,
        confirmed=confirmed_body(),
    )

    return api_response(result)


@management_api.get("/invites/<invite_id>/activations")
@protected(admin_only=True)
def invite_activations_route(invite_id):
    validate_query_fields((
        "limit",
        "offset",
    ))

    admin_id = current_user_id()
    identifier = parse_invite_id(invite_id)

    limit, offset = parse_admin_page()

    result = management.get_invite_activations(
        admin_id,
        identifier,
        limit=limit,
        offset=offset,
    )

    return api_response(result)


def register_admin_management_routes(app):
    if management_api.name not in app.blueprints:
        app.register_blueprint(management_api)

    return app


def get_admin_management_api_info():
    return {
        "version": ADMIN_MANAGEMENT_API_VERSION,
        "route_count": len(MANAGEMENT_ROUTES),
        "admin_only": True,
        "server_side_authorization": True,
        "confirmation_required": True,
        "player_management": True,
        "access_management": True,
        "blocking": True,
        "invite_management": True,
        "activation_history": True,
        "admin_self_protection": True,
        "private_messages_exposed": False,
        "invite_hashes_exposed": False,
        "management": management.get_management_info(),
    }
