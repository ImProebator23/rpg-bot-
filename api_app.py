from bot import create_app

from api_bunker import register_bunker_routes
from api_coop import register_coop_routes
from api_images import register_image_routes
from api_login import register_login_routes
from api_realm import register_realm_routes
from api_progress import register_progress_routes
from api_shop import register_shop_routes
from api_war import register_war_routes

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

from api_admin import (
    register_admin_routes,
    get_admin_api_info,
)

from api_admin_management import (
    register_admin_management_routes,
    get_admin_management_api_info,
)

from api_admin_operations import (
    register_admin_operations_routes,
    get_admin_operations_api_info,
)


APPLICATION_API_VERSION = 9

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

ADMIN_MODULES = (
    (
        "admin_dashboard",
        register_admin_routes,
        get_admin_api_info,
    ),
    (
        "admin_management",
        register_admin_management_routes,
        get_admin_management_api_info,
    ),
    (
        "admin_operations",
        register_admin_operations_routes,
        get_admin_operations_api_info,
    ),
)


def register_game_api(app):
    if app.extensions.get("rpg_game_api"):
        return app

    registered = []
    registered_admin = []

    for name, register, _ in API_MODULES:
        register(app)
        registered.append(name)

    for name, register, _ in ADMIN_MODULES:
        register(app)
        registered_admin.append(name)

    app.extensions["rpg_game_api"] = {
        "version": APPLICATION_API_VERSION,
        "modules": registered,
        "admin_modules": registered_admin,
    }

    return app


def create_api_app():
    app = create_app()
    register_game_api(app)
    register_image_routes(app)
    register_progress_routes(app)
    register_coop_routes(app)
    register_shop_routes(app)
    register_war_routes(app)
    register_login_routes(app)
    register_realm_routes(app)
    register_bunker_routes(app)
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

    admin_modules = {
        name: get_info()
        for name, _, get_info in ADMIN_MODULES
    }

    game_routes = sum(
        module["route_count"]
        for module in modules.values()
    )

    admin_routes = sum(
        module["route_count"]
        for module in admin_modules.values()
    )

    return {
        "version": APPLICATION_API_VERSION,
        "core": get_api_core_info(),
        "modules": modules,
        "admin_modules": admin_modules,
        "module_count": len(modules),
        "admin_module_count": len(admin_modules),
        "game_routes": game_routes,
        "admin_routes": admin_routes,
        "total_routes": game_routes + admin_routes,
        "uses_existing_server": True,
        "telegram_authentication": True,
        "protected_routes": True,
        "server_side_permissions": True,
        "admin_authorization": True,
    }
