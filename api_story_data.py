import logging

from flask import request

import achievements
import config
import stories

from database import db

from api_core import (
    APIError,
    require_integer,
    require_string,
)


logger = logging.getLogger(__name__)

STORY_DATA_VERSION = 1

STORY_FOLDERS = frozenset({
    "active",
    "archive",
    "favorites",
    "trash",
    "all",
})

STORY_CREATE_FIELDS = frozenset({
    "title",
    "description",
    "genre",
    "difficulty",
    "style",
    "perspective",
    "response_length",
})

PUBLIC_STORY_FIELDS = (
    "id",
    "parent_story_id",
    "title",
    "description",
    "genre",
    "difficulty",
    "current_location",
    "game_time",
    "game_minutes",
    "total_turns",
    "revision",
    "is_archived",
    "is_favorite",
    "deleted_at",
    "created_at",
    "updated_at",
)

PUBLIC_MESSAGE_FIELDS = (
    "id",
    "turn_number",
    "role",
    "content",
    "choices",
    "is_bookmarked",
    "created_at",
)


def public_story(row):
    result = {
        key: row[key]
        for key in PUBLIC_STORY_FIELDS
        if key in row
    }

    if "id" not in result:
        raise APIError(
            "INVALID_STORY_DATA",
            "Не удалось получить историю.",
            500,
        )

    result["id"] = str(result["id"])

    if result.get("parent_story_id") is not None:
        result["parent_story_id"] = str(
            result["parent_story_id"]
        )

    result["is_deleted"] = (
        result.get("deleted_at") is not None
    )

    result["is_branch"] = (
        result.get("parent_story_id") is not None
    )

    result["has_started"] = (
        result.get("total_turns", 0) > 0
    )

    return result


def public_message(row):
    result = {
        key: row[key]
        for key in PUBLIC_MESSAGE_FIELDS
        if key in row
    }

    if "id" not in result:
        raise APIError(
            "INVALID_MESSAGE_DATA",
            "Не удалось получить сообщение.",
            500,
        )

    result["id"] = str(result["id"])

    choices = result.get("choices")

    if not isinstance(choices, list):
        choices = []

    result["choices"] = [
        item for item in choices
        if isinstance(item, str)
    ]

    result["is_bookmarked"] = bool(
        result.get("is_bookmarked", False)
    )

    return result


def parse_query_integer(
    name,
    default=None,
    minimum=0,
    maximum=9223372036854775807,
):
    value = request.args.get(name)

    if value is None:
        return default

    if (
        not value
        or not value.isascii()
        or not value.isdecimal()
        or len(value) > 19
    ):
        raise APIError(
            "INVALID_QUERY_INTEGER",
            "Некорректный числовой параметр.",
            400,
        )

    return require_integer(
        int(value),
        minimum=minimum,
        maximum=maximum,
    )


def parse_message_id(value):
    if (
        not isinstance(value, str)
        or not value
        or not value.isascii()
        or not value.isdecimal()
        or len(value) > 19
    ):
        raise APIError(
            "INVALID_MESSAGE_ID",
            "Некорректный идентификатор сообщения.",
            400,
        )

    return require_integer(
        int(value),
        minimum=1,
    )


def parse_story_folder():
    value = request.args.get("folder", "active")

    if value not in STORY_FOLDERS:
        raise APIError(
            "INVALID_STORY_FOLDER",
            "Неизвестная папка историй.",
            400,
        )

    return value


def parse_story_search():
    value = request.args.get("search", "")

    return require_string(
        value,
        minimum=0,
        maximum=100,
    )


def parse_story_page():
    limit = parse_query_integer(
        "limit",
        default=config.DEFAULT_HISTORY_PAGE_SIZE,
        minimum=1,
        maximum=config.MAX_HISTORY_PAGE_SIZE,
    )

    offset = parse_query_integer(
        "offset",
        default=0,
        minimum=0,
        maximum=1_000_000,
    )

    return limit, offset


def parse_history_page():
    limit = parse_query_integer(
        "limit",
        default=config.DEFAULT_HISTORY_PAGE_SIZE,
        minimum=1,
        maximum=config.MAX_HISTORY_PAGE_SIZE,
    )

    before_id = parse_query_integer(
        "before_id",
        default=None,
        minimum=1,
    )

    return limit, before_id


