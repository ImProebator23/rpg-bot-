import config

from achievement_catalog import (
    ACHIEVEMENTS,
    CATEGORIES,
    METRICS,
    RARITIES,
    get_catalog_info,
)

from auth import (
    get_user,
    require_access,
    require_game_available,
    require_not_blocked,
)

from database import db
from stories import StoryError


ACHIEVEMENT_VERSION = 1


class AchievementError(StoryError):
    pass


def require_achievement_access(user_id):
    if not config.FEATURE_ACHIEVEMENTS:
        raise AchievementError(
            "ACHIEVEMENTS_DISABLED",
            "Достижения временно отключены.",
            403,
        )

    if type(user_id) is not int or user_id <= 0:
        raise AchievementError(
            "INVALID_USER",
            "Некорректный пользователь.",
            401,
        )

    user = get_user(user_id)

    if user is None:
        raise AchievementError(
            "USER_NOT_FOUND",
            "Пользователь не найден.",
            404,
        )

    require_game_available(user)

    return user


def lock_achievement_owner(conn, user_id):
    user = conn.execute(
        """
        SELECT *
        FROM rpg_users
        WHERE telegram_id = %s
        FOR UPDATE
        """,
        (user_id,),
    ).fetchone()

    if user is None:
        raise AchievementError(
            "USER_NOT_FOUND",
            "Пользователь не найден.",
            404,
        )

    require_not_blocked(user)
    require_access(user)

    return user


def load_achievement_metrics(conn, user_id):
    row = conn.execute(
        """
        WITH owned AS MATERIALIZED (
            SELECT
                id,
                parent_story_id,
                total_turns,
                game_minutes
            FROM rpg_stories
            WHERE owner_id = %s
              AND deleted_at IS NULL
        ),

        story_metrics AS (
            SELECT
                COUNT(*) FILTER (
                    WHERE parent_story_id IS NOT NULL
                ) AS branches,
                COALESCE(MAX(total_turns), 0) AS longest_story,
                COALESCE(MAX(game_minutes), 0) AS game_minutes
            FROM owned
        ),

        character_counts AS (
            SELECT
                c.story_id,
                COUNT(*) AS total
            FROM rpg_characters AS c
            JOIN owned AS s ON s.id = c.story_id
            WHERE c.character_type <> 'player'
            GROUP BY c.story_id
        ),

        relationship_metrics AS (
            SELECT
                COALESCE(MAX(r.trust), 0) AS max_trust,
                COALESCE(MAX(r.respect), 0) AS max_respect,
                COALESCE(MAX(r.affection), 0) AS max_affection,
                COALESCE(MAX(r.hostility), 0) AS max_hostility
            FROM rpg_relationships AS r
            JOIN owned AS s ON s.id = r.story_id
        ),

        inventory_counts AS (
            SELECT
                i.story_id,
                COUNT(*) AS total
            FROM rpg_inventory AS i
            JOIN owned AS s ON s.id = i.story_id
            GROUP BY i.story_id
        ),

        quest_counts AS (
            SELECT
                q.story_id,
                COUNT(*) AS total,
                COUNT(*) FILTER (
                    WHERE q.status = 'completed'
                ) AS completed
            FROM rpg_quests AS q
            JOIN owned AS s ON s.id = q.story_id
            GROUP BY q.story_id
        ),

        event_counts AS (
            SELECT
                e.story_id,
                COUNT(*) AS completed
            FROM rpg_events AS e
            JOIN owned AS s ON s.id = e.story_id
            WHERE e.status = 'completed'
            GROUP BY e.story_id
        ),

        bookmark_counts AS (
            SELECT
                m.story_id,
                COUNT(*) AS total
            FROM rpg_messages AS m
            JOIN owned AS s ON s.id = m.story_id
            WHERE m.is_bookmarked = TRUE
            GROUP BY m.story_id
        )

        SELECT
            u.total_turns,
            u.total_stories,

            sm.branches,
            sm.longest_story,
            sm.game_minutes,

            rm.max_trust,
            rm.max_respect,
            rm.max_affection,
            rm.max_hostility,

            COALESCE(
                (SELECT MAX(total) FROM character_counts),
                0
            ) AS characters,

            COALESCE(
                (SELECT MAX(total) FROM inventory_counts),
                0
            ) AS inventory_slots,

            COALESCE(
                (SELECT MAX(total) FROM quest_counts),
                0
            ) AS quests_total,

            COALESCE(
                (SELECT MAX(completed) FROM quest_counts),
                0
            ) AS quests_completed,

            COALESCE(
                (SELECT MAX(completed) FROM event_counts),
                0
            ) AS events_completed,

            COALESCE(
                (SELECT MAX(total) FROM bookmark_counts),
                0
            ) AS bookmarks,

            (
                SELECT COUNT(*)
                FROM rpg_savepoints AS sp
                JOIN owned AS s ON s.id = sp.story_id
                WHERE sp.is_automatic = FALSE
            ) AS manual_savepoints

        FROM rpg_users AS u
        CROSS JOIN story_metrics AS sm
        CROSS JOIN relationship_metrics AS rm
        WHERE u.telegram_id = %s
        """,
        (
            user_id,
            user_id,
        ),
    ).fetchone()

    if row is None:
        raise AchievementError(
            "USER_NOT_FOUND",
            "Пользователь не найден.",
            404,
        )

    return normalize_metrics(row)


