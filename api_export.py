import json

from datetime import datetime, timezone

from flask import Blueprint, Response, request

import config
import stories

from database import db

from api_core import (
    APIError,
    api_response,
    current_user_id,
    protected,
    require_uuid,
    validate_query_fields,
)


EXPORT_API_VERSION = 1
EXPORT_FORMAT_VERSION = 1

MAX_EXPORT_BYTES = 8 * 1024 * 1024
MAX_EXPORT_MESSAGES = 10000
EXPORT_BATCH_SIZE = 100

EXPORT_FORMATS = ("json", "txt")

export_api = Blueprint(
    "export_api",
    __name__,
    url_prefix="/api/stories",
)

EXPORT_ROUTES = (
    ("GET", "/api/stories/<story_id>/export/info"),
    ("GET", "/api/stories/<story_id>/export"),
)

ROLE_TITLES = {
    "user": "Игрок",
    "assistant": "Повествование",
    "event": "Событие",
}


def require_export_features():
    if not config.FEATURE_CLOUD_SAVES:
        raise APIError(
            "CLOUD_SAVES_DISABLED",
            "Облачные сохранения отключены.",
            403,
        )

    if not config.FEATURE_EXPORT:
        raise APIError(
            "EXPORT_DISABLED",
            "Экспорт историй временно отключён.",
            403,
        )


def export_request(story_id):
    require_export_features()

    return current_user_id(), require_uuid(story_id)


def export_boolean(name, default):
    value = request.args.get(name)

    if value is None:
        return default

    if value == "true":
        return True

    if value == "false":
        return False

    raise APIError(
        "INVALID_EXPORT_OPTION",
        "Допустимые значения: true или false.",
        400,
    )


def export_format():
    value = request.args.get("format", "json")

    if value not in EXPORT_FORMATS:
        raise APIError(
            "INVALID_EXPORT_FORMAT",
            "Поддерживаются только форматы JSON и TXT.",
            400,
        )

    return value


def iso_date(value):
    if value is None:
        return None

    return value.isoformat()


def public_export_story(story):
    return {
        "title": story["title"],
        "description": story["description"],
        "genre": story["genre"],
        "difficulty": story["difficulty"],
        "location": story["current_location"],
        "game_time": story["game_time"],
        "game_minutes": story["game_minutes"],
        "total_turns": story["total_turns"],
        "created_at": iso_date(story["created_at"]),
        "updated_at": iso_date(story["updated_at"]),
    }


def public_export_message(
    row,
    include_choices,
    include_timestamps,
):
    result = {
        "turn_number": row["turn_number"],
        "role": row["role"],
        "content": row["content"],
        "is_bookmarked": row["is_bookmarked"],
    }

    if include_choices:
        choices = row.get("choices")

        if not isinstance(choices, list):
            choices = []

        result["choices"] = [
            choice
            for choice in choices
            if isinstance(choice, str)
        ][:4]

    if include_timestamps:
        result["created_at"] = iso_date(row["created_at"])

    return result


def get_export_statistics(conn, story_id, bookmarks_only):
    return conn.execute(
        """
        SELECT COUNT(*) AS message_count,
               COUNT(*) FILTER (
                   WHERE is_bookmarked = TRUE
               ) AS bookmark_count,
               COALESCE(
                   SUM(octet_length(content)),
                   0
               ) AS content_bytes
        FROM rpg_messages
        WHERE story_id = %s
          AND (%s = FALSE OR is_bookmarked = TRUE)
          AND role IN ('user', 'assistant', 'event')
        """,
        (story_id, bookmarks_only),
    ).fetchone()


def require_export_size(statistics):
    if statistics["message_count"] > MAX_EXPORT_MESSAGES:
        raise APIError(
            "EXPORT_MESSAGE_LIMIT",
            "В истории слишком много сообщений для одного файла.",
            413,
        )

    if statistics["content_bytes"] > MAX_EXPORT_BYTES:
        raise APIError(
            "EXPORT_TOO_LARGE",
            "История превышает допустимый размер экспорта.",
            413,
        )


