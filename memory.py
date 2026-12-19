import json
from uuid import uuid4

import config
from database import db


class MemoryErrorRPG(Exception):
    pass


def normalize_fact(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".!?…")


def limit_text(value, maximum: int) -> str:
    if value is None:
        return ""

    return str(value).strip()[:maximum]


def json_length(data) -> int:
    return len(
        json.dumps(
            data,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
    )


def unique_facts(facts: list[str], limit: int = 40) -> list[str]:
    result = []
    seen = set()

    if limit <= 0:
        return result

    for fact in facts:
        if not isinstance(fact, str):
            continue

        text = limit_text(fact, 500)
        key = normalize_fact(text)

        if not key or key in seen:
            continue

        seen.add(key)
        result.append(text)

        if len(result) >= limit:
            break

    return result


def get_story_for_memory(conn, story_id, user_id: int) -> dict:
    story = conn.execute(
        """
        SELECT id, title, description, genre, difficulty,
               world_settings, player_state, world_state,
               memory_summary, current_location, game_time,
               game_minutes, total_turns, revision
        FROM rpg_stories
        WHERE id = %s
          AND owner_id = %s
          AND deleted_at IS NULL
        """,
        (story_id, user_id),
    ).fetchone()

    if not story:
        raise MemoryErrorRPG("История не найдена.")

    return story


def load_recent_messages(conn, story_id) -> list[dict]:
    rows = conn.execute(
        """
        SELECT turn_number, role, content
        FROM rpg_messages
        WHERE story_id = %s
          AND role IN ('user', 'assistant', 'event')
        ORDER BY turn_number DESC, id DESC
        LIMIT %s
        """,
        (story_id, config.MEMORY_RECENT_MESSAGES),
    ).fetchall()

    return [
        {
            "turn": row["turn_number"],
            "role": row["role"],
            "content": limit_text(row["content"], 3500),
        }
        for row in reversed(rows)
    ]


def load_important_facts(conn, story_id) -> list[dict]:
    rows = conn.execute(
        """
        SELECT category, content, importance,
               source_turn, is_pinned
        FROM rpg_memories
        WHERE story_id = %s
          AND is_active = TRUE
        ORDER BY is_pinned DESC,
                 importance DESC,
                 source_turn DESC,
                 created_at DESC
        LIMIT %s
        """,
        (story_id, config.MEMORY_MAX_IMPORTANT_FACTS),
    ).fetchall()

    return [
        {
            "category": row["category"],
            "content": limit_text(row["content"], 500),
            "importance": row["importance"],
            "turn": row["source_turn"],
            "pinned": row["is_pinned"],
        }
        for row in rows
    ]


def load_characters(conn, story_id) -> list[dict]:
    rows = conn.execute(
        """
        SELECT c.name, c.character_type, c.age, c.occupation,
               c.description, c.location, c.mood, c.is_alive,
               r.relationship_type, r.trust, r.respect,
               r.sympathy, r.affection, r.hostility, r.jealousy
        FROM rpg_characters c
        LEFT JOIN rpg_relationships r
          ON r.story_id = c.story_id
         AND r.character_id = c.id
        WHERE c.story_id = %s
          AND c.is_active = TRUE
        ORDER BY
            CASE WHEN c.character_type = 'player' THEN 0 ELSE 1 END,
            c.last_seen_turn DESC NULLS LAST,
            c.updated_at DESC
        LIMIT %s
        """,
        (story_id, config.MEMORY_MAX_ACTIVE_CHARACTERS),
    ).fetchall()

    result = []

    for row in rows:
        character = dict(row)
        character["description"] = limit_text(
            character["description"], 500
        )
        result.append(character)

    return result


def load_inventory(conn, story_id) -> list[dict]:
    rows = conn.execute(
        """
        SELECT name, quantity, category, is_equipped, durability
        FROM rpg_inventory
        WHERE story_id = %s
        ORDER BY is_equipped DESC, updated_at DESC
        LIMIT 50
        """,
        (story_id,),
    ).fetchall()

    return [dict(row) for row in rows]


def load_quests(conn, story_id) -> list[dict]:
    rows = conn.execute(
        """
        SELECT title, description, status,
               progress, deadline_game_minutes
        FROM rpg_quests
        WHERE story_id = %s
          AND status IN ('active', 'available')
        ORDER BY
            CASE WHEN status = 'active' THEN 0 ELSE 1 END,
            deadline_game_minutes ASC NULLS LAST,
            updated_at DESC
        LIMIT %s
        """,
        (story_id, config.MEMORY_MAX_ACTIVE_QUESTS),
    ).fetchall()

    result = []

    for row in rows:
        quest = dict(row)
        quest["description"] = limit_text(quest["description"], 400)
        result.append(quest)

    return result


def load_events(conn, story_id) -> list[dict]:
    rows = conn.execute(
        """
        SELECT title, description, event_type,
               scheduled_game_minutes
        FROM rpg_events
        WHERE story_id = %s
          AND status = 'pending'
        ORDER BY scheduled_game_minutes ASC
        LIMIT 10
        """,
        (story_id,),
    ).fetchall()

    result = []

    for row in rows:
        event = dict(row)
        event["description"] = limit_text(event["description"], 300)
        result.append(event)

    return result


def add_with_budget(
    context: dict,
    key: str,
    values: list,
    budget: int,
    reverse: bool = False,
) -> None:
    context[key] = []

    source = reversed(values) if reverse else values

    for item in source:
        if reverse:
            context[key].insert(0, item)
        else:
            context[key].append(item)

        if json_length(context) > budget:
            if reverse:
                context[key].pop(0)
            else:
                context[key].pop()
            continue


def build_memory_context(
    story: dict,
    messages: list[dict],
    facts: list[dict],
    characters: list[dict],
    inventory: list[dict],
    quests: list[dict],
    events: list[dict],
    budget: int = 16000,
) -> dict:
    if budget < 1000:
        raise MemoryErrorRPG("Недостаточный размер контекста.")

    context = {
        "story": {
            "title": limit_text(story.get("title"), 100),
            "description": limit_text(
                story.get("description"), 1500
            ),
            "genre": limit_text(story.get("genre"), 80),
            "difficulty": limit_text(story.get("difficulty"), 50),
            "location": limit_text(
                story.get("current_location"), 250
            ),
            "game_time": limit_text(story.get("game_time"), 120),
            "game_minutes": story.get("game_minutes", 0),
            "turn": story.get("total_turns", 0),
        },
        "summary": limit_text(
            story.get("memory_summary"),
            min(config.MEMORY_MAX_CHARACTERS, 3000),
        ),
        "messages": [],
        "facts": [],
        "characters": [],
        "inventory": [],
        "quests": [],
        "events": [],
    }

    for key in ("world_settings", "player_state", "world_state"):
        value = story.get(key) or {}

        if not isinstance(value, dict):
            continue

        if json_length(value) <= 1500:
            context[key] = value

    if json_length(context) > budget:
        for key in ("world_state", "world_settings", "player_state"):
            if json_length(context) <= budget:
                break
            context.pop(key, None)

    while json_length(context) > budget and context["summary"]:
        context["summary"] = context["summary"][:-200]

    while (
        json_length(context) > budget
        and context["story"]["description"]
    ):
        context["story"]["description"] = (
            context["story"]["description"][:-200]
        )

    if json_length(context) > budget:
        raise MemoryErrorRPG("Основное состояние слишком большое.")

    base_size = json_length(context)
    available = budget - base_size

    add_with_budget(
        context,
        "messages",
        messages,
        base_size + int(available * 0.45),
        reverse=True,
    )

    add_with_budget(
        context,
        "facts",
        facts,
        base_size + int(available * 0.65),
    )

    add_with_budget(
        context,
        "characters",
        characters,
        base_size + int(available * 0.80),
    )

    add_with_budget(
        context,
        "events",
        events,
        base_size + int(available * 0.87),
    )

    add_with_budget(
        context,
        "quests",
        quests,
        base_size + int(available * 0.94),
    )

    add_with_budget(
        context,
        "inventory",
        inventory,
        budget,
    )

    return context


def get_game_context(
    story_id,
    user_id: int,
    budget: int = 16000,
) -> dict:
    with db() as conn:
        story = get_story_for_memory(conn, story_id, user_id)
        messages = load_recent_messages(conn, story_id)

        facts = []
        characters = []
        inventory = []
        quests = []
        events = []

        if config.MEMORY_ENABLED:
            facts = load_important_facts(conn, story_id)

        if config.FEATURE_CHARACTERS:
            characters = load_characters(conn, story_id)

        if config.FEATURE_INVENTORY:
            inventory = load_inventory(conn, story_id)

        if config.FEATURE_QUESTS:
            quests = load_quests(conn, story_id)

        if config.FEATURE_GAME_TIME:
            events = load_events(conn, story_id)

    return build_memory_context(
        story=story,
        messages=messages,
        facts=facts,
        characters=characters,
        inventory=inventory,
        quests=quests,
        events=events,
        budget=budget,
    )


def save_scene_memories(
    conn,
    story_id,
    turn_number: int,
    facts: list[str],
) -> int:
    if not config.MEMORY_ENABLED:
        return 0

    cleaned = unique_facts(facts, limit=10)

    if not cleaned:
        return 0

    existing = conn.execute(
        """
        SELECT content
        FROM rpg_memories
        WHERE story_id = %s
          AND is_active = TRUE
        ORDER BY created_at DESC
        LIMIT 500
        """,
        (story_id,),
    ).fetchall()

    known = {
        normalize_fact(row["content"])
        for row in existing
    }

    saved = 0

    for fact in cleaned:
        key = normalize_fact(fact)

        if key in known:
            continue

        conn.execute(
            """
            INSERT INTO rpg_memories
                (id, story_id, category, content,
                 importance, source_turn)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                uuid4(),
                story_id,
                "event",
                fact,
                5,
                turn_number,
            ),
        )

        known.add(key)
        saved += 1

    return saved


def update_memory_summary(
    conn,
    story_id,
    previous_summary: str,
    scene_summary: str,
    turn_number: int,
) -> str:
    if not config.MEMORY_ENABLED:
        return previous_summary or ""

    previous = (previous_summary or "").strip()
    latest = limit_text(scene_summary, 1200)

    if not latest:
        return previous

    lines = previous.splitlines() if previous else []
    lines.append(f"Ход {turn_number}: {latest}")

    maximum = config.MEMORY_MAX_CHARACTERS

    while len("\n".join(lines)) > maximum and len(lines) > 1:
        lines.pop(0)

    updated = "\n".join(lines)[-maximum:]

    conn.execute(
        """
        UPDATE rpg_stories
        SET memory_summary = %s,
            updated_at = NOW()
        WHERE id = %s
        """,
        (updated, story_id),
    )

    return updated


def set_memory_pinned(
    user_id: int,
    story_id,
    memory_id,
    pinned: bool,
) -> bool:
    if not isinstance(pinned, bool):
        raise ValueError("Некорректное состояние закрепления.")

    with db() as conn:
        row = conn.execute(
            """
            UPDATE rpg_memories AS m
            SET is_pinned = %s,
                updated_at = NOW()
            FROM rpg_stories AS s
            WHERE m.id = %s
              AND m.story_id = %s
              AND s.id = m.story_id
              AND s.owner_id = %s
              AND s.deleted_at IS NULL
            RETURNING m.id
            """,
            (pinned, memory_id, story_id, user_id),
        ).fetchone()

    return row is not None


def list_story_memories(
    user_id: int,
    story_id,
    limit: int = 50,
    offset: int = 0,
) -> list[dict]:
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    with db() as conn:
        get_story_for_memory(conn, story_id, user_id)

        rows = conn.execute(
            """
            SELECT id, category, content, importance,
                   source_turn, is_pinned, created_at
            FROM rpg_memories
            WHERE story_id = %s
              AND is_active = TRUE
            ORDER BY is_pinned DESC, created_at DESC
            LIMIT %s OFFSET %s
            """,
            (story_id, limit, offset),
        ).fetchall()

    return [dict(row) for row in rows]
