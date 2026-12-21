import config
import calendar_engine
import game_clock
import stories

from database import db
from api_core import APIError


WORLD_DATA_VERSION = 1

WORLD_FEATURES = {
    "characters": "FEATURE_CHARACTERS",
    "relationships": "FEATURE_RELATIONSHIPS",
    "inventory": "FEATURE_INVENTORY",
    "quests": "FEATURE_QUESTS",
    "events": "FEATURE_GAME_TIME",
    "memories": "MEMORY_ENABLED",
    "calendar": "FEATURE_GAME_TIME",
}

RELATIONSHIP_METRICS = (
    "trust",
    "respect",
    "sympathy",
    "affection",
    "hostility",
    "jealousy",
)

QUEST_STATUSES = {
    "all",
    "available",
    "active",
    "completed",
    "failed",
    "abandoned",
}

EVENT_STATUSES = {
    "all",
    "pending",
    "completed",
    "cancelled",
}

CHARACTER_FIELDS = (
    "name",
    "character_type",
    "age",
    "gender",
    "occupation",
    "description",
    "location",
    "mood",
    "is_alive",
    "is_active",
    "first_met_turn",
    "last_seen_turn",
)

ITEM_FIELDS = (
    "name",
    "description",
    "category",
    "quantity",
    "rarity",
    "weight",
    "price",
    "durability",
    "is_equipped",
    "acquired_turn",
)

QUEST_FIELDS = (
    "title",
    "description",
    "quest_type",
    "status",
    "progress",
    "started_turn",
    "completed_turn",
    "deadline_game_minutes",
)

EVENT_FIELDS = (
    "title",
    "description",
    "event_type",
    "scheduled_game_minutes",
    "status",
    "created_at",
    "processed_at",
)

MEMORY_FIELDS = (
    "category",
    "content",
    "importance",
    "source_turn",
    "is_pinned",
    "created_at",
)


def require_world_feature(section):
    if not config.FEATURE_CLOUD_SAVES:
        raise APIError(
            "CLOUD_SAVES_DISABLED",
            "Облачные сохранения отключены.",
            403,
        )

    feature = WORLD_FEATURES.get(section)

    if feature is None:
        raise APIError(
            "UNKNOWN_WORLD_SECTION",
            "Неизвестный раздел игрового мира.",
            400,
        )

    if not getattr(config, feature, False):
        raise APIError(
            "WORLD_FEATURE_DISABLED",
            "Этот раздел временно отключён.",
            403,
        )

    if section == "relationships" and not config.FEATURE_CHARACTERS:
        raise APIError(
            "CHARACTERS_DISABLED",
            "Система персонажей отключена.",
            403,
        )


def public_fields(row, fields):
    return {
        key: row.get(key)
        for key in fields
    }


def public_character(row):
    result = public_fields(row, CHARACTER_FIELDS)
    result["id"] = str(row["id"])
    result["is_player"] = row["character_type"] == "player"
    return result


def public_relationship(row):
    result = {
        "character_id": str(row["character_id"]),
        "character_name": row["character_name"],
        "relationship_type": row["relationship_type"],
    }

    for metric in RELATIONSHIP_METRICS:
        result[metric] = row[metric]

    return result


def public_item(row):
    result = public_fields(row, ITEM_FIELDS)
    result["id"] = str(row["id"])

    quantity = row["quantity"]
    weight = row.get("weight")
    price = row.get("price")
    durability = row.get("durability")

    result["total_weight"] = (
        weight * quantity if weight is not None else None
    )

    result["total_value"] = (
        price * quantity if price is not None else None
    )

    result["is_broken"] = (
        durability is not None and durability == 0
    )

    return result


def public_objectives(objectives):
    if not isinstance(objectives, list):
        return []

    result = []

    for objective in objectives[:20]:
        if not isinstance(objective, dict):
            continue

        title = objective.get("title")

        if not isinstance(title, str):
            continue

        result.append({
            "title": title[:250],
            "completed": objective.get("completed") is True,
        })

    return result


