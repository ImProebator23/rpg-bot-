from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

import config
from auth import get_user_limits
from database import db
from prompts import (
    DIFFICULTY_RULES,
    GENRE_RULES,
    LENGTH_RULES,
    PERSPECTIVE_RULES,
    STYLE_RULES,
)


class StoryError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def to_dict(self) -> dict:
        return {
            "success": False,
            "error": {
                "code": self.code,
                "message": self.message,
            },
        }


def validate_uuid(value) -> UUID:
    try:
        return UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise StoryError(
            "INVALID_ID",
            "Некорректный идентификатор.",
        ) from None


def validate_text(
    value: str,
    maximum: int,
    required: bool = True,
) -> str:
    if not isinstance(value, str):
        raise StoryError("INVALID_TEXT", "Ожидался текст.")

    text = value.strip()

    if required and not text:
        raise StoryError("EMPTY_TEXT", "Поле не может быть пустым.")

    if len(text) > maximum:
        raise StoryError(
            "TEXT_TOO_LONG",
            f"Максимальная длина — {maximum} символов.",
        )

    if "\x00" in text:
        raise StoryError(
            "INVALID_TEXT",
            "Недопустимые символы.",
        )

    return text


def validate_option(value, options: dict, name: str) -> str:
    if not isinstance(value, str) or value not in options:
        raise StoryError(
            "INVALID_OPTION",
            f"Некорректный параметр: {name}.",
        )

    return value


def validate_page(limit: int, offset: int) -> tuple[int, int]:
    if type(limit) is not int or type(offset) is not int:
        raise StoryError(
            "INVALID_PAGE",
            "Некорректные параметры страницы.",
        )

    return (
        max(1, min(limit, config.MAX_HISTORY_PAGE_SIZE)),
        max(0, offset),
    )


def require_story(
    conn,
    user_id: int,
    story_id,
    lock: bool = False,
    include_deleted: bool = False,
) -> dict:
    story_id = validate_uuid(story_id)

    query = """
        SELECT *
        FROM rpg_stories
        WHERE id = %s AND owner_id = %s
    """

    if not include_deleted:
        query += " AND deleted_at IS NULL"

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (story_id, user_id),
    ).fetchone()

    if not row:
        raise StoryError(
            "STORY_NOT_FOUND",
            "История не найдена.",
            404,
        )

    return row


def require_story_idle(conn, story_id) -> None:
    busy = conn.execute(
        """
        SELECT 1
        FROM rpg_turn_requests
        WHERE story_id = %s
          AND status = 'processing'
          AND lease_until > NOW()
        LIMIT 1
        """,
        (story_id,),
    ).fetchone()

    if busy:
        raise StoryError(
            "STORY_BUSY",
            "Дождитесь завершения текущего хода.",
            409,
        )


def lock_user(conn, user_id: int) -> None:
    row = conn.execute(
        """
        SELECT telegram_id
        FROM rpg_users
        WHERE telegram_id = %s
        FOR UPDATE
        """,
        (user_id,),
    ).fetchone()

    if not row:
        raise StoryError(
            "USER_NOT_FOUND",
            "Пользователь не найден.",
            404,
        )


