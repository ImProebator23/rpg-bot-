from datetime import datetime, timezone

import auth
import config

from database import db
from psycopg.types.json import Jsonb

from api_core import APIError
from admin_dashboard import (
    build_page,
    validate_admin_page,
    public_admin_player,
)


ADMIN_MANAGEMENT_VERSION = 1

MAX_BLOCK_HOURS = 8760
MAX_BLOCK_REASON = 500
MAX_INVITE_DAYS = 365

INVITE_FILTERS = {
    "all",
    "active",
    "expired",
    "exhausted",
    "revoked",
}


def require_admin(admin_id):
    auth.require_admin(admin_id)


def require_confirmation(confirmed):
    if confirmed is not True:
        raise APIError(
            "CONFIRMATION_REQUIRED",
            "Необходимо подтвердить действие.",
            400,
        )


def require_target(admin_id, target_user_id):
    require_admin(admin_id)

    if (
        type(target_user_id) is not int
        or target_user_id < 1
        or target_user_id > 9_223_372_036_854_775_807
    ):
        raise APIError(
            "INVALID_PLAYER_ID",
            "Некорректный идентификатор игрока.",
            400,
        )

    if auth.is_admin(target_user_id):
        raise APIError(
            "ADMIN_PROTECTED",
            "Нельзя изменить права администратора.",
            403,
        )

    player = auth.get_user(target_user_id)

    if player is None:
        raise APIError(
            "PLAYER_NOT_FOUND",
            "Игрок не найден.",
            404,
        )

    return player


def get_updated_player(target_user_id):
    player = auth.get_user(target_user_id)

    if player is None:
        raise APIError(
            "PLAYER_NOT_FOUND",
            "Игрок не найден.",
            404,
        )

    result = public_admin_player(player)

    result["block_reason"] = player.get("block_reason")

    return result


def grant_player_access(
    admin_id,
    target_user_id,
    confirmed=False,
):
    require_target(admin_id, target_user_id)
    require_confirmation(confirmed)

    auth.grant_access(
        admin_id,
        target_user_id,
    )

    return {
        "updated": True,
        "action": "grant_access",
        "player": get_updated_player(target_user_id),
    }


def revoke_player_access(
    admin_id,
    target_user_id,
    confirmed=False,
):
    require_target(admin_id, target_user_id)
    require_confirmation(confirmed)

    auth.revoke_access(
        admin_id,
        target_user_id,
    )

    return {
        "updated": True,
        "action": "revoke_access",
        "player": get_updated_player(target_user_id),
        "stories_preserved": True,
    }


def block_player(
    admin_id,
    target_user_id,
    reason,
    duration_hours=None,
    confirmed=False,
):
    require_target(admin_id, target_user_id)
    require_confirmation(confirmed)

    if (
        not isinstance(reason, str)
        or not reason.strip()
        or len(reason.strip()) > MAX_BLOCK_REASON
        or "\x00" in reason
    ):
        raise APIError(
            "INVALID_BLOCK_REASON",
            "Укажите причину блокировки до 500 символов.",
            400,
        )

    if duration_hours is not None:
        if (
            type(duration_hours) is not int
            or duration_hours < 1
            or duration_hours > MAX_BLOCK_HOURS
        ):
            raise APIError(
                "INVALID_BLOCK_DURATION",
                "Допустимый срок блокировки: от 1 до 8760 часов.",
                400,
            )

    auth.block_user(
        admin_id,
        target_user_id,
        reason=reason.strip(),
        duration_hours=duration_hours,
    )

    return {
        "updated": True,
        "action": "block",
        "permanent": duration_hours is None,
        "duration_hours": duration_hours,
        "player": get_updated_player(target_user_id),
        "stories_preserved": True,
    }


def unblock_player(
    admin_id,
    target_user_id,
    confirmed=False,
):
    require_target(admin_id, target_user_id)
    require_confirmation(confirmed)

    auth.unblock_user(
        admin_id,
        target_user_id,
    )

    return {
        "updated": True,
        "action": "unblock",
        "player": get_updated_player(target_user_id),
    }


def validate_invite_options(max_uses, expiration_days):
    if (
        type(max_uses) is not int
        or max_uses < 1
        or max_uses > config.INVITE_MAX_USES
    ):
        raise APIError(
            "INVALID_INVITE_USES",
            "Некорректное количество активаций.",
            400,
        )

    if (
        type(expiration_days) is not int
        or expiration_days < 1
        or expiration_days > MAX_INVITE_DAYS
    ):
        raise APIError(
            "INVALID_INVITE_EXPIRATION",
            "Срок действия должен составлять от 1 до 365 дней.",
            400,
        )


