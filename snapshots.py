from copy import deepcopy

from psycopg.types.json import Jsonb

from stories import StoryError


SNAPSHOT_VERSION = 1


class SnapshotError(StoryError):
    pass


def create_turn_snapshot(story: dict, context: dict) -> dict:
    return {
        "version": SNAPSHOT_VERSION,
        "story_id": str(story["id"]),
        "revision": story["revision"],
        "total_turns": story["total_turns"],
        "game_minutes": story["game_minutes"],
        "game_time": story["game_time"],
        "current_location": story["current_location"],
        "memory_summary": story["memory_summary"],
        "context": deepcopy(context),
    }


def validate_snapshot(snapshot: dict, story: dict) -> dict:
    if not isinstance(snapshot, dict):
        raise SnapshotError(
            "INVALID_SNAPSHOT",
            "Снимок состояния повреждён.",
            409,
        )

    required = {
        "version",
        "story_id",
        "revision",
        "total_turns",
        "game_minutes",
        "game_time",
        "current_location",
        "memory_summary",
        "context",
    }

    if not required.issubset(snapshot):
        raise SnapshotError(
            "INCOMPLETE_SNAPSHOT",
            "Снимок состояния неполный.",
            409,
        )

    if snapshot["version"] != SNAPSHOT_VERSION:
        raise SnapshotError(
            "SNAPSHOT_VERSION",
            "Версия снимка состояния не поддерживается.",
            409,
        )

    if snapshot["story_id"] != str(story["id"]):
        raise SnapshotError(
            "SNAPSHOT_MISMATCH",
            "Снимок принадлежит другой истории.",
            409,
        )

    for key in ("revision", "total_turns", "game_minutes"):
        if type(snapshot[key]) is not int or snapshot[key] < 0:
            raise SnapshotError(
                "INVALID_SNAPSHOT",
                "Некорректные данные снимка.",
                409,
            )

    if snapshot["total_turns"] != story["total_turns"] - 1:
        raise SnapshotError(
            "SNAPSHOT_OUTDATED",
            "Снимок не соответствует последнему ходу.",
            409,
        )

    if snapshot["revision"] >= story["revision"]:
        raise SnapshotError(
            "SNAPSHOT_REVISION",
            "Некорректная версия состояния.",
            409,
        )

    if not isinstance(snapshot["context"], dict):
        raise SnapshotError(
            "INVALID_CONTEXT",
            "Игровой контекст повреждён.",
            409,
        )

    for key in ("game_time", "current_location", "memory_summary"):
        if not isinstance(snapshot[key], str):
            raise SnapshotError(
                "INVALID_SNAPSHOT",
                "Некорректные текстовые данные снимка.",
                409,
            )

    return deepcopy(snapshot)


def load_last_snapshot(conn, story: dict) -> dict:
    row = conn.execute(
        """
        SELECT id, metadata
        FROM rpg_messages
        WHERE story_id = %s
          AND turn_number = %s
          AND role = 'assistant'
        """,
        (story["id"], story["total_turns"]),
    ).fetchone()

    if not row:
        raise SnapshotError(
            "SNAPSHOT_NOT_FOUND",
            "Последняя сцена не найдена.",
            404,
        )

    metadata = row["metadata"] or {}
    snapshot = metadata.get("before_turn")

    if not snapshot:
        raise SnapshotError(
            "SNAPSHOT_UNAVAILABLE",
            "Для этой сцены перегенерация недоступна.",
            409,
        )

    return validate_snapshot(snapshot, story)


def remove_previous_snapshot(conn, story_id, turn_number: int) -> None:
    if turn_number <= 0:
        return

    conn.execute(
        """
        UPDATE rpg_messages
        SET metadata = metadata - 'before_turn'
        WHERE story_id = %s
          AND turn_number = %s
          AND role = 'assistant'
        """,
        (story_id, turn_number),
    )


def build_scene_metadata(
    snapshot: dict,
    revision: int,
    regenerated: bool = False,
    regeneration_count: int = 0,
) -> Jsonb:
    return Jsonb({
        "before_turn": snapshot,
        "revision": revision,
        "regenerated": regenerated,
        "regeneration_count": regeneration_count,
    })
