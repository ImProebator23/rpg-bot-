from datetime import datetime, timezone

import auth
import config

from database import db
from api_core import APIError


ADMIN_DASHBOARD_VERSION = 1

USER_FILTERS = {
    "all",
    "active",
    "blocked",
    "waiting",
    "recent",
    "notifications",
}

MAX_ADMIN_PAGE_SIZE = 100
MAX_ADMIN_OFFSET = 1_000_000
MAX_ACTIVITY_DAYS = 30

BLOCKED_SQL = """
    (
        is_blocked = TRUE
        OR (
            blocked_until IS NOT NULL
            AND blocked_until > NOW()
        )
    )
"""


def require_administrator(admin_id):
    auth.require_admin(admin_id)


def validate_admin_page(limit, offset):
    if (
        type(limit) is not int
        or limit < 1
        or limit > MAX_ADMIN_PAGE_SIZE
    ):
        raise APIError(
            "INVALID_ADMIN_LIMIT",
            "Некорректное количество записей.",
            400,
        )

    if (
        type(offset) is not int
        or offset < 0
        or offset > MAX_ADMIN_OFFSET
    ):
        raise APIError(
            "INVALID_ADMIN_OFFSET",
            "Некорректное смещение страницы.",
            400,
        )


def build_page(items, total, limit, offset):
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(items) < total,
    }


def get_player_counts(conn):
    row = conn.execute(
        f"""
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (
                WHERE access_granted = TRUE
                AND NOT {BLOCKED_SQL}
            ) AS with_access,
            COUNT(*) FILTER (
                WHERE access_granted = FALSE
                AND NOT {BLOCKED_SQL}
            ) AS waiting_access,
            COUNT(*) FILTER (
                WHERE {BLOCKED_SQL}
            ) AS blocked,
            COUNT(*) FILTER (
                WHERE last_seen >= NOW() - INTERVAL '15 minutes'
            ) AS active_15_minutes,
            COUNT(*) FILTER (
                WHERE last_seen >= NOW() - INTERVAL '24 hours'
            ) AS active_24_hours,
            COUNT(*) FILTER (
                WHERE last_seen >= NOW() - INTERVAL '7 days'
            ) AS active_7_days,
            COUNT(*) FILTER (
                WHERE created_at >= NOW() - INTERVAL '24 hours'
            ) AS registered_24_hours,
            COUNT(*) FILTER (
                WHERE notifications_enabled = TRUE
            ) AS notifications_enabled
        FROM rpg_users
        """
    ).fetchone()

    return dict(row)


def get_story_counts(conn):
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS total,
            COUNT(*) FILTER (
                WHERE deleted_at IS NULL
                AND is_archived = FALSE
            ) AS active,
            COUNT(*) FILTER (
                WHERE deleted_at IS NULL
                AND is_archived = TRUE
            ) AS archived,
            COUNT(*) FILTER (
                WHERE deleted_at IS NOT NULL
            ) AS deleted,
            COUNT(*) FILTER (
                WHERE deleted_at IS NULL
                AND is_favorite = TRUE
            ) AS favorites,
            COUNT(*) FILTER (
                WHERE deleted_at IS NULL
                AND parent_story_id IS NOT NULL
            ) AS branches,
            COUNT(*) FILTER (
                WHERE deleted_at IS NULL
                AND total_turns > 0
            ) AS started,
            COALESCE(
                SUM(total_turns) FILTER (
                    WHERE deleted_at IS NULL
                ),
                0
            )::bigint AS total_turns
        FROM rpg_stories
        """
    ).fetchone()

    return dict(row)


def get_world_counts(conn):
    row = conn.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM rpg_messages)
                AS messages,

            (SELECT COUNT(*) FROM rpg_characters)
                AS characters,

            (SELECT COUNT(*) FROM rpg_relationships)
                AS relationships,

            (SELECT COUNT(*) FROM rpg_inventory)
                AS inventory_items,

            (SELECT COUNT(*) FROM rpg_quests)
                AS quests,

            (SELECT COUNT(*) FROM rpg_events)
                AS events,

            (SELECT COUNT(*) FROM rpg_memories)
                AS memories,

            (SELECT COUNT(*) FROM rpg_savepoints
             WHERE is_automatic = FALSE)
                AS manual_savepoints,

            (SELECT COUNT(*) FROM rpg_savepoints
             WHERE is_automatic = TRUE)
                AS recovery_copies,

            (SELECT COUNT(*) FROM rpg_achievements)
                AS unlocked_achievements,

            (SELECT COUNT(*) FROM rpg_media)
                AS media_files
        """
    ).fetchone()

    return dict(row)