def export_info(user_id, story_id):
    with db() as conn:
        story = stories.require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        statistics = get_export_statistics(
            conn,
            story_id,
            False,
        )

        return {
            "story_id": str(story["id"]),
            "title": story["title"],
            "revision": story["revision"],
            "formats": list(EXPORT_FORMATS),
            "message_count": statistics["message_count"],
            "bookmark_count": statistics["bookmark_count"],
            "content_bytes": statistics["content_bytes"],
            "maximum_bytes": MAX_EXPORT_BYTES,
            "maximum_messages": MAX_EXPORT_MESSAGES,
            "include_choices": True,
            "include_timestamps": True,
            "bookmarks_only": True,
            "full_backup": False,
            "contains_private_ai_data": False,
            "uses_ai_generation": False,
        }


def iterate_export_messages(
    conn,
    story_id,
    bookmarks_only,
    include_choices,
    include_timestamps,
):
    last_id = 0

    while True:
        rows = conn.execute(
            """
            SELECT id,
                   turn_number,
                   role,
                   content,
                   choices,
                   is_bookmarked,
                   created_at
            FROM rpg_messages
            WHERE story_id = %s
              AND id > %s
              AND (%s = FALSE OR is_bookmarked = TRUE)
              AND role IN ('user', 'assistant', 'event')
            ORDER BY id ASC
            LIMIT %s
            """,
            (
                story_id,
                last_id,
                bookmarks_only,
                EXPORT_BATCH_SIZE,
            ),
        ).fetchall()

        if not rows:
            break

        for row in rows:
            last_id = row["id"]

            yield public_export_message(
                row,
                include_choices,
                include_timestamps,
            )

        if len(rows) < EXPORT_BATCH_SIZE:
            break


class ExportBuffer:
    def __init__(self):
        self.content = bytearray()

    def write(self, text):
        encoded = text.encode("utf-8")

        if len(self.content) + len(encoded) > MAX_EXPORT_BYTES:
            raise APIError(
                "EXPORT_TOO_LARGE",
                "Размер готового файла превышает 8 МБ.",
                413,
            )

        self.content.extend(encoded)

    def finish(self):
        return bytes(self.content)


