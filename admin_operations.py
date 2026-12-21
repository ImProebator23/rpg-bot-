from datetime import datetime, timedelta, timezone
from uuid import uuid4

import auth
import telegram_bot

from database import db
from psycopg.types.json import Jsonb

from api_core import APIError
from admin_management import log_action


ADMIN_OPERATIONS_VERSION = 1

BROADCAST_KEY = "admin_broadcast_v1"

MAX_BROADCAST_LENGTH = 3000
MAX_BROADCAST_RECIPIENTS = 500
BROADCAST_PREVIEW_MINUTES = 15
BROADCAST_LEASE_SECONDS = 90
BROADCAST_INTERVAL_SECONDS = 1

BROADCAST_LOCK_ID = 741004123

ACTIVE_STATUSES = {
    "draft",
    "running",
}

FINAL_STATUSES = {
    "completed",
    "cancelled",
    "expired",
}


def utc_now():
    return datetime.now(timezone.utc)


def require_admin(admin_id):
    auth.require_admin(admin_id)


def require_confirmation(confirmed):
    if confirmed is not True:
        raise APIError(
            "CONFIRMATION_REQUIRED",
            "Необходимо подтвердить действие.",
            400,
        )


def require_boolean_setting(value):
    if type(value) is not bool:
        raise APIError(
            "INVALID_SERVER_SETTING",
            "Ожидается значение true или false.",
            400,
        )

    return value


def get_server_controls(admin_id):
    require_admin(admin_id)

    return {
        "maintenance": auth.maintenance_enabled(),
        "registration_open": auth.registration_is_open(),
        "persistent_settings": True,
        "administrator_bypass": True,
        "updated_at": utc_now(),
    }


def change_maintenance(
    admin_id,
    enabled,
    confirmed=False,
):
    require_admin(admin_id)
    require_confirmation(confirmed)
    require_boolean_setting(enabled)

    auth.set_maintenance_mode(
        admin_id,
        enabled,
    )

    return {
        "updated": True,
        "setting": "maintenance_mode",
        "enabled": auth.maintenance_enabled(),
        "registration_open": auth.registration_is_open(),
    }


def change_registration(
    admin_id,
    enabled,
    confirmed=False,
):
    require_admin(admin_id)
    require_confirmation(confirmed)
    require_boolean_setting(enabled)

    auth.set_registration_open(
        admin_id,
        enabled,
    )

    return {
        "updated": True,
        "setting": "registration_open",
        "enabled": auth.registration_is_open(),
        "maintenance": auth.maintenance_enabled(),
    }


def validate_broadcast_text(value):
    if not isinstance(value, str):
        raise APIError(
            "INVALID_BROADCAST_TEXT",
            "Текст объявления должен быть строкой.",
            400,
        )

    value = value.strip()

    if not value or len(value) > MAX_BROADCAST_LENGTH:
        raise APIError(
            "INVALID_BROADCAST_LENGTH",
            "Объявление должно содержать от 1 до 3000 символов.",
            400,
        )

    for character in value:
        number = ord(character)

        if number < 32 and character not in "\n\r\t":
            raise APIError(
                "INVALID_BROADCAST_TEXT",
                "Текст содержит недопустимые символы.",
                400,
            )

        if 0xD800 <= number <= 0xDFFF:
            raise APIError(
                "INVALID_BROADCAST_TEXT",
                "Некорректная кодировка текста.",
                400,
            )

    return value


def get_recipient_rows(conn):
    return conn.execute(
        """
        SELECT telegram_id,
               access_granted,
               is_blocked,
               blocked_until,
               notifications_enabled
        FROM rpg_users
        WHERE notifications_enabled = TRUE
          AND access_granted = TRUE
          AND is_blocked = FALSE
          AND (
              blocked_until IS NULL
              OR blocked_until <= NOW()
          )
        ORDER BY telegram_id ASC
        LIMIT %s
        """,
        (MAX_BROADCAST_RECIPIENTS + 1,),
    ).fetchall()