def get_invite_counts(conn):
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS total,

            COUNT(*) FILTER (
                WHERE is_active = TRUE
                AND used_count < max_uses
                AND (
                    expires_at IS NULL
                    OR expires_at > NOW()
                )
            ) AS available,

            COUNT(*) FILTER (
                WHERE used_count >= max_uses
            ) AS exhausted,

            COUNT(*) FILTER (
                WHERE expires_at IS NOT NULL
                AND expires_at <= NOW()
            ) AS expired,

            COUNT(*) FILTER (
                WHERE revoked_at IS NOT NULL
            ) AS revoked,

            COALESCE(SUM(used_count), 0)::bigint
                AS total_activations
        FROM rpg_invites
        """
    ).fetchone()

    return dict(row)


def get_ai_counts(conn):
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS used_today,

            COUNT(*) FILTER (
                WHERE success = TRUE
            ) AS successful,

            COUNT(*) FILTER (
                WHERE success = FALSE
                AND error_code IS DISTINCT FROM 'PROCESSING'
            ) AS failed,

            COUNT(*) FILTER (
                WHERE error_code = 'PROCESSING'
                AND success = FALSE
            ) AS processing,

            COUNT(DISTINCT user_id)
                AS unique_users,

            COUNT(*) FILTER (
                WHERE request_type = 'regenerate'
            ) AS regenerations,

            COALESCE(
                SUM(input_tokens),
                0
            )::bigint AS input_tokens,

            COALESCE(
                SUM(output_tokens),
                0
            )::bigint AS output_tokens,

            COALESCE(
                ROUND(
                    AVG(duration_ms) FILTER (
                        WHERE success = TRUE
                    )
                ),
                0
            )::bigint AS average_duration_ms

        FROM rpg_ai_usage

        WHERE created_at >= (
            DATE_TRUNC(
                'day',
                NOW() AT TIME ZONE 'UTC'
            ) AT TIME ZONE 'UTC'
        )
        """
    ).fetchone()

    result = dict(row)

    limit = config.GLOBAL_DAILY_AI_LIMIT
    used = result["used_today"]

    completed = (
        result["successful"]
        + result["failed"]
    )

    result.update({
        "daily_limit": limit,
        "remaining_today": max(0, limit - used),
        "limit_percent": (
            round(used * 100 / limit, 2)
            if limit > 0 else None
        ),
        "success_percent": (
            round(
                result["successful"] * 100 / completed,
                2,
            )
            if completed > 0 else None
        ),
        "total_tokens": (
            result["input_tokens"]
            + result["output_tokens"]
        ),
        "reset_timezone": "UTC",
        "provider": "google",
        "external_quota_verified": False,
        "usage_unit": "generation_reservation",
    })

    return result


