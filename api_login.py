"""API входа по коду для браузера и программы для ПК."""

import logging

from flask import Blueprint, request

import weblogin
from api_core import (
    APIError,
    api_response,
    handle_api_exception,
    read_json_body,
)

logger = logging.getLogger(__name__)
login_api = Blueprint("login_api", __name__, url_prefix="/api/login")


def client_address():
    """Адрес посетителя.

    На Render запрос идёт через Cloudflare, и последний адрес цепочки общий
    для многих игроков, поэтому сначала берём заголовок Cloudflare.
    """

    for header in ("CF-Connecting-IP", "True-Client-IP"):
        value = request.headers.get(header, "").strip()

        if value:
            return value[:64]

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

        notify_owner(token)

        return api_response({"token": token})

    except Exception as error:
        return handle_api_exception(error)


def notify_owner(token):
    """Сообщает игроку в Telegram о новом входе на сайте."""

    try:
        import telegram_bot

        user = weblogin.authenticate(token, require_game_access=False)
        telegram_bot.send_message(
            user["telegram_id"],
            "🔐 Выполнен вход на сайте игры по твоему коду.\n"
            "Если это был не ты, отправь /logout.",
        )
    except Exception as error:
        logger.warning("Уведомление о входе: %s", type(error).__name__)


def register_login_routes(app):
    app.register_blueprint(login_api)