def invite_status(row):
    now = datetime.now(timezone.utc)

    if row.get("revoked_at") is not None:
        return "revoked"

    if not row["is_active"]:
        if row["used_count"] >= row["max_uses"]:
            return "exhausted"

        return "revoked"

    expires_at = row.get("expires_at")

    if expires_at is not None and expires_at <= now:
        return "expired"

    if row["used_count"] >= row["max_uses"]:
        return "exhausted"

    return "active"


def public_invite(row):
    status = invite_status(row)

    remaining = max(
        0,
        row["max_uses"] - row["used_count"],
    )

    return {
        "id": str(row["id"]),
        "code_hint": row.get("code_hint"),
        "max_uses": row["max_uses"],
        "used_count": row["used_count"],
        "remaining_uses": remaining,
        "status": status,
        "available": status == "active",
        "is_active": row["is_active"],
        "created_at": row["created_at"],
        "expires_at": row.get("expires_at"),
        "revoked_at": row.get("revoked_at"),
    }


def log_action(
    conn,
    admin_id,
    action,
    details=None,
    target_user_id=None,
):
    conn.execute(
        """
        INSERT INTO rpg_admin_logs (
            admin_id,
            action,
            target_user_id,
            details
        )
        VALUES (%s, %s, %s, %s)
        """,
        (
            admin_id,
            action,
            target_user_id,
            Jsonb(details or {}),
        ),
    )


def create_admin_invite(
    admin_id,
    max_uses=1,
    expiration_days=7,
    confirmed=False,
):
    require_admin(admin_id)
    require_confirmation(confirmed)

    validate_invite_options(
        max_uses,
        expiration_days,
    )

    with db() as conn:
        created = None
        code = None

        for _ in range(5):
            code = auth.generate_invite_code()
            code_hash = auth.hash_invite_code(code)
            code_hint = code[-5:]

            created = conn.execute(
                """
                INSERT INTO rpg_invites (
                    code_hash,
                    code_hint,
                    created_by,
                    max_uses,
                    used_count,
                    is_active,
                    expires_at
                )
                VALUES (
                    %s,
                    %s,
                    %s,
                    %s,
                    0,
                    TRUE,
                    NOW() + (%s * INTERVAL '1 day')
                )
                ON CONFLICT (code_hash) DO NOTHING
                RETURNING id,
                          code_hint,
                          max_uses,
                          used_count,
                          is_active,
                          expires_at,
                          created_at,
                          revoked_at
                """,
                (
                    code_hash,
                    code_hint,
                    admin_id,
                    max_uses,
                    expiration_days,
                ),
            ).fetchone()

            if created is not None:
                break

        if created is None:
            raise APIError(
                "INVITE_CREATION_FAILED",
                "Не удалось создать уникальное приглашение.",
                503,
            )

        log_action(
            conn,
            admin_id,
            "admin_invite_created",
            details={
                "invite_id": created["id"],
                "max_uses": max_uses,
                "expiration_days": expiration_days,
            },
        )

        return {
            "created": True,
            "code": code,
            "show_once": True,
            "invite": public_invite(created),
        }


def get_invite_filter_sql(status):
    filters = {
        "all": "TRUE",

        "active": """
            is_active = TRUE
            AND revoked_at IS NULL
            AND used_count < max_uses
            AND (
                expires_at IS NULL
                OR expires_at > NOW()
            )
        """,

        "expired": """
            is_active = TRUE
            AND revoked_at IS NULL
            AND expires_at IS NOT NULL
            AND expires_at <= NOW()
        """,

        "exhausted": """
            revoked_at IS NULL
            AND used_count >= max_uses
            AND (
                is_active = FALSE
                OR expires_at IS NULL
                OR expires_at > NOW()
            )
        """,

        "revoked": """
            revoked_at IS NOT NULL
            OR (
                is_active = FALSE
                AND used_count < max_uses
            )
        """,
    }

    if status not in filters:
        raise APIError(
            "INVALID_INVITE_FILTER",
            "Неизвестный фильтр приглашений.",
            400,
        )

    return filters[status]


