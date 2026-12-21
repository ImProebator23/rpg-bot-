from flask import Blueprint

from database import db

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


SETTINGS_API_VERSION = 1

settings_api = Blueprint(
    "settings_api",
    __name__,
    url_prefix="/api",
)

SETTINGS_ROUTES = (
    ("GET", "/api/settings"),
    ("PATCH", "/api/settings"),
    ("POST", "/api/settings/reset"),
    ("GET", "/api/settings/options"),
)

THEMES = {
    "midnight": {
        "title": "Полночь",
        "description": "Тёмная фиолетово-золотая тема.",
        "background": "#090A10",
        "accent": "#9275FF",
    },
    "telegram": {
        "title": "Классическая",
        "description": "Оформление в стиле старой версии.",
        "background": "#17212B",
        "accent": "#5288C1",
    },
    "obsidian": {
        "title": "Обсидиан",
        "description": "Глубокий чёрный фон.",
        "background": "#050505",
        "accent": "#A78BFA",
    },
    "royal": {
        "title": "Королевская",
        "description": "Тёмное золото и благородные оттенки.",
        "background": "#15110D",
        "accent": "#E8C77A",
    },
    "forest": {
        "title": "Тёмный лес",
        "description": "Спокойные зелёные оттенки.",
        "background": "#0C1713",
        "accent": "#53D6A0",
    },
    "ocean": {
        "title": "Океан",
        "description": "Глубокие синие оттенки.",
        "background": "#081421",
        "accent": "#58B8FF",
    },
    "crimson": {
        "title": "Багровая",
        "description": "Тёмно-красное оформление.",
        "background": "#190C12",
        "accent": "#FF647C",
    },
    "light": {
        "title": "Светлая",
        "description": "Светлое оформление для чтения.",
        "background": "#F4F5FA",
        "accent": "#6846D8",
    },
}

RESPONSE_LENGTHS = {
    "short": {
        "title": "Короткие",
        "description": "Более компактное повествование.",
    },
    "medium": {
        "title": "Средние",
        "description": "Баланс подробностей и динамики.",
    },
    "long": {
        "title": "Подробные",
        "description": "Больше деталей и атмосферных описаний.",
    },
}

DEFAULT_SETTINGS = {
    "theme": "midnight",
    "font_size": 16,
    "animations": True,
    "haptic_feedback": True,
    "sound_enabled": False,
    "auto_scroll": True,
    "show_timestamps": True,
    "response_length": "medium",
}

BOOLEAN_SETTINGS = {
    "animations",
    "haptic_feedback",
    "sound_enabled",
    "auto_scroll",
    "show_timestamps",
}

SETTING_FIELDS = frozenset(DEFAULT_SETTINGS)

MIN_FONT_SIZE = 12
MAX_FONT_SIZE = 32


def public_settings(row):
    result = {}

    for field, default in DEFAULT_SETTINGS.items():
        value = row.get(field, default)

        if field == "theme":
            if value not in THEMES:
                value = default

        elif field == "response_length":
            if value not in RESPONSE_LENGTHS:
                value = default

        elif field == "font_size":
            if (
                type(value) is not int
                or value < MIN_FONT_SIZE
                or value > MAX_FONT_SIZE
            ):
                value = default

        elif field in BOOLEAN_SETTINGS:
            if type(value) is not bool:
                value = default

        result[field] = value

    result["updated_at"] = row.get("updated_at")

    return result


def validate_settings_update(body):
    if not body:
        raise APIError(
            "EMPTY_SETTINGS_UPDATE",
            "Не указаны настройки для изменения.",
            400,
        )

    unknown = set(body) - SETTING_FIELDS

    if unknown:
        raise APIError(
            "UNKNOWN_SETTING",
            "Обнаружена неизвестная настройка.",
            400,
        )

    result = {}

    for field, value in body.items():
        if field in BOOLEAN_SETTINGS:
            result[field] = require_boolean(value)

        elif field == "font_size":
            result[field] = require_integer(
                value,
                minimum=MIN_FONT_SIZE,
                maximum=MAX_FONT_SIZE,
            )

        elif field == "theme":
            theme = require_string(
                value,
                maximum=32,
                minimum=1,
            )

            if theme not in THEMES:
                raise APIError(
                    "INVALID_THEME",
                    "Неизвестная тема оформления.",
                    400,
                )

            result[field] = theme

        elif field == "response_length":
            length = require_string(
                value,
                maximum=20,
                minimum=1,
            )

            if length not in RESPONSE_LENGTHS:
                raise APIError(
                    "INVALID_RESPONSE_LENGTH",
                    "Неизвестная длина ответа.",
                    400,
                )

            result[field] = length

    return result