def public_quest(row, game_minutes):
    result = public_fields(row, QUEST_FIELDS)
    result["id"] = str(row["id"])

    objectives = public_objectives(row.get("objectives"))
    result["objectives"] = objectives
    result["objectives_total"] = len(objectives)

    result["objectives_completed"] = sum(
        1 for objective in objectives
        if objective["completed"]
    )

    deadline = row.get("deadline_game_minutes")
    result["countdown"] = None

    if (
        config.FEATURE_GAME_TIME
        and deadline is not None
        and row["status"] in {"active", "available"}
    ):
        result["countdown"] = game_clock.get_countdown(
            game_minutes,
            deadline,
        )

    if not config.FEATURE_GAME_TIME:
        result["deadline_game_minutes"] = None

    return result


def public_event(row, game_minutes):
    result = public_fields(row, EVENT_FIELDS)
    result["id"] = str(row["id"])
    result["countdown"] = None

    scheduled = row.get("scheduled_game_minutes")

    if row["status"] == "pending" and scheduled is not None:
        result["countdown"] = game_clock.get_countdown(
            game_minutes,
            scheduled,
        )

    return result


def public_memory(row):
    result = public_fields(row, MEMORY_FIELDS)
    result["id"] = str(row["id"])
    return result


def world_header(story):
    return {
        "story_id": str(story["id"]),
        "revision": story["revision"],
        "turn_number": story["total_turns"],
        "archived": story["is_archived"],
    }


def build_page(story, items, total, limit, offset):
    result = world_header(story)

    result.update({
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
    })

    return result


def get_characters(user_id, story_id, limit, offset, active_only=False):
    require_world_feature("characters")

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_characters
            WHERE story_id = %s
              AND (%s = FALSE OR is_active = TRUE)
            """,
            (story_id, active_only),
        ).fetchone()["total"]

        rows = conn.execute(
            """
            SELECT id, name, character_type, age, gender,
                   occupation, description, location, mood,
                   is_alive, is_active, first_met_turn,
                   last_seen_turn
            FROM rpg_characters
            WHERE story_id = %s
              AND (%s = FALSE OR is_active = TRUE)
            ORDER BY
                CASE WHEN character_type = 'player'
                     THEN 0 ELSE 1 END,
                is_active DESC,
                name ASC,
                id ASC
            LIMIT %s OFFSET %s
            """,
            (story_id, active_only, limit, offset),
        ).fetchall()

        result = build_page(
            story,
            [public_character(row) for row in rows],
            total,
            limit,
            offset,
        )

        result["active_only"] = active_only
        result["maximum"] = config.MAX_CHARACTERS_PER_STORY

        return result


def get_character_card(user_id, story_id, character_id):
    require_world_feature("characters")

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        row = conn.execute(
            """
            SELECT id, name, character_type, age, gender,
                   occupation, description, location, mood,
                   is_alive, is_active, first_met_turn,
                   last_seen_turn
            FROM rpg_characters
            WHERE story_id = %s AND id = %s
            """,
            (story_id, character_id),
        ).fetchone()

        if row is None:
            raise APIError(
                "CHARACTER_NOT_FOUND",
                "Персонаж не найден.",
                404,
            )

        relationship = None

        if (
            config.FEATURE_RELATIONSHIPS
            and row["character_type"] != "player"
        ):
            relation = conn.execute(
                """
                SELECT r.character_id,
                       c.name AS character_name,
                       r.relationship_type,
                       r.trust, r.respect, r.sympathy,
                       r.affection, r.hostility, r.jealousy
                FROM rpg_relationships AS r
                JOIN rpg_characters AS c
                  ON c.id = r.character_id
                 AND c.story_id = r.story_id
                WHERE r.story_id = %s
                  AND r.character_id = %s
                """,
                (story_id, character_id),
            ).fetchone()

            if relation is not None:
                relationship = public_relationship(relation)

        result = world_header(story)
        result["character"] = public_character(row)
        result["relationship"] = relationship

        return result


def get_relationships(user_id, story_id, limit, offset):
    require_world_feature("relationships")

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_relationships AS r
            JOIN rpg_characters AS c
              ON c.id = r.character_id
             AND c.story_id = r.story_id
            WHERE r.story_id = %s
              AND c.character_type <> 'player'
            """,
            (story_id,),
        ).fetchone()["total"]

        rows = conn.execute(
            """
            SELECT r.character_id,
                   c.name AS character_name,
                   r.relationship_type,
                   r.trust, r.respect, r.sympathy,
                   r.affection, r.hostility, r.jealousy
            FROM rpg_relationships AS r
            JOIN rpg_characters AS c
              ON c.id = r.character_id
             AND c.story_id = r.story_id
            WHERE r.story_id = %s
              AND c.character_type <> 'player'
            ORDER BY c.name ASC, c.id ASC
            LIMIT %s OFFSET %s
            """,
            (story_id, limit, offset),
        ).fetchall()

        result = build_page(
            story,
            [public_relationship(row) for row in rows],
            total,
            limit,
            offset,
        )

        result["metrics"] = list(RELATIONSHIP_METRICS)
        result["minimum_value"] = 0
        result["maximum_value"] = 100

        return result


