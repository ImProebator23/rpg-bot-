import config
from auth import get_user_limits
from database import db


USAGE_LOCK_ID = 741004025


class UsageError(Exception):
    def __init__(self, code: str, message: str, status: int = 429):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def to_dict(self) -> dict:
        return {
            "success": False,
            "error": {
                "code": self.code,
                "message": self.message,
            },
        }


def get_usage_counts(conn, user_id: int) -> dict:
    return conn.execute(
        """
        SELECT
            COUNT(*) FILTER (
                WHERE created_at >=
                    DATE_TRUNC('day', NOW() AT TIME ZONE 'UTC')
                    AT TIME ZONE 'UTC'
            ) AS global_today,

            COUNT(*) FILTER (
                WHERE user_id = %s
                  AND created_at >=
                    DATE_TRUNC('day', NOW() AT TIME ZONE 'UTC')
                    AT TIME ZONE 'UTC'
            ) AS user_today,

            COUNT(*) FILTER (
                WHERE user_id = %s
                  AND created_at > NOW() - INTERVAL '1 minute'
            ) AS user_minute,

            MAX(created_at) FILTER (
                WHERE user_id = %s
            ) AS last_request,

            EXTRACT(EPOCH FROM (
                NOW() - MAX(created_at) FILTER (
                    WHERE user_id = %s
                )
            )) AS seconds_since_last

        FROM rpg_ai_usage
        WHERE created_at >= LEAST(
            DATE_TRUNC('day', NOW() AT TIME ZONE 'UTC')
                AT TIME ZONE 'UTC',
            NOW() - INTERVAL '1 day'
        )
        """,
        (user_id, user_id, user_id, user_id),
    ).fetchone()


def reserve_generation(
    user_id: int,
    model: str,
    request_type: str = "text",
) -> int:
    if not config.AI_ENABLED:
        raise UsageError(
            "AI_DISABLED",
            "Генерация временно отключена.",
            503,
        )

    if not isinstance(model, str) or not model.strip():
        raise UsageError(
            "MODEL_NOT_CONFIGURED",
            "Модель ИИ не настроена.",
            503,
        )

    if request_type not in ("text", "regenerate"):
        raise UsageError(
            "INVALID_REQUEST_TYPE",
            "Неизвестный тип генерации.",
            400,
        )

    limits = get_user_limits(user_id)

    with db() as conn:
        conn.execute(
            "SELECT pg_advisory_xact_lock(%s)",
            (USAGE_LOCK_ID,),
        )

        counts = get_usage_counts(conn, user_id)

        if counts["global_today"] >= config.GLOBAL_DAILY_AI_LIMIT:
            raise UsageError(
                "GLOBAL_DAILY_LIMIT",
                "Общий дневной лимит генерации исчерпан.",
            )

        if counts["user_today"] >= limits["daily_ai_limit"]:
            raise UsageError(
                "USER_DAILY_LIMIT",
                "Ваш дневной лимит генерации исчерпан.",
            )

        if counts["user_minute"] >= limits["ai_requests_per_minute"]:
            raise UsageError(
                "USER_MINUTE_LIMIT",
                "Слишком много запросов. Подождите немного.",
            )

        seconds = counts["seconds_since_last"]
        cooldown = limits["action_cooldown_seconds"]

        if seconds is not None and float(seconds) < cooldown:
            raise UsageError(
                "ACTION_COOLDOWN",
                "Подождите перед следующим действием.",
            )

        row = conn.execute(
            """
            INSERT INTO rpg_ai_usage
                (user_id, provider, model, request_type,
                 success, error_code)
            VALUES (%s, %s, %s, %s, FALSE, %s)
            RETURNING id
            """,
            (
                user_id,
                "google",
                model.strip()[:150],
                request_type,
                "PROCESSING",
            ),
        ).fetchone()

    return row["id"]