def normalize_metrics(metrics):
    if not isinstance(metrics, dict):
        raise AchievementError(
            "INVALID_METRICS",
            "Некорректные данные прогресса.",
            500,
        )

    result = {}

    for metric in METRICS:
        value = metrics.get(metric)

        if type(value) is not int or value < 0:
            raise AchievementError(
                "INVALID_METRICS",
                "Некорректные данные прогресса.",
                500,
            )

        result[metric] = value

    return result


def calculate_progress(achievement, metrics, unlocked=False):
    current = metrics.get(achievement.metric, 0)

    if type(current) is not int or current < 0:
        raise AchievementError(
            "INVALID_PROGRESS",
            "Некорректный прогресс достижения.",
            500,
        )

    target = achievement.target

    if unlocked:
        current = target
    else:
        current = min(current, target)

    percent = current * 100 // target

    return {
        "current": current,
        "target": target,
        "percent": min(100, percent),
        "completed": current >= target,
    }


def get_unlocked_rows(conn, user_id):
    rows = conn.execute(
        """
        SELECT
            achievement_code,
            title,
            description,
            unlocked_at
        FROM rpg_achievements
        WHERE user_id = %s
        ORDER BY unlocked_at DESC, id DESC
        """,
        (user_id,),
    ).fetchall()

    return {
        row["achievement_code"]: row
        for row in rows
    }


def insert_achievement(conn, user_id, achievement):
    return conn.execute(
        """
        INSERT INTO rpg_achievements (
            user_id,
            achievement_code,
            title,
            description
        )
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (
            user_id,
            achievement_code
        ) DO NOTHING
        RETURNING
            achievement_code,
            title,
            description,
            unlocked_at
        """,
        (
            user_id,
            achievement.code,
            achievement.title,
            achievement.description,
        ),
    ).fetchone()


def public_achievement(achievement, metrics, row=None):
    unlocked = row is not None
    hidden = achievement.secret and not unlocked

    if hidden:
        return {
            "code": None,
            "title": "Секретное достижение",
            "description": "Условия получения скрыты.",
            "icon": "🔒",
            "category": achievement.category,
            "category_title": CATEGORIES[achievement.category],
            "rarity": achievement.rarity,
            "rarity_title": RARITIES[achievement.rarity]["title"],
            "color": RARITIES[achievement.rarity]["color"],
            "points": achievement.points,
            "secret": True,
            "hidden": True,
            "unlocked": False,
            "unlocked_at": None,
            "progress": None,
        }

    progress = calculate_progress(
        achievement,
        metrics,
        unlocked=unlocked,
    )

    return {
        "code": achievement.code,
        "title": achievement.title,
        "description": achievement.description,
        "icon": achievement.icon,
        "category": achievement.category,
        "category_title": CATEGORIES[achievement.category],
        "rarity": achievement.rarity,
        "rarity_title": RARITIES[achievement.rarity]["title"],
        "color": RARITIES[achievement.rarity]["color"],
        "points": achievement.points,
        "secret": achievement.secret,
        "hidden": False,
        "unlocked": unlocked,
        "unlocked_at": (
            row["unlocked_at"].isoformat()
            if unlocked else None
        ),
        "progress": progress,
    }


def synchronize_achievements(conn, user_id):
    metrics = load_achievement_metrics(
        conn,
        user_id,
    )

    unlocked = get_unlocked_rows(
        conn,
        user_id,
    )

    received = []

    for achievement in ACHIEVEMENTS:
        if achievement.code in unlocked:
            continue

        current = metrics[achievement.metric]

        if current < achievement.target:
            continue

        row = insert_achievement(
            conn,
            user_id,
            achievement,
        )

        if row is None:
            continue

        unlocked[achievement.code] = row

        received.append(
            public_achievement(
                achievement,
                metrics,
                row,
            )
        )

    return {
        "metrics": metrics,
        "unlocked": unlocked,
        "received": received,
    }