def get_settings_row(conn, user_id, lock=False):
    conn.execute(
        """
        INSERT INTO rpg_user_settings (user_id)
        VALUES (%s)
        ON CONFLICT (user_id) DO NOTHING
        """,
        (user_id,),
    )

    query = """
        SELECT theme,
               font_size,
               animations,
               haptic_feedback,
               sound_enabled,
               auto_scroll,
               show_timestamps,
               response_length,
               updated_at
        FROM rpg_user_settings
        WHERE user_id = %s
    """

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (user_id,),
    ).fetchone()

    if row is None:
        raise APIError(
            "SETTINGS_NOT_FOUND",
            "Не удалось получить настройки.",
            500,
        )

    return row


def load_settings(user_id):
    with db() as conn:
        row = get_settings_row(conn, user_id)
        return public_settings(row)


def save_settings(user_id, changes):
    changes = validate_settings_update(changes)

    with db() as conn:
        current = get_settings_row(
            conn,
            user_id,
            lock=True,
        )

        values = {
            field: current[field]
            for field in SETTING_FIELDS
        }

        values.update(changes)

        row = conn.execute(
            """
            UPDATE rpg_user_settings
            SET theme = %s,
                font_size = %s,
                animations = %s,
                haptic_feedback = %s,
                sound_enabled = %s,
                auto_scroll = %s,
                show_timestamps = %s,
                response_length = %s,
                updated_at = NOW()
            WHERE user_id = %s
            RETURNING theme,
                      font_size,
                      animations,
                      haptic_feedback,
                      sound_enabled,
                      auto_scroll,
                      show_timestamps,
                      response_length,
                      updated_at
            """,
            (
                values["theme"],
                values["font_size"],
                values["animations"],
                values["haptic_feedback"],
                values["sound_enabled"],
                values["auto_scroll"],
                values["show_timestamps"],
                values["response_length"],
                user_id,
            ),
        ).fetchone()

        if row is None:
            raise APIError(
                "SETTINGS_UPDATE_FAILED",
                "Не удалось сохранить настройки.",
                500,
            )

        return public_settings(row)


def get_settings_options():
    return {
        "themes": [
            {
                "id": theme_id,
                **description,
            }
            for theme_id, description in THEMES.items()
        ],
        "response_lengths": [
            {
                "id": length_id,
                **description,
            }
            for length_id, description in RESPONSE_LENGTHS.items()
        ],
        "font_size": {
            "minimum": MIN_FONT_SIZE,
            "maximum": MAX_FONT_SIZE,
            "step": 1,
            "default": DEFAULT_SETTINGS["font_size"],
        },
        "boolean_settings": sorted(BOOLEAN_SETTINGS),
        "defaults": dict(DEFAULT_SETTINGS),
    }


@settings_api.get("/settings")
@protected()
def get_settings_route():
    validate_query_fields()

    user_id = current_user_id()

    return api_response({
        "settings": load_settings(user_id),
    })


@settings_api.patch("/settings")
@protected()
def update_settings_route():
    validate_query_fields()

    user_id = current_user_id()

    body = read_json_body(
        allowed_fields=SETTING_FIELDS,
        maximum_bytes=4096,
    )

    settings = save_settings(user_id, body)

    return api_response({
        "updated": True,
        "changed_fields": sorted(body),
        "settings": settings,
    })


@settings_api.post("/settings/reset")
@protected()
def reset_settings_route():
    validate_query_fields()

    user_id = current_user_id()

    body = read_json_body(
        allowed_fields={"confirmed"},
        required_fields={"confirmed"},
        maximum_bytes=1024,
    )

    confirmed = require_boolean(body["confirmed"])

    if confirmed is not True:
        raise APIError(
            "CONFIRMATION_REQUIRED",
            "Подтвердите сброс настроек.",
            400,
        )

    settings = save_settings(
        user_id,
        dict(DEFAULT_SETTINGS),
    )

    return api_response({
        "reset": True,
        "settings": settings,
    })


@settings_api.get("/settings/options")
@protected()
def settings_options_route():
    validate_query_fields()

    return api_response(get_settings_options())


def register_settings_routes(app):
    if settings_api.name not in app.blueprints:
        app.register_blueprint(settings_api)

    return app


def get_settings_api_info():
    return {
        "version": SETTINGS_API_VERSION,
        "route_count": len(SETTINGS_ROUTES),
        "themes": len(THEMES),
        "response_lengths": len(RESPONSE_LENGTHS),
        "minimum_font_size": MIN_FONT_SIZE,
        "maximum_font_size": MAX_FONT_SIZE,
        "persistent_settings": True,
        "partial_updates": True,
        "reset_enabled": True,
        "owner_validation": True,
        "private_settings_exposed": False,
    }