def get_broadcast_audience(admin_id):
    require_admin(admin_id)

    with db() as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_accounts,

                COUNT(*) FILTER (
                    WHERE notifications_enabled = TRUE
                ) AS subscribed,

                COUNT(*) FILTER (
                    WHERE notifications_enabled = TRUE
                    AND access_granted = TRUE
                    AND is_blocked = FALSE
                    AND (
                        blocked_until IS NULL
                        OR blocked_until <= NOW()
                    )
                ) AS eligible

            FROM rpg_users
            """
        ).fetchone()

    return {
        "total_accounts": row["total_accounts"],
        "subscribed": row["subscribed"],
        "eligible": row["eligible"],
        "maximum_recipients": MAX_BROADCAST_RECIPIENTS,
        "within_limit": (
            row["eligible"] <= MAX_BROADCAST_RECIPIENTS
        ),
        "opt_in_required": True,
        "blocked_users_excluded": True,
    }


def lock_broadcast(conn):
    conn.execute(
        """
        SELECT pg_advisory_xact_lock(%s)
        """,
        (BROADCAST_LOCK_ID,),
    )


def load_broadcast(conn):
    row = conn.execute(
        """
        SELECT value
        FROM rpg_server_settings
        WHERE key = %s
        FOR UPDATE
        """,
        (BROADCAST_KEY,),
    ).fetchone()

    if row is None:
        return None

    value = row["value"]

    if not isinstance(value, dict):
        raise APIError(
            "INVALID_BROADCAST_STATE",
            "Повреждено состояние рассылки.",
            500,
        )

    return value


def store_broadcast(conn, admin_id, state):
    conn.execute(
        """
        INSERT INTO rpg_server_settings (
            key,
            value,
            updated_by,
            updated_at
        )
        VALUES (%s, %s, %s, NOW())

        ON CONFLICT (key)
        DO UPDATE SET
            value = EXCLUDED.value,
            updated_by = EXCLUDED.updated_by,
            updated_at = NOW()
        """,
        (
            BROADCAST_KEY,
            Jsonb(state),
            admin_id,
        ),
    )


def require_broadcast(state, broadcast_id):
    if (
        state is None
        or state.get("id") != str(broadcast_id)
    ):
        raise APIError(
            "BROADCAST_NOT_FOUND",
            "Рассылка не найдена.",
            404,
        )

    return state


def expire_draft(state):
    if state["status"] != "draft":
        return False

    expires_at = datetime.fromisoformat(
        state["expires_at"]
    )

    if utc_now() < expires_at:
        return False

    state["status"] = "expired"
    state["finished_at"] = utc_now().isoformat()
    state["recipients"] = []
    state["text"] = ""

    return True


def complete_if_finished(state):
    if state["status"] != "running":
        return False

    if state.get("in_flight") is not None:
        return False

    if state["cursor"] < state["total"]:
        return False

    state["status"] = "completed"
    state["finished_at"] = utc_now().isoformat()

    state["recipients"] = []
    state["text"] = ""

    return True


def recover_expired_delivery(state):
    delivery = state.get("in_flight")

    if not delivery:
        return False

    lease_until = datetime.fromisoformat(
        delivery["lease_until"]
    )

    if utc_now() < lease_until:
        return False

    state["uncertain"] += 1
    state["in_flight"] = None

    complete_if_finished(state)

    return True


def public_broadcast(state):
    processed = (
        state["sent"]
        + state["failed"]
        + state["skipped"]
        + state["uncertain"]
    )

    total = state["total"]

    return {
        "id": state["id"],
        "status": state["status"],
        "total": total,
        "processed": processed,
        "sent": state["sent"],
        "failed": state["failed"],
        "skipped": state["skipped"],
        "uncertain": state["uncertain"],
        "remaining": max(0, total - processed),
        "progress_percent": (
            round(processed * 100 / total, 2)
            if total else 0
        ),
        "created_at": state["created_at"],
        "expires_at": state.get("expires_at"),
        "started_at": state.get("started_at"),
        "finished_at": state.get("finished_at"),
        "delivery_in_progress": (
            state.get("in_flight") is not None
        ),
        "next_attempt_at": state.get("next_attempt_at"),
        "can_confirm": state["status"] == "draft",
        "can_cancel": state["status"] in ACTIVE_STATUSES,
        "can_continue": state["status"] == "running",
    }


def preview_broadcast(admin_id, text):
    require_admin(admin_id)

    text = validate_broadcast_text(text)

    with db() as conn:
        lock_broadcast(conn)

        previous = load_broadcast(conn)

        if previous is not None:
            expire_draft(previous)
            recover_expired_delivery(previous)

            if previous["status"] in ACTIVE_STATUSES:
                raise APIError(
                    "BROADCAST_ALREADY_ACTIVE",
                    "Завершите или отмените предыдущую рассылку.",
                    409,
                )

            if previous.get("in_flight") is not None:
                raise APIError(
                    "BROADCAST_DELIVERY_PENDING",
                    "Предыдущая отправка ещё не завершена.",
                    409,
                )

        rows = get_recipient_rows(conn)

        recipients = [
            row["telegram_id"]
            for row in rows
            if not auth.user_is_blocked(row)
        ]

        if not recipients:
            raise APIError(
                "NO_BROADCAST_RECIPIENTS",
                "Нет игроков, подписавшихся на уведомления.",
                409,
            )

        if len(recipients) > MAX_BROADCAST_RECIPIENTS:
            raise APIError(
                "BROADCAST_RECIPIENT_LIMIT",
                "Количество получателей превышает лимит рассылки.",
                409,
            )

        now = utc_now()

        state = {
            "id": str(uuid4()),
            "status": "draft",
            "text": text,
            "created_at": now.isoformat(),
            "expires_at": (
                now + timedelta(
                    minutes=BROADCAST_PREVIEW_MINUTES
                )
            ).isoformat(),
            "started_at": None,
            "finished_at": None,
            "recipients": recipients,
            "total": len(recipients),
            "cursor": 0,
            "sent": 0,
            "failed": 0,
            "skipped": 0,
            "uncertain": 0,
            "in_flight": None,
            "next_attempt_at": None,
        }

        store_broadcast(conn, admin_id, state)

        log_action(
            conn,
            admin_id,
            "broadcast_preview_created",
            details={
                "broadcast_id": state["id"],
                "recipients": state["total"],
            },
        )

        return {
            "preview": True,
            "text": text,
            "confirmation_required": True,
            "broadcast": public_broadcast(state),
        }


def confirm_broadcast(
    admin_id,
    broadcast_id,
    confirmed=False,
):
    require_admin(admin_id)
    require_confirmation(confirmed)

    with db() as conn:
        lock_broadcast(conn)

        state = require_broadcast(
            load_broadcast(conn),
            broadcast_id,
        )

        if expire_draft(state):
            store_broadcast(conn, admin_id, state)

            return {
                "started": False,
                "expired": True,
                "broadcast": public_broadcast(state),
            }

        if state["status"] != "draft":
            raise APIError(
                "BROADCAST_ALREADY_CONFIRMED",
                "Эту рассылку нельзя подтвердить повторно.",
                409,
            )

        state["status"] = "running"
        state["started_at"] = utc_now().isoformat()

        store_broadcast(conn, admin_id, state)

        log_action(
            conn,
            admin_id,
            "broadcast_confirmed",
            details={
                "broadcast_id": state["id"],
                "recipients": state["total"],
            },
        )

        return {
            "started": True,
            "expired": False,
            "broadcast": public_broadcast(state),
        }


def get_broadcast_status(admin_id):
    require_admin(admin_id)

    with db() as conn:
        lock_broadcast(conn)

        state = load_broadcast(conn)

        if state is None:
            return {
                "available": False,
                "broadcast": None,
            }

        changed = expire_draft(state)

        if recover_expired_delivery(state):
            changed = True

        if changed:
            store_broadcast(conn, admin_id, state)

        result = {
            "available": True,
            "broadcast": public_broadcast(state),
        }

        if state["status"] == "draft":
            result["text"] = state["text"]

        return result


def cancel_broadcast(
    admin_id,
    broadcast_id,
    confirmed=False,
):
    require_admin(admin_id)
    require_confirmation(confirmed)

    with db() as conn:
        lock_broadcast(conn)

        state = require_broadcast(
            load_broadcast(conn),
            broadcast_id,
        )

        if state["status"] == "cancelled":
            return {
                "cancelled": True,
                "already_cancelled": True,
                "broadcast": public_broadcast(state),
            }

        if state["status"] not in ACTIVE_STATUSES:
            raise APIError(
                "BROADCAST_NOT_ACTIVE",
                "Рассылка уже завершена.",
                409,
            )

        state["status"] = "cancelled"
        state["finished_at"] = utc_now().isoformat()
        state["recipients"] = []
        state["text"] = ""

        store_broadcast(conn, admin_id, state)

        log_action(
            conn,
            admin_id,
            "broadcast_cancelled",
            details={
                "broadcast_id": state["id"],
                "sent": state["sent"],
            },
        )

        return {
            "cancelled": True,
            "already_cancelled": False,
            "broadcast": public_broadcast(state),
        }


def reserve_delivery(admin_id, broadcast_id):
    with db() as conn:
        lock_broadcast(conn)

        state = require_broadcast(
            load_broadcast(conn),
            broadcast_id,
        )

        recover_expired_delivery(state)

        if state["status"] != "running":
            store_broadcast(conn, admin_id, state)

            return {
                "delivery": None,
                "broadcast": public_broadcast(state),
            }

        if state.get("in_flight") is not None:
            return {
                "delivery": None,
                "busy": True,
                "broadcast": public_broadcast(state),
            }

        next_attempt = state.get("next_attempt_at")

        if next_attempt:
            scheduled = datetime.fromisoformat(next_attempt)

            if utc_now() < scheduled:
                return {
                    "delivery": None,
                    "waiting": True,
                    "broadcast": public_broadcast(state),
                }

        if complete_if_finished(state):
            store_broadcast(conn, admin_id, state)

            return {
                "delivery": None,
                "broadcast": public_broadcast(state),
            }

        index = state["cursor"]
        user_id = state["recipients"][index]

        state["cursor"] += 1

        delivery = {
            "id": str(uuid4()),
            "user_id": user_id,
            "lease_until": (
                utc_now()
                + timedelta(seconds=BROADCAST_LEASE_SECONDS)
            ).isoformat(),
        }

        state["in_flight"] = delivery

        state["next_attempt_at"] = (
            utc_now()
            + timedelta(seconds=BROADCAST_INTERVAL_SECONDS)
        ).isoformat()

        store_broadcast(conn, admin_id, state)

        return {
            "delivery": delivery,
            "text": state["text"],
        }


def recipient_is_eligible(user_id):
    player = auth.get_user(user_id)

    if player is None:
        return False

    if auth.user_is_blocked(player):
        return False

    if not player.get("access_granted"):
        return False

    return player.get("notifications_enabled") is True


def send_broadcast_message(user_id, text):
    telegram_bot.telegram_api(
        "sendMessage",
        {
            "chat_id": user_id,
            "text": text,
            "link_preview_options": {
                "is_disabled": True,
            },
        },
    )


def finish_delivery(
    admin_id,
    broadcast_id,
    delivery_id,
    outcome,
):
    if outcome not in {
        "sent",
        "failed",
        "skipped",
        "uncertain",
    }:
        raise APIError(
            "INVALID_DELIVERY_OUTCOME",
            "Некорректный результат отправки.",
            500,
        )

    with db() as conn:
        lock_broadcast(conn)

        state = require_broadcast(
            load_broadcast(conn),
            broadcast_id,
        )

        delivery = state.get("in_flight")

        if not delivery or delivery["id"] != delivery_id:
            return public_broadcast(state)

        state[outcome] += 1
        state["in_flight"] = None

        completed = complete_if_finished(state)

        store_broadcast(conn, admin_id, state)

        if completed:
            log_action(
                conn,
                admin_id,
                "broadcast_completed",
                details={
                    "broadcast_id": state["id"],
                    "total": state["total"],
                    "sent": state["sent"],
                    "failed": state["failed"],
                    "skipped": state["skipped"],
                    "uncertain": state["uncertain"],
                },
            )

        return public_broadcast(state)


def process_broadcast_step(admin_id, broadcast_id):
    require_admin(admin_id)

    reservation = reserve_delivery(
        admin_id,
        broadcast_id,
    )

    delivery = reservation.get("delivery")

    if delivery is None:
        return {
            "processed": False,
            "busy": reservation.get("busy", False),
            "waiting": reservation.get("waiting", False),
            "broadcast": reservation["broadcast"],
        }

    user_id = delivery["user_id"]

    try:
        eligible = recipient_is_eligible(user_id)
    except Exception:
        eligible = None

    if eligible is False:
        outcome = "skipped"

    elif eligible is None:
        outcome = "failed"

    else:
        try:
            send_broadcast_message(
                user_id,
                reservation["text"],
            )

            outcome = "sent"

        except Exception:
            outcome = "uncertain"

    result = finish_delivery(
        admin_id,
        broadcast_id,
        delivery["id"],
        outcome,
    )

    return {
        "processed": True,
        "outcome": outcome,
        "broadcast": result,
    }


def get_operations_info():
    return {
        "version": ADMIN_OPERATIONS_VERSION,
        "maintenance_control": True,
        "registration_control": True,
        "persistent_controls": True,
        "broadcast_preview": True,
        "broadcast_confirmation": True,
        "broadcast_cancellation": True,
        "broadcast_progress": True,
        "opt_in_only": True,
        "recipient_recheck": True,
        "delivery_reservation": True,
        "automatic_retry_uncertain_delivery": False,
        "maximum_text_length": MAX_BROADCAST_LENGTH,
        "maximum_recipients": MAX_BROADCAST_RECIPIENTS,
        "preview_minutes": BROADCAST_PREVIEW_MINUTES,
        "interval_seconds": BROADCAST_INTERVAL_SECONDS,
        "additional_paid_worker_required": False,
    }
