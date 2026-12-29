"""Путь: Бесконечная RPG 4.0 — Telegram Bot."""

import hmac
import logging
import re
import sys
import weblogin
from datetime import timezone

import requests
from flask import jsonify, request

import auth
import bot_staff
import bunker
import config
import coop
import progress
import shop
from database import db, get_database_statistics


logger = logging.getLogger(__name__)

API_URL = f"https://api.telegram.org/bot{config.BOT_TOKEN}"
PAGE_SIZE = 8

PLAYER_COMMANDS = {
    "start": "🏠 Главное меню",
    "play": "🎮 Начать игру",
    "profile": "👤 Мой профиль",
    "stories": "📚 Мои истории",
    "stats": "📊 Статистика",
    "activate": "🔑 Активировать код",
    "settings": "⚙️ Настройки",
    "notifications": "🔔 Уведомления",
    "status": "🌐 Состояние сервера",
    "id": "🆔 Мой Telegram ID",
    "invite": "👥 Пригласить друга",
    "help": "📖 Помощь",
}

ADMIN_COMMANDS = {
    "admin": "👑 Администрирование",
    "newcode": "🎟 Создать приглашение",
    "codes": "🔑 Пригласительные коды",
    "revoke": "❌ Отозвать приглашение",
    "users": "👥 Пользователи",
    "info": "🔍 Информация об игроке",
    "allow": "✅ Выдать доступ",
    "deny": "🔒 Отозвать доступ",
    "block": "🚫 Заблокировать игрока",
    "unblock": "🔓 Разблокировать игрока",
    "server": "📈 Статистика сервера",
    "maintenance": "🛠 Технические работы",
    "registration": "🚪 Регистрация",
    "limits": "⚡ Игровые лимиты",
    **bot_staff.COMMANDS,
}


# ============================================================
# Telegram Bot API
# ============================================================

class TelegramError(Exception):
    pass


def telegram_api(method, payload=None):
    try:
        response = requests.post(
            f"{API_URL}/{method}",
            json=payload or {},
            timeout=(5, 15),
            allow_redirects=False,
        )
        data = response.json()
    except (requests.RequestException, ValueError):
        logger.error("Ошибка соединения с Telegram: %s", method)
        raise TelegramError(method) from None

    if not isinstance(data, dict) or not data.get("ok"):
        logger.error(
            "Ошибка Telegram API: %s, HTTP %s",
            method,
            response.status_code,
        )
        raise TelegramError(method)

    return data.get("result")


def send_message(chat_id, text, keyboard=None, protect=False):
    payload = {
        "chat_id": chat_id,
        "text": str(text)[:3900],
        "protect_content": protect,
        "link_preview_options": {"is_disabled": True},
    }

    if keyboard:
        payload["reply_markup"] = {"inline_keyboard": keyboard}

    return telegram_api("sendMessage", payload)


def answer_callback(callback_id):
    try:
        telegram_api(
            "answerCallbackQuery",
            {"callback_query_id": callback_id},
        )
    except TelegramError:
        logger.warning("Не удалось подтвердить нажатие кнопки")


def button(text, action):
    return {"text": text, "callback_data": action}


def game_button():
    return {
        "text": "🎮 Начать игру",
        "web_app": {"url": config.WEB_APP_URL},
    }


def back_keyboard():
    return [[button("◀️ Главное меню", "start")]]


def back_admin_keyboard():
    return [[button("◀️ Панель управления", "admin")]]


