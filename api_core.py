import json
import logging

from datetime import date, datetime
from decimal import Decimal
from functools import wraps
from uuid import UUID, uuid4

from flask import g, jsonify, request
from werkzeug.exceptions import HTTPException

import auth
import weblogin
import config

from stories import StoryError


API_VERSION = 1

logger = logging.getLogger(__name__)


class APIError(Exception):
    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def serialize_value(value):
    if value is None:
        return None

    if isinstance(value, UUID):
        return str(value)

    if isinstance(value, (datetime, date)):
        return value.isoformat()

    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Invalid decimal value.")

        return str(value)

    if isinstance(value, dict):
        return {
            str(key): serialize_value(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [
            serialize_value(item)
            for item in value
        ]

    if isinstance(value, float):
        if not (-float("inf") < value < float("inf")):
            raise ValueError("Invalid numeric value.")

        return value

    if isinstance(value, (str, int, bool)):
        return value

    raise TypeError(
        f"Unsupported API value: {type(value).__name__}"
    )


def get_request_id():
    value = getattr(g, "request_id", None)

    if value is None:
        value = str(uuid4())
        g.request_id = value

    return str(value)


def api_response(data=None, status=200):
    payload = {
        "success": True,
        "data": serialize_value(data),
        "request_id": get_request_id(),
    }

    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Request-ID"] = get_request_id()

    return response


def api_error(code, message, status=400):
    payload = {
        "success": False,
        "error": {
            "code": str(code),
            "message": str(message),
        },
        "request_id": get_request_id(),
    }

    response = jsonify(payload)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Request-ID"] = get_request_id()

    return response


def handle_api_exception(error):
    if isinstance(error, (APIError, auth.AuthError, StoryError)):
        status = error.status

        if type(status) is not int or not 400 <= status <= 599:
            status = 500

        if status >= 500:
            logger.error(
                "API service error: %s request=%s",
                type(error).__name__,
                get_request_id(),
            )

            return api_error(
                error.code,
                "Сервис временно недоступен.",
                status,
            )

        return api_error(
            error.code,
            error.message,
            status,
        )

    if isinstance(error, HTTPException):
        status = error.code or 500

        messages = {
            400: "Некорректный запрос.",
            401: "Требуется авторизация.",
            403: "Доступ запрещён.",
            404: "Ресурс не найден.",
            405: "Метод запроса не поддерживается.",
            413: "Слишком большой запрос.",
            415: "Неподдерживаемый формат данных.",
            429: "Слишком много запросов.",
        }

        return api_error(
            f"HTTP_{status}",
            messages.get(status, "Ошибка обработки запроса."),
            status,
        )

    logger.error(
        "Unexpected API error: %s request=%s",
        type(error).__name__,
        get_request_id(),
    )

    return api_error(
        "INTERNAL_ERROR",
        "Не удалось обработать запрос. Попробуйте позднее.",
        500,
    )


def reject_duplicate_keys(pairs):
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key.")

        result[key] = value

    return result


def reject_constant(value):
    raise ValueError("Invalid JSON constant.")


def read_json_body(
    allowed_fields=None,
    required_fields=None,
    maximum_bytes=None,
):
    if not request.is_json:
        raise APIError(
            "JSON_REQUIRED",
            "Ожидается запрос в формате JSON.",
            415,
        )

    maximum = (
        config.MAX_REQUEST_SIZE
        if maximum_bytes is None
        else maximum_bytes
    )

    if (
        request.content_length is not None
        and request.content_length > maximum
    ):
        raise APIError(
            "REQUEST_TOO_LARGE",
            "Слишком большой запрос.",
            413,
        )

    raw = request.get_data(cache=True)

    if len(raw) > maximum:
        raise APIError(
            "REQUEST_TOO_LARGE",
            "Слишком большой запрос.",
            413,
        )

    if not raw:
        raise APIError(
            "EMPTY_JSON",
            "Тело запроса отсутствует.",
            400,
        )

    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_constant,
        )
    except (
        ValueError,
        UnicodeError,
        RecursionError,
        OverflowError,
    ):
        raise APIError(
            "INVALID_JSON",
            "Некорректный формат JSON.",
            400,
        ) from None

    if not isinstance(data, dict):
        raise APIError(
            "JSON_OBJECT_REQUIRED",
            "Ожидается объект JSON.",
            400,
        )

    if allowed_fields is not None:
        unknown = set(data) - set(allowed_fields)

        if unknown:
            raise APIError(
                "UNKNOWN_FIELDS",
                "Запрос содержит недопустимые поля.",
                400,
            )

    if required_fields is not None:
        missing = set(required_fields) - set(data)

        if missing:
            raise APIError(
                "MISSING_FIELDS",
                "Не заполнены обязательные поля.",
                400,
            )

    return data


def validate_query_fields(allowed_fields=()):
    allowed = set(allowed_fields)

    for key in request.args:
        if key not in allowed:
            raise APIError(
                "UNKNOWN_QUERY_PARAMETER",
                "Недопустимый параметр запроса.",
                400,
            )

        if len(request.args.getlist(key)) != 1:
            raise APIError(
                "DUPLICATE_QUERY_PARAMETER",
                "Параметр запроса указан несколько раз.",
                400,
            )


def require_boolean(value):
    if type(value) is not bool:
        raise APIError(
            "INVALID_BOOLEAN",
            "Ожидается логическое значение.",
            400,
        )

    return value


def require_integer(
    value,
    minimum=0,
    maximum=9223372036854775807,
):
    if (
        type(value) is not int
        or value < minimum
        or value > maximum
    ):
        raise APIError(
            "INVALID_INTEGER",
            "Некорректное числовое значение.",
            400,
        )

    return value


def require_string(value, maximum=2000, minimum=1):
    if not isinstance(value, str):
        raise APIError(
            "INVALID_TEXT",
            "Ожидается текстовое значение.",
            400,
        )

    value = value.strip()

    if (
        len(value) < minimum
        or len(value) > maximum
        or "\x00" in value
        or any(
            0xD800 <= ord(char) <= 0xDFFF
            for char in value
        )
    ):
        raise APIError(
            "INVALID_TEXT",
            "Некорректная длина или содержимое текста.",
            400,
        )

    return value


def require_uuid(value):
    if not isinstance(value, str):
        raise APIError(
            "INVALID_UUID",
            "Некорректный идентификатор.",
            400,
        )

    try:
        result = UUID(value)
    except (ValueError, AttributeError):
        raise APIError(
            "INVALID_UUID",
            "Некорректный идентификатор.",
            400,
        ) from None

    if result.int == 0:
        raise APIError(
            "INVALID_UUID",
            "Некорректный идентификатор.",
            400,
        )

    return result


def get_telegram_init_data():
    value = request.headers.get(
        "X-Telegram-Init-Data",
        "",
    )

    if not value or not value.strip():
        raise APIError(
            "TELEGRAM_AUTH_REQUIRED",
            "Откройте игру через Telegram.",
            401,
        )

    if len(value) > 16384:
        raise APIError(
            "INVALID_TELEGRAM_DATA",
            "Некорректные данные авторизации.",
            401,
        )

    return value


def authenticate_web(require_access):
    """Вход по ключу из браузера. Админские права так не выдаются."""

    token = request.headers.get("Authorization", "")[7:].strip()

    if not token or len(token) > 200:
        raise APIError("WEB_SESSION_EXPIRED", "Войди заново.", 401)

    g.via_web = True

    try:
        return weblogin.authenticate(token, require_access)
    except weblogin.LoginError as error:
        raise APIError(error.code, error.message, error.status) from error


def authenticate_request(require_access=True):
    if (
        not request.headers.get("X-Telegram-Init-Data")
        and request.headers.get("Authorization", "").startswith("Bearer ")
    ):
        user = authenticate_web(require_access)
    else:
        user = auth.authenticate_init_data(
            get_telegram_init_data(),
            require_game_access=require_access,
        )

    user_id = user["telegram_id"]

    auth.require_api_rate_limit(user_id)

    g.api_user = user
    g.api_user_id = user_id

    return user


def current_user():
    user = getattr(g, "api_user", None)

    if user is None:
        raise APIError(
            "AUTH_REQUIRED",
            "Требуется авторизация.",
            401,
        )

    return user


def current_user_id():
    return current_user()["telegram_id"]


def protected(require_access=True, admin_only=False):
    def decorator(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            try:
                user = authenticate_request(
                    require_access=require_access,
                )

                if admin_only:
                    auth.require_admin(
                        user["telegram_id"]
                    )

                return function(*args, **kwargs)

            except Exception as error:
                return handle_api_exception(error)

        return wrapper

    return decorator


def get_api_core_info():
    return {
        "version": API_VERSION,
        "telegram_authentication": True,
        "server_identity_only": True,
        "rate_limiting": True,
        "strict_json": True,
        "duplicate_json_protection": True,
        "safe_error_responses": True,
        "request_identifiers": True,
        "cache_enabled": False,
        "client_admin_flags": False,
    }