def finish_generation(
    usage_id: int,
    success: bool,
    input_tokens: int = 0,
    output_tokens: int = 0,
    duration_ms: int = 0,
    error_code: str | None = None,
) -> bool:
    if type(success) is not bool:
        raise ValueError("Некорректный статус генерации.")

    input_tokens = min(max(int(input_tokens), 0), 2147483647)
    output_tokens = min(max(int(output_tokens), 0), 2147483647)
    duration_ms = min(max(int(duration_ms), 0), 2147483647)

    if success:
        error_code = None
    else:
        error_code = str(error_code or "AI_ERROR")[:100]

    with db() as conn:
        row = conn.execute(
            """
            UPDATE rpg_ai_usage
            SET success = %s,
                input_tokens = %s,
                output_tokens = %s,
                duration_ms = %s,
                error_code = %s
            WHERE id = %s
              AND error_code = 'PROCESSING'
            RETURNING id
            """,
            (
                success,
                input_tokens,
                output_tokens,
                duration_ms,
                error_code,
                usage_id,
            ),
        ).fetchone()

    return row is not None


def get_usage_status(user_id: int) -> dict:
    limits = get_user_limits(user_id)

    with db() as conn:
        counts = get_usage_counts(conn, user_id)

        statistics = conn.execute(
            """
            SELECT
                COUNT(*) FILTER (
                    WHERE success = TRUE
                ) AS successful,

                COUNT(*) FILTER (
                    WHERE success = FALSE
                      AND error_code IS DISTINCT FROM 'PROCESSING'
                ) AS failed,

                COUNT(*) FILTER (
                    WHERE error_code = 'PROCESSING'
                ) AS processing,

                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens

            FROM rpg_ai_usage
            WHERE user_id = %s
              AND created_at >=
                DATE_TRUNC('day', NOW() AT TIME ZONE 'UTC')
                AT TIME ZONE 'UTC'
            """,
            (user_id,),
        ).fetchone()

    remaining = max(
        0,
        limits["daily_ai_limit"] - counts["user_today"],
    )

    global_remaining = max(
        0,
        config.GLOBAL_DAILY_AI_LIMIT - counts["global_today"],
    )

    return {
        "daily_limit": limits["daily_ai_limit"],
        "used_today": counts["user_today"],
        "remaining_today": remaining,
        "available_generations": min(remaining, global_remaining),
        "requests_last_minute": counts["user_minute"],
        "minute_limit": limits["ai_requests_per_minute"],
        "cooldown_seconds": limits["action_cooldown_seconds"],
        "successful": statistics["successful"],
        "failed": statistics["failed"],
        "processing": statistics["processing"],
        "input_tokens": int(statistics["input_tokens"]),
        "output_tokens": int(statistics["output_tokens"]),
        "reset_timezone": "UTC",
    }


def get_global_usage_statistics() -> dict:
    with db() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_requests,
                COUNT(DISTINCT user_id) AS unique_users,

                COUNT(*) FILTER (
                    WHERE success = TRUE
                ) AS successful,

                COUNT(*) FILTER (
                    WHERE success = FALSE
                      AND error_code IS DISTINCT FROM 'PROCESSING'
                ) AS failed,

                COUNT(*) FILTER (
                    WHERE error_code = 'PROCESSING'
                ) AS processing,

                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,

                COALESCE(
                    AVG(duration_ms) FILTER (WHERE success = TRUE),
                    0
                ) AS average_duration_ms

            FROM rpg_ai_usage
            WHERE created_at >=
                DATE_TRUNC('day', NOW() AT TIME ZONE 'UTC')
                AT TIME ZONE 'UTC'
            """
        ).fetchone()

    return {
        "daily_limit": config.GLOBAL_DAILY_AI_LIMIT,
        "total_requests": row["total_requests"],
        "remaining": max(
            0,
            config.GLOBAL_DAILY_AI_LIMIT - row["total_requests"],
        ),
        "unique_users": row["unique_users"],
        "successful": row["successful"],
        "failed": row["failed"],
        "processing": row["processing"],
        "input_tokens": int(row["input_tokens"]),
        "output_tokens": int(row["output_tokens"]),
        "average_duration_ms": round(
            float(row["average_duration_ms"]), 2
        ),
    }