def list_admin_invites(
    admin_id,
    limit=30,
    offset=0,
    status="all",
):
    require_admin(admin_id)
    validate_admin_page(limit, offset)

    filter_sql = get_invite_filter_sql(status)

    with db() as conn:
        total = conn.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM rpg_invites
            WHERE ({filter_sql})
            """
        ).fetchone()["total"]

        rows = conn.execute(
            f"""
            SELECT id,
                   code_hint,
                   max_uses,
                   used_count,
                   is_active,
                   expires_at,
                   created_at,
                   revoked_at
            FROM rpg_invites
            WHERE ({filter_sql})
            ORDER BY created_at DESC,
                     id DESC
            LIMIT %s OFFSET %s
            """,
            (limit, offset),
        ).fetchall()

    items = [
        public_invite(row)
        for row in rows
    ]

    result = build_page(
        items,
        total,
        limit,
        offset,
    )

    result["status"] = status

    return result


def require_invite(conn, invite_id, lock=False):
    if (
        type(invite_id) is not int
        or invite_id < 1
        or invite_id > 9_223_372_036_854_775_807
    ):
        raise APIError(
            "INVALID_INVITE_ID",
            "Некорректный идентификатор приглашения.",
            400,
        )

    query = """
        SELECT id,
               code_hint,
               max_uses,
               used_count,
               is_active,
               expires_at,
               created_at,
               revoked_at
        FROM rpg_invites
        WHERE id = %s
    """

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (invite_id,),
    ).fetchone()

    if row is None:
        raise APIError(
            "INVITE_NOT_FOUND",
            "Приглашение не найдено.",
            404,
        )

    return row


def get_admin_invite(admin_id, invite_id):
    require_admin(admin_id)

    with db() as conn:
        row = require_invite(
            conn,
            invite_id,
        )

        return {
            "invite": public_invite(row),
        }


def revoke_admin_invite(
    admin_id,
    invite_id,
    confirmed=False,
):
    require_admin(admin_id)
    require_confirmation(confirmed)

    with db() as conn:
        row = require_invite(
            conn,
            invite_id,
            lock=True,
        )

        if row["revoked_at"] is not None:
            return {
                "revoked": True,
                "already_revoked": True,
                "invite": public_invite(row),
            }

        updated = conn.execute(
            """
            UPDATE rpg_invites
            SET is_active = FALSE,
                revoked_at = NOW()
            WHERE id = %s
            RETURNING id,
                      code_hint,
                      max_uses,
                      used_count,
                      is_active,
                      expires_at,
                      created_at,
                      revoked_at
            """,
            (invite_id,),
        ).fetchone()

        log_action(
            conn,
            admin_id,
            "admin_invite_revoked",
            details={
                "invite_id": invite_id,
                "used_count": row["used_count"],
            },
        )

        return {
            "revoked": True,
            "already_revoked": False,
            "invite": public_invite(updated),
        }


def get_invite_activations(
    admin_id,
    invite_id,
    limit=30,
    offset=0,
):
    require_admin(admin_id)
    validate_admin_page(limit, offset)

    with db() as conn:
        invite = require_invite(
            conn,
            invite_id,
        )

        total = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM rpg_invite_uses
            WHERE invite_id = %s
            """,
            (invite_id,),
        ).fetchone()["total"]

        rows = conn.execute(
            """
            SELECT iu.user_id,
                   iu.used_at,
                   u.username,
                   u.first_name,
                   u.last_name
            FROM rpg_invite_uses AS iu
            JOIN rpg_users AS u
              ON u.telegram_id = iu.user_id
            WHERE iu.invite_id = %s
            ORDER BY iu.used_at DESC,
                     iu.id DESC
            LIMIT %s OFFSET %s
            """,
            (invite_id, limit, offset),
        ).fetchall()

    items = [
        {
            "telegram_id": str(row["user_id"]),
            "username": row.get("username"),
            "first_name": row.get("first_name"),
            "last_name": row.get("last_name"),
            "used_at": row["used_at"],
        }
        for row in rows
    ]

    result = build_page(
        items,
        total,
        limit,
        offset,
    )

    result["invite"] = public_invite(invite)

    return result


def get_management_info():
    return {
        "version": ADMIN_MANAGEMENT_VERSION,
        "manual_access": True,
        "revoke_access": True,
        "temporary_blocks": True,
        "permanent_blocks": True,
        "unblock": True,
        "admin_self_protection": True,
        "invite_creation": True,
        "invite_revocation": True,
        "invite_activation_history": True,
        "invite_filters": sorted(INVITE_FILTERS),
        "maximum_block_hours": MAX_BLOCK_HOURS,
        "maximum_reason_length": MAX_BLOCK_REASON,
        "maximum_invite_days": MAX_INVITE_DAYS,
        "maximum_invite_uses": config.INVITE_MAX_USES,
        "full_invite_visible_once": True,
        "invite_hashes_exposed": False,
        "stories_preserved": True,
    }
