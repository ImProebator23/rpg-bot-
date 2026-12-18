"""
Путь: Бесконечная RPG 4.0
telegram_bot.py

Telegram-бот и обработка Webhook.

Возможности:
- Главное меню
- Запуск Telegram Mini App
- Профиль игрока
- Статистика
- Облачные истории
- Активация приглашений
- Административные команды
- Управление регистрацией
- Блокировки пользователей
- Настройки уведомлений
- Защита Webhook
- Защита от повторных обновлений

Этот модуль НЕ запускает polling.
"""

import hmac
import logging
import re

from datetime import timezone

import requests

from flask import jsonify, request

import config
import auth

from database import (
    db,
    get_database_statistics,
)


# ============================================================
# ЖУРНАЛИРОВАНИЕ
# ============================================================

logger = logging.getLogger(__name__)


# ============================================================
# НАСТРОЙКИ TELEGRAM
# ============================================================

TELEGRAM_API_URL = (
    "https://api.telegram.org/bot"
    + config.BOT_TOKEN
)

TELEGRAM_CONNECT_TIMEOUT = 5

TELEGRAM_READ_TIMEOUT = 20

TELEGRAM_MESSAGE_LIMIT = 3900

USERS_PER_PAGE = 10

INVITES_PER_PAGE = 10

STORIES_PER_PAGE = 10

UPDATE_LEASE_SECONDS = 120


# ============================================================
# КОМАНДЫ ИГРОКОВ
# ============================================================

PLAYER_COMMANDS = [

    {
        "command": "start",
        "description": "🏠 Главное меню",
    },

    {
        "command": "play",
        "description": "🎮 Запустить игру",
    },

    {
        "command": "profile",
        "description": "👤 Мой профиль",
    },

    {
        "command": "stories",
        "description": "📚 Мои истории",
    },

    {
        "command": "stats",
        "description": "📊 Моя статистика",
    },

    {
        "command": "activate",
        "description": "🔑 Активировать приглашение",
    },

    {
        "command": "settings",
        "description": "⚙️ Настройки",
    },

    {
        "command": "notifications",
        "description": "🔔 Управление уведомлениями",
    },

    {
        "command": "id",
        "description": "🆔 Мой Telegram ID",
    },

    {
        "command": "status",
        "description": "🌐 Состояние сервера",
    },

    {
        "command": "help",
        "description": "📖 Помощь",
    },

]


# ============================================================
# КОМАНДЫ АДМИНИСТРАТОРА
# ============================================================

ADMIN_COMMANDS = [

    {
        "command": "admin",
        "description": "👑 Управление игрой",
    },

    {
        "command": "newcode",
        "description": "🎟 Создать приглашение",
    },

    {
        "command": "codes",
        "description": "🔑 Список приглашений",
    },

    {
        "command": "revoke",
        "description": "❌ Отозвать приглашение",
    },

    {
        "command": "users",
        "description": "👥 Список игроков",
    },

    {
        "command": "info",
        "description": "🔍 Информация об игроке",
    },

    {
        "command": "allow",
        "description": "✅ Выдать доступ",
    },

    {
        "command": "deny",
        "description": "🔒 Отозвать доступ",
    },

    {
        "command": "block",
        "description": "🚫 Блокировка игрока",
    },

    {
        "command": "unblock",
        "description": "🔓 Разблокировка игрока",
    },

    {
        "command": "server",
        "description": "📈 Статистика сервера",
    },

    {
        "command": "maintenance",
        "description": "🛠 Технические работы",
    },

    {
        "command": "registration",
        "description": "🚪 Управление регистрацией",
    },

    {
        "command": "limits",
        "description": "⚡ Ограничения игры",
    },

]


ADMIN_COMMAND_NAMES = {
    item["command"]
    for item in ADMIN_COMMANDS
}


# ============================================================
# ОШИБКИ TELEGRAM API
# ============================================================

class TelegramAPIError(Exception):

    def __init__(
        self,
        method,
        error_code=None,
    ):

        super().__init__(
            f"Telegram API error: {method}"
        )

        self.method = method
        self.error_code = error_code


# ============================================================
# ЗАПРОСЫ К TELEGRAM BOT API
# ============================================================

