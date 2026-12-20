from bot import create_app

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

from api_core import get_api_core_info


APPLICATION_API_VERSION = 3


def register_game_api(app):
    if app.extensions.get("rpg_game_api"):
        return app

    register_account_routes(app)
    register_story_routes(app)
    register_game_routes(app)

    app.extensions["rpg_game_api"] = {
        "version": APPLICATION_API_VERSION,
        "modules": [
            "account",
            "stories",
            "game",
        ],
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
            method for method in rule.methods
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
    account = get_account_api_info()
    stories = get_stories_api_info()
    game = get_game_api_info()

    modules = {
        "account": account,
        "stories": stories,
        "game": game,
    }

    total_routes = sum(
        module["route_count"]
        for module in modules.values()
    )

    return {
        "version": APPLICATION_API_VERSION,
        "core": get_api_core_info(),
        "modules": modules,
        "game_routes": total_routes,
        "uses_existing_server": True,
        "telegram_authentication": True,
        "protected_routes": True,
        "server_side_permissions": True,
    }
