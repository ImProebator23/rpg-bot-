from uuid import uuid4

from psycopg.types.json import Jsonb

import config
from database import db
from game_clock import get_countdown, validate_minutes
from stories import (
    StoryError,
    require_story,
    validate_text,
    validate_uuid,
)


QUEST_TYPES = {
    "main",
    "side",
    "personal",
    "relationship",
    "survival",
    "exploration",
    "investigation",
    "custom",
}

QUEST_STATUSES = {
    "available",
    "active",
    "completed",
    "failed",
    "abandoned",
}

FINAL_STATUSES = {
    "completed",
    "failed",
    "abandoned",
}

TRANSITIONS = {
    "available": {"active", "failed", "abandoned"},
    "active": {"completed", "failed", "abandoned"},
    "completed": set(),
    "failed": set(),
    "abandoned": set(),
}


class QuestError(StoryError):
    pass


def validate_progress(value: int) -> int:
    if type(value) is not int or not 0 <= value <= 100:
        raise QuestError(
            "INVALID_PROGRESS",
            "Прогресс должен быть от 0 до 100.",
        )

    return value


def validate_objectives(objectives) -> list:
    if objectives is None:
        return []

    if not isinstance(objectives, list) or len(objectives) > 20:
        raise QuestError(
            "INVALID_OBJECTIVES",
            "Некорректный список целей.",
        )

    result = []
    names = set()

    for objective in objectives:
        title = validate_text(objective, 250)
        key = " ".join(title.casefold().split())

        if key in names:
            raise QuestError(
                "DUPLICATE_OBJECTIVE",
                "Цели задания не должны повторяться.",
            )

        names.add(key)

        result.append({
            "title": title,
            "completed": False,
        })

    return result


def require_quest(conn, story_id, quest_id, lock=False):
    quest_id = validate_uuid(quest_id)

    query = """
        SELECT *
        FROM rpg_quests
        WHERE story_id = %s AND id = %s
    """

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (story_id, quest_id),
    ).fetchone()

    if not row:
        raise QuestError(
            "QUEST_NOT_FOUND",
            "Задание не найдено.",
            404,
        )

    return row


def create_quest(
    conn,
    story: dict,
    title: str,
    description: str = "",
    quest_type: str = "side",
    objectives=None,
    deadline_game_minutes=None,
    active: bool = True,
    turn_number: int = 0,
) -> dict:
    if not config.FEATURE_QUESTS:
        raise QuestError(
            "QUESTS_DISABLED",
            "Система заданий отключена.",
            403,
        )

    title = validate_text(title, 150)
    description = validate_text(
        description, 2000, required=False
    )

    if (
        not isinstance(quest_type, str)
        or quest_type not in QUEST_TYPES
    ):
        raise QuestError(
            "INVALID_QUEST_TYPE",
            "Неизвестный тип задания.",
        )

    if type(active) is not bool:
        raise QuestError(
            "INVALID_QUEST_STATE",
            "Некорректное состояние задания.",
        )

    if type(turn_number) is not int or turn_number < 0:
        raise QuestError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    objectives = validate_objectives(objectives)

    if deadline_game_minutes is not None:
        validate_minutes(deadline_game_minutes)

        if deadline_game_minutes <= story["game_minutes"]:
            raise QuestError(
                "INVALID_DEADLINE",
                "Срок задания должен быть в будущем.",
            )

    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM rpg_quests
        WHERE story_id = %s
          AND status IN ('active', 'available')
        """,
        (story["id"],),
    ).fetchone()

    if row["total"] >= config.MEMORY_MAX_ACTIVE_QUESTS:
        raise QuestError(
            "QUEST_LIMIT",
            "Достигнут лимит текущих заданий.",
            409,
        )

    duplicate = conn.execute(
        """
        SELECT id
        FROM rpg_quests
        WHERE story_id = %s
          AND LOWER(title) = LOWER(%s)
          AND status IN ('active', 'available')
        LIMIT 1
        """,
        (story["id"], title),
    ).fetchone()

    if duplicate:
        raise QuestError(
            "QUEST_ALREADY_EXISTS",
            "Такое задание уже существует.",
            409,
        )

    return conn.execute(
        """
        INSERT INTO rpg_quests (
            id, story_id, title, description,
            quest_type, status, objectives,
            progress, started_turn,
            deadline_game_minutes
        )
        VALUES (
            %s, %s, %s, %s, %s,
            %s, %s, 0, %s, %s
        )
        RETURNING *
        """,
        (
            uuid4(),
            story["id"],
            title,
            description,
            quest_type,
            "active" if active else "available",
            Jsonb(objectives),
            turn_number if active else None,
            deadline_game_minutes,
        ),
    ).fetchone()


def change_quest_status(
    conn,
    story_id,
    quest_id,
    status: str,
    turn_number: int,
) -> dict:
    if (
        not isinstance(status, str)
        or status not in QUEST_STATUSES
    ):
        raise QuestError(
            "INVALID_QUEST_STATUS",
            "Неизвестный статус задания.",
        )

    if type(turn_number) is not int or turn_number < 0:
        raise QuestError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    quest = require_quest(
        conn, story_id, quest_id, lock=True
    )

    current = quest["status"]

    if current == status:
        return quest

    if status not in TRANSITIONS[current]:
        raise QuestError(
            "INVALID_QUEST_TRANSITION",
            "Такое изменение статуса невозможно.",
            409,
        )

    progress = quest["progress"]
    objectives = list(quest["objectives"] or [])
    started_turn = quest["started_turn"]
    completed_turn = None

    if status == "active":
        started_turn = turn_number

    if status in FINAL_STATUSES:
        completed_turn = turn_number

    if status == "completed":
        progress = 100

        objectives = [
            {**objective, "completed": True}
            for objective in objectives
        ]

    return conn.execute(
        """
        UPDATE rpg_quests
        SET status = %s,
            progress = %s,
            objectives = %s,
            started_turn = %s,
            completed_turn = %s,
            updated_at = NOW()
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (
            status,
            progress,
            Jsonb(objectives),
            started_turn,
            completed_turn,
            quest["id"],
            story_id,
        ),
    ).fetchone()