def get_generation_counts(conn):
    row = conn.execute(
        """
        SELECT
            COUNT(*) FILTER (
                WHERE status = 'processing'
                AND lease_until > NOW()
            ) AS active,

            COUNT(*) FILTER (
                WHERE status = 'processing'
                AND lease_until <= NOW()
            ) AS expired_processing,

            COUNT(*) FILTER (
                WHERE status = 'completed'
                AND created_at >= NOW() - INTERVAL '24 hours'
            ) AS completed_24_hours,

            COUNT(*) FILTER (
                WHERE status = 'failed'
                AND created_at >= NOW() - INTERVAL '24 hours'
            ) AS failed_24_hours,

            COUNT(*) FILTER (
                WHERE status = 'cancelled'
                AND created_at >= NOW() - INTERVAL '24 hours'
            ) AS cancelled_24_hours
        FROM rpg_turn_requests
        """
    ).fetchone()

    return dict(row)


def get_dashboard(admin_id):
    require_administrator(admin_id)

    with db() as conn:
        players = get_player_counts(conn)
        stories = get_story_counts(conn)
        world = get_world_counts(conn)
        invites = get_invite_counts(conn)
        ai = get_ai_counts(conn)
        generations = get_generation_counts(conn)

    return {
        "version": ADMIN_DASHBOARD_VERSION,
        "generated_at": datetime.now(timezone.utc),
        "players": players,
        "stories": stories,
        "world": world,
        "invites": invites,
        "ai": ai,
        "generations": generations,
        "maintenance": auth.maintenance_enabled(),
        "registration_open": auth.registration_is_open(),
    }


def public_admin_player(row):
    blocked = auth.user_is_blocked(row)

    return {
        "telegram_id": str(row["telegram_id"]),
        "username": row.get("username"),
        "first_name": row.get("first_name"),
        "last_name": row.get("last_name"),
        "language_code": row.get("language_code"),
        "is_admin": auth.is_admin(row["telegram_id"]),
        "access_granted": row["access_granted"],
        "is_blocked": blocked,
        "blocked_until": row.get("blocked_until"),
        "notifications_enabled": row["notifications_enabled"],
        "total_turns": row["total_turns"],
        "total_stories": row["total_stories"],
        "created_at": row["created_at"],
        "last_seen": row["last_seen"],
    }


def get_user_filter_sql(status):
    filters = {
        "all": "TRUE",

        "active": (
            f"access_granted = TRUE AND NOT {BLOCKED_SQL}"
        ),

        "blocked": BLOCKED_SQL,

        "waiting": (
            f"access_granted = FALSE AND NOT {BLOCKED_SQL}"
        ),

        "recent": (
            "last_seen >= NOW() - INTERVAL '15 minutes'"
        ),

        "notifications": (
            "notifications_enabled = TRUE"
        ),
    }

    if status not in filters:
        raise APIError(
            "INVALID_USER_FILTER",
            "Неизвестный фильтр игроков.",
            400,
        )

    return filters[status]