def telegram_api(method, payload=None):
    """
    Выполняет запрос к Telegram Bot API.

    Токен бота не записывается в журнал.
    """

    url = f"{TELEGRAM_API_URL}/{method}"

    try:

        response = requests.post(
            url,
            json=payload or {},
            timeout=(
                TELEGRAM_CONNECT_TIMEOUT,
                TELEGRAM_READ_TIMEOUT,
            ),
        )

    except requests.RequestException:

        logger.error(
            "Ошибка соединения с Telegram: %s",
            method,
        )

        raise TelegramAPIError(
            method
        ) from None

    try:

        result = response.json()

    except ValueError:

        raise TelegramAPIError(
            method,
            response.status_code,
        ) from None

    if (
        not isinstance(result, dict)
        or not result.get("ok")
    ):

        error_code = (
            result.get("error_code")
            if isinstance(result, dict)
            else response.status_code
        )

        logger.error(
            "Ошибка Telegram API: %s, код %s",
            method,
            error_code,
        )

        raise TelegramAPIError(
            method,
            error_code,
        )

    return result.get("result")


# ============================================================
# НАСТРОЙКА КОМАНД TELEGRAM
# ============================================================

def configure_bot_commands():

    telegram_api(
        "setMyCommands",
        {
            "commands": PLAYER_COMMANDS,

            "scope": {
                "type": "all_private_chats",
            },
        },
    )

    logger.info(
        "Команды игроков зарегистрированы"
    )

    try:

        telegram_api(
            "setMyCommands",
            {
                "commands": (
                    PLAYER_COMMANDS
                    + ADMIN_COMMANDS
                ),

                "scope": {
                    "type": "chat",
                    "chat_id": config.ADMIN_ID,
                },
            },
        )

        logger.info(
            "Команды администратора зарегистрированы"
        )

    except TelegramAPIError:

        logger.warning(
            "Не удалось установить отдельное меню "
            "администратора. Команды доступны вручную."
        )


# ============================================================
# КНОПКА МЕНЮ TELEGRAM
# ============================================================

def configure_menu_button():

    telegram_api(
        "setChatMenuButton",
        {
            "menu_button": {

                "type": "web_app",

                "text": "🎮 Играть",

                "web_app": {
                    "url": config.WEB_APP_URL,
                },

            },
        },
    )

    logger.info(
        "Кнопка запуска Mini App настроена"
    )


# ============================================================
# ПОДКЛЮЧЕНИЕ WEBHOOK
# ============================================================

def register_webhook():
    """
    Вызывается только при запуске нового сервера.

    Не следует запускать одновременно
    с прежним polling-ботом.
    """

    result = telegram_api(
        "setWebhook",
        {

            "url": config.WEBHOOK_URL,

            "secret_token": config.WEBHOOK_SECRET,

            "allowed_updates": [
                "message",
            ],

            "max_connections": 4,

            "drop_pending_updates": False,

        },
    )

    if result is not True:

        raise TelegramAPIError(
            "setWebhook"
        )

    logger.info(
        "Telegram Webhook зарегистрирован"
    )

    return True


def get_webhook_status():

    info = telegram_api(
        "getWebhookInfo"
    )

    if not isinstance(info, dict):
        return {}

    return {

        "configured": (
            info.get("url")
            == config.WEBHOOK_URL
        ),

        "pending_updates": info.get(
            "pending_update_count",
            0,
        ),

        "last_error_date": info.get(
            "last_error_date"
        ),

        "max_connections": info.get(
            "max_connections"
        ),

    }


# ============================================================
# КНОПКИ ЗАПУСКА ИГРЫ
# ============================================================

def play_keyboard():

    return {

        "inline_keyboard": [

            [

                {

                    "text": (
                        "🎮 Открыть игровой мир"
                    ),

                    "web_app": {

                        "url": config.WEB_APP_URL,

                    },

                }

            ]

        ]

    }


# ============================================================
# ОТПРАВКА СООБЩЕНИЙ
# ============================================================

def send_message(
    chat_id,
    text,
    keyboard=None,
    protect_content=False,
):

    text = str(text)

    if len(text) > TELEGRAM_MESSAGE_LIMIT:

        text = (
            text[:TELEGRAM_MESSAGE_LIMIT - 30]
            + "\n\n…Сообщение сокращено."
        )

    payload = {

        "chat_id": chat_id,

        "text": text,

        "protect_content": protect_content,

        "link_preview_options": {
            "is_disabled": True,
        },

    }

    if keyboard is not None:

        payload["reply_markup"] = keyboard

    return telegram_api(
        "sendMessage",
        payload,
    )


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