def check_story_limit(conn, user_id: int) -> None:
    limits = get_user_limits(user_id)

    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM rpg_stories
        WHERE owner_id = %s
          AND deleted_at IS NULL
        """,
        (user_id,),
    ).fetchone()

    if row["total"] >= limits["max_stories"]:
        raise StoryError(
            "STORY_LIMIT_REACHED",
            "Достигнут лимит историй. Удалите ненужную историю.",
            409,
        )


def create_story(
    user_id: int,
    title: str = "Новая история",
    description: str = "",
    genre: str = "custom",
    difficulty: str = "normal",
    style: str = "balanced",
    perspective: str = "second",
    response_length: str = "medium",
) -> dict:
    title = validate_text(title, config.MAX_STORY_TITLE_LENGTH)

    description = validate_text(
        description,
        config.MAX_STORY_DESCRIPTION_LENGTH,
        required=False,
    )

    validate_option(genre, GENRE_RULES, "жанр")
    validate_option(difficulty, DIFFICULTY_RULES, "сложность")
    validate_option(style, STYLE_RULES, "стиль")
    validate_option(perspective, PERSPECTIVE_RULES, "лицо")
    validate_option(response_length, LENGTH_RULES, "длина ответа")

    settings = {
        "style": style,
        "perspective": perspective,
        "response_length": response_length,
    }

    story_id = uuid4()

    with db() as conn:
        lock_user(conn, user_id)
        check_story_limit(conn, user_id)

        story = conn.execute(
            """
            INSERT INTO rpg_stories
                (id, owner_id, title, description,
                 genre, difficulty, world_settings)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                story_id,
                user_id,
                title,
                description,
                genre,
                difficulty,
                Jsonb(settings),
            ),
        ).fetchone()

        conn.execute(
            """
            UPDATE rpg_users
            SET total_stories = total_stories + 1,
                updated_at = NOW()
            WHERE telegram_id = %s
            """,
            (user_id,),
        )

    return story


def get_story(user_id: int, story_id) -> dict:
    with db() as conn:
        return require_story(conn, user_id, story_id)


def list_stories(
    user_id: int,
    folder: str = "active",
    limit: int = 30,
    offset: int = 0,
    search: str = "",
) -> dict:
    limit, offset = validate_page(limit, offset)
    search = validate_text(search, 100, required=False)

    folders = {
        "active": "deleted_at IS NULL AND is_archived = FALSE",
        "archive": "deleted_at IS NULL AND is_archived = TRUE",
        "favorites": "deleted_at IS NULL AND is_favorite = TRUE",
        "trash": "deleted_at IS NOT NULL",
        "all": "deleted_at IS NULL",
    }

    if not isinstance(folder, str) or folder not in folders:
        raise StoryError(
            "INVALID_FOLDER",
            "Неизвестная папка.",
        )

    condition = folders[folder]
    params = [user_id]

    if search:
        condition += " AND STRPOS(LOWER(title), LOWER(%s)) > 0"
        params.append(search)

    with db() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM rpg_stories
            WHERE owner_id = %s AND {condition}
            """,
            tuple(params),
        ).fetchone()["total"]

        rows = conn.execute(
            f"""
            SELECT id, title, genre, difficulty,
                   current_location, game_time,
                   total_turns, revision,
                   is_archived, is_favorite,
                   parent_story_id, deleted_at,
                   created_at, updated_at
            FROM rpg_stories
            WHERE owner_id = %s AND {condition}
            ORDER BY is_favorite DESC, updated_at DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            (*params, limit, offset),
        ).fetchall()

    return {
        "items": rows,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }


def rename_story(user_id: int, story_id, title: str) -> dict:
    title = validate_text(title, config.MAX_STORY_TITLE_LENGTH)

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)
        require_story_idle(conn, story["id"])

        return conn.execute(
            """
            UPDATE rpg_stories
            SET title = %s, updated_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (title, story["id"]),
        ).fetchone()


def set_favorite(user_id: int, story_id, enabled: bool) -> dict:
    if type(enabled) is not bool:
        raise StoryError(
            "INVALID_FAVORITE",
            "Некорректное состояние избранного.",
        )

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)

        return conn.execute(
            """
            UPDATE rpg_stories
            SET is_favorite = %s
            WHERE id = %s
            RETURNING *
            """,
            (enabled, story["id"]),
        ).fetchone()


def set_archived(user_id: int, story_id, enabled: bool) -> dict:
    if type(enabled) is not bool:
        raise StoryError(
            "INVALID_ARCHIVE",
            "Некорректное состояние архива.",
        )

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)
        require_story_idle(conn, story["id"])

        return conn.execute(
            """
            UPDATE rpg_stories
            SET is_archived = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (enabled, story["id"]),
        ).fetchone()