def format_date(value):
    if value is None:
        return "Бессрочно"
    return value.astimezone(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")


def clean_text(value, limit=70):
    return " ".join(str(value or "").split())[:limit]


def player_name(user):
    return clean_text(
        user.get("first_name") or user.get("username") or "Путешественник"
    )


def account_status(user):
    if auth.is_admin(user["telegram_id"]):
        return "👑 Владелец"
    if auth.user_is_blocked(user):
        return "🚫 Заблокирован"
    if auth.has_access(user):
        return "✅ Доступ открыт"
    return "🔒 Ожидает приглашения"


def positive_number(value, maximum=auth.MAX_TELEGRAM_ID):
    if not re.fullmatch(r"[0-9]{1,19}", str(value)):
        raise auth.AuthError("INVALID_NUMBER", "Укажите правильное число.", 400)

    number = int(value)

    if not 1 <= number <= maximum:
        raise auth.AuthError(
            "INVALID_NUMBER",
            f"Укажите число от 1 до {maximum}.",
            400,
        )

    return number


def get_page(args):
    if not args:
        return 1

    if len(args) != 1:
        raise auth.AuthError("INVALID_PAGE", "Неверный номер страницы.", 400)

    return positive_number(args[0], 100000)


def get_target(args):
    if len(args) != 1:
        raise auth.AuthError(
            "INVALID_ID",
            "Укажите Telegram ID пользователя.",
            400,
        )

    return positive_number(args[0])


def pagination(command, page, has_next, admin=False):
    row = []

    if page > 1:
        row.append(button("⬅️ Назад", f"{command} {page - 1}"))

    if has_next:
        row.append(button("Далее ➡️", f"{command} {page + 1}"))

    keyboard = [row] if row else []
    keyboard.extend(back_admin_keyboard() if admin else back_keyboard())

    return keyboard


# ============================================================
# Главное меню
# ============================================================

def show_main_menu(user):
    uid = user["telegram_id"]
    name = player_name(user)
    admin = auth.is_admin(uid)

    if not auth.has_access(user):
        text = (
            "🌌 ПУТЬ: БЕСКОНЕЧНАЯ RPG\n"
            "━━━━━━━━━━━━━━━━━━\n\n"
            f"Привет, {name}!\n\n"
            "Здесь начинается твоя собственная история.\n\n"
            "🔒 Доступ предоставляется по приглашениям.\n\n"
            "Отправь полученный код в этот чат, "
            "чтобы открыть игровой мир.\n\n"
            f"🆔 Твой ID: {uid}"
        )

        keyboard = [
            [button("🔑 Активировать код", "activate")],
            [button("🆔 Мой ID", "id"), button("📖 Помощь", "help")],
        ]

        return send_message(uid, text, keyboard)

    if not admin and auth.maintenance_enabled():
        return send_message(
            uid,
            "🛠 Технические работы\n\n"
            "Сейчас мы улучшаем игровой мир.\n"
            "Попробуй вернуться немного позже.",
            [[button("🔄 Проверить состояние", "status")]],
        )

    text = (
        "🌌 ПУТЬ: БЕСКОНЕЧНАЯ RPG\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Добро пожаловать, {name}!\n\n"
        "Здесь ты пишешь, что делает герой, а ИИ-мастер отвечает, "
        "что из этого вышло.\n\n"
        "🎲 Проверки кубика d20\n"
        "🎒 Характеристики и инвентарь\n"
        "🖼 Иллюстрации к сценам\n"
        "👥 Игра вдвоём и втроём\n\n"
        "Нажми «Начать игру» 👇"
    )

    keyboard = [
        [game_button()],
        [button("👤 Профиль", "profile"), button("📚 Истории", "stories")],
        [button("📊 Статистика", "stats"), button("⚙️ Настройки", "settings")],
        [button("👥 Пригласить друга", "invite"), button("📖 Помощь", "help")],
        [button("🌐 Сервер", "status")],
    ]

    if admin:
        text += "\n\n👑 Режим владельца активен"
        keyboard.append([button("👑 Администрирование", "admin")])

    return send_message(uid, text, keyboard)


# ============================================================
# Профиль и статистика
# ============================================================

def show_profile(user):
    uid = user["telegram_id"]
    stats = auth.get_user_statistics(uid)
    limits = auth.get_user_limits(uid)

    username = user.get("username")
    username = f"@{username}" if username else "Не указан"

    text = (
        "👤 ПРОФИЛЬ ИГРОКА\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Имя: {player_name(user)}\n"
        f"Telegram: {username}\n"
        f"ID: {uid}\n\n"
        f"Статус: {account_status(user)}\n\n"
        f"📚 Историй: {stats['stories']}/{limits['max_stories']}\n"
        f"🎲 Игровых ходов: {stats['total_turns']}\n"
        f"🏆 Достижений: {stats['achievements']}\n"
        f"⭐ Избранных: {stats['favorite_stories']}\n\n"
        f"⚡ Запросов ИИ: {stats['ai_requests_today']}"
        f"/{limits['daily_ai_limit']}\n\n"
        f"📅 Регистрация:\n{format_date(user['created_at'])}"
    )

    keyboard = [
        [button("📊 Статистика", "stats"), button("⚙️ Настройки", "settings")],
        *back_keyboard(),
    ]

    return send_message(uid, text, keyboard)


def show_stats(user):
    auth.require_access(user)

    uid = user["telegram_id"]
    stats = auth.get_user_statistics(uid)
    limits = auth.get_user_limits(uid)

    remaining = max(
        0,
        limits["daily_ai_limit"] - stats["ai_requests_today"],
    )

    text = (
        "📊 ЛИЧНАЯ СТАТИСТИКА\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"📚 Историй: {stats['stories']}\n"
        f"⭐ Избранных: {stats['favorite_stories']}\n"
        f"📦 В архиве: {stats['archived_stories']}\n"
        f"🗑 В корзине: {stats['deleted_stories']}\n\n"
        f"🎲 Игровых ходов: {stats['total_turns']}\n"
        f"🏆 Достижений: {stats['achievements']}\n\n"
        "🧠 Использование ИИ\n\n"
        f"Сегодня: {stats['ai_requests_today']}\n"
        f"Личный лимит: {limits['daily_ai_limit']}\n"
        f"Осталось по личному лимиту: {remaining}\n\n"
        "Сброс счётчика: 00:00 UTC.\n"
        "Также действуют общие квоты сервера и модели."
    )

    return send_message(uid, text, back_keyboard())


def show_stories(user, args):
    auth.require_game_available(user)

    uid = user["telegram_id"]
    page = get_page(args)
    offset = (page - 1) * PAGE_SIZE

    with db() as conn:
        stories = conn.execute(
            """
            SELECT title, total_turns, current_location,
                   is_favorite, updated_at
            FROM rpg_stories
            WHERE owner_id = %s
              AND deleted_at IS NULL
              AND is_archived = FALSE
            ORDER BY is_favorite DESC, updated_at DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            (uid, PAGE_SIZE + 1, offset),
        ).fetchall()

    lines = ["📚 МОИ ИСТОРИИ", "━━━━━━━━━━━━━━━━━━", f"Страница: {page}", ""]

    if not stories:
        lines.append("На этой странице пока нет облачных историй.")

    for index, story in enumerate(stories[:PAGE_SIZE], start=offset + 1):
        icon = "⭐" if story["is_favorite"] else "📖"
        location = clean_text(story["current_location"]) or "Неизвестно"

        lines.extend([
            f"{icon} {index}. {clean_text(story['title'])}",
            f"🎲 Ходов: {story['total_turns']}",
            f"📍 {location}",
            f"🕒 {format_date(story['updated_at'])}",
            "",
        ])

    keyboard = [[game_button()]]
    keyboard.extend(pagination("stories", page, len(stories) > PAGE_SIZE))

    return send_message(uid, "\n".join(lines), keyboard)


# ============================================================
# Активация приглашений
# ============================================================

def activate_invite(user, args):
    uid = user["telegram_id"]

    if auth.has_access(user):
        return send_message(
            uid,
            "✅ У тебя уже есть доступ к игре.",
            back_keyboard(),
        )

    if len(args) != 1:
        return send_message(
            uid,
            "🔑 АКТИВАЦИЯ ДОСТУПА\n\n"
            "Отправь свой пригласительный код в этот чат.\n\n"
            "Формат:\nPATH-XXXXX-XXXXX-XXXXX",
            back_keyboard(),
        )

    auth.redeem_invite(uid, args[0])

    return send_message(
        uid,
        "🎉 ДОСТУП ОТКРЫТ!\n\n"
        "Поздравляем! Приглашение активировано.\n\n"
        "Доступ сохранён за твоим Telegram-аккаунтом.\n\n"
        "Добро пожаловать в игровой мир!",
        back_keyboard(),
    )


# ============================================================
# Настройки
# ============================================================

def show_settings(user):
    uid = user["telegram_id"]
    enabled = user["notifications_enabled"]
    limits = auth.get_user_limits(uid)

    status = "Включены" if enabled else "Отключены"
    switch = "off" if enabled else "on"
    label = "🔕 Отключить уведомления" if enabled else "🔔 Включить уведомления"

    text = (
        "⚙️ НАСТРОЙКИ\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"🔔 Уведомления: {status}\n\n"
        f"📚 Максимум историй: {limits['max_stories']}\n"
        f"💾 Точек сохранения: {limits['max_savepoints']}\n"
        f"✍️ Длина действия: {limits['max_action_length']} символов\n\n"
        "Подписка на новости игры добровольная."
    )

    keyboard = [
        [button(label, f"notifications {switch}")],
        *back_keyboard(),
    ]

    return send_message(uid, text, keyboard)


def show_status(user):
    uid = user["telegram_id"]
    maintenance = auth.maintenance_enabled()
    registration = auth.registration_is_open()

    status = "🛠 Технические работы" if maintenance else "🟢 Сервер отвечает"
    access = "Открытая" if registration else "По приглашениям"

    text = (
        "🌐 СОСТОЯНИЕ СЕРВЕРА\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Сервер: {status}\n"
        "PostgreSQL: 🟢 Доступна\n"
        f"Регистрация: {access}\n"
        f"Версия: {config.APP_VERSION}\n\n"
        "Доступность генерации ИИ проверяется отдельно."
    )

    return send_message(uid, text, back_keyboard())


def show_invite_friend(user):
    auth.require_access(user)

    uid = user["telegram_id"]
    data = progress.referral_summary(uid)
    name = telegram_api("getMe").get("username")

    return send_message(
        uid,
        "👥 ПРИГЛАСИ ДРУГА\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Твоя ссылка:\nhttps://t.me/{name}?start={data['code']}\n\n"
        f"Друзей: {data['invited']}, их друзей: "
        f"{data['invited_indirect']}\n"
        f"Баллов: {data['points']} (тратятся в магазине)\n\n"
        "Чтобы играть, другу всё равно нужен код приглашения от владельца.",
        back_keyboard(),
    )


def show_help(user):
    uid = user["telegram_id"]

    text = (
        "📖 КАК ИГРАТЬ\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "1. Открой игру и создай историю: кто герой, где он и что "
        "происходит.\n"
        "2. Пиши действия своими словами или выбирай из вариантов.\n"
        "3. 🎲 Кубик: выбери характеристику, и следующее действие "
        "пройдёт проверку.\n"
        "4. 🎒 Герой: здоровье, энергия, предметы и зелья.\n"
        "5. 👥 В шапке истории позови друзей в совместную игру.\n\n"
        "КОМАНДЫ\n"
        "/play — начать игру\n"
        "/stories — мои истории\n"
        "/profile — профиль и /stats — статистика\n"
        "/invite — пригласить друга\n"
        "/activate — ввести код приглашения\n"
        "/settings — настройки и уведомления\n"
        "/paysupport — вопросы об оплате\n\n"
        "🔐 Не передавай другим людям данные своего аккаунта."
    )

    if auth.is_admin(uid):
        text += "\n\n👑 /admin — Панель управления"

    return send_message(uid, text, back_keyboard())


# ============================================================
# Панель администратора
# ============================================================

def show_admin(user):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    stats = get_database_statistics()
    maintenance = auth.maintenance_enabled()
    registration = auth.registration_is_open()

    text = (
        "👑 ПАНЕЛЬ УПРАВЛЕНИЯ\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"👥 Пользователей: {stats['total_users']}\n"
        f"✅ С доступом: {stats['active_accounts']}\n"
        f"🟢 Активность за 15 мин: {stats['recently_active']}\n"
        f"🚫 Заблокировано: {stats['blocked_users']}\n"
        f"📚 Историй: {stats['total_stories']}\n"
        f"🎟 Активных кодов: {stats['active_invites']}\n\n"
        f"🧠 Запросов ИИ: {stats['ai_requests_today']}"
        f"/{config.GLOBAL_DAILY_AI_LIMIT}\n\n"
        f"🛠 Техработы: {'Включены' if maintenance else 'Выключены'}\n"
        f"🚪 Регистрация: {'Открыта' if registration else 'Закрыта'}"
    )

    keyboard = [
        [button("🎟 Новый код", "invite_menu"), button("🔑 Мои коды", "codes")],
        [button("👥 Игроки", "users"), button("📈 Сервер", "server")],
        [button("⚡ Лимиты", "limits"), button("🛠 Техработы", "maintenance")],
        [button("🚪 Регистрация", "registration")],
        [button("🛡 Помощники", "admins"), button("📜 Журнал", "log")],
        [button("🩺 Диагностика", "diag"), button("💾 Копия базы", "backup")],
        [button("🔄 Обновить", "admin")],
        *back_keyboard(),
    ]

    return send_message(uid, text, keyboard, protect=True)


def show_invite_menu(user):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    text = (
        "🎟 СОЗДАНИЕ ПРИГЛАШЕНИЯ\n\n"
        "Выбери количество активаций.\n\n"
        f"Срок по умолчанию: {config.INVITE_EXPIRATION_DAYS} дней.\n\n"
        "Для собственных параметров:\n"
        "/newcode 10 30\n\n"
        "10 активаций на 30 дней."
    )

    keyboard = [
        [button("👤 На 1 игрока", "newcode 1")],
        [button("👥 На 5 игроков", "newcode 5")],
        [button("👥 На 10 игроков", "newcode 10")],
        [button("👥 На 25 игроков", "newcode 25")],
        [button("🌍 На 50 игроков", "newcode 50")],
        *back_admin_keyboard(),
    ]

    return send_message(uid, text, keyboard)


def create_invite(user, args):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    if len(args) > 2:
        return send_message(uid, "Использование: /newcode 5 30")

    uses = positive_number(args[0], config.INVITE_MAX_USES) if args else None
    days = positive_number(args[1], 365) if len(args) == 2 else None

    invite = auth.create_invite(uid, uses, days)

    text = (
        "🎟 ПРИГЛАШЕНИЕ СОЗДАНО\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Номер: #{invite['id']}\n\n"
        f"🔑 {invite['code']}\n\n"
        f"Активаций: {invite['max_uses']}\n"
        f"Действует до:\n{format_date(invite['expires_at'])}\n\n"
        "Сохрани код. Полностью получить его повторно "
        "из базы данных нельзя."
    )

    keyboard = [
        [button("🎟 Создать ещё", "invite_menu")],
        [button("🔑 Список кодов", "codes")],
        *back_admin_keyboard(),
    ]

    return send_message(uid, text, keyboard)


def show_invites(user, args):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    page = get_page(args)
    offset = (page - 1) * PAGE_SIZE
    invites = auth.list_invites(uid, PAGE_SIZE + 1, offset)

    labels = {
        "active": "🟢 Активен",
        "expired": "⌛ Истёк",
        "exhausted": "✅ Использован",
        "revoked": "❌ Отозван",
    }

    lines = [
        "🔑 ПРИГЛАШЕНИЯ",
        "━━━━━━━━━━━━━━━━━━",
        f"Страница: {page}",
        "",
    ]

    if not invites:
        lines.append("Приглашений пока нет.")

    for invite in invites[:PAGE_SIZE]:
        status = labels.get(invite["status"], "Неизвестно")

        lines.extend([
            f"#{invite['id']} — {status}",
            str(invite["code_hint"]),
            f"Активаций: {invite['used_count']}/{invite['max_uses']}",
            f"До: {format_date(invite['expires_at'])}",
            "",
        ])

    lines.append("Отозвать код: /revoke НОМЕР")

    keyboard = [[button("🎟 Новый код", "invite_menu")]]
    keyboard.extend(pagination("codes", page, len(invites) > PAGE_SIZE, True))

    return send_message(uid, "\n".join(lines), keyboard, protect=True)


# ============================================================
# Управление пользователями
# ============================================================

def show_users(user, args):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    page = get_page(args)
    offset = (page - 1) * PAGE_SIZE
    users = auth.list_users(uid, PAGE_SIZE + 1, offset)

    text = (
        "👥 ПОЛЬЗОВАТЕЛИ\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Страница: {page}\n\n"
        "Нажми на игрока, чтобы открыть его профиль."
    )

    if not users:
        text += "\n\nНа этой странице нет пользователей."

    keyboard = []

    for player in users[:PAGE_SIZE]:
        target = player["telegram_id"]

        if auth.is_admin(target):
            icon = "👑"
        elif auth.user_is_blocked(player):
            icon = "🚫"
        elif auth.has_access(player):
            icon = "✅"
        else:
            icon = "🔒"

        label = f"{icon} {player_name(player)[:28]} · {target}"
        keyboard.append([button(label, f"info {target}")])

    keyboard.extend(pagination("users", page, len(users) > PAGE_SIZE, True))

    return send_message(uid, text, keyboard, protect=True)


def show_user_info(user, args):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    target_id = get_target(args)
    target = auth.get_user(target_id)

    if not target:
        return send_message(uid, "Пользователь не найден.", back_admin_keyboard())

    stats = auth.get_user_statistics(target_id)
    username = target.get("username") or "Не указан"

    text = (
        "🔍 ИНФОРМАЦИЯ ОБ ИГРОКЕ\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Имя: {player_name(target)}\n"
        f"Telegram: {username}\n"
        f"ID: {target_id}\n"
        f"Статус: {account_status(target)}\n\n"
        f"📚 Историй: {stats['stories']}\n"
        f"🎲 Ходов: {stats['total_turns']}\n"
        f"🏆 Достижений: {stats['achievements']}\n"
        f"🧠 Запросов ИИ: {stats['ai_requests_today']}\n\n"
        f"Регистрация:\n{format_date(target['created_at'])}\n\n"
        f"Последняя активность:\n{format_date(target['last_seen'])}"
    )

    keyboard = []

    if auth.user_is_blocked(target):
        text += (
            f"\n\n🚫 До: {format_date(target['blocked_until'])}"
            f"\nПричина: {target.get('block_reason') or 'Не указана'}"
        )

    if not auth.is_admin(target_id):
        keyboard.append([
            button("✅ Выдать доступ", f"confirm allow {target_id}"),
            button("🔒 Отозвать", f"confirm deny {target_id}"),
        ])

        if auth.user_is_blocked(target):
            keyboard.append([
                button("🔓 Разблокировать", f"confirm unblock {target_id}")
            ])
        else:
            keyboard.append([
                button("🚫 Блокировка", f"confirm block {target_id}")
            ])

    keyboard.append([button("👥 Игроки", "users")])
    keyboard.extend(back_admin_keyboard())

    return send_message(uid, text, keyboard, protect=True)


def confirm_admin_action(user, args):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    labels = {
        "allow": "Выдать доступ",
        "deny": "Отозвать доступ",
        "block": "Заблокировать бессрочно",
        "unblock": "Разблокировать",
    }

    if len(args) != 2 or args[0] not in labels:
        return send_message(uid, "Некорректное действие.")

    action = args[0]
    target = positive_number(args[1])

    if auth.is_admin(target):
        return send_message(uid, "Нельзя изменять доступ владельца.")

    text = (
        "⚠️ ПОДТВЕРЖДЕНИЕ\n\n"
        f"Действие: {labels[action]}\n"
        f"Telegram ID: {target}\n\n"
        "Подтвердить действие?"
    )

    keyboard = [
        [button("✅ Подтвердить", f"{action} {target}")],
        [button("❌ Отмена", f"info {target}")],
    ]

    return send_message(uid, text, keyboard, protect=True)


def manage_user(user, command, args):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    if command == "block":
        if not args:
            return send_message(
                uid,
                "/block ID — Бессрочно\n"
                "/block ID 24 — На сутки\n"
                "/block ID 24 Причина",
            )

        target = positive_number(args[0])
        rest = args[1:]
        hours = None

        if rest and re.fullmatch(r"[0-9]+", rest[0]):
            hours = positive_number(rest[0], 87600)
            rest = rest[1:]

        reason = " ".join(rest) or None
        result = auth.block_user(uid, target, reason, hours)

        text = (
            f"🚫 Пользователь {target} заблокирован.\n"
            f"До: {format_date(result['blocked_until'])}"
        )

    else:
        target = get_target(args)

        if command == "allow":
            result = auth.grant_access(uid, target)
            text = f"✅ Доступ выдан: {target}"

            if auth.user_is_blocked(result):
                text += "\nБлокировка остаётся активной."

        elif command == "deny":
            auth.revoke_access(uid, target)
            text = f"🔒 Доступ отозван: {target}"

            if auth.registration_is_open():
                text += "\n⚠️ При открытой регистрации доступ вернётся при входе."

        elif command == "unblock":
            auth.unblock_user(uid, target)
            text = f"🔓 Пользователь разблокирован: {target}"

        else:
            return send_message(uid, "Неизвестное действие.")

    keyboard = [
        [button("👤 Открыть профиль", f"info {target}")],
        *back_admin_keyboard(),
    ]

    return send_message(uid, text, keyboard, protect=True)


# ============================================================
# Управление сервером
# ============================================================

def show_server(user):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    stats = get_database_statistics()

    text = (
        "📈 СТАТИСТИКА СЕРВЕРА\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        f"Версия: {config.APP_VERSION}\n"
        "PostgreSQL: 🟢 Доступна\n\n"
        "👥 ПОЛЬЗОВАТЕЛИ\n\n"
        f"Всего: {stats['total_users']}\n"
        f"С доступом: {stats['active_accounts']}\n"
        f"Активность за 15 минут: {stats['recently_active']}\n"
        f"Заблокировано: {stats['blocked_users']}\n\n"
        "📚 ИГРОВОЙ МИР\n\n"
        f"Историй: {stats['total_stories']}\n"
        f"Сообщений: {stats['total_messages']}\n"
        f"Персонажей: {stats['total_characters']}\n"
        f"Медиафайлов: {stats['total_media']}\n\n"
        "🧠 ИСКУССТВЕННЫЙ ИНТЕЛЛЕКТ\n\n"
        f"Запросов сегодня: {stats['ai_requests_today']}\n"
        f"Внутренний лимит: {config.GLOBAL_DAILY_AI_LIMIT}\n\n"
        f"🎟 Активных кодов: {stats['active_invites']}"
    )

    keyboard = [
        [button("🔄 Обновить", "server")],
        *back_admin_keyboard(),
    ]

    return send_message(uid, text, keyboard, protect=True)


def show_limits(user):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    text = (
        "⚡ ЛИМИТЫ ИГРЫ\n"
        "━━━━━━━━━━━━━━━━━━\n\n"
        "👤 Игроки\n"
        f"Историй: {config.MAX_STORIES_PER_USER}\n"
        f"Длина действия: {config.MAX_ACTION_LENGTH}\n"
        f"Запросов ИИ в день: {config.USER_DAILY_AI_LIMIT}\n\n"
        "👑 Владелец\n"
        f"Историй: {config.MAX_STORIES_ADMIN}\n"
        f"Длина действия: {config.MAX_ADMIN_ACTION_LENGTH}\n"
        f"Запросов ИИ в день: {config.ADMIN_DAILY_AI_LIMIT}\n\n"
        "🌍 Сервер\n"
        f"Запросов ИИ в день: {config.GLOBAL_DAILY_AI_LIMIT}\n"
        f"Одновременных генераций: {config.AI_MAX_CONCURRENT_REQUESTS}\n"
        f"Размер очереди: {config.AI_MAX_QUEUE_SIZE}\n\n"
        "💾 Истории\n"
        f"Персонажей: {config.MAX_CHARACTERS_PER_STORY}\n"
        f"Предметов: {config.MAX_INVENTORY_ITEMS}\n"
        f"Точек сохранения: {config.MAX_SAVEPOINTS_PER_STORY}\n\n"
        "Это внутренние настройки игры, а не подтверждённые "
        "квоты бесплатного тарифа Google."
    )

    return send_message(uid, text, back_admin_keyboard())


def manage_server_setting(user, command, args):
    uid = user["telegram_id"]
    auth.require_admin(uid)

    if command == "maintenance":
        title = "🛠 Технические работы"
        getter = auth.maintenance_enabled
        setter = auth.set_maintenance_mode
    else:
        title = "🚪 Открытая регистрация"
        getter = auth.registration_is_open
        setter = auth.set_registration_open

    if args:
        if len(args) != 1 or args[0] not in ("on", "off"):
            return send_message(uid, f"Использование: /{command} on или off")

        setter(uid, args[0] == "on")

    enabled = getter()
    status = "🟢 Включено" if enabled else "🔴 Выключено"
    next_value = "off" if enabled else "on"
    label = "Выключить" if enabled else "Включить"

    text = f"{title}\n\nТекущее состояние: {status}"

    if command == "registration":
        text += (
            "\n\nПри открытой регистрации новые игроки "
            "смогут входить без приглашений."
        )

    keyboard = [
        [button(label, f"{command} {next_value}")],
        *back_admin_keyboard(),
    ]

    return send_message(uid, text, keyboard)


# ============================================================
# Обработка команд и кнопок
# ============================================================

def dispatch(user, command, args):
    uid = user["telegram_id"]

    admin_actions = set(ADMIN_COMMANDS) | {"invite_menu", "confirm"}

    if command in admin_actions:
        auth.require_admin(uid)

    if command == "login":
        auth.require_not_blocked(user)
        return send_message(
            uid,
            "🖥 Код для входа в браузере или программе для ПК:\n\n"
            f"{weblogin.issue_code(uid)}\n\n"
            "Действует 5 минут, один раз. Никому его не отправляй: "
            "по нему открывается твой аккаунт.\n"
            "Выйти на всех устройствах: /logout",
            protect=True,
        )

    if command == "logout":
        weblogin.logout_all(uid)
        return send_message(uid, "🔒 Все входы вне Telegram завершены.")

    if command == "id":
        return send_message(uid, f"🆔 Твой Telegram ID:\n\n{uid}")

    if command == "refund":
        auth.require_admin(uid)

        if uid != config.ADMIN_ID:
            return send_message(uid, "⚠️ Возвраты делает только владелец.")

        return refund_payment(uid, args)

    # Помощь по оплате доступна всем, даже заблокированным.
    if command == "paysupport":
        return send_message(
            uid,
            "💫 Оплата звёздами\n\n"
            "Если покупка не появилась или нужен возврат, напиши владельцу "
            f"бота и укажи свой ID: {uid}.\n"
            "Возврат делается в те же Telegram Stars.",
        )

    auth.require_not_blocked(user)

    if command == "start":
        if len(args) == 1 and args[0].upper().startswith("PATH-"):
            return activate_invite(user, args)

        table = bunker.parse_code(args[0]) if len(args) == 1 else None

        if table and auth.has_access(user):
            return send_message(
                uid,
                "☢ Тебя зовут за стол «Бункера».",
                [[{
                    "text": "🎮 Сесть за стол",
                    "web_app": {"url": f"{config.WEB_APP_URL}?bunker={table}"},
                }]],
            )

        code = coop.parse_code(args[0]) if len(args) == 1 else None

        if code and auth.has_access(user):
            return send_message(
                uid,
                "👥 Тебя зовут в совместную историю.",
                [[{
                    "text": "🎮 Присоединиться",
                    "web_app": {"url": f"{config.WEB_APP_URL}?coop={code}"},
                }]],
            )

        if len(args) == 1:
            try:
                progress.record_referral(uid, progress.parse_referrer(args[0]))
            except Exception as exc:
                logger.warning("Реферал не засчитан: %s", type(exc).__name__)

        return show_main_menu(user)

    if command == "play":
        auth.require_game_available(user)

        return send_message(
            uid,
            "🎮 Твоя история начинается здесь.\n\n"
            "Нажми кнопку, чтобы открыть игровой мир.",
            [[game_button()], *back_keyboard()],
        )

    if command == "profile":
        return show_profile(user)

    if command == "stats":
        return show_stats(user)

    if command == "stories":
        return show_stories(user, args)

    if command == "activate":
        return activate_invite(user, args)

    if command == "settings":
        return show_settings(user)

    if command == "notifications":
        if args:
            if len(args) != 1 or args[0] not in ("on", "off"):
                return send_message(uid, "/notifications on или off")

            enabled = args[0] == "on"
            auth.set_notifications(uid, enabled)
            user["notifications_enabled"] = enabled

        return show_settings(user)

    if command in bot_staff.COMMANDS:
        return bot_staff.handle(sys.modules[__name__], user, command, args)

    if command == "invite":
        return show_invite_friend(user)

    if command == "help":
        return show_help(user)

    if command == "status":
        return show_status(user)

    if command == "admin":
        return show_admin(user)

    if command == "invite_menu":
        return show_invite_menu(user)

    if command == "newcode":
        return create_invite(user, args)

    if command == "codes":
        return show_invites(user, args)

    if command == "revoke":
        invite_id = get_target(args)
        auth.revoke_invite(uid, invite_id)

        return send_message(
            uid,
            f"❌ Приглашение #{invite_id} отозвано.\n\n"
            "Ранее выданный доступ сохраняется.",
            back_admin_keyboard(),
        )

    if command == "users":
        return show_users(user, args)

    if command == "info":
        return show_user_info(user, args)

    if command == "confirm":
        return confirm_admin_action(user, args)

    if command in ("allow", "deny", "block", "unblock"):
        return manage_user(user, command, args)

    if command == "server":
        return show_server(user)

    if command == "limits":
        return show_limits(user)

    if command in ("maintenance", "registration"):
        return manage_server_setting(user, command, args)

    if command == "unknown" and auth.has_access(user):
        return send_message(
            uid,
            "✍️ Действия героя пишутся внутри игры, а не в этот чат.",
            [[game_button()], *back_keyboard()],
        )

    return send_message(
        uid,
        "🌌 Неизвестная команда.\n\n"
        "Используй /help или открой главное меню.",
        back_keyboard(),
    )


def process_update(update):
    callback = update.get("callback_query")

    if isinstance(callback, dict):
        sender = callback.get("from")
        message = callback.get("message")
        text = callback.get("data")

        if not isinstance(message, dict):
            return

        if not isinstance(text, str) or len(text) > 64:
            return

        callback_id = callback.get("id")

        if isinstance(callback_id, str):
            answer_callback(callback_id)

        parts = text.strip().split()

    else:
        message = update.get("message")

        if not isinstance(message, dict):
            return

        sender = message.get("from")
        text = message.get("text")

        if not isinstance(text, str) or len(text) > 4096:
            return

        text = text.strip()

        if text.upper().startswith("PATH-"):
            parts = ["activate", text]
        elif text.startswith("/"):
            parts = text[1:].split()

            if parts:
                parts[0] = parts[0].split("@", 1)[0]
        else:
            parts = ["unknown"]

    if not parts or not isinstance(sender, dict):
        return

    chat = message.get("chat")

    if not isinstance(chat, dict) or chat.get("type") != "private":
        return

    uid = sender.get("id")

    if type(uid) is not int or chat.get("id") != uid:
        return

    if sender.get("is_bot"):
        return

    try:
        auth.validate_telegram_id(uid)

        allowed = auth.check_rate_limit(
            scope_key=f"telegram:{uid}",
            action="bot_commands",
            limit=90 if auth.is_admin(uid) else 30,
            window_seconds=60,
        )

        if not allowed:
            return

        user = auth.register_user(sender)
        command = parts[0].lower()
        args = parts[1:]

        dispatch(user, command, args)

    except auth.AuthError as exc:
        send_message(uid, f"⚠️ {exc.message}", back_keyboard())


# ============================================================
# Платежи Telegram Stars
# ============================================================

def refund_payment(uid, args):
    payment = shop.find_payment(args[0]) if len(args) == 1 else None

    if not payment:
        return send_message(uid, "Формат: /refund ID_платежа")

    telegram_api(
        "refundStarPayment",
        {
            "user_id": payment["user_id"],
            "telegram_payment_charge_id": args[0],
        },
    )
    shop.remove_payment(args[0])

    return send_message(uid, f"✅ Возвращено {payment['stars']} ⭐")


def answer_pre_checkout(query):
    sender = query.get("from") or {}
    uid = sender.get("id")

    try:
        error = shop.check_payment(
            uid,
            query.get("invoice_payload"),
            query.get("currency"),
            query.get("total_amount"),
        )
    except Exception as exc:
        logger.error("Проверка платежа: %s", type(exc).__name__)
        error = "Сервис временно недоступен. Попробуй позже."

    payload = {"pre_checkout_query_id": query.get("id"), "ok": error is None}

    if error:
        payload["error_message"] = error

    telegram_api("answerPreCheckoutQuery", payload)


def accept_payment(message):
    """True, если покупка записана или это не наш платёж."""

    payment = message["successful_payment"]
    uid = (message.get("from") or {}).get("id")

    try:
        recorded = shop.record_payment(
            uid,
            payment.get("invoice_payload"),
            payment.get("telegram_payment_charge_id"),
            payment.get("total_amount"),
        )
    except Exception as exc:
        logger.error("Платёж не записан: %s", type(exc).__name__)
        return False

    if recorded:
        try:
            send_message(uid, "✅ Оплата получена. Покупка доступна в магазине.")
            send_message(
                config.ADMIN_ID,
                f"💫 Покупка: {payment.get('total_amount')} ⭐, игрок {uid}\n"
                f"Возврат: /refund {payment.get('telegram_payment_charge_id')}",
            )
        except TelegramError:
            logger.warning("Не удалось отправить подтверждение оплаты")
    else:
        logger.error("Неизвестный платёж от %s", uid)

    return True


# ============================================================
# Защита от повторных обновлений
# ============================================================

def claim_update(update_id):
    with db() as conn:
        row = conn.execute(
            """
            INSERT INTO rpg_telegram_updates (
                update_id, status, lease_until
            )
            VALUES (
                %s, 'processing', NOW() + INTERVAL '3 minutes'
            )
            ON CONFLICT (update_id) DO NOTHING
            RETURNING update_id
            """,
            (update_id,),
        ).fetchone()

        if row:
            return "claimed"

        existing = conn.execute(
            """
            SELECT status, lease_until > NOW() AS busy
            FROM rpg_telegram_updates
            WHERE update_id = %s
            """,
            (update_id,),
        ).fetchone()

        if existing and existing["status"] == "processing":
            if existing["busy"]:
                return "busy"

            conn.execute(
                """
                UPDATE rpg_telegram_updates
                SET status = 'failed',
                    processed_at = NOW(),
                    lease_until = NULL
                WHERE update_id = %s
                  AND status = 'processing'
                  AND lease_until <= NOW()
                """,
                (update_id,),
            )

        return "duplicate"


def finish_update(update_id, success):
    with db() as conn:
        conn.execute(
            """
            UPDATE rpg_telegram_updates
            SET status = %s,
                processed_at = NOW(),
                lease_until = NULL
            WHERE update_id = %s
              AND status = 'processing'
            """,
            ("completed" if success else "failed", update_id),
        )


# ============================================================
# Telegram Webhook
# ============================================================

def verify_webhook_secret():
    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token",
        "",
    )

    return bool(
        secret
        and secret.isascii()
        and hmac.compare_digest(secret, config.WEBHOOK_SECRET)
    )


def telegram_webhook():
    if not verify_webhook_secret():
        return jsonify({"ok": False}), 403

    if not request.is_json:
        return jsonify({"ok": False}), 415

    update = request.get_json(silent=True)

    if not isinstance(update, dict):
        return jsonify({"ok": False}), 400

    update_id = update.get("update_id")

    if type(update_id) is not int or not 0 <= update_id <= auth.MAX_TELEGRAM_ID:
        return jsonify({"ok": False}), 400

    query = update.get("pre_checkout_query")

    if isinstance(query, dict):
        try:
            answer_pre_checkout(query)
        except TelegramError:
            logger.warning("Не удалось ответить на проверку платежа")

        return jsonify({"ok": True}), 200

    if "message" not in update and "callback_query" not in update:
        return jsonify({"ok": True}), 200

    message = update.get("message")

    # Оплаченную покупку Telegram должен повторить, пока она не записана.
    if isinstance(message, dict) and isinstance(
        message.get("successful_payment"), dict
    ):
        if accept_payment(message):
            return jsonify({"ok": True}), 200

        return jsonify({"ok": False}), 503

    try:
        state = claim_update(update_id)
    except Exception as exc:
        logger.error("Ошибка регистрации обновления: %s", type(exc).__name__)
        return jsonify({"ok": False}), 503

    if state == "duplicate":
        return jsonify({"ok": True}), 200

    if state == "busy":
        return jsonify({"ok": False}), 503

    success = False

    try:
        process_update(update)
        success = True

    except TelegramError:
        logger.warning("Ошибка доставки ответа Telegram: %s", update_id)

    except Exception as exc:
        logger.error(
            "Ошибка обработки Telegram update %s: %s",
            update_id,
            type(exc).__name__,
        )

    finally:
        try:
            finish_update(update_id, success)
        except Exception as exc:
            logger.error("Ошибка фиксации обновления: %s", type(exc).__name__)

    # Не повторяем автоматически операции с неизвестным результатом.
    return jsonify({"ok": True}), 200


def register_telegram_routes(app):
    app.add_url_rule(
        config.WEBHOOK_PATH,
        endpoint="telegram_webhook",
        view_func=telegram_webhook,
        methods=["POST"],
    )

    logger.info("Маршрут Telegram Webhook зарегистрирован")


# ============================================================
# Первоначальная настройка Telegram
# ============================================================

def configure_bot_commands():
    players = [
        {"command": name, "description": description}
        for name, description in PLAYER_COMMANDS.items()
    ]

    admins = [
        {"command": name, "description": description}
        for name, description in ADMIN_COMMANDS.items()
    ]

    telegram_api(
        "setMyCommands",
        {
            "commands": players,
            "scope": {"type": "all_private_chats"},
        },
    )

    try:
        telegram_api(
            "setMyCommands",
            {
                "commands": players + admins,
                "scope": {
                    "type": "chat",
                    "chat_id": config.ADMIN_ID,
                },
            },
        )
    except TelegramError:
        logger.warning("Не удалось установить персональные команды владельца")


def configure_bot_description():
    """Текст в профиле бота и на пустом экране перед кнопкой «Старт»."""

    telegram_api(
        "setMyDescription",
        {
            "description": (
                "Бесконечная текстовая RPG с ИИ-мастером: любой жанр и "
                "эпоха, кубик d20, инвентарь, картинки и игра с друзьями."
            ),
        },
    )
    telegram_api(
        "setMyShortDescription",
        {"short_description": "Твоя история с ИИ-мастером. Любой мир."},
    )


def configure_menu_button():
    telegram_api(
        "setChatMenuButton",
        {
            "menu_button": {
                "type": "web_app",
                "text": "🎮 Играть",
                "web_app": {"url": config.WEB_APP_URL},
            }
        },
    )


def register_webhook():
    result = telegram_api(
        "setWebhook",
        {
            "url": config.WEBHOOK_URL,
            "secret_token": config.WEBHOOK_SECRET,
            "allowed_updates": [
                "message",
                "callback_query",
                "pre_checkout_query",
            ],
            "max_connections": 4,
            "drop_pending_updates": False,
        },
    )

    if result is not True:
        raise TelegramError("setWebhook")

    logger.info("Telegram Webhook успешно зарегистрирован")
    return True


def get_webhook_status():
    result = telegram_api("getWebhookInfo")

    if not isinstance(result, dict):
        return {"configured": False}

    return {
        "configured": result.get("url") == config.WEBHOOK_URL,
        "pending_updates": result.get("pending_update_count", 0),
        "last_error_date": result.get("last_error_date"),
    }


def setup_telegram_bot(enable_webhook=True):
    info = telegram_api("getMe")

    if not isinstance(info, dict):
        raise TelegramError("getMe")

    logger.info("Telegram-бот подтверждён: @%s", info.get("username"))

    try:
        configure_bot_commands()
    except TelegramError:
        logger.warning("Не удалось обновить команды Telegram")

    try:
        configure_bot_description()
    except TelegramError:
        logger.warning("Не удалось обновить описание бота")

    try:
        configure_menu_button()
    except TelegramError:
        logger.warning("Не удалось обновить кнопку запуска игры")

    if enable_webhook:
        register_webhook()

    logger.info("Настройка Telegram-бота завершена")

    return {
        "id": info.get("id"),
        "username": info.get("username"),
        "webhook_enabled": enable_webhook,
    }