def list_admin_players(
    admin_id,
    limit=30,
    offset=0,
    status="all",
    search="",
):
    require_administrator(admin_id)
    validate_admin_page(limit, offset)

    if not isinstance(search, str) or len(search) > 100:
        raise APIError(
            "INVALID_PLAYER_SEARCH",
            "Некорректный поисковый запрос.",
            400,
        )

    search = search.strip()

    if search.startswith("@"):
        search = search[1:]

    filter_sql = get_user_filter_sql(status)

    where = f"""
        WHERE ({filter_sql})
        AND (
            %s = ''
            OR POSITION(
                LOWER(%s) IN LOWER(COALESCE(username, ''))
            ) > 0
            OR POSITION(
                LOWER(%s) IN LOWER(COALESCE(first_name, ''))
            ) > 0
            OR POSITION(
                LOWER(%s) IN LOWER(COALESCE(last_name, ''))
            ) > 0
            OR telegram_id::text = %s
        )
    """

    parameters = (
        search,
        search,
        search,
        search,
        search,
    )

    with db() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM rpg_users
            {where}
            """,
            parameters,
        ).fetchone()["total"]

        rows = conn.execute(
            f"""
            SELECT telegram_id,
                   username,
                   first_name,
                   last_name,
                   language_code,
                   access_granted,
                   is_blocked,
                   blocked_until,
                   notifications_enabled,
                   total_turns,
                   total_stories,
                   created_at,
                   last_seen
            FROM rpg_users
            {where}
            ORDER BY last_seen DESC,
                     telegram_id ASC
            LIMIT %s OFFSET %s
            """,
            parameters + (limit, offset),
        ).fetchall()

    items = [
        public_admin_player(row)
        for row in rows
    ]

    result = build_page(
        items,
        total,
        limit,
        offset,
    )

    result["status"] = status
    result["search"] = search

    return result


def get_admin_player(admin_id, target_user_id):
    require_administrator(admin_id)

    with db() as conn:
        player = conn.execute(
            """
            SELECT telegram_id,
                   username,
                   first_name,
                   last_name,
                   language_code,
                   access_granted,
                   is_blocked,
                   blocked_until,
                   block_reason,
                   notifications_enabled,
                   total_turns,
                   total_stories,
                   created_at,
                   updated_at,
                   last_seen
            FROM rpg_users
            WHERE telegram_id = %s
            """,
            (target_user_id,),
        ).fetchone()

        if player is None:
            raise APIError(
                "PLAYER_NOT_FOUND",
                "Игрок не найден.",
                404,
            )

        story_statistics = conn.execute(
            """
            SELECT
                COUNT(*) AS total,

                COUNT(*) FILTER (
                    WHERE deleted_at IS NULL
                    AND is_archived = FALSE
                ) AS active,

                COUNT(*) FILTER (
                    WHERE deleted_at IS NULL
                    AND is_archived = TRUE
                ) AS archived,

                COUNT(*) FILTER (
                    WHERE deleted_at IS NOT NULL
                ) AS deleted,

                COUNT(*) FILTER (
                    WHERE deleted_at IS NULL
                    AND parent_story_id IS NOT NULL
                ) AS branches

            FROM rpg_stories
            WHERE owner_id = %s
            """,
            (target_user_id,),
        ).fetchone()

        ai = conn.execute(
            """
            SELECT
                COUNT(*) AS total,

                COUNT(*) FILTER (
                    WHERE success = TRUE
                ) AS successful,

                COUNT(*) FILTER (
                    WHERE success = FALSE
                    AND error_code IS DISTINCT FROM 'PROCESSING'
                ) AS failed,

                COUNT(*) FILTER (
                    WHERE created_at >= (
                        DATE_TRUNC(
                            'day',
                            NOW() AT TIME ZONE 'UTC'
                        ) AT TIME ZONE 'UTC'
                    )
                ) AS used_today,

                COALESCE(
                    SUM(input_tokens),
                    0
                )::bigint AS input_tokens,

                COALESCE(
                    SUM(output_tokens),
                    0
                )::bigint AS output_tokens

            FROM rpg_ai_usage
            WHERE user_id = %s
            """,
            (target_user_id,),
        ).fetchone()

        achievements = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_achievements
            WHERE user_id = %s
            """,
            (target_user_id,),
        ).fetchone()["total"]

    profile = public_admin_player(player)

    profile["block_reason"] = player.get("block_reason")
    profile["updated_at"] = player["updated_at"]

    return {
        "player": profile,
        "stories": dict(story_statistics),
        "ai": dict(ai),
        "achievements": achievements,
        "limits": auth.get_user_limits(target_user_id),
        "private_messages_exposed": False,
    }


