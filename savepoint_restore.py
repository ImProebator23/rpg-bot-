import restore_storage
import savepoints

from database import db
from stories import (
    StoryError,
    require_story,
    require_story_idle,
    validate_uuid,
)


RESTORE_VERSION = 1


class RestoreError(StoryError):
    pass


def require_confirmation(confirmed):
    if confirmed is not True:
        raise RestoreError(
            "RESTORE_CONFIRMATION_REQUIRED",
            "Подтвердите загрузку сохранения.",
            400,
        )


def require_expected_revision(expected_revision):
    if (
        type(expected_revision) is not int
        or expected_revision < 0
    ):
        raise RestoreError(
            "INVALID_REVISION",
            "Необходимо указать текущую версию истории.",
            400,
        )


def require_restore_story(conn, user_id, story_id):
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
        raise RestoreError(
            "STORY_ARCHIVED",
            "Сначала разархивируйте историю.",
            409,
        )

    if story["total_turns"] < 1:
        raise RestoreError(
            "EMPTY_STORY",
            "История ещё не начата.",
            409,
        )

    return story


def build_restore_preview(story, row):
    snapshot = row["snapshot"]

    restore_storage.validate_restore_snapshot(
        snapshot,
        story,
    )

    state = snapshot["story"]

    turn_difference = (
        story["total_turns"] - state["total_turns"]
    )

    time_difference = (
        story["game_minutes"] - state["game_minutes"]
    )

    return {
        "story_id": str(story["id"]),
        "savepoint_id": str(row["id"]),
        "savepoint_title": row["title"],
        "savepoint_description": row["description"],
        "created_at": row["created_at"].isoformat(),
        "current_revision": story["revision"],
        "current": {
            "title": story["title"],
            "turn_number": story["total_turns"],
            "game_time": story["game_time"],
            "game_minutes": story["game_minutes"],
            "location": story["current_location"],
        },
        "target": {
            "title": state["title"],
            "turn_number": state["total_turns"],
            "game_time": state["game_time"],
            "game_minutes": state["game_minutes"],
            "location": state["current_location"],
        },
        "turn_difference": turn_difference,
        "time_difference_minutes": time_difference,
        "statistics": dict(snapshot["statistics"]),
        "size_bytes": savepoints.get_snapshot_size(snapshot),
        "automatic_backup": True,
        "confirmation_required": True,
        "will_replace_current_world": True,
    }


def preview_savepoint_restore(
    user_id,
    story_id,
    savepoint_id,
):
    savepoints.require_savepoint_access(user_id)

    story_id = validate_uuid(story_id)
    savepoint_id = validate_uuid(savepoint_id)

    with db() as conn:
        story = require_restore_story(
            conn,
            user_id,
            story_id,
        )

        row = savepoints.require_savepoint(
            conn,
            story_id,
            savepoint_id,
            lock=True,
        )

        return build_restore_preview(
            story,
            row,
        )


def build_restore_result(
    restored,
    savepoint_id,
    previous_revision,
    recovery_id=None,
    recovery=False,
):
    story = restored["story"]

    return {
        "success": True,
        "restored": True,
        "recovery": recovery,
        "story_id": str(story["id"]),
        "savepoint_id": str(savepoint_id),
        "title": story["title"],
        "previous_revision": previous_revision,
        "revision": story["revision"],
        "turn_number": story["total_turns"],
        "game_time": story["game_time"],
        "game_minutes": story["game_minutes"],
        "location": story["current_location"],
        "statistics": restored["verified"],
        "updated_at": story["updated_at"].isoformat(),
        "recovery_available": recovery_id is not None,
        "recovery_id": (
            str(recovery_id)
            if recovery_id is not None
            else None
        ),
    }