def validate_story_creation(data):
    result = {}

    if "title" in data:
        result["title"] = require_string(
            data["title"],
            maximum=config.MAX_STORY_TITLE_LENGTH,
        )

    if "description" in data:
        result["description"] = require_string(
            data["description"],
            maximum=config.MAX_STORY_DESCRIPTION_LENGTH,
            minimum=0,
        )

    option_fields = (
        "genre",
        "difficulty",
        "style",
        "perspective",
        "response_length",
    )

    for key in option_fields:
        if key in data:
            result[key] = require_string(
                data[key],
                maximum=64,
            )

    return result


def get_story_details(user_id, story_id):
    with db() as conn:
        row = stories.require_story(
            conn,
            user_id,
            story_id,
        )

        result = public_story(row)

        settings = row.get("world_settings")

        if not isinstance(settings, dict):
            settings = {}

        result["settings"] = {
            "style": settings.get(
                "style",
                "balanced",
            ),
            "perspective": settings.get(
                "perspective",
                "second",
            ),
            "response_length": settings.get(
                "response_length",
                "medium",
            ),
        }

        return result


def get_story_listing(
    user_id,
    folder,
    limit,
    offset,
    search,
):
    result = stories.list_stories(
        user_id,
        folder=folder,
        limit=limit,
        offset=offset,
        search=search,
    )

    return {
        "items": [
            public_story(row)
            for row in result["items"]
        ],
        "total": result["total"],
        "limit": result["limit"],
        "offset": result["offset"],
        "has_more": result["has_more"],
        "folder": folder,
        "search": search,
    }


def get_story_history(
    user_id,
    story_id,
    limit,
    before_id,
):
    result = stories.get_history(
        user_id,
        story_id,
        limit=limit,
        before_id=before_id,
    )

    next_before_id = result.get("next_before_id")

    return {
        "story_id": str(story_id),
        "items": [
            public_message(row)
            for row in result["items"]
        ],
        "limit": limit,
        "has_more": result["has_more"],
        "next_before_id": (
            str(next_before_id)
            if next_before_id is not None
            else None
        ),
        "revision": result["revision"],
    }


def get_story_bookmarks(
    user_id,
    story_id,
    limit,
    before_id,
):
    with db() as conn:
        story = stories.require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        if before_id is None:
            rows = conn.execute(
                """
                SELECT
                    id,
                    turn_number,
                    role,
                    content,
                    choices,
                    is_bookmarked,
                    created_at
                FROM rpg_messages
                WHERE story_id = %s
                  AND is_bookmarked = TRUE
                ORDER BY id DESC
                LIMIT %s
                """,
                (story_id, limit + 1),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    id,
                    turn_number,
                    role,
                    content,
                    choices,
                    is_bookmarked,
                    created_at
                FROM rpg_messages
                WHERE story_id = %s
                  AND is_bookmarked = TRUE
                  AND id < %s
                ORDER BY id DESC
                LIMIT %s
                """,
                (
                    story_id,
                    before_id,
                    limit + 1,
                ),
            ).fetchall()

        has_more = len(rows) > limit
        rows = rows[:limit]

        next_before_id = (
            str(rows[-1]["id"])
            if has_more and rows
            else None
        )

        return {
            "story_id": str(story_id),
            "items": [
                public_message(row)
                for row in rows
            ],
            "limit": limit,
            "has_more": has_more,
            "next_before_id": next_before_id,
            "revision": story["revision"],
        }


def check_new_achievements(user_id):
    if not config.FEATURE_ACHIEVEMENTS:
        return {
            "newly_unlocked": [],
            "new_count": 0,
            "new_points": 0,
            "pending": False,
        }

    try:
        result = achievements.check_achievements(
            user_id
        )

        return {
            "newly_unlocked": result["new_achievements"],
            "new_count": result["new_count"],
            "new_points": result["new_points"],
            "pending": False,
        }

    except Exception as error:
        logger.warning(
            "Achievement synchronization failed: %s",
            type(error).__name__,
        )

        return {
            "newly_unlocked": [],
            "new_count": 0,
            "new_points": 0,
            "pending": True,
        }


def get_story_data_info():
    return {
        "version": STORY_DATA_VERSION,
        "folders": sorted(STORY_FOLDERS),
        "creation_fields": sorted(STORY_CREATE_FIELDS),
        "public_story_fields": list(PUBLIC_STORY_FIELDS),
        "public_message_fields": list(PUBLIC_MESSAGE_FIELDS),
        "private_metadata_excluded": True,
        "owner_validation": True,
        "history_pagination": True,
        "bookmark_pagination": True,
        "achievement_support": True,
    }
