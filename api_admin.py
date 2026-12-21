from flask import Blueprint, request

import admin_dashboard as dashboard

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    require_string,
    validate_query_fields,
)

from api_story_data import parse_query_integer


ADMIN_API_VERSION = 1

admin_api = Blueprint(
    "admin_api",
    __name__,
    url_prefix="/api/admin",
)

ADMIN_ROUTES = (
    ("GET", "/api/admin/dashboard"),
    ("GET", "/api/admin/players"),
    ("GET", "/api/admin/players/<target_user_id>"),
    ("GET", "/api/admin/activity"),
    ("GET", "/api/admin/logs"),
    ("GET", "/api/admin/server"),
)

MAX_TELEGRAM_ID = 9_223_372_036_854_775_807


def parse_admin_player_id(value):
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 19
        or not value.isascii()
        or not value.isdecimal()
    ):
        raise APIError(
            "INVALID_PLAYER_ID",
            "Некорректный Telegram ID.",
            400,
        )

    number = int(value)

    if number < 1 or number > MAX_TELEGRAM_ID:
        raise APIError(
            "INVALID_PLAYER_ID",
            "Некорректный Telegram ID.",
            400,
        )

    return number


def parse_admin_page():
    limit = parse_query_integer(
        "limit",
        default=30,
        minimum=1,
        maximum=dashboard.MAX_ADMIN_PAGE_SIZE,
    )

    offset = parse_query_integer(
        "offset",
        default=0,
        minimum=0,
        maximum=dashboard.MAX_ADMIN_OFFSET,
    )

    return limit, offset


def parse_player_search():
    value = request.args.get("search", "")

    if not value.strip():
        return ""

    return require_string(
        value,
        maximum=100,
        minimum=1,
    )


def parse_player_filter():
    value = request.args.get("status", "all")

    if value not in dashboard.USER_FILTERS:
        raise APIError(
            "INVALID_USER_FILTER",
            "Неизвестный фильтр игроков.",
            400,
        )

    return value


@admin_api.get("/dashboard")
@protected(admin_only=True)
def dashboard_route():
    validate_query_fields()

    admin_id = current_user_id()

    result = dashboard.get_dashboard(admin_id)

    return api_response(result)


@admin_api.get("/players")
@protected(admin_only=True)
def players_route():
    validate_query_fields((
        "limit",
        "offset",
        "status",
        "search",
    ))

    admin_id = current_user_id()

    limit, offset = parse_admin_page()
    status = parse_player_filter()
    search = parse_player_search()

    result = dashboard.list_admin_players(
        admin_id,
        limit=limit,
        offset=offset,
        status=status,
        search=search,
    )

    return api_response(result)


@admin_api.get("/players/<target_user_id>")
@protected(admin_only=True)
def player_details_route(target_user_id):
    validate_query_fields()

    admin_id = current_user_id()

    player_id = parse_admin_player_id(
        target_user_id
    )

    result = dashboard.get_admin_player(
        admin_id,
        player_id,
    )

    return api_response(result)


@admin_api.get("/activity")
@protected(admin_only=True)
def activity_route():
    validate_query_fields(("days",))

    admin_id = current_user_id()

    days = parse_query_integer(
        "days",
        default=7,
        minimum=1,
        maximum=dashboard.MAX_ACTIVITY_DAYS,
    )

    result = dashboard.get_activity_history(
        admin_id,
        days=days,
    )

    return api_response(result)


@admin_api.get("/logs")
@protected(admin_only=True)
def logs_route():
    validate_query_fields((
        "limit",
        "offset",
        "target_user_id",
    ))

    admin_id = current_user_id()

    limit, offset = parse_admin_page()

    target_user_id = None

    if "target_user_id" in request.args:
        target_user_id = parse_admin_player_id(
            request.args["target_user_id"]
        )

    result = dashboard.get_admin_logs(
        admin_id,
        limit=limit,
        offset=offset,
        target_user_id=target_user_id,
    )

    return api_response(result)


@admin_api.get("/server")
@protected(admin_only=True)
def server_route():
    validate_query_fields()

    admin_id = current_user_id()

    result = dashboard.get_server_overview(
        admin_id
    )

    return api_response(result)


def register_admin_routes(app):
    if admin_api.name not in app.blueprints:
        app.register_blueprint(admin_api)

    return app


def get_admin_api_info():
    return {
        "version": ADMIN_API_VERSION,
        "route_count": len(ADMIN_ROUTES),
        "admin_only": True,
        "signed_telegram_identity": True,
        "server_side_authorization": True,
        "dashboard": True,
        "players": True,
        "player_details": True,
        "activity": True,
        "logs": True,
        "server": True,
        "read_only": True,
        "private_messages_exposed": False,
        "credentials_exposed": False,
        "dashboard_info": dashboard.get_admin_dashboard_info(),
    }
