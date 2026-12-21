from bot import create_app

from api_core import get_api_core_info

from api_account import (
    register_account_routes,
    get_account_api_info,
)

from api_stories import (
    register_story_routes,
    get_stories_api_info,
)

from api_game import (
    register_game_routes,
    get_game_api_info,
)

from api_world import (
    register_world_routes,
    get_world_api_info,
)

from api_savepoints import (
    register_savepoint_routes,
    get_savepoints_api_info,
)

from api_branches import (
    register_branch_routes,
    get_branches_api_info,
)

from api_settings import (
    register_settings_routes,
    get_settings_api_info,
)

from api_export import (
    register_export_routes,
    get_export_api_info,
)


APPLICATION_API_VERSION = 6

API_MODULES = (
    (
        "account",
        register_account_routes,
        get_account_api_info,
    ),
    (
        "stories",
        register_story_routes,
        get_stories_api_info,
    ),
    (
        "game",
        register_game_routes,
        get_game_api_info,
    ),
    (
        "world",
        register_world_routes,
        get_world_api_info,
    ),
    (
        "savepoints",
        register_savepoint_routes,
        get_savepoints_api_info,
    ),
    (
        "branches",
        register_branch_routes,
        get_branches_api_info,
    ),
    (
        "settings",
        register_settings_routes,
        get_settings_api_info,
    ),
    (
        "export",
        register_export_routes,
        get_export_api_info,
    ),
)


def register_game_api(app):
    if app.extensions.get("rpg_game_api"):
        return app

    registered = []

    for name, register, _ in API_MODULES:
        register(app)
        registered.append(name)

    app.extensions["rpg_game_api"] = {
        "version": APPLICATION_API_VERSION,
        "modules": registered,
    }

    return app


def create_api_app():
    app = create_app()
    register_game_api(app)
    return app


def get_registered_api_routes(app):
    routes = []

    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue

        methods = sorted(
            method
            for method in rule.methods
            if method not in {"HEAD", "OPTIONS"}
        )

        routes.append({
            "path": rule.rule,
            "methods": methods,
            "endpoint": rule.endpoint,
        })

    return sorted(
        routes,
        key=lambda route: (
            route["path"],
            route["endpoint"],
        ),
    )


def get_application_api_info():
    modules = {
        name: get_info()
        for name, _, get_info in API_MODULES
    }

    route_count = sum(
        module["route_count"]
        for module in modules.values()
    )

    return {
        "version": APPLICATION_API_VERSION,
        "core": get_api_core_info(),
        "modules": modules,
        "module_count": len(modules),
        "game_routes": route_count,
        "uses_existing_server": True,
        "telegram_authentication": True,
        "protected_routes": True,
        "server_side_permissions": True,
    }
