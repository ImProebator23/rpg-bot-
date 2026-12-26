"""API магазина."""

from flask import Blueprint

import shop
import telegram_bot
from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    read_json_body,
    validate_query_fields,
)

shop_api = Blueprint("shop_api", __name__, url_prefix="/api/shop")


def request_user():
    validate_query_fields()

    return current_user_id()


@shop_api.get("")
@protected()
def catalog_route():
    return api_response(shop.catalog(request_user()))


@shop_api.post("/daily")
@protected()
def daily_route():
    user_id = request_user()
    read_json_body(allowed_fields=set(), required_fields=set())
    shop.claim_daily(user_id)

    return api_response(shop.catalog(user_id))


@shop_api.post("/<item>/redeem")
@protected()
def redeem_route(item):
    user_id = request_user()
    read_json_body(allowed_fields=set(), required_fields=set())
    shop.redeem(user_id, item)

    return api_response(shop.catalog(user_id))


@shop_api.post("/<item>/invoice")
@protected()
def invoice_route(item):
    user_id = request_user()
    read_json_body(allowed_fields=set(), required_fields=set())
    params = shop.invoice(user_id, item)

    try:
        link = telegram_bot.telegram_api("createInvoiceLink", params)
    except telegram_bot.TelegramError:
        raise APIError(
            "INVOICE_FAILED", "Telegram не создал счёт.", 502
        ) from None

    return api_response({"link": link})


def register_shop_routes(app):
    app.register_blueprint(shop_api)