def get_inventory(user_id, story_id, limit, offset):
    require_world_feature("inventory")

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        summary = conn.execute(
            """
            SELECT COUNT(*) AS slots_used,
                   COALESCE(SUM(quantity), 0) AS total_quantity,
                   COALESCE(SUM(weight * quantity), 0)
                       AS known_weight,
                   COALESCE(SUM(price * quantity), 0)
                       AS known_value,
                   COUNT(*) FILTER (
                       WHERE is_equipped = TRUE
                   ) AS equipped_count,
                   COUNT(*) FILTER (
                       WHERE durability = 0
                   ) AS broken_count
            FROM rpg_inventory
            WHERE story_id = %s
            """,
            (story_id,),
        ).fetchone()

        rows = conn.execute(
            """
            SELECT id, name, description, category,
                   quantity, rarity, weight, price,
                   durability, is_equipped, acquired_turn
            FROM rpg_inventory
            WHERE story_id = %s
            ORDER BY is_equipped DESC,
                     category ASC,
                     name ASC,
                     id ASC
            LIMIT %s OFFSET %s
            """,
            (story_id, limit, offset),
        ).fetchall()

        result = build_page(
            story,
            [public_item(row) for row in rows],
            summary["slots_used"],
            limit,
            offset,
        )

        result["summary"] = {
            "slots_used": summary["slots_used"],
            "slots_max": config.MAX_INVENTORY_ITEMS,
            "total_quantity": summary["total_quantity"],
            "known_weight": summary["known_weight"],
            "known_value": summary["known_value"],
            "equipped_count": summary["equipped_count"],
            "broken_count": summary["broken_count"],
        }

        return result


def get_quests(user_id, story_id, limit, offset, status="all"):
    require_world_feature("quests")

    if status not in QUEST_STATUSES:
        raise APIError(
            "INVALID_QUEST_STATUS",
            "Неизвестный статус задания.",
            400,
        )

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_quests
            WHERE story_id = %s
              AND (%s = 'all' OR status = %s)
            """,
            (story_id, status, status),
        ).fetchone()["total"]

        rows = conn.execute(
            """
            SELECT id, title, description, quest_type,
                   status, objectives, progress,
                   started_turn, completed_turn,
                   deadline_game_minutes
            FROM rpg_quests
            WHERE story_id = %s
              AND (%s = 'all' OR status = %s)
            ORDER BY
                CASE status
                    WHEN 'active' THEN 0
                    WHEN 'available' THEN 1
                    WHEN 'completed' THEN 2
                    WHEN 'failed' THEN 3
                    ELSE 4
                END,
                deadline_game_minutes ASC NULLS LAST,
                created_at DESC,
                id ASC
            LIMIT %s OFFSET %s
            """,
            (story_id, status, status, limit, offset),
        ).fetchall()

        items = [
            public_quest(row, story["game_minutes"])
            for row in rows
        ]

        result = build_page(
            story, items, total, limit, offset
        )

        result["status"] = status

        return result


def get_events(user_id, story_id, limit, offset, status="pending"):
    require_world_feature("events")

    if status not in EVENT_STATUSES:
        raise APIError(
            "INVALID_EVENT_STATUS",
            "Неизвестный статус события.",
            400,
        )

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_events
            WHERE story_id = %s
              AND (%s = 'all' OR status = %s)
            """,
            (story_id, status, status),
        ).fetchone()["total"]

        rows = conn.execute(
            """
            SELECT id, title, description, event_type,
                   scheduled_game_minutes, status,
                   created_at, processed_at
            FROM rpg_events
            WHERE story_id = %s
              AND (%s = 'all' OR status = %s)
            ORDER BY
                CASE WHEN status = 'pending'
                     THEN 0 ELSE 1 END,
                scheduled_game_minutes ASC,
                id ASC
            LIMIT %s OFFSET %s
            """,
            (story_id, status, status, limit, offset),
        ).fetchall()

        items = [
            public_event(row, story["game_minutes"])
            for row in rows
        ]

        result = build_page(
            story, items, total, limit, offset
        )

        result["status"] = status

        return result