def get_activity_history(admin_id, days=7):
    require_administrator(admin_id)

    if (
        type(days) is not int
        or days < 1
        or days > MAX_ACTIVITY_DAYS
    ):
        raise APIError(
            "INVALID_ACTIVITY_PERIOD",
            "Допустимый период: от 1 до 30 дней.",
            400,
        )

    with db() as conn:
        rows = conn.execute(
            """
            WITH calendar AS (
                SELECT generate_series(
                    (NOW() AT TIME ZONE 'UTC')::date
                        - (%s::integer - 1),
                    (NOW() AT TIME ZONE 'UTC')::date,
                    INTERVAL '1 day'
                )::date AS day
            ),

            ai AS (
                SELECT
                    (created_at AT TIME ZONE 'UTC')::date AS day,
                    COUNT(*) AS requests,
                    COUNT(DISTINCT user_id) AS unique_players,
                    COUNT(*) FILTER (
                        WHERE success = TRUE
                    ) AS successful,
                    COUNT(*) FILTER (
                        WHERE success = FALSE
                        AND error_code IS DISTINCT FROM 'PROCESSING'
                    ) AS failed,
                    COALESCE(
                        SUM(input_tokens),
                        0
                    )::bigint AS input_tokens,
                    COALESCE(
                        SUM(output_tokens),
                        0
                    )::bigint AS output_tokens

                FROM rpg_ai_usage

                WHERE created_at >= (
                    (
                        (NOW() AT TIME ZONE 'UTC')::date
                        - (%s::integer - 1)
                    )::timestamp AT TIME ZONE 'UTC'
                )

                GROUP BY 1
            ),

            registrations AS (
                SELECT
                    (created_at AT TIME ZONE 'UTC')::date AS day,
                    COUNT(*) AS new_players

                FROM rpg_users

                WHERE created_at >= (
                    (
                        (NOW() AT TIME ZONE 'UTC')::date
                        - (%s::integer - 1)
                    )::timestamp AT TIME ZONE 'UTC'
                )

                GROUP BY 1
            ),

            created_stories AS (
                SELECT
                    (created_at AT TIME ZONE 'UTC')::date AS day,
                    COUNT(*) AS new_stories

                FROM rpg_stories

                WHERE created_at >= (
                    (
                        (NOW() AT TIME ZONE 'UTC')::date
                        - (%s::integer - 1)
                    )::timestamp AT TIME ZONE 'UTC'
                )

                GROUP BY 1
            )

            SELECT
                c.day,
                COALESCE(a.requests, 0) AS requests,
                COALESCE(a.unique_players, 0) AS unique_players,
                COALESCE(a.successful, 0) AS successful,
                COALESCE(a.failed, 0) AS failed,
                COALESCE(a.input_tokens, 0) AS input_tokens,
                COALESCE(a.output_tokens, 0) AS output_tokens,
                COALESCE(r.new_players, 0) AS new_players,
                COALESCE(s.new_stories, 0) AS new_stories

            FROM calendar AS c

            LEFT JOIN ai AS a
                ON a.day = c.day

            LEFT JOIN registrations AS r
                ON r.day = c.day

            LEFT JOIN created_stories AS s
                ON s.day = c.day

            ORDER BY c.day ASC
            """,
            (days, days, days, days),
        ).fetchall()

    return {
        "days": days,
        "timezone": "UTC",
        "items": [dict(row) for row in rows],
        "total": len(rows),
    }