def update_progress(
    conn,
    story_id,
    quest_id,
    progress: int,
    turn_number: int,
) -> dict:
    progress = validate_progress(progress)

    quest = require_quest(
        conn, story_id, quest_id, lock=True
    )

    if quest["status"] != "active":
        raise QuestError(
            "QUEST_NOT_ACTIVE",
            "Задание не активно.",
            409,
        )

    if progress < quest["progress"]:
        raise QuestError(
            "PROGRESS_DECREASE",
            "Прогресс задания не может уменьшаться.",
            409,
        )

    if progress == 100:
        return change_quest_status(
            conn,
            story_id,
            quest_id,
            "completed",
            turn_number,
        )

    return conn.execute(
        """
        UPDATE rpg_quests
        SET progress = %s,
            updated_at = NOW()
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (progress, quest["id"], story_id),
    ).fetchone()


def complete_objective(
    conn,
    story_id,
    quest_id,
    objective_index: int,
    turn_number: int,
) -> dict:
    quest = require_quest(
        conn, story_id, quest_id, lock=True
    )

    if quest["status"] != "active":
        raise QuestError(
            "QUEST_NOT_ACTIVE",
            "Задание не активно.",
            409,
        )

    objectives = list(quest["objectives"] or [])

    if (
        type(objective_index) is not int
        or not 0 <= objective_index < len(objectives)
    ):
        raise QuestError(
            "OBJECTIVE_NOT_FOUND",
            "Цель задания не найдена.",
            404,
        )

    if objectives[objective_index]["completed"]:
        return quest

    objectives[objective_index]["completed"] = True

    completed = sum(
        1 for item in objectives if item["completed"]
    )

    progress = max(
        quest["progress"],
        completed * 100 // len(objectives),
    )

    conn.execute(
        """
        UPDATE rpg_quests
        SET objectives = %s,
            updated_at = NOW()
        WHERE id = %s AND story_id = %s
        """,
        (Jsonb(objectives), quest["id"], story_id),
    )

    return update_progress(
        conn,
        story_id,
        quest_id,
        progress,
        turn_number,
    )


def get_expired_quests(conn, story_id, game_minutes: int):
    game_minutes = validate_minutes(game_minutes)

    return conn.execute(
        """
        SELECT *
        FROM rpg_quests
        WHERE story_id = %s
          AND status IN ('active', 'available')
          AND deadline_game_minutes IS NOT NULL
          AND deadline_game_minutes <= %s
        ORDER BY deadline_game_minutes ASC
        """,
        (story_id, game_minutes),
    ).fetchall()


def list_quests(
    user_id: int,
    story_id,
    status: str = "all",
) -> list[dict]:
    if (
        not isinstance(status, str)
        or (
            status != "all"
            and status not in QUEST_STATUSES
        )
    ):
        raise QuestError(
            "INVALID_QUEST_STATUS",
            "Некорректный фильтр заданий.",
        )

    with db() as conn:
        story = require_story(conn, user_id, story_id)

        query = """
            SELECT *
            FROM rpg_quests
            WHERE story_id = %s
        """

        params = [story["id"]]

        if status != "all":
            query += " AND status = %s"
            params.append(status)

        query += """
            ORDER BY
                CASE status
                    WHEN 'active' THEN 0
                    WHEN 'available' THEN 1
                    WHEN 'completed' THEN 2
                    ELSE 3
                END,
                deadline_game_minutes ASC NULLS LAST,
                updated_at DESC
            LIMIT 100
        """

        rows = conn.execute(
            query,
            tuple(params),
        ).fetchall()

    result = []

    for row in rows:
        quest = dict(row)
        deadline = quest["deadline_game_minutes"]

        quest["countdown"] = None

        if deadline is not None and quest["status"] not in FINAL_STATUSES:
            quest["countdown"] = get_countdown(
                story["game_minutes"],
                deadline,
            )

        result.append(quest)

    return result