def encode_json(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def write_json_export(
    buffer,
    story,
    messages,
    statistics,
    exported_at,
    options,
):
    header = {
        "format": "path-rpg-chat",
        "version": EXPORT_FORMAT_VERSION,
        "exported_at": exported_at,
        "story": public_export_story(story),
        "options": options,
        "message_count": statistics["message_count"],
    }

    encoded_header = encode_json(header)

    buffer.write(encoded_header[:-1])
    buffer.write(',"messages":[')

    count = 0

    for message in messages:
        if count:
            buffer.write(",")

        buffer.write(encode_json(message))
        count += 1

    buffer.write("]}")

    return count


def write_text_export(
    buffer,
    story,
    messages,
    statistics,
    exported_at,
    options,
):
    buffer.write("ПУТЬ: БЕСКОНЕЧНАЯ RPG\n")
    buffer.write("=" * 42 + "\n\n")

    buffer.write(f"История: {story['title']}\n")
    buffer.write(f"Жанр: {story['genre']}\n")
    buffer.write(f"Сложность: {story['difficulty']}\n")
    buffer.write(f"Игровых ходов: {story['total_turns']}\n")

    if story["current_location"]:
        buffer.write(
            f"Местоположение: {story['current_location']}\n"
        )

    if story["game_time"]:
        buffer.write(
            f"Игровое время: {story['game_time']}\n"
        )

    buffer.write(
        f"Сообщений: {statistics['message_count']}\n"
    )

    buffer.write(f"Дата экспорта: {exported_at}\n")

    if options["bookmarks_only"]:
        buffer.write("Режим: только закладки\n")

    if story["description"]:
        buffer.write("\nОписание истории:\n")
        buffer.write(story["description"])
        buffer.write("\n")

    buffer.write("\n" + "=" * 42 + "\n")

    count = 0

    for message in messages:
        role = ROLE_TITLES.get(
            message["role"],
            "Сообщение",
        )

        buffer.write("\n")
        buffer.write(f"Ход {message['turn_number']} — {role}")

        if message["is_bookmarked"]:
            buffer.write(" [Закладка]")

        buffer.write("\n")

        if "created_at" in message:
            buffer.write(f"{message['created_at']}\n")

        buffer.write("\n")
        buffer.write(message["content"])
        buffer.write("\n")

        choices = message.get("choices", [])

        if choices:
            buffer.write("\nВарианты действий:\n")

            for index, choice in enumerate(choices, start=1):
                buffer.write(f"{index}. {choice}\n")

        buffer.write("\n" + "-" * 42 + "\n")

        count += 1

    buffer.write("\nКонец экспортированной истории.\n")

    return count


def create_export(
    user_id,
    story_id,
    file_format,
    bookmarks_only=False,
    include_choices=True,
    include_timestamps=True,
):
    if file_format not in EXPORT_FORMATS:
        raise APIError(
            "INVALID_EXPORT_FORMAT",
            "Неизвестный формат файла.",
            400,
        )

    options = {
        "bookmarks_only": bookmarks_only,
        "include_choices": include_choices,
        "include_timestamps": include_timestamps,
    }

    exported_at = datetime.now(timezone.utc).isoformat()

    buffer = ExportBuffer()

    with db() as conn:
        story = stories.require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        statistics = get_export_statistics(
            conn,
            story_id,
            bookmarks_only,
        )

        require_export_size(statistics)

        messages = iterate_export_messages(
            conn,
            story_id,
            bookmarks_only,
            include_choices,
            include_timestamps,
        )

        if file_format == "json":
            writer = write_json_export
        else:
            writer = write_text_export

        count = writer(
            buffer,
            story,
            messages,
            statistics,
            exported_at,
            options,
        )

        if count != statistics["message_count"]:
            raise APIError(
                "EXPORT_STATE_CHANGED",
                "История изменилась. Повторите экспорт.",
                409,
            )

        revision = story["revision"]

    return {
        "content": buffer.finish(),
        "revision": revision,
        "message_count": count,
    }


def build_download_response(result, story_id, file_format):
    filename = f"path-rpg-{story_id}.{file_format}"

    if file_format == "json":
        content_type = "application/json; charset=utf-8"
    else:
        content_type = "text/plain; charset=utf-8"

    response = Response(
        result["content"],
        status=200,
        content_type=content_type,
    )

    response.headers["Content-Disposition"] = (
        f'attachment; filename="{filename}"'
    )

    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"

    response.headers["X-Story-Revision"] = str(
        result["revision"]
    )

    response.headers["X-Export-Messages"] = str(
        result["message_count"]
    )

    return response


@export_api.get("/<story_id>/export/info")
@protected()
def export_info_route(story_id):
    validate_query_fields()

    user_id, story_uuid = export_request(story_id)

    result = export_info(
        user_id,
        story_uuid,
    )

    return api_response(result)


@export_api.get("/<story_id>/export")
@protected()
def export_story_route(story_id):
    validate_query_fields((
        "format",
        "bookmarks_only",
        "include_choices",
        "include_timestamps",
    ))

    user_id, story_uuid = export_request(story_id)

    file_format = export_format()

    bookmarks_only = export_boolean(
        "bookmarks_only",
        False,
    )

    include_choices = export_boolean(
        "include_choices",
        True,
    )

    include_timestamps = export_boolean(
        "include_timestamps",
        True,
    )

    result = create_export(
        user_id,
        story_uuid,
        file_format,
        bookmarks_only=bookmarks_only,
        include_choices=include_choices,
        include_timestamps=include_timestamps,
    )

    return build_download_response(
        result,
        story_uuid,
        file_format,
    )


def register_export_routes(app):
    if export_api.name not in app.blueprints:
        app.register_blueprint(export_api)

    return app


def get_export_api_info():
    return {
        "version": EXPORT_API_VERSION,
        "route_count": len(EXPORT_ROUTES),
        "format_version": EXPORT_FORMAT_VERSION,
        "formats": list(EXPORT_FORMATS),
        "maximum_bytes": MAX_EXPORT_BYTES,
        "maximum_messages": MAX_EXPORT_MESSAGES,
        "bookmark_filter": True,
        "choice_export": True,
        "timestamp_export": True,
        "owner_validation": True,
        "private_snapshots_exposed": False,
        "private_ai_context_exposed": False,
        "uses_ai_generation": False,
    }