def restore_savepoint(
    user_id,
    story_id,
    savepoint_id,
    expected_revision,
    confirmed=False,
):
    savepoints.require_savepoint_access(user_id)

    require_confirmation(confirmed)
    require_expected_revision(expected_revision)

    story_id = validate_uuid(story_id)
    savepoint_id = validate_uuid(savepoint_id)

    with db() as conn:
        story = require_restore_story(
            conn,
            user_id,
            story_id,
        )

        savepoints.validate_revision(
            story,
            expected_revision,
        )

        row = savepoints.require_savepoint(
            conn,
            story_id,
            savepoint_id,
            lock=True,
        )

        snapshot = row["snapshot"]

        restore_storage.validate_restore_snapshot(
            snapshot,
            story,
        )

        backup = restore_storage.create_recovery_copy(
            conn,
            story,
        )

        restored = restore_storage.apply_snapshot(
            conn,
            story,
            snapshot,
        )

        return build_restore_result(
            restored=restored,
            savepoint_id=savepoint_id,
            previous_revision=story["revision"],
            recovery_id=backup["id"],
            recovery=False,
        )


def get_recovery_status(user_id, story_id):
    savepoints.require_savepoint_access(user_id)

    story_id = validate_uuid(story_id)

    with db() as conn:
        story = require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        row = restore_storage.get_recovery_row(
            conn,
            story_id,
        )

        if row is None:
            return {
                "available": False,
                "story_id": str(story_id),
                "revision": story["revision"],
                "recovery": None,
            }

        snapshot = row["snapshot"]

        restore_storage.validate_restore_snapshot(
            snapshot,
            story,
        )

        state = snapshot["story"]

        expected = snapshot.get("recovery_revision")

        available = (
            type(expected) is int
            and expected == story["revision"]
            and not story["is_archived"]
        )

        return {
            "available": available,
            "story_id": str(story_id),
            "revision": story["revision"],
            "recovery": {
                "id": str(row["id"]),
                "title": row["title"],
                "created_at": row["created_at"].isoformat(),
                "turn_number": row["turn_number"],
                "game_time": state["game_time"],
                "game_minutes": state["game_minutes"],
                "location": state["current_location"],
                "statistics": dict(snapshot["statistics"]),
            },
        }


def undo_last_restore(
    user_id,
    story_id,
    recovery_id,
    expected_revision,
    confirmed=False,
):
    savepoints.require_savepoint_access(user_id)

    require_confirmation(confirmed)
    require_expected_revision(expected_revision)

    story_id = validate_uuid(story_id)
    recovery_id = validate_uuid(recovery_id)

    with db() as conn:
        story = require_restore_story(
            conn,
            user_id,
            story_id,
        )

        savepoints.validate_revision(
            story,
            expected_revision,
        )

        row = restore_storage.get_recovery_row(
            conn,
            story_id,
            lock=True,
        )

        if row is None or row["id"] != recovery_id:
            raise RestoreError(
                "RECOVERY_NOT_FOUND",
                "Резервная копия не найдена.",
                404,
            )

        snapshot = row["snapshot"]

        if (
            snapshot.get("recovery_kind")
            != restore_storage.RECOVERY_KIND
        ):
            raise RestoreError(
                "INVALID_RECOVERY",
                "Некорректная резервная копия.",
                409,
            )

        recovery_revision = snapshot.get(
            "recovery_revision"
        )

        if (
            type(recovery_revision) is not int
            or recovery_revision != story["revision"]
        ):
            raise RestoreError(
                "RECOVERY_EXPIRED",
                "После загрузки история уже изменилась.",
                409,
            )

        restore_storage.validate_restore_snapshot(
            snapshot,
            story,
        )

        restored = restore_storage.apply_snapshot(
            conn,
            story,
            snapshot,
        )

        restore_storage.delete_recovery_copy(
            conn,
            story_id,
            recovery_id,
        )

        return build_restore_result(
            restored=restored,
            savepoint_id=recovery_id,
            previous_revision=story["revision"],
            recovery_id=None,
            recovery=True,
        )


def get_restore_info():
    return {
        "version": RESTORE_VERSION,
        "restore_enabled": True,
        "preview_enabled": True,
        "automatic_backup": True,
        "undo_last_restore": True,
        "confirmation_required": True,
        "revision_required": True,
        "ownership_required": True,
        "preserve_manual_savepoints": True,
        "preserve_account_statistics": True,
        "preserve_ai_usage": True,
        "restore_tables": list(
            restore_storage.INSERT_ORDER
        ),
    }
