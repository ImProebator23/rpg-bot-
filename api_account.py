from flask import Blueprint, request

import achievements
import auth
import config
import usage

from api_core import (
    APIError,
    api_response,
    current_user,
    current_user_id,
    protected,
    read_json_body,
    require_boolean,
    require_string,
    validate_query_fields,
)


ACCOUNT_API_VERSION = 2


account_api = Blueprint(
    "account_api",
    __name__,
    url_prefix="/api",
)


ACCOUNT_ROUTES = (
    "/api/session",
    "/api/profile",
    "/api/access/activate",
    "/api/account/notifications",
    "/api/account/limits",
    "/api/account/usage",
    "/api/account/statistics",
    "/api/achievements",
    "/api/achievements/check",
)


def public_profile(user):
    user_id = user["telegram_id"]

    return {
        "telegram_id": str(user_id),
        "username": user.get("username"),
        "first_name": user.get("first_name"),
        "last_name": user.get("last_name"),
        "language_code": user.get("language_code") or "ru",
        "is_admin": auth.is_admin(user_id),
        "access_granted": auth.has_access(user),
        "notifications_enabled": bool(
            user.get("notifications_enabled", False)
        ),
        "created_at": user.get("created_at"),
        "last_seen": user.get("last_seen"),
    }


def public_limits(user_id):
    limits = auth.get_user_limits(user_id)

    allowed = (
        "max_stories",
        "max_action_length",
        "daily_ai_limit",
        "max_savepoints",
        "max_inventory_items",
        "max_characters",
        "ai_requests_per_minute",
        "action_cooldown_seconds",
    )

    return {
        key: limits[key]
        for key in allowed
        if key in limits
    }


def public_usage(user_id):
    result = usage.get_usage_status(user_id)

    allowed = (
        "daily_limit",
        "used_today",
        "remaining_today",
        "available_generations",
        "requests_last_minute",
        "minute_limit",
        "cooldown_seconds",
        "successful",
        "failed",
        "processing",
        "reset_timezone",
    )

    return {
        key: result[key]
        for key in allowed
        if key in result
    }


def public_account_statistics(user):
    user_id = user["telegram_id"]

    statistics = auth.get_user_statistics(user_id)

    allowed = (
        "stories",
        "archived_stories",
        "favorite_stories",
        "deleted_stories",
        "ai_requests_today",
    )

    result = {
        key: statistics[key]
        for key in allowed
        if key in statistics
    }

    result["total_turns"] = int(user["total_turns"])
    result["total_stories"] = int(user["total_stories"])

    return result


def build_achievement_response(result):
    items = result["items"]
    newly_unlocked = result["new_achievements"]
    summary = result["statistics"]

    return {
        "items": items,
        "total": summary["total"],
        "filtered_total": result["total"],
        "summary": summary,
        "newly_unlocked": newly_unlocked,
        "new_count": len(newly_unlocked),
        "new_points": sum(
            item["points"]
            for item in newly_unlocked
        ),
    }


def build_achievement_check_response(result):
    return {
        "newly_unlocked": result["new_achievements"],
        "new_count": result["new_count"],
        "new_points": result["new_points"],
        "summary": result["statistics"],
    }


def build_player_statistics(user):
    user_id = user["telegram_id"]

    statistics = public_account_statistics(user)

    if not config.FEATURE_ACHIEVEMENTS:
        return {
            "statistics": statistics,
            "achievements": None,
            "recent_achievements": [],
            "newly_unlocked": [],
            "new_count": 0,
            "new_points": 0,
        }

    result = achievements.list_achievements(
        user_id,
        category="all",
        rarity="all",
        status="unlocked",
    )

    unlocked = result["items"]
    newly_unlocked = result["new_achievements"]

    recent = sorted(
        unlocked,
        key=lambda item: (
            item["unlocked_at"],
            item["code"],
        ),
        reverse=True,
    )[:5]

    return {
        "statistics": statistics,
        "achievements": result["statistics"],
        "recent_achievements": recent,
        "newly_unlocked": newly_unlocked,
        "new_count": len(newly_unlocked),
        "new_points": sum(
            item["points"]
            for item in newly_unlocked
        ),
    }


def session_configuration():
    return {
        "name": config.APP_NAME,
        "version": config.APP_VERSION,
        "language": config.APP_LANGUAGE,
        "registration_open": auth.registration_is_open(),
        "features": {
            "cloud_saves": config.FEATURE_CLOUD_SAVES,
            "inventory": config.FEATURE_INVENTORY,
            "characters": config.FEATURE_CHARACTERS,
            "relationships": config.FEATURE_RELATIONSHIPS,
            "quests": config.FEATURE_QUESTS,
            "game_time": config.FEATURE_GAME_TIME,
            "achievements": config.FEATURE_ACHIEVEMENTS,
            "savepoints": config.FEATURE_SAVEPOINTS,
            "story_branches": config.FEATURE_STORY_BRANCHES,
            "custom_actions": config.FEATURE_CUSTOM_ACTIONS,
            "regeneration": config.FEATURE_REGENERATION,
            "export": config.FEATURE_EXPORT,
            "import": config.FEATURE_IMPORT,
        },
    }


