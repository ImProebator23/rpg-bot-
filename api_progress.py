"""API листа персонажа, инвентаря и рефералов."""

import logging

from flask import Blueprint

import progress
import telegram_bot
from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    require_uuid,
    validate_query_fields,
)

logger = logging.getLogger(__name__)

progress_api = Blueprint("progress_api", __name__, url_prefix="/api")

_bot_username = None


def story_request(story_id):
    validate_query_fields()

    return current_user_id(), require_uuid(story_id)


def body(field, kind):
    data = read_json_body(allowed_fields={field}, required_fields={field})

    if type(data[field]) is not kind:
        raise APIError("INVALID_FIELD", "Некорректное значение.", 400)

    return data[field]


@progress_api.get("/stories/<story_id>/sheet")
@protected()
def sheet_route(story_id):
    return api_response(progress.get_sheet(*story_request(story_id)))


@progress_api.post("/stories/<story_id>/sheet/upgrade")
@protected()
def upgrade_route(story_id):
    user_id, story = story_request(story_id)

    return api_response(
        progress.upgrade_stat(user_id, story, body("stat", str))
    )


@progress_api.post("/stories/<story_id>/inventory/<item_id>/equip")
@protected()
def equip_route(story_id, item_id):
    user_id, story = story_request(story_id)

    return api_response(progress.equip_item(
        user_id, story, require_uuid(item_id), body("equipped", bool)
    ))


@progress_api.post("/stories/<story_id>/inventory/<item_id>/use")
@protected()
def use_route(story_id, item_id):
    user_id, story = story_request(story_id)

    return api_response(
        progress.use_item(user_id, story, require_uuid(item_id))
    )


def bot_username():
    global _bot_username

    if _bot_username is None:
        try:
            info = telegram_bot.telegram_api("getMe")
            _bot_username = info.get("username")
        except telegram_bot.TelegramError:
            logger.warning("Не удалось узнать имя бота")

    return _bot_username


@progress_api.get("/referral")
@protected()
def referral_route():
    validate_query_fields()
    data = progress.referral_summary(current_user_id())
    name = bot_username()
    data["link"] = (
        f"https://t.me/{name}?start={data['code']}" if name else None
    )

    return api_response(data)


def register_progress_routes(app):
    app.register_blueprint(progress_api)