def build_achievement_statistics(unlocked):
    total = len(ACHIEVEMENTS)

    received = 0
    points = 0
    maximum_points = 0
    secret_total = 0
    secret_received = 0

    rarity_statistics = {
        key: {
            "title": data["title"],
            "color": data["color"],
            "total": 0,
            "unlocked": 0,
        }
        for key, data in RARITIES.items()
    }

    category_statistics = {
        key: {
            "title": title,
            "total": 0,
            "unlocked": 0,
        }
        for key, title in CATEGORIES.items()
    }

    for achievement in ACHIEVEMENTS:
        maximum_points += achievement.points

        rarity = rarity_statistics[achievement.rarity]
        category = category_statistics[achievement.category]

        rarity["total"] += 1
        category["total"] += 1

        if achievement.secret:
            secret_total += 1

        if achievement.code not in unlocked:
            continue

        received += 1
        points += achievement.points

        rarity["unlocked"] += 1
        category["unlocked"] += 1

        if achievement.secret:
            secret_received += 1

    return {
        "total": total,
        "unlocked": received,
        "locked": total - received,
        "percent": received * 100 // max(total, 1),
        "points": points,
        "maximum_points": maximum_points,
        "secret_total": secret_total,
        "secret_unlocked": secret_received,
        "rarities": rarity_statistics,
        "categories": category_statistics,
    }


def check_achievements(user_id):
    require_achievement_access(user_id)

    with db() as conn:
        lock_achievement_owner(conn, user_id)

        result = synchronize_achievements(
            conn,
            user_id,
        )

        received = result["received"]

        return {
            "success": True,
            "new_achievements": received,
            "new_count": len(received),
            "new_points": sum(
                item["points"]
                for item in received
            ),
            "statistics": build_achievement_statistics(
                result["unlocked"]
            ),
        }


def list_achievements(
    user_id,
    category="all",
    rarity="all",
    status="all",
):
    require_achievement_access(user_id)

    if not isinstance(category, str) or (
        category != "all"
        and category not in CATEGORIES
    ):
        raise AchievementError(
            "INVALID_CATEGORY",
            "Неизвестная категория достижений.",
            400,
        )

    if not isinstance(rarity, str) or (
        rarity != "all"
        and rarity not in RARITIES
    ):
        raise AchievementError(
            "INVALID_RARITY",
            "Неизвестная редкость достижения.",
            400,
        )

    if not isinstance(status, str) or status not in (
        "all",
        "unlocked",
        "locked",
    ):
        raise AchievementError(
            "INVALID_STATUS",
            "Неизвестный фильтр достижений.",
            400,
        )

    with db() as conn:
        lock_achievement_owner(conn, user_id)

        result = synchronize_achievements(
            conn,
            user_id,
        )

        metrics = result["metrics"]
        unlocked = result["unlocked"]

        items = []

        for achievement in ACHIEVEMENTS:
            if (
                category != "all"
                and achievement.category != category
            ):
                continue

            if (
                rarity != "all"
                and achievement.rarity != rarity
            ):
                continue

            row = unlocked.get(achievement.code)

            if status == "unlocked" and row is None:
                continue

            if status == "locked" and row is not None:
                continue

            items.append(
                public_achievement(
                    achievement,
                    metrics,
                    row,
                )
            )

        return {
            "items": items,
            "total": len(items),
            "new_achievements": result["received"],
            "statistics": build_achievement_statistics(
                unlocked
            ),
        }


def get_achievement_statistics(user_id):
    result = check_achievements(user_id)

    return result["statistics"]


def get_recent_achievements(user_id, limit=5):
    if (
        type(limit) is not int
        or limit < 1
        or limit > 40
    ):
        raise AchievementError(
            "INVALID_LIMIT",
            "Некорректное количество достижений.",
            400,
        )

    result = list_achievements(
        user_id,
        status="unlocked",
    )

    items = sorted(
        result["items"],
        key=lambda item: (
            item["unlocked_at"],
            item["code"],
        ),
        reverse=True,
    )

    return {
        "items": items[:limit],
        "total": len(items),
        "limit": limit,
    }


def get_achievement_info():
    catalog = get_catalog_info()

    return {
        "version": ACHIEVEMENT_VERSION,
        "enabled": config.FEATURE_ACHIEVEMENTS,
        "catalog_version": catalog["version"],
        "total": catalog["total"],
        "secret": catalog["secret"],
        "maximum_points": catalog["maximum_points"],
        "rarity_levels": len(RARITIES),
        "categories": len(CATEGORIES),
        "account_wide": True,
        "progress_enabled": True,
        "duplicate_protection": True,
        "persistent_unlocks": True,
        "server_side_validation": True,
        "uses_ai_generation": False,
    }
