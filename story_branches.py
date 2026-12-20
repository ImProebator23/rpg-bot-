import branch_storage
import config
import restore_storage
import savepoints

from auth import (
    get_user,
    get_user_limits,
    require_game_available,
)
from database import db
from stories import (
    StoryError,
    require_story,
    require_story_idle,
    validate_text,
    validate_uuid,
)


BRANCH_VERSION = 1
MAX_BRANCH_TITLE = 100


class BranchError(StoryError):
    pass


def require_branch_access(user_id):
    if not config.FEATURE_STORY_BRANCHES:
        raise BranchError(
            "BRANCHES_DISABLED",
            "Сюжетные ветки временно отключены.",
            403,
        )

    if type(user_id) is not int or user_id <= 0:
        raise BranchError(
            "INVALID_USER",
            "Некорректный пользователь.",
            401,
        )

    user = get_user(user_id)

    if not user:
        raise BranchError(
            "USER_NOT_FOUND",
            "Пользователь не найден.",
            404,
        )

    require_game_available(user)

    return user


def validate_branch_title(title):
    return validate_text(
        title,
        MAX_BRANCH_TITLE,
    )


def validate_branch_revision(expected_revision):
    if (
        type(expected_revision) is not int
        or expected_revision < 0
    ):
        raise BranchError(
            "INVALID_REVISION",
            "Необходимо указать версию истории.",
            400,
        )


def lock_branch_owner(conn, user_id):
    owner = conn.execute(
        "SELECT * FROM rpg_users "
        "WHERE telegram_id = %s "
        "FOR UPDATE",
        (user_id,),
    ).fetchone()

    if owner is None:
        raise BranchError(
            "USER_NOT_FOUND",
            "Пользователь не найден.",
            404,
        )

    return owner


def count_user_stories(conn, user_id):
    row = conn.execute(
        "SELECT COUNT(*) AS total "
        "FROM rpg_stories "
        "WHERE owner_id = %s",
        (user_id,),
    ).fetchone()

    return row["total"]


def require_branch_slot(conn, user_id, maximum):
    count = count_user_stories(
        conn,
        user_id,
    )

    if count >= maximum:
        raise BranchError(
            "STORY_LIMIT",
            "Достигнут лимит историй. "
            "Освободите место для новой ветки.",
            409,
        )

    return count


def require_branch_source(
    conn,
    user_id,
    story_id,
):
    story = require_story(
        conn,
        user_id,
        story_id,
        lock=True,
    )

    require_story_idle(
        conn,
        story_id,
    )

    if story["is_archived"]:
        raise BranchError(
            "STORY_ARCHIVED",
            "Сначала разархивируйте историю.",
            409,
        )

    if story["total_turns"] < 1:
        raise BranchError(
            "EMPTY_STORY",
            "Сначала начните историю.",
            409,
        )

    return story


def get_branch_source_snapshot(
    conn,
    source,
    savepoint_id=None,
):
    if savepoint_id is None:
        snapshot = savepoints.build_savepoint_snapshot(
            conn,
            source,
        )

        return {
            "kind": "current",
            "savepoint_id": None,
            "savepoint_title": None,
            "snapshot": snapshot,
        }

    if not config.FEATURE_SAVEPOINTS:
        raise BranchError(
            "SAVEPOINTS_DISABLED",
            "Сохранения временно отключены.",
            403,
        )

    savepoint_id = validate_uuid(savepoint_id)

    row = savepoints.require_savepoint(
        conn,
        source["id"],
        savepoint_id,
        lock=True,
    )

    restore_storage.validate_restore_snapshot(
        row["snapshot"],
        source,
    )

    return {
        "kind": "savepoint",
        "savepoint_id": str(row["id"]),
        "savepoint_title": row["title"],
        "snapshot": row["snapshot"],
    }


def public_branch(story):
    return {
        "id": str(story["id"]),
        "parent_story_id": (
            str(story["parent_story_id"])
            if story["parent_story_id"] is not None
            else None
        ),
        "title": story["title"],
        "genre": story["genre"],
        "difficulty": story["difficulty"],
        "location": story["current_location"],
        "game_time": story["game_time"],
        "game_minutes": story["game_minutes"],
        "total_turns": story["total_turns"],
        "revision": story["revision"],
        "is_archived": story["is_archived"],
        "is_favorite": story["is_favorite"],
        "created_at": story["created_at"].isoformat(),
        "updated_at": story["updated_at"].isoformat(),
    }


