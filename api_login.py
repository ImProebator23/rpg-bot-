"""API входа по коду для браузера и программы для ПК."""

from flask import Blueprint, request

import weblogin
from api_core import (
    APIError,
    api_response,
    handle_api_exception,
    read_json_body,
)

login_api = Blueprint("login_api", __name__, url_prefix="/api/login")


def client_address():
    """Последний адрес в цепочке добавляет прокси хостинга."""

    forwarded = request.headers.get("X-Forwarded-For", "")

    return (forwarded.split(",")[-1].strip() or request.remote_addr or "?")[:64]


@login_api.post("")
def login_route():
    try:
        data = read_json_body(
            allowed_fields={"code"}, required_fields={"code"}
        )

        if not isinstance(data["code"], str) or len(data["code"]) > 32:
            raise APIError("INVALID_CODE", "Некорректный код.", 400)

        try:
            token = weblogin.redeem(data["code"], client_address())
        except weblogin.LoginError as error:
            raise APIError(error.code, error.message, error.status) from error

        return api_response({"token": token})

    except Exception as error:
        return handle_api_exception(error)


def register_login_routes(app):
    app.register_blueprint(login_api)