def delete_story(user_id: int, story_id) -> dict:
    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)
        require_story_idle(conn, story["id"])

        return conn.execute(
            """
            UPDATE rpg_stories
            SET deleted_at = NOW(),
                updated_at = NOW()
            WHERE id = %s
            RETURNING id, title, deleted_at
            """,
            (story["id"],),
        ).fetchone()


def restore_story(user_id: int, story_id) -> dict:
    with db() as conn:
        lock_user(conn, user_id)

        story = require_story(
            conn,
            user_id,
            story_id,
            lock=True,
            include_deleted=True,
        )

        if story["deleted_at"] is None:
            return story

        check_story_limit(conn, user_id)

        return conn.execute(
            """
            UPDATE rpg_stories
            SET deleted_at = NULL,
                is_archived = FALSE,
                updated_at = NOW()
            WHERE id = %s
            RETURNING *
            """,
            (story["id"],),
        ).fetchone()


def permanently_delete_story(
    user_id: int,
    story_id,
    confirmed: bool = False,
) -> bool:
    if confirmed is not True:
        raise StoryError(
            "CONFIRMATION_REQUIRED",
            "Требуется подтверждение окончательного удаления.",
        )

    with db() as conn:
        story = require_story(
            conn,
            user_id,
            story_id,
            lock=True,
            include_deleted=True,
        )

        if story["deleted_at"] is None:
            raise StoryError(
                "NOT_IN_TRASH",
                "Сначала переместите историю в корзину.",
                409,
            )

        require_story_idle(conn, story["id"])

        conn.execute(
            """
            DELETE FROM rpg_stories
            WHERE id = %s AND owner_id = %s
            """,
            (story["id"], user_id),
        )

    return True


def get_history(
    user_id: int,
    story_id,
    limit: int = 30,
    before_id: int | None = None,
) -> dict:
    limit, _ = validate_page(limit, 0)

    if before_id is not None:
        if type(before_id) is not int or before_id <= 0:
            raise StoryError(
                "INVALID_CURSOR",
                "Некорректная позиция истории.",
            )

    with db() as conn:
        story = require_story(conn, user_id, story_id)

        query = """
            SELECT id, turn_number, role, content,
                   choices, is_bookmarked, created_at
            FROM rpg_messages
            WHERE story_id = %s
        """

        params = [story["id"]]

        if before_id is not None:
            query += " AND id < %s"
            params.append(before_id)

        query += " ORDER BY id DESC LIMIT %s"
        params.append(limit + 1)

        rows = conn.execute(query, tuple(params)).fetchall()

    has_more = len(rows) > limit
    items = list(reversed(rows[:limit]))

    return {
        "items": items,
        "has_more": has_more,
        "next_before_id": (
            items[0]["id"] if has_more and items else None
        ),
        "revision": story["revision"],
    }


def set_bookmark(
    user_id: int,
    story_id,
    message_id: int,
    enabled: bool,
) -> dict:
    if type(message_id) is not int or message_id <= 0:
        raise StoryError("INVALID_MESSAGE", "Некорректное сообщение.")

    if type(enabled) is not bool:
        raise StoryError("INVALID_BOOKMARK", "Некорректная закладка.")

    with db() as conn:
        story = require_story(conn, user_id, story_id, lock=True)

        row = conn.execute(
            """
            UPDATE rpg_messages
            SET is_bookmarked = %s
            WHERE id = %s AND story_id = %s
            RETURNING id, is_bookmarked
            """,
            (enabled, message_id, story["id"]),
        ).fetchone()

        if not row:
            raise StoryError(
                "MESSAGE_NOT_FOUND",
                "Сообщение не найдено.",
                404,
            )

        return row


def list_bookmarks(user_id: int, story_id) -> list[dict]:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        return conn.execute(
            """
            SELECT id, turn_number, role, content,
                   choices, created_at
            FROM rpg_messages
            WHERE story_id = %s
              AND is_bookmarked = TRUE
            ORDER BY id DESC
            LIMIT 100
            """,
            (story["id"],),
        ).fetchall()