def format_date(value):

    if value is None:
        return "Не указано"

    return value.astimezone(
        timezone.utc
    ).strftime(
        "%d.%m.%Y %H:%M UTC"
    )


def safe_name(value):

    if not value:
        return "Игрок"

    text = str(value)

    text = " ".join(
        text.split()
    )

    return text[:60] or "Игрок"


def display_name(user):

    name = user.get("first_name")

    if name:
        return safe_name(name)

    username = user.get("username")

    if username:
        return safe_name(username)

    return "Путешественник"


def display_username(user):

    username = user.get("username")

    if username:
        return "@" + safe_name(username)

    return "Не указан"


def format_boolean(value):

    return (
        "✅ Включено"
        if value
        else "❌ Выключено"
    )


def account_status(user):

    if auth.is_admin(
        user["telegram_id"]
    ):

        return "👑 Владелец"

    if auth.user_is_blocked(user):

        return "🚫 Заблокирован"

    if auth.has_access(user):

        return "✅ Доступ открыт"

    return "🔒 Ожидает приглашения"


def parse_positive_number(
    value,
    maximum=9_223_372_036_854_775_807,
):

    if not isinstance(value, str):

        raise auth.AuthError(
            "INVALID_NUMBER",
            "Укажите корректное число.",
            400,
        )

    if not re.fullmatch(
        r"[0-9]{1,19}",
        value,
    ):

        raise auth.AuthError(
            "INVALID_NUMBER",
            "Укажите корректное положительное число.",
            400,
        )

    number = int(value)

    if not 1 <= number <= maximum:

        raise auth.AuthError(
            "INVALID_NUMBER",
            f"Допустимое значение: от 1 до {maximum}.",
            400,
        )

    return number


def parse_page(args):

    if not args:
        return 1

    if len(args) != 1:

        raise auth.AuthError(
            "INVALID_PAGE",
            "Укажите один номер страницы.",
            400,
        )

    return parse_positive_number(
        args[0],
        100000,
    )


def parse_switch(args):

    if len(args) != 1:

        raise auth.AuthError(
            "INVALID_SWITCH",
            "Используйте on или off.",
            400,
        )

    value = args[0].lower()

    if value == "on":
        return True

    if value == "off":
        return False

    raise auth.AuthError(
        "INVALID_SWITCH",
        "Используйте on или off.",
        400,
    )


def parse_target_id(args):

    if len(args) != 1:

        raise auth.AuthError(
            "INVALID_TARGET",
            "Укажите Telegram ID пользователя.",
            400,
        )

    return parse_positive_number(
        args[0]
    )


# ============================================================
# ГЛАВНОЕ МЕНЮ
# ============================================================

def command_start(user, args):

    user_id = user["telegram_id"]

    name = display_name(user)

    if (
        args
        and len(args) == 1
        and args[0].upper().startswith("PATH-")
    ):

        return command_activate(
            user,
            args,
        )

    if not auth.has_access(user):

        text = (

            "🌌 ПУТЬ: БЕСКОНЕЧНАЯ RPG\n"

            "━━━━━━━━━━━━━━━━━━\n\n"

            f"Привет, {name}!\n\n"

            "Добро пожаловать в мир, "
            "где каждое решение меняет историю.\n\n"

            "Создавай собственных персонажей, "
            "исследуй неизведанные миры, "
            "заводи друзей и определяй свою судьбу.\n\n"

            "🔒 Сейчас доступ предоставляется "
            "по приглашениям.\n\n"

            "Если у тебя уже есть код, "
            "отправь его прямо в этот чат.\n\n"

            "Или используй команду:\n"

            "/activate ТВОЙ_КОД\n\n"

            f"🆔 Твой Telegram ID: {user_id}\n\n"

            "📖 Помощь — /help"

        )

        return {
            "text": text,
        }

    if (
        auth.maintenance_enabled()
        and not auth.is_admin(user_id)
    ):

        return {

            "text": (

                "🛠 Технические работы\n\n"