def get_memories(user_id, story_id, limit, offset, pinned_only=False):
    require_world_feature("memories")

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_memories
            WHERE story_id = %s
              AND is_active = TRUE
              AND (%s = FALSE OR is_pinned = TRUE)
            """,
            (story_id, pinned_only),
        ).fetchone()["total"]

        rows = conn.execute(
            """
            SELECT id, category, content, importance,
                   source_turn, is_pinned, created_at
            FROM rpg_memories
            WHERE story_id = %s
              AND is_active = TRUE
              AND (%s = FALSE OR is_pinned = TRUE)
            ORDER BY is_pinned DESC,
                     importance DESC,
                     source_turn DESC,
                     created_at DESC,
                     id ASC
            LIMIT %s OFFSET %s
            """,
            (story_id, pinned_only, limit, offset),
        ).fetchall()

        result = build_page(
            story,
            [public_memory(row) for row in rows],
            total,
            limit,
            offset,
        )

        result["pinned_only"] = pinned_only

        return result


def get_calendar(user_id, story_id):
    require_world_feature("calendar")

    with db() as conn:
        story = stories.require_story(
            conn, user_id, story_id, lock=True
        )

        settings = story.get("world_settings") or {}
        minutes = story["game_minutes"]
        calendar = None

        start = settings.get("calendar_start")

        if start:
            calendar = calendar_engine.build_calendar_state(
                start,
                minutes,
                southern=settings.get(
                    "southern_hemisphere", False
                ) is True,
            )

        event = conn.execute(
            """
            SELECT id, title, description, event_type,
                   scheduled_game_minutes, status,
                   created_at, processed_at
            FROM rpg_events
            WHERE story_id = %s
              AND status = 'pending'
            ORDER BY scheduled_game_minutes ASC, id ASC
            LIMIT 1
            """,
            (story_id,),
        ).fetchone()

        nearest_event = (
            public_event(event, minutes)
            if event is not None else None
        )

        nearest_quest = None

        if config.FEATURE_QUESTS:
            quest = conn.execute(
                """
                SELECT id, title, description, quest_type,
                       status, objectives, progress,
                       started_turn, completed_turn,
                       deadline_game_minutes
                FROM rpg_quests
                WHERE story_id = %s
                  AND status IN ('active', 'available')
                  AND deadline_game_minutes IS NOT NULL
                ORDER BY deadline_game_minutes ASC, id ASC
                LIMIT 1
                """,
                (story_id,),
            ).fetchone()

            if quest is not None:
                nearest_quest = public_quest(quest, minutes)

        result = world_header(story)

        result.update({
            "game_time": story["game_time"],
            "game_minutes": minutes,
            "location": story["current_location"],
            "elapsed": game_clock.get_elapsed_time(minutes),
            "calendar_enabled": calendar is not None,
            "calendar": calendar,
            "nearest_event": nearest_event,
            "nearest_quest_deadline": nearest_quest,
            "automatic_time_passage": False,
        })

        return result


def get_world_data_info():
    return {
        "version": WORLD_DATA_VERSION,
        "sections": list(WORLD_FEATURES),
        "relationship_metrics": list(RELATIONSHIP_METRICS),
        "owner_validation": True,
        "pagination": True,
        "calendar_support": True,
        "quest_countdowns": True,
        "event_countdowns": True,
        "private_character_knowledge": False,
        "private_ai_context": False,
        "private_undo_journals": False,
        "client_world_modifications": False,
    }
