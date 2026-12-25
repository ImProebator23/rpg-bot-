"""Ежедневная копия базы: бот присылает её владельцу в Telegram."""

import gzip
import json
import logging
import threading
from datetime import datetime, timezone

import requests

import config
from database import db

logger = logging.getLogger(__name__)

# Служебные таблицы и коды приглашений в копию не попадают.
TABLES = (
    "rpg_users", "rpg_user_settings", "rpg_stories", "rpg_messages",
    "rpg_characters", "rpg_relationships", "rpg_inventory", "rpg_quests",
    "rpg_memories", "rpg_events", "rpg_savepoints", "rpg_achievements",
    "rpg_sheets", "rpg_referrals", "rpg_purchases", "rpg_rooms",
    "rpg_room_members", "rpg_wars", "rpg_war_players", "rpg_war_turns",
    "rpg_war_dispatches", "rpg_staff",
)

MAX_FILE_BYTES = 45 * 1024 * 1024
CHECK_SECONDS = 3600


def build_backup():
    data = {"created_at": datetime.now(timezone.utc), "tables": {}}

    with db() as conn:
        for table in TABLES:
            exists = conn.execute(
                "SELECT to_regclass(%s) AS name", (table,)
            ).fetchone()["name"]

            if exists:
                # Имя берётся только из постоянного списка TABLES.
                data["tables"][table] = conn.execute(
                    f"SELECT * FROM {table}"
                ).fetchall()

    raw = json.dumps(data, ensure_ascii=False, default=str)

    return gzip.compress(raw.encode("utf-8"))


def send_document(name, content, caption):
    response = requests.post(
        f"https://api.telegram.org/bot{config.BOT_TOKEN}/sendDocument",
        data={"chat_id": config.ADMIN_ID, "caption": caption},
        files={"document": (name, content, "application/gzip")},
        timeout=(5, 120),
        allow_redirects=False,
    )

    return response.status_code == 200 and response.json().get("ok") is True


def claim_day(day):
    with db() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS rpg_backups ("
            "day DATE PRIMARY KEY, "
            "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW())"
        )

        return conn.execute(
            "INSERT INTO rpg_backups (day) VALUES (%s) "
            "ON CONFLICT (day) DO NOTHING RETURNING day",
            (day,),
        ).fetchone() is not None


def release_day(day):
    with db() as conn:
        conn.execute("DELETE FROM rpg_backups WHERE day = %s", (day,))


def send_now():
    """Копия по команде владельца, вне суточного расписания."""

    content = build_backup()

    if len(content) > MAX_FILE_BYTES:
        return False

    return send_document(
        f"rpg-backup-{datetime.now(timezone.utc):%Y-%m-%d-%H%M}.json.gz",
        content,
        "Резервная копия базы. Не пересылайте: внутри данные игроков.",
    )


def run_once():
    """Делает копию не чаще одного раза в сутки. True, если отправлена."""

    day = datetime.now(timezone.utc).date()

    if not claim_day(day):
        return False

    sent = False

    try:
        content = build_backup()

        if len(content) > MAX_FILE_BYTES:
            logger.error("Резервная копия больше лимита Telegram")
        else:
            sent = send_document(
                f"rpg-backup-{day}.json.gz",
                content,
                f"Резервная копия базы за {day}. Не пересылайте: "
                "внутри данные игроков.",
            )
    finally:
        if not sent:
            release_day(day)

    return sent


def start_backup_thread(stop_event):
    if not config.env_bool("BACKUP_ENABLED", True):
        return None

    def worker():
        # Первая копия — не сразу, чтобы не мешать запуску сервера.
        delay = 120

        while not stop_event.wait(delay):
            delay = CHECK_SECONDS

            try:
                run_once()
            except Exception as error:
                # Текст ошибки может содержать токен в адресе запроса.
                logger.error("Резервная копия: %s", type(error).__name__)

    thread = threading.Thread(target=worker, name="backup", daemon=True)
    thread.start()

    return thread
