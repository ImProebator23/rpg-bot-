"""Команды бота для владельца и его помощников."""

import logging
import os

import auth
import backup
import config
import groq
import openrouter
import perks
import shop
import staff
from database import db

logger = logging.getLogger(__name__)

COMMANDS = {
    "admins": "🛡 Помощники",
    "addadmin": "➕ Назначить помощника",
    "deladmin": "➖ Снять помощника",
    "log": "📜 Журнал действий",
    "gift": "🎁 Подарить товар",
    "diag": "🩺 Диагностика",
    "stats": "📊 Сводка по игре",
    "givestars": "⭐ Выдать бонусные звёзды",
    "setlimit": "⚡ Личный лимит ИИ игроку",
    "backup": "💾 Копия базы сейчас",
}


def target_id(args):
    value = args[0] if args else ""

    if not value.isascii() or not value.isdigit() or len(value) > 18:
        raise staff.StaffError("Нужен числовой Telegram ID игрока.")

    return int(value)


def set_staff_menu(bot, user_id, commands):
    """Меню команд в личном чате помощника; не критично при ошибке."""

    scope = {"type": "chat", "chat_id": user_id}

    try:
        if commands is None:
            bot.telegram_api("deleteMyCommands", {"scope": scope})
        else:
            bot.telegram_api(
                "setMyCommands",
                {
                    "scope": scope,
                    "commands": [
                        {"command": name, "description": text}
                        for name, text in commands.items()
                    ],
                },
            )
    except bot.TelegramError:
        logger.warning("Не удалось обновить меню команд помощника")


def notify(bot, user_id, text):
    try:
        bot.send_message(user_id, text)
    except bot.TelegramError:
        logger.warning("Не удалось уведомить пользователя")


def list_text():
    rows = staff.list_admins()
    lines = ["🛡 ПОМОЩНИКИ", "━━━━━━━━━━━━━━━━━━"]
    lines += [
        f"• {row['first_name'] or 'Без имени'} — {row['user_id']}"
        for row in rows
    ] or ["Пока никого."]
    lines += [
        "",
        "Назначить: /addadmin ID",
        "Снять: /deladmin ID",
        "ID человек узнаёт командой /id.",
    ]

    return "\n".join(lines)


def diagnostics():
    try:
        with db() as conn:
            conn.execute("SELECT 1")
        database = "✅ отвечает"
    except Exception:
        database = "❌ не отвечает"

    def mark(flag):
        return "✅ настроен" if flag else "— не настроен"

    return "\n".join([
        "🩺 ДИАГНОСТИКА",
        "━━━━━━━━━━━━━━━━━━",
        f"База данных: {database}",
        f"Gemini: {mark(config.GEMINI_API_KEY)}",
        f"Запасной ИИ (Groq): {mark(groq.configured())}",
        f"Запасной ИИ (OpenRouter): {mark(openrouter.configured())}",
        "Картинки Cloudflare: "
        + mark(os.getenv("CLOUDFLARE_API_TOKEN", "").strip()),
        f"Оплата Stars: {'включена' if shop.stars_enabled() else 'выключена'}",
    ])


def number(value, top):
    if not value.isascii() or not value.isdigit() or int(value) > top:
        raise staff.StaffError(f"Нужно число от 0 до {top}.")

    return int(value)


def statistics():
    shop.ensure_schema()
    queries = (
        ("Игроков", "SELECT COUNT(*) AS n FROM rpg_users"),
        ("Новых за сутки", "SELECT COUNT(*) AS n FROM rpg_users "
         "WHERE created_at > NOW() - INTERVAL '1 day'"),
        ("Историй", "SELECT COUNT(*) AS n FROM rpg_stories "
         "WHERE deleted_at IS NULL"),
        ("Ходов всего", "SELECT COALESCE(SUM(total_turns), 0) AS n "
         "FROM rpg_stories"),
        ("Покупок за ⭐", "SELECT COUNT(*) AS n FROM rpg_purchases "
         "WHERE stars > 0"),
        ("Получено ⭐", "SELECT COALESCE(SUM(stars), 0) AS n "
         "FROM rpg_purchases"),
    )

    with db() as conn:
        lines = [
            f"{title}: {conn.execute(sql).fetchone()['n']}"
            for title, sql in queries
        ]

    return "\n".join(["📊 СВОДКА", "━━━━━━━━━━━━━━━━━━", *lines])


