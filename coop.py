"""Кооператив: 2–3 игрока, общий ход и общий вердикт мастера."""

import logging
import secrets
import threading
import uuid

from database import db
from stories import StoryError, require_story

logger = logging.getLogger(__name__)

MAX_PLAYERS = 3
MAX_ACTION = 500

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS rpg_rooms (
        story_id UUID PRIMARY KEY
            REFERENCES rpg_stories(id) ON DELETE CASCADE,
        owner_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id) ON DELETE CASCADE,
        code TEXT NOT NULL UNIQUE
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rpg_room_members (
        story_id UUID NOT NULL
            REFERENCES rpg_rooms(story_id) ON DELETE CASCADE,
        user_id BIGINT NOT NULL
            REFERENCES rpg_users(telegram_id) ON DELETE CASCADE,
        action TEXT NOT NULL DEFAULT '',
        action_revision BIGINT NOT NULL DEFAULT -1,
        joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        PRIMARY KEY (story_id, user_id)
    )
    """,
)

_schema_lock = threading.Lock()
_schema_ready = False


def ensure_schema():
    global _schema_ready

    with _schema_lock:
        if _schema_ready:
            return

        with db() as conn:
            for statement in SCHEMA:
                conn.execute(statement)

        _schema_ready = True


def require_member(conn, user_id, story_id):
    room = conn.execute(
        "SELECT r.story_id, r.owner_id, r.code, s.title, s.total_turns "
        "FROM rpg_rooms r "
        "JOIN rpg_room_members m ON m.story_id = r.story_id "
        "JOIN rpg_stories s ON s.id = r.story_id "
        "WHERE r.story_id = %s AND m.user_id = %s "
        "AND s.deleted_at IS NULL",
        (story_id, user_id),
    ).fetchone()

    if not room:
        raise StoryError("ROOM_NOT_FOUND", "Комната не найдена.", 404)

    return room


def read_members(conn, story_id):
    return conn.execute(
        "SELECT m.user_id, u.first_name, m.action, m.action_revision "
        "FROM rpg_room_members m "
        "JOIN rpg_users u ON u.telegram_id = m.user_id "
        "WHERE m.story_id = %s ORDER BY m.joined_at, m.user_id",
        (story_id,),
    ).fetchall()


def open_room(user_id, story_id):
    """Создаёт комнату для своей истории или возвращает существующую."""

    ensure_schema()

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)
        conn.execute(
            "INSERT INTO rpg_rooms (story_id, owner_id, code) "
            "VALUES (%s, %s, %s) ON CONFLICT (story_id) DO NOTHING",
            (story["id"], user_id, secrets.token_urlsafe(9)),
        )
        conn.execute(
            "INSERT INTO rpg_room_members (story_id, user_id) "
            "VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (story["id"], user_id),
        )

        return str(story["id"])


def join_room(user_id, code):
    ensure_schema()

    with db() as conn:
        # Блокировка комнаты не даёт двум друзьям занять последнее место.
        room = conn.execute(
            "SELECT story_id FROM rpg_rooms WHERE code = %s FOR UPDATE",
            (code,),
        ).fetchone()

        if not room:
            raise StoryError(
                "ROOM_NOT_FOUND", "Приглашение недействительно.", 404
            )

        members = read_members(conn, room["story_id"])

        if all(row["user_id"] != user_id for row in members):
            if len(members) >= MAX_PLAYERS:
                raise StoryError("ROOM_FULL", "В комнате уже нет мест.", 409)

            conn.execute(
                "INSERT INTO rpg_room_members (story_id, user_id) "
                "VALUES (%s, %s)",
                (room["story_id"], user_id),
            )

        return str(room["story_id"])


def list_rooms(user_id):
    ensure_schema()

    with db() as conn:
        rows = conn.execute(
            "SELECT s.id, s.title, r.owner_id FROM rpg_room_members m "
            "JOIN rpg_rooms r ON r.story_id = m.story_id "
            "JOIN rpg_stories s ON s.id = m.story_id "
            "WHERE m.user_id = %s AND s.deleted_at IS NULL "
            "ORDER BY m.joined_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()

    return [
        {
            "story_id": str(row["id"]),
            "title": row["title"],
            "is_owner": row["owner_id"] == user_id,
        }
        for row in rows
    ]


def room_view(user_id, story_id):
    ensure_schema()

    with db() as conn:
        room = require_member(conn, user_id, story_id)
        revision = current_revision(conn, room["story_id"])
        members = read_members(conn, room["story_id"])
        messages = conn.execute(
            "SELECT role, content FROM rpg_messages WHERE story_id = %s "
            "ORDER BY turn_number DESC, "
            "CASE role WHEN 'user' THEN 0 ELSE 1 END DESC LIMIT 6",
            (room["story_id"],),
        ).fetchall()

    return {
        "story_id": str(room["story_id"]),
        "title": room["title"],
        "code": room["code"],
        "is_owner": room["owner_id"] == user_id,
        "revision": revision,
        "started": room["total_turns"] > 0,
        "max_players": MAX_PLAYERS,
        "players": [
            {
                "name": (row["first_name"] or "Игрок")[:30],
                "you": row["user_id"] == user_id,
                "ready": row["action_revision"] == revision,
            }
            for row in members
        ],
        "messages": [
            {"role": row["role"], "content": row["content"]}
            for row in reversed(messages)
        ],
    }


def current_revision(conn, story_id):
    return conn.execute(
        "SELECT revision FROM rpg_stories WHERE id = %s", (story_id,)
    ).fetchone()["revision"]


def submit_action(user_id, story_id, action, revision):
    """Записывает действие. True, если походили все участники."""

    ensure_schema()

    if not action or len(action) > MAX_ACTION:
        raise StoryError(
            "INVALID_ACTION", f"Действие: от 1 до {MAX_ACTION} знаков.", 400
        )

    with db() as conn:
        room = require_member(conn, user_id, story_id)

        if room["total_turns"] < 1:
            raise StoryError(
                "GAME_NOT_STARTED",
                "Владелец ещё не начал историю.",
                409,
            )

        if current_revision(conn, room["story_id"]) != revision:
            raise StoryError(
                "REVISION_CONFLICT", "Сцена уже изменилась.", 409
            )

        conn.execute(
            "UPDATE rpg_room_members SET action = %s, action_revision = %s "
            "WHERE story_id = %s AND user_id = %s",
            (action, revision, room["story_id"], user_id),
        )

        members = read_members(conn, room["story_id"])

    return len(members) > 1 and all(
        row["action_revision"] == revision for row in members
    )


def combined_turn(user_id, story_id, revision, forced=False):
    """Данные для общего хода: (владелец, история, request_id, текст)."""

    with db() as conn:
        room = require_member(conn, user_id, story_id)

        if forced and room["owner_id"] != user_id:
            raise StoryError(
                "OWNER_ONLY", "Завершить ход может только владелец.", 403
            )

        members = read_members(conn, room["story_id"])

    lines = [
        f"{(row['first_name'] or 'Игрок')[:30]}: {row['action']}"
        for row in members
        if row["action_revision"] == revision
    ]

    if not lines:
        raise StoryError("NO_ACTIONS", "Никто ещё не сделал ход.", 409)

    text = (
        "Совместный ход. Каждый участник играет своего персонажа; опиши "
        "общий исход и что случилось с каждым.\n" + "\n".join(lines)
    )

    return room["owner_id"], room["story_id"], str(uuid.uuid4()), text


def leave_room(user_id, story_id):
    """Участник выходит; владелец закрывает комнату."""

    ensure_schema()

    with db() as conn:
        room = require_member(conn, user_id, story_id)

        if room["owner_id"] == user_id:
            conn.execute(
                "DELETE FROM rpg_rooms WHERE story_id = %s",
                (room["story_id"],),
            )
        else:
            conn.execute(
                "DELETE FROM rpg_room_members "
                "WHERE story_id = %s AND user_id = %s",
                (room["story_id"], user_id),
            )


def parse_code(argument):
    if not isinstance(argument, str) or not argument.startswith("coop_"):
        return None

    code = argument[5:]

    if not 8 <= len(code) <= 32:
        return None

    if not all(c.isascii() and (c.isalnum() or c in "-_") for c in code):
        return None

    return code
