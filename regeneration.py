from psycopg.types.json import Jsonb

import config
from snapshots import build_scene_metadata, load_last_snapshot
from stories import StoryError


class RegenerationError(StoryError):
    pass


def prepare_regeneration(conn, story: dict) -> dict:
    if not config.FEATURE_REGENERATION:
        raise RegenerationError(
            "REGENERATION_DISABLED",
            "Перегенерация отключена.",
            403,
        )

    if story["total_turns"] < 1:
        raise RegenerationError(
            "NO_SCENE",
            "Пока нет сцены для перегенерации.",
            409,
        )

    rows = conn.execute(
        """
        SELECT id, role, content, metadata
        FROM rpg_messages
        WHERE story_id = %s
          AND turn_number = %s
          AND role IN ('user', 'assistant')
        """,
        (story["id"], story["total_turns"]),
    ).fetchall()

    messages = {
        row["role"]: row
        for row in rows
    }

    if "user" not in messages or "assistant" not in messages:
        raise RegenerationError(
            "INCOMPLETE_TURN",
            "Последний ход сохранён не полностью.",
            409,
        )

    snapshot = load_last_snapshot(conn, story)

    assistant = messages["assistant"]
    metadata = assistant["metadata"] or {}

    return {
        "action": messages["user"]["content"],
        "previous_scene": assistant["content"],
        "assistant_id": assistant["id"],
        "snapshot": snapshot,
        "context": snapshot["context"],
        "regeneration_count": int(
            metadata.get("regeneration_count", 0)
        ),
    }


def replace_last_scene(
    conn,
    story: dict,
    scene,
    preparation: dict,
    revision: int,
) -> dict:
    turn_number = story["total_turns"]

    metadata = build_scene_metadata(
        snapshot=preparation["snapshot"],
        revision=revision,
        regenerated=True,
        regeneration_count=(
            preparation["regeneration_count"] + 1
        ),
    )

    message = conn.execute(
        """
        UPDATE rpg_messages
        SET content = %s,
            choices = %s,
            scene_data = %s,
            metadata = %s
        WHERE id = %s
          AND story_id = %s
          AND turn_number = %s
          AND role = 'assistant'
        RETURNING id, created_at, is_bookmarked
        """,
        (
            scene.narrative,
            Jsonb(scene.choices),
            Jsonb(scene.storage_data()),
            metadata,
            preparation["assistant_id"],
            story["id"],
            turn_number,
        ),
    ).fetchone()

    if not message:
        raise RegenerationError(
            "SCENE_REPLACEMENT_FAILED",
            "Не удалось заменить последнюю сцену.",
            409,
        )

    conn.execute(
        """
        UPDATE rpg_memories
        SET is_active = FALSE,
            updated_at = NOW()
        WHERE story_id = %s
          AND source_turn = %s
          AND category = 'event'
          AND is_active = TRUE
        """,
        (story["id"], turn_number),
    )

    return message