def preview_branch(
    user_id,
    story_id,
    savepoint_id=None,
):
    require_branch_access(user_id)

    story_id = validate_uuid(story_id)

    limits = get_user_limits(user_id)

    with db() as conn:
        source = require_branch_source(
            conn,
            user_id,
            story_id,
        )

        selected = get_branch_source_snapshot(
            conn,
            source,
            savepoint_id,
        )

        snapshot = selected["snapshot"]
        state = snapshot["story"]

        count = count_user_stories(
            conn,
            user_id,
        )

        maximum = limits["max_stories"]

        return {
            "source_story_id": str(story_id),
            "source_title": source["title"],
            "source_revision": source["revision"],
            "source_kind": selected["kind"],
            "savepoint_id": selected["savepoint_id"],
            "savepoint_title": selected["savepoint_title"],
            "turn_number": state["total_turns"],
            "game_time": state["game_time"],
            "game_minutes": state["game_minutes"],
            "location": state["current_location"],
            "statistics": dict(snapshot["statistics"]),
            "stories_used": count,
            "stories_max": maximum,
            "can_create": count < maximum,
            "preserve_original": True,
        }


def create_branch(
    user_id,
    story_id,
    title,
    expected_revision,
    savepoint_id=None,
):
    require_branch_access(user_id)

    story_id = validate_uuid(story_id)
    title = validate_branch_title(title)

    validate_branch_revision(expected_revision)

    limits = get_user_limits(user_id)

    with db() as conn:
        owner = lock_branch_owner(
            conn,
            user_id,
        )

        if owner["is_blocked"] and owner["blocked_until"] is None:
            raise BranchError(
                "USER_BLOCKED",
                "Доступ ограничен.",
                403,
            )

        source = require_branch_source(
            conn,
            user_id,
            story_id,
        )

        savepoints.validate_revision(
            source,
            expected_revision,
        )

        count = require_branch_slot(
            conn,
            user_id,
            limits["max_stories"],
        )

        selected = get_branch_source_snapshot(
            conn,
            source,
            savepoint_id,
        )

        created = branch_storage.create_branch_storage(
            conn,
            source,
            selected["snapshot"],
            title,
        )

        branch = created["story"]

        return {
            "success": True,
            "branch": public_branch(branch),
            "source_story_id": str(source["id"]),
            "source_kind": selected["kind"],
            "source_savepoint_id": selected["savepoint_id"],
            "statistics": created["statistics"],
            "stories_used": count + 1,
            "stories_max": limits["max_stories"],
        }


def list_branches(
    user_id,
    story_id,
    include_archived=True,
):
    require_branch_access(user_id)

    story_id = validate_uuid(story_id)

    if type(include_archived) is not bool:
        raise BranchError(
            "INVALID_FILTER",
            "Некорректный фильтр историй.",
            400,
        )

    with db() as conn:
        source = require_story(
            conn,
            user_id,
            story_id,
        )

        query = (
            "SELECT * FROM rpg_stories "
            "WHERE owner_id = %s "
            "AND parent_story_id = %s "
            "AND deleted_at IS NULL "
        )

        if not include_archived:
            query += "AND is_archived = FALSE "

        query += "ORDER BY created_at DESC, id DESC"

        rows = conn.execute(
            query,
            (
                user_id,
                story_id,
            ),
        ).fetchall()

        return {
            "source": public_branch(source),
            "items": [
                public_branch(row)
                for row in rows
            ],
            "total": len(rows),
        }


def get_branch_family(user_id, story_id):
    require_branch_access(user_id)

    story_id = validate_uuid(story_id)

    with db() as conn:
        current = require_story(
            conn,
            user_id,
            story_id,
        )

        rows = conn.execute(
            "SELECT * FROM rpg_stories "
            "WHERE owner_id = %s "
            "AND deleted_at IS NULL "
            "ORDER BY created_at, id",
            (user_id,),
        ).fetchall()

        indexed = {
            row["id"]: row
            for row in rows
        }

        ancestors = []
        visited = {current["id"]}

        parent_id = current["parent_story_id"]

        while parent_id is not None:
            if parent_id in visited:
                raise BranchError(
                    "BRANCH_CYCLE",
                    "Обнаружена ошибка структуры сюжетных веток.",
                    409,
                )

            parent = indexed.get(parent_id)

            if parent is None:
                break

            visited.add(parent_id)

            ancestors.append(
                public_branch(parent)
            )

            parent_id = parent["parent_story_id"]

        ancestors.reverse()

        children = [
            public_branch(row)
            for row in rows
            if row["parent_story_id"] == current["id"]
        ]

        siblings = []

        if current["parent_story_id"] is not None:
            siblings = [
                public_branch(row)
                for row in rows
                if (
                    row["parent_story_id"]
                    == current["parent_story_id"]
                    and row["id"] != current["id"]
                )
            ]

        return {
            "current": public_branch(current),
            "ancestors": ancestors,
            "children": children,
            "siblings": siblings,
            "depth": len(ancestors),
            "children_count": len(children),
        }


def get_branch_info():
    return {
        "version": BRANCH_VERSION,
        "enabled": config.FEATURE_STORY_BRANCHES,
        "from_current_story": True,
        "from_manual_savepoint": True,
        "independent_progress": True,
        "nested_branches": True,
        "preserve_original": True,
        "maximum_title_length": MAX_BRANCH_TITLE,
        "uses_story_slots": True,
        "regenerate_inherited_turn": False,
    }