def handle(bot, user, command, args):
    """bot — модуль telegram_bot: через него идут все отправки."""

    uid = user["telegram_id"]
    auth.require_admin(uid)
    back = bot.back_admin_keyboard()

    try:
        if command == "admins":
            return bot.send_message(uid, list_text(), back)

        if command == "addadmin":
            staff.require_owner(uid)
            target = target_id(args)

            if args[1:] != ["yes"]:
                return bot.send_message(
                    uid,
                    f"Назначить {target} помощником?\n\nОн сможет управлять "
                    "игроками, приглашениями, рассылками и настройками "
                    "сервера. Назначать помощников, делать возвраты и брать "
                    "копию базы сможешь только ты.",
                    [[bot.button("✅ Назначить", f"addadmin {target} yes")],
                     *back],
                )

            staff.add_admin(uid, target)
            auth.log_admin_action(uid, "add_admin", target)
            set_staff_menu(
                bot, target, {**bot.PLAYER_COMMANDS, **bot.ADMIN_COMMANDS}
            )
            notify(bot, target, "🛡 Тебя назначили помощником. Команда: /admin")

            return bot.send_message(uid, "✅ Помощник назначен.", back)

        if command == "deladmin":
            target = target_id(args)
            staff.remove_admin(uid, target)
            auth.log_admin_action(uid, "remove_admin", target)
            set_staff_menu(bot, target, None)
            notify(bot, target, "Права помощника сняты.")

            return bot.send_message(uid, "✅ Помощник снят.", back)

        if command == "log":
            lines = ["📜 ПОСЛЕДНИЕ ДЕЙСТВИЯ", "━━━━━━━━━━━━━━━━━━"]
            lines += [
                f"{bot.format_date(row['created_at'])}\n"
                f"{row['admin_id']}: {row['action']}"
                + (f" → {row['target_user_id']}"
                   if row["target_user_id"] else "")
                for row in staff.recent_actions()
            ] or ["Пусто."]

            return bot.send_message(uid, "\n".join(lines), back)

        if command == "gift":
            staff.require_owner(uid)

            if len(args) != 2 or args[1] not in shop.ITEMS:
                raise staff.StaffError(
                    "Формат: /gift ID товар\nТовары: " + ", ".join(shop.ITEMS)
                )

            target = target_id(args)

            if not shop.gift(target, args[1]):
                raise staff.StaffError("Игрок не найден или товар уже есть.")

            auth.log_admin_action(uid, "gift", target, {"item": args[1]})
            notify(bot, target, f"🎁 Тебе подарок: {shop.ITEMS[args[1]][1]}")

            return bot.send_message(uid, "✅ Подарено.", back)

        if command == "diag":
            return bot.send_message(uid, diagnostics(), back)

        if command == "stats":
            return bot.send_message(uid, statistics(), back)

        if command == "givestars":
            staff.require_owner(uid)

            if len(args) != 2:
                raise staff.StaffError("Формат: /givestars ID количество")

            target, amount = target_id(args), number(args[1], 10000)

            if not shop.grant(target, amount):
                raise staff.StaffError("Игрок не найден.")

            auth.log_admin_action(uid, "give_stars", target, {"n": amount})
            notify(bot, target, f"⭐ Тебе начислено бонусных звёзд: {amount}")

            return bot.send_message(uid, "✅ Начислено.", back)

        if command == "setlimit":
            staff.require_owner(uid)

            if len(args) != 2:
                raise staff.StaffError(
                    "Формат: /setlimit ID число (или /setlimit ID off)"
                )

            target = target_id(args)
            value = None if args[1] == "off" \
                else number(args[1], perks.MAX_LIMIT)
            perks.set_limit(target, value)
            auth.log_admin_action(uid, "set_limit", target, {"n": value})

            return bot.send_message(uid, "✅ Лимит изменён.", back)

        staff.require_owner(uid)

        if not backup.send_now():
            raise staff.StaffError("Копия не отправилась, смотри логи Render.")

        return bot.send_message(uid, "✅ Копия отправлена.", back)

    except staff.StaffError as error:
        return bot.send_message(uid, f"⚠️ {error}", back)