def get_admin_logs(
    admin_id,
    limit=30,
    offset=0,
    target_user_id=None,
):
    require_administrator(admin_id)
    validate_admin_page(limit, offset)

    with db() as conn:
        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_admin_logs
            WHERE (
                %s::bigint IS NULL
                OR target_user_id = %s::bigint
            )
            """,
            (target_user_id, target_user_id),
        ).fetchone()["total"]

        rows = conn.execute(
            """
            SELECT id,
                   admin_id,
                   action,
                   target_user_id,
                   created_at
            FROM rpg_admin_logs
            WHERE (
                %s::bigint IS NULL
                OR target_user_id = %s::bigint
            )
            ORDER BY created_at DESC,
                     id DESC
            LIMIT %s OFFSET %s
            """,
            (
                target_user_id,
                target_user_id,
                limit,
                offset,
            ),
        ).fetchall()

    items = []

    for row in rows:
        target = row["target_user_id"]

        items.append({
            "id": str(row["id"]),
            "admin_id": str(row["admin_id"]),
            "action": row["action"],
            "target_user_id": (
                str(target)
                if target is not None
                else None
            ),
            "created_at": row["created_at"],
        })

    return build_page(
        items,
        total,
        limit,
        offset,
    )


def get_server_overview(admin_id):
    require_administrator(admin_id)

    with db() as conn:
        database_available = (
            conn.execute(
                "SELECT 1 AS available"
            ).fetchone()["available"] == 1
        )

    return {
        "application": {
            "name": config.APP_NAME,
            "version": config.APP_VERSION,
        },
        "generated_at": datetime.now(timezone.utc),
        "database": {
            "available": database_available,
            "engine": "PostgreSQL",
            "pool_max": config.DB_POOL_MAX,
        },
        "registration": {
            "open": auth.registration_is_open(),
            "maintenance": auth.maintenance_enabled(),
        },
        "ai": {
            "enabled": config.AI_ENABLED,
            "model_configured": bool(config.GEMINI_MODEL),
            "provider": "google",
            "user_daily_limit": config.USER_DAILY_AI_LIMIT,
            "admin_daily_limit": config.ADMIN_DAILY_AI_LIMIT,
            "global_daily_limit": config.GLOBAL_DAILY_AI_LIMIT,
            "maximum_concurrent": config.AI_MAX_CONCURRENT_REQUESTS,
            "queue_size": config.AI_MAX_QUEUE_SIZE,
            "maximum_retries": config.AI_MAX_RETRIES,
            "external_quota_verified": False,
        },
        "features": {
            "cloud_saves": config.FEATURE_CLOUD_SAVES,
            "characters": config.FEATURE_CHARACTERS,
            "relationships": config.FEATURE_RELATIONSHIPS,
            "inventory": config.FEATURE_INVENTORY,
            "quests": config.FEATURE_QUESTS,
            "game_time": config.FEATURE_GAME_TIME,
            "achievements": config.FEATURE_ACHIEVEMENTS,
            "savepoints": config.FEATURE_SAVEPOINTS,
            "branches": config.FEATURE_STORY_BRANCHES,
            "custom_actions": config.FEATURE_CUSTOM_ACTIONS,
            "regeneration": config.FEATURE_REGENERATION,
            "export": config.FEATURE_EXPORT,
            "import": config.FEATURE_IMPORT,
            "memory": config.MEMORY_ENABLED,
            "images": config.FEATURE_IMAGE_GENERATION,
            "video": config.FEATURE_VIDEO_GENERATION,
            "gallery": config.FEATURE_GALLERY,
        },
        "limits": {
            "stories_per_user": config.MAX_STORIES_PER_USER,
            "stories_admin": config.MAX_STORIES_ADMIN,
            "savepoints_per_story": config.MAX_SAVEPOINTS_PER_STORY,
            "characters_per_story": config.MAX_CHARACTERS_PER_STORY,
            "inventory_items": config.MAX_INVENTORY_ITEMS,
            "action_length": config.MAX_ACTION_LENGTH,
            "trash_retention_days": config.TRASH_RETENTION_DAYS,
        },
    }


def get_admin_dashboard_info():
    return {
        "version": ADMIN_DASHBOARD_VERSION,
        "player_statistics": True,
        "story_statistics": True,
        "world_statistics": True,
        "ai_statistics": True,
        "generation_statistics": True,
        "activity_history": True,
        "player_search": True,
        "player_filters": sorted(USER_FILTERS),
        "player_details": True,
        "admin_logs": True,
        "server_overview": True,
        "maximum_activity_days": MAX_ACTIVITY_DAYS,
        "maximum_page_size": MAX_ADMIN_PAGE_SIZE,
        "private_messages_exposed": False,
        "credentials_exposed": False,
    }
