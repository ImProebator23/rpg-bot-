import hashlib
import json

import config
from database import db
from stories import StoryError, require_story, validate_uuid


class TurnError(StoryError):
    pass


def get_lease_seconds() -> int:
    attempts = min(config.AI_MAX_RETRIES + 1, 3)

    return (
        config.AI_TIMEOUT_SECONDS * attempts
        + 90
    )


def action_hash(
    action: str,
    mode: str,
    expected_revision: int,
) -> str:
    payload = json.dumps(
        {
            "action": action.strip(),
            "mode": mode,
            "revision": expected_revision,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_turn(
    action: str,
    mode: str,
    expected_revision: int,
) -> None:
    if not isinstance(action, str) or not action.strip():
        raise TurnError(
            "EMPTY_ACTION",
            "Введите действие персонажа.",
        )

    if len(action) > config.MAX_ADMIN_ACTION_LENGTH:
        raise TurnError(
            "ACTION_TOO_LONG",
            "Действие слишком длинное.",
        )

    if mode not in ("start", "continue", "regenerate"):
        raise TurnError(
            "INVALID_MODE",
            "Неизвестный режим хода.",
        )

    if type(expected_revision) is not int or expected_revision < 0:
        raise TurnError(
            "INVALID_REVISION",
            "Некорректная версия истории.",
        )


def expire_old_turns(conn, story_id) -> None:
    conn.execute(
        """
        UPDATE rpg_turn_requests
        SET status = 'failed',
            error_code = 'TURN_EXPIRED',
            completed_at = NOW()
        WHERE story_id = %s
          AND status = 'processing'
          AND lease_until <= NOW()
        """,
        (story_id,),
    )


def reserve_turn(
    user_id: int,
    story_id,
    request_id,
    action: str,
    expected_revision: int,
    mode: str = "continue",
) -> dict:
    validate_turn(action, mode, expected_revision)

    request_id = validate_uuid(request_id)
    story_id = validate_uuid(story_id)

    fingerprint = action_hash(
        action,
        mode,
        expected_revision,
    )

    with db() as conn:
        story = require_story(
            conn,
            user_id,
            story_id,
            lock=True,
        )

        expire_old_turns(conn, story_id)

        existing = conn.execute(
            """
            SELECT id, user_id, story_id, request_hash,
                   status, result_revision, error_code
            FROM rpg_turn_requests
            WHERE id = %s
            """,
            (request_id,),
        ).fetchone()

        if existing:
            if (
                existing["user_id"] != user_id
                or existing["story_id"] != story_id
                or existing["request_hash"] != fingerprint
            ):
                raise TurnError(
                    "REQUEST_CONFLICT",
                    "Идентификатор запроса уже используется.",
                    409,
                )

            return {
                "created": False,
                "request_id": request_id,
                "status": existing["status"],
                "result_revision": existing["result_revision"],
                "error_code": existing["error_code"],
            }

        if story["is_archived"]:
            raise TurnError(
                "STORY_ARCHIVED",
                "Сначала верните историю из архива.",
                409,
            )

        if story["revision"] != expected_revision:
            raise TurnError(
                "REVISION_CONFLICT",
                "История изменилась. Обновите чат.",
                409,
            )

        if mode == "start" and story["total_turns"] > 0:
            raise TurnError(
                "STORY_ALREADY_STARTED",
                "История уже начата.",
                409,
            )

        if mode in ("continue", "regenerate"):
            if story["total_turns"] == 0:
                raise TurnError(
                    "STORY_NOT_STARTED",
                    "Сначала начните историю.",
                    409,
                )

        if mode == "regenerate" and not config.FEATURE_REGENERATION:
            raise TurnError(
                "REGENERATION_DISABLED",
                "Перегенерация отключена.",
                403,
            )

        busy = conn.execute(
            """
            SELECT 1
            FROM rpg_turn_requests
            WHERE story_id = %s
              AND status = 'processing'
            LIMIT 1
            """,
            (story_id,),
        ).fetchone()

        if busy:
            raise TurnError(
                "TURN_IN_PROGRESS",
                "Предыдущий ход ещё обрабатывается.",
                409,
            )

        inserted = conn.execute(
            """
            INSERT INTO rpg_turn_requests
                (id, user_id, story_id, expected_revision,
                 request_hash, status, lease_until)
            VALUES (
                %s, %s, %s, %s, %s, 'processing',
                NOW() + (%s * INTERVAL '1 second')
            )
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            (
                request_id,
                user_id,
                story_id,
                expected_revision,
                fingerprint,
                get_lease_seconds(),
            ),
        ).fetchone()

        if not inserted:
            raise TurnError(
                "REQUEST_CONFLICT",
                "Запрос уже обрабатывается.",
                409,
            )

        return {
            "created": True,
            "request_id": request_id,
            "status": "processing",
            "expected_revision": expected_revision,
            "mode": mode,
        }


def require_active_turn(
    conn,
    user_id: int,
    story_id,
    request_id,
) -> dict:
    story = require_story(
        conn,
        user_id,
        story_id,
        lock=True,
    )

    row = conn.execute(
        """
        SELECT id, expected_revision,
               status, lease_until > NOW() AS valid_lease
        FROM rpg_turn_requests
        WHERE id = %s
          AND user_id = %s
          AND story_id = %s
        FOR UPDATE
        """,
        (
            validate_uuid(request_id),
            user_id,
            story["id"],
        ),
    ).fetchone()

    if not row:
        raise TurnError(
            "TURN_NOT_FOUND",
            "Ход не найден.",
            404,
        )

    if row["status"] != "processing":
        raise TurnError(
            "TURN_NOT_ACTIVE",
            "Этот ход уже завершён.",
            409,
        )

    if not row["valid_lease"]:
        raise TurnError(
            "TURN_EXPIRED",
            "Время обработки хода истекло.",
            409,
        )

    if row["expected_revision"] != story["revision"]:
        raise TurnError(
            "REVISION_CONFLICT",
            "История была изменена.",
            409,
        )

    if story["is_archived"]:
        raise TurnError(
            "STORY_ARCHIVED",
            "История перенесена в архив.",
            409,
        )

    return story


def complete_turn(
    conn,
    user_id: int,
    story_id,
    request_id,
    result_revision: int,
) -> None:
    row = conn.execute(
        """
        UPDATE rpg_turn_requests
        SET status = 'completed',
            result_revision = %s,
            completed_at = NOW(),
            lease_until = NULL
        WHERE id = %s
          AND user_id = %s
          AND story_id = %s
          AND status = 'processing'
          AND expected_revision = %s
          AND lease_until > NOW()
        RETURNING id
        """,
        (
            result_revision,
            validate_uuid(request_id),
            user_id,
            validate_uuid(story_id),
            result_revision - 1,
        ),
    ).fetchone()

    if not row:
        raise TurnError(
            "TURN_COMPLETION_FAILED",
            "Не удалось подтвердить сохранение хода.",
            409,
        )


def fail_turn(
    user_id: int,
    story_id,
    request_id,
    error_code: str,
) -> bool:
    error_code = str(error_code)[:100]

    with db() as conn:
        row = conn.execute(
            """
            UPDATE rpg_turn_requests
            SET status = 'failed',
                error_code = %s,
                completed_at = NOW(),
                lease_until = NULL
            WHERE id = %s
              AND story_id = %s
              AND user_id = %s
              AND status = 'processing'
            RETURNING id
            """,
            (
                error_code,
                validate_uuid(request_id),
                validate_uuid(story_id),
                user_id,
            ),
        ).fetchone()

    return row is not None


def get_turn_status(
    user_id: int,
    story_id,
    request_id,
) -> dict:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        expire_old_turns(conn, story["id"])

        row = conn.execute(
            """
            SELECT id, status, expected_revision,
                   result_revision, error_code,
                   created_at, completed_at
            FROM rpg_turn_requests
            WHERE id = %s
              AND story_id = %s
              AND user_id = %s
            """,
            (
                validate_uuid(request_id),
                story["id"],
                user_id,
            ),
        ).fetchone()

    if not row:
        raise TurnError(
            "TURN_NOT_FOUND",
            "Ход не найден.",
            404,
        )

    return row