@account_api.get("/session")
@protected(require_access=False)
def get_session():
    validate_query_fields()

    user = current_user()
    user_id = current_user_id()

    access = auth.has_access(user)
    admin = auth.is_admin(user_id)
    maintenance = auth.maintenance_enabled()

    return api_response({
        "authenticated": True,
        "profile": public_profile(user),
        "access": {
            "granted": access,
            "invite_required": not access,
            "maintenance": maintenance,
            "can_play": access and (
                not maintenance or admin
            ),
        },
        "configuration": session_configuration(),
        "limits": (
            public_limits(user_id)
            if access
            else None
        ),
    })


@account_api.get("/profile")
@protected()
def get_profile():
    validate_query_fields()

    user = current_user()
    user_id = current_user_id()

    return api_response({
        "profile": public_profile(user),
        "limits": public_limits(user_id),
        "usage": public_usage(user_id),
    })


@account_api.post("/access/activate")
@protected(require_access=False)
def activate_invitation():
    validate_query_fields()

    data = read_json_body(
        allowed_fields={"code"},
        required_fields={"code"},
        maximum_bytes=1024,
    )

    code = require_string(
        data["code"],
        maximum=128,
    )

    user_id = current_user_id()

    auth.redeem_invite(
        user_id,
        code,
    )

    user = auth.get_user(user_id)

    if not user or not auth.has_access(user):
        raise APIError(
            "ACTIVATION_FAILED",
            "Не удалось активировать доступ.",
            409,
        )

    auth.require_not_blocked(user)

    maintenance = auth.maintenance_enabled()

    return api_response({
        "activated": True,
        "access_granted": True,
        "can_play": (
            not maintenance or auth.is_admin(user_id)
        ),
        "maintenance": maintenance,
        "profile": public_profile(user),
    })


@account_api.patch("/account/notifications")
@protected()
def update_notifications():
    validate_query_fields()

    data = read_json_body(
        allowed_fields={"enabled"},
        required_fields={"enabled"},
        maximum_bytes=512,
    )

    enabled = require_boolean(data["enabled"])
    user_id = current_user_id()

    auth.set_notifications(
        user_id,
        enabled,
    )

    user = auth.get_user(user_id)

    if user is None:
        raise APIError(
            "USER_NOT_FOUND",
            "Игрок не найден.",
            404,
        )

    auth.require_not_blocked(user)

    return api_response({
        "notifications_enabled": user[
            "notifications_enabled"
        ],
    })


@account_api.get("/account/limits")
@protected()
def get_limits():
    validate_query_fields()

    return api_response({
        "limits": public_limits(current_user_id()),
    })


@account_api.get("/account/usage")
@protected()
def get_usage():
    validate_query_fields()

    return api_response({
        "usage": public_usage(current_user_id()),
    })


@account_api.get("/account/statistics")
@protected()
def get_statistics():
    validate_query_fields()

    result = build_player_statistics(
        current_user(),
    )

    return api_response(result)


@account_api.get("/achievements")
@protected()
def get_achievement_list():
    validate_query_fields({
        "category",
        "rarity",
        "status",
    })

    category = request.args.get("category", "all")
    rarity = request.args.get("rarity", "all")
    status = request.args.get("status", "all")

    result = achievements.list_achievements(
        current_user_id(),
        category=category,
        rarity=rarity,
        status=status,
    )

    return api_response(
        build_achievement_response(result)
    )


@account_api.post("/achievements/check")
@protected()
def check_player_achievements():
    validate_query_fields()

    read_json_body(
        allowed_fields=set(),
        maximum_bytes=256,
    )

    result = achievements.check_achievements(
        current_user_id(),
    )

    return api_response(
        build_achievement_check_response(result)
    )


def register_account_routes(app):
    app.register_blueprint(account_api)


def get_account_api_info():
    return {
        "version": ACCOUNT_API_VERSION,
        "routes": list(ACCOUNT_ROUTES),
        "route_count": len(ACCOUNT_ROUTES),
        "session": True,
        "telegram_authorization": True,
        "invitation_activation": True,
        "profile": True,
        "notifications": True,
        "limits": True,
        "usage": True,
        "statistics": True,
        "achievements": True,
        "achievement_response_adapter": True,
        "client_identity_allowed": False,
    }
