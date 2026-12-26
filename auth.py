"""
Путь: Бесконечная RPG 4.0
auth.py

Система авторизации и контроля доступа.

- Проверка подписи Telegram Mini App
- Проверка срока действия авторизации
- Регистрация пользователей
- Автоматическое определение администратора
- Пригласительные коды
- Защита от перебора кодов
- Ограничение запросов
- Блокировка пользователей
- Техническое обслуживание
- Журнал административных действий
"""

import hashlib
import hmac
import json
import re
import secrets
import time

from datetime import datetime, timezone
from urllib.parse import parse_qsl

from flask import g, has_request_context
from psycopg.types.json import Jsonb

import config
import perks
import staff

from database import db


# ============================================================
# КОНСТАНТЫ
# ============================================================

MAX_TELEGRAM_ID = 9_223_372_036_854_775_807

MAX_INIT_DATA_LENGTH = 16384

MAX_FUTURE_AUTH_SECONDS = 30

INVITE_ALPHABET = (
    "ABCDEFGHJKLMNPQRSTUVWXYZ"
    "23456789"
)

INVITE_PATTERN = re.compile(
    r"^PATH-[A-HJ-NP-Z2-9]{5}"
    r"-[A-HJ-NP-Z2-9]{5}"
    r"-[A-HJ-NP-Z2-9]{5}$"
)

HASH_PATTERN = re.compile(
    r"^[a-f0-9]{64}$"
)


# ============================================================
# ОШИБКИ АВТОРИЗАЦИИ
# ============================================================

class AuthError(Exception):
    """
    Контролируемая ошибка авторизации.
    """

    def __init__(
        self,
        code,
        message,
        status=401,
    ):

        super().__init__(message)

        self.code = code
        self.message = message
        self.status = status

    def to_dict(self):

        return {
            "success": False,
            "error": {
                "code": self.code,
                "message": self.message,
            },
        }


# ============================================================
# ПРОВЕРКА TELEGRAM ID
# ============================================================

def validate_telegram_id(user_id):

    if type(user_id) is not int:

        raise AuthError(
            "INVALID_TELEGRAM_ID",
            "Некорректный Telegram ID.",
            400,
        )

    if not 1 <= user_id <= MAX_TELEGRAM_ID:

        raise AuthError(
            "INVALID_TELEGRAM_ID",
            "Некорректный Telegram ID.",
            400,
        )

    return user_id


def is_admin(user_id):
    """
    Проверяет ID уже подтверждённого пользователя.
    """

    # Из браузера и программы для ПК админских прав нет.
    if has_request_context() and g.get("via_web"):
        return False

    # Владелец из настроек сервера или назначенный им помощник.
    return staff.is_owner(user_id) or staff.is_staff(user_id)


def require_admin(user_id):

    if not is_admin(user_id):

        raise AuthError(
            "ADMIN_REQUIRED",
            "Недостаточно прав для выполнения действия.",
            403,
        )


# ============================================================
# ПРОВЕРКА ПОДПИСИ TELEGRAM MINI APP
# ============================================================

def verify_telegram_init_data(init_data):
    """
    Проверяет оригинальный Telegram WebApp.initData.

    Telegram ID извлекается только после
    успешной проверки подписи.
    """

    if not isinstance(init_data, str):

        raise AuthError(
            "MISSING_INIT_DATA",
            "Откройте игру через Telegram.",
        )

    if not init_data:

        raise AuthError(
            "MISSING_INIT_DATA",
            "Откройте игру через Telegram.",
        )

    if len(init_data) > MAX_INIT_DATA_LENGTH:

        raise AuthError(
            "INVALID_INIT_DATA",
            "Некорректные данные авторизации.",
        )

    try:

        pairs = parse_qsl(
            init_data,
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=64,
            errors="strict",
        )

    except (ValueError, UnicodeError):

        raise AuthError(
            "INVALID_INIT_DATA",
            "Не удалось проверить данные Telegram.",
        ) from None

    data = {}

    for key, value in pairs:

        if not key or key in data:

            raise AuthError(
                "INVALID_INIT_DATA",
                "Некорректные данные Telegram.",
            )

        data[key] = value

    received_hash = data.pop("hash", None)

    if (
        not received_hash
        or not HASH_PATTERN.fullmatch(received_hash)
    ):

        raise AuthError(
            "INVALID_SIGNATURE",
            "Не удалось подтвердить авторизацию.",
        )

    data_check_string = "\n".join(
        f"{key}={value}"
        for key, value in sorted(data.items())
    )

    secret_key = hmac.new(
        key=b"WebAppData",
        msg=config.BOT_TOKEN.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).digest()

    expected_hash = hmac.new(
        key=secret_key,
        msg=data_check_string.encode("utf-8"),
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(
        expected_hash,
        received_hash,
    ):

        raise AuthError(
            "INVALID_SIGNATURE",
            "Подпись Telegram недействительна.",
        )

    # Проверяем время авторизации.

    try:

        auth_date = int(data["auth_date"])

    except (KeyError, ValueError, TypeError):

        raise AuthError(
            "INVALID_AUTH_DATE",
            "Некорректное время авторизации.",
        ) from None

    current_time = int(time.time())

    if auth_date > current_time + MAX_FUTURE_AUTH_SECONDS:

        raise AuthError(
            "INVALID_AUTH_DATE",
            "Некорректное время авторизации.",
        )

    if (
        current_time - auth_date
        > config.TELEGRAM_AUTH_MAX_AGE
    ):

        raise AuthError(
            "AUTH_EXPIRED",
            "Сессия истекла. Закройте и откройте игру заново.",
        )

    # Получаем подписанные данные пользователя.

    try:

        user = json.loads(data["user"])

    except (
        KeyError,
        ValueError,
        TypeError,
        RecursionError,
    ):

        raise AuthError(
            "INVALID_USER_DATA",
            "Не удалось получить данные аккаунта.",
        ) from None

    if not isinstance(user, dict):

        raise AuthError(
            "INVALID_USER_DATA",
            "Некорректные данные аккаунта.",
        )

    validate_telegram_id(user.get("id"))

    if user.get("is_bot") is True:

        raise AuthError(
            "BOT_ACCOUNT",
            "Игровой аккаунт должен принадлежать пользователю.",
            403,
        )

    return user


# ============================================================
# БЕЗОПАСНАЯ ОБРАБОТКА ТЕКСТА ПРОФИЛЯ
# ============================================================

def clean_profile_text(
    value,
    max_length=128,
):

    if not isinstance(value, str):
        return None

    value = value.replace("\x00", "")
    value = value.strip()

    if not value:
        return None

    return value[:max_length]


# ============================================================
# ГЛОБАЛЬНЫЕ НАСТРОЙКИ СЕРВЕРА
# ============================================================

def get_server_setting(
    key,
    default=None,
):

    with db() as conn:

        result = conn.execute(
            """
            SELECT value

            FROM rpg_server_settings

            WHERE key = %s
            """,
            (key,),
        ).fetchone()

    if result is None:
        return default

    return result["value"]


def registration_is_open():

    return get_server_setting(
        "registration_open",
        config.REGISTRATION_OPEN,
    ) is True


def maintenance_enabled():

    return get_server_setting(
        "maintenance_mode",
        config.MAINTENANCE_MODE,
    ) is True


# ============================================================
# ЖУРНАЛ АДМИНИСТРАТОРА
# ============================================================

def _write_admin_log(
    conn,
    admin_id,
    action,
    target_user_id=None,
    details=None,
):

    require_admin(admin_id)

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


def log_admin_action(
    admin_id,
    action,
    target_user_id=None,
    details=None,
):

    require_admin(admin_id)

    with db() as conn:

        _write_admin_log(
            conn,
            admin_id,
            action,
            target_user_id,
            details,
        )


# ============================================================
# УПРАВЛЕНИЕ ГЛОБАЛЬНЫМИ НАСТРОЙКАМИ
# ============================================================

def set_server_setting(
    admin_id,
    key,
    value,
):

    require_admin(admin_id)

    allowed_settings = {
        "registration_open",
        "maintenance_mode",
    }

    if key not in allowed_settings:

        raise AuthError(
            "INVALID_SETTING",
            "Неизвестная настройка сервера.",
            400,
        )

    if type(value) is not bool:

        raise AuthError(
            "INVALID_SETTING_VALUE",
            "Некорректное значение настройки.",
            400,
        )

    with db() as conn:

        conn.execute(
            """
            INSERT INTO rpg_server_settings (

                key,
                value,
                updated_by

            )

            VALUES (%s, %s, %s)

            ON CONFLICT (key)

            DO UPDATE SET

                value = EXCLUDED.value,

                updated_by = EXCLUDED.updated_by,

                updated_at = NOW()
            """,
            (
                key,
                Jsonb(value),
                admin_id,
            ),
        )

        _write_admin_log(
            conn,
            admin_id,
            "UPDATE_SERVER_SETTING",
            details={
                "key": key,
                "value": value,
            },
        )

    return value


def set_maintenance_mode(
    admin_id,
    enabled,
):

    return set_server_setting(
        admin_id,
        "maintenance_mode",
        enabled,
    )


def set_registration_open(
    admin_id,
    enabled,
):

    return set_server_setting(
        admin_id,
        "registration_open",
        enabled,
    )


# ============================================================
# РЕГИСТРАЦИЯ ПОЛЬЗОВАТЕЛЯ
# ============================================================

def register_user(telegram_user):
    """
    Принимает только подтверждённые Telegram-данные.

    Источник:
    - Проверенная подпись Mini App
    - Проверенный Telegram Webhook

    Нельзя передавать сюда произвольный JSON сайта.
    """

    if not isinstance(telegram_user, dict):

        raise AuthError(
            "INVALID_USER_DATA",
            "Некорректные данные аккаунта.",
            400,
        )

    user_id = validate_telegram_id(
        telegram_user.get("id")
    )

    if telegram_user.get("is_bot") is True:

        raise AuthError(
            "BOT_ACCOUNT",
            "Регистрация ботов запрещена.",
            403,
        )

    username = clean_profile_text(
        telegram_user.get("username"),
        64,
    )

    first_name = clean_profile_text(
        telegram_user.get("first_name"),
        128,
    )

    last_name = clean_profile_text(
        telegram_user.get("last_name"),
        128,
    )

    language_code = clean_profile_text(
        telegram_user.get("language_code"),
        16,
    ) or "ru"

    with db() as conn:

        setting = conn.execute(
            """
            SELECT value

            FROM rpg_server_settings

            WHERE key = 'registration_open'
            """
        ).fetchone()

        registration_open = (
            setting["value"] is True
            if setting
            else config.REGISTRATION_OPEN
        )

        grant_access = (
            is_admin(user_id)
            or registration_open
        )

        user = conn.execute(
            """
            INSERT INTO rpg_users (

                telegram_id,
                username,
                first_name,
                last_name,
                language_code,
                access_granted

            )

            VALUES (
                %s, %s, %s, %s, %s, %s
            )

            ON CONFLICT (telegram_id)

            DO UPDATE SET

                username = EXCLUDED.username,

                first_name = EXCLUDED.first_name,

                last_name = EXCLUDED.last_name,

                language_code = EXCLUDED.language_code,

                last_seen = NOW(),

                updated_at = NOW(),

                access_granted = (
                    rpg_users.access_granted
                    OR (
                        EXCLUDED.access_granted
                        AND NOT rpg_users.is_blocked
                    )
                )

            RETURNING *
            """,
            (
                user_id,
                username,
                first_name,
                last_name,
                language_code,
                grant_access,
            ),
        ).fetchone()

        conn.execute(
            """
            INSERT INTO rpg_user_settings (
                user_id
            )

            VALUES (%s)

            ON CONFLICT (user_id)
            DO NOTHING
            """,
            (user_id,),
        )

    return dict(user)


# ============================================================
# ПОЛУЧЕНИЕ АККАУНТА
# ============================================================

def get_user(user_id):

    validate_telegram_id(user_id)

    with db() as conn:

        user = conn.execute(
            """
            SELECT *

            FROM rpg_users

            WHERE telegram_id = %s
            """,
            (user_id,),
        ).fetchone()

    if user is None:
        return None

    return dict(user)


# ============================================================
# ПРОВЕРКА БЛОКИРОВКИ
# ============================================================

def user_is_blocked(user):

    if not user:
        return False

    if is_admin(user["telegram_id"]):
        return False

    if not user.get("is_blocked"):
        return False

    blocked_until = user.get("blocked_until")

    if blocked_until is None:
        return True

    return blocked_until > datetime.now(timezone.utc)


def require_not_blocked(user):

    if not user:

        raise AuthError(
            "USER_NOT_FOUND",
            "Аккаунт не найден.",
            404,
        )

    if user_is_blocked(user):

        raise AuthError(
            "ACCOUNT_BLOCKED",
            "Ваш доступ к игре заблокирован.",
            403,
        )


# ============================================================
# ПРОВЕРКА ДОСТУПА
# ============================================================

def has_access(user):

    if not user:
        return False

    if is_admin(user["telegram_id"]):
        return True

    if user_is_blocked(user):
        return False

    return user.get("access_granted") is True


def require_access(user):

    require_not_blocked(user)

    if not has_access(user):

        raise AuthError(
            "INVITE_REQUIRED",
            "Для доступа требуется пригласительный код.",
            403,
        )


def require_game_available(user):

    require_access(user)

    if is_admin(user["telegram_id"]):
        return

    if maintenance_enabled():

        raise AuthError(
            "MAINTENANCE_MODE",
            "В игре проводятся технические работы.",
            503,
        )


# ============================================================
# АВТОРИЗАЦИЯ MINI APP
# ============================================================

def authenticate_init_data(
    init_data,
    require_game_access=True,
):

    telegram_user = verify_telegram_init_data(
        init_data
    )

    user = register_user(
        telegram_user
    )

    require_not_blocked(user)

    if require_game_access:
        require_game_available(user)

    return user


# ============================================================
# ПУБЛИЧНЫЕ ДАННЫЕ АККАУНТА
# ============================================================

def public_user_data(user):

    if not user:
        return None

    user_id = user["telegram_id"]

    return {

        "id": user_id,

        "username": user.get("username"),

        "first_name": user.get("first_name"),

        "last_name": user.get("last_name"),

        "language_code": user.get(
            "language_code",
            "ru",
        ),

        "is_admin": is_admin(user_id),

        "has_access": has_access(user),

        "is_blocked": user_is_blocked(user),

        "notifications_enabled": user.get(
            "notifications_enabled",
            False,
        ),

        "total_turns": user.get(
            "total_turns",
            0,
        ),

        "total_stories": user.get(
            "total_stories",
            0,
        ),

        "created_at": (
            user["created_at"].isoformat()
            if user.get("created_at")
            else None
        ),

    }


# ============================================================
# ОГРАНИЧЕНИЕ ЗАПРОСОВ
# ============================================================

def check_rate_limit(
    scope_key,
    action,
    limit,
    window_seconds,
):
    """
    Атомарное ограничение количества запросов.

    Счётчики хранятся в PostgreSQL.

    True — запрос разрешён.
    False — лимит превышен.
    """

    if (
        type(limit) is not int
        or type(window_seconds) is not int
        or limit < 1
        or window_seconds < 1
    ):

        raise ValueError(
            "Некорректные параметры ограничения запросов"
        )

    with db() as conn:

        result = conn.execute(
            """
            INSERT INTO rpg_rate_limits (

                scope_key,
                action,
                window_start,
                request_count

            )

            VALUES (%s, %s, NOW(), 1)

            ON CONFLICT (scope_key, action)

            DO UPDATE SET

                window_start = CASE

                    WHEN
                        rpg_rate_limits.window_start
                        <= NOW() - (
                            %s * INTERVAL '1 second'
                        )

                    THEN NOW()

                    ELSE rpg_rate_limits.window_start

                END,

                request_count = CASE

                    WHEN
                        rpg_rate_limits.window_start
                        <= NOW() - (
                            %s * INTERVAL '1 second'
                        )

                    THEN 1

                    ELSE LEAST(
                        rpg_rate_limits.request_count + 1,
                        %s
                    )

                END

            RETURNING request_count
            """,
            (
                str(scope_key),
                str(action),
                window_seconds,
                window_seconds,
                limit + 1,
            ),
        ).fetchone()

    return result["request_count"] <= limit


def require_api_rate_limit(user_id):

    validate_telegram_id(user_id)

    limit = (
        config.ADMIN_RATE_LIMIT_PER_MINUTE
        if is_admin(user_id)
        else config.API_RATE_LIMIT_PER_MINUTE
    )

    allowed = check_rate_limit(
        scope_key=f"user:{user_id}",
        action="api",
        limit=limit,
        window_seconds=60,
    )

    if not allowed:

        raise AuthError(
            "RATE_LIMITED",
            "Слишком много запросов. Подождите немного.",
            429,
        )


# ============================================================
# ГЕНЕРАЦИЯ ПРИГЛАСИТЕЛЬНЫХ КОДОВ
# ============================================================

def generate_invite_code():

    groups = []

    for _ in range(3):

        group = "".join(
            secrets.choice(INVITE_ALPHABET)
            for _ in range(5)
        )

        groups.append(group)

    return "PATH-" + "-".join(groups)


def normalize_invite_code(code):

    if not isinstance(code, str):
        return ""

    if len(code) > 64:
        return ""

    return code.strip().upper()


def hash_invite_code(code):

    normalized = normalize_invite_code(code)

    return hashlib.sha256(
        normalized.encode("utf-8")
    ).hexdigest()


# ============================================================
# СОЗДАНИЕ ПРИГЛАСИТЕЛЬНОГО КОДА
# ============================================================

def create_invite(
    admin_id,
    max_uses=None,
    expiration_days=None,
):

    require_admin(admin_id)

    if max_uses is None:

        max_uses = config.INVITE_DEFAULT_USES

    if expiration_days is None:

        expiration_days = config.INVITE_EXPIRATION_DAYS

    if (
        type(max_uses) is not int
        or not 1 <= max_uses <= config.INVITE_MAX_USES
    ):

        raise AuthError(
            "INVALID_INVITE_USES",
            (
                "Количество активаций должно быть "
                f"от 1 до {config.INVITE_MAX_USES}."
            ),
            400,
        )

    if (
        type(expiration_days) is not int
        or not 1 <= expiration_days <= 365
    ):

        raise AuthError(
            "INVALID_INVITE_EXPIRATION",
            "Срок действия должен быть от 1 до 365 дней.",
            400,
        )

    for _ in range(5):

        code = generate_invite_code()

        code_hash = hash_invite_code(code)

        code_hint = "PATH-*****-*****-" + code[-5:]

        with db() as conn:

            invite = conn.execute(
                """
                INSERT INTO rpg_invites (

                    code_hash,
                    code_hint,
                    created_by,
                    max_uses,
                    expires_at

                )

                VALUES (

                    %s,
                    %s,
                    %s,
                    %s,

                    NOW() + (
                        %s * INTERVAL '1 day'
                    )

                )

                ON CONFLICT (code_hash)
                DO NOTHING

                RETURNING

                    id,
                    code_hint,
                    max_uses,
                    used_count,
                    expires_at,
                    created_at
                """,
                (
                    code_hash,
                    code_hint,
                    admin_id,
                    max_uses,
                    expiration_days,
                ),
            ).fetchone()

            if invite is None:
                continue

            _write_admin_log(
                conn,
                admin_id,
                "CREATE_INVITE",
                details={
                    "invite_id": invite["id"],
                    "max_uses": max_uses,
                    "expiration_days": expiration_days,
                },
            )

        return {

            "id": invite["id"],

            "code": code,

            "code_hint": invite["code_hint"],

            "max_uses": invite["max_uses"],

            "used_count": invite["used_count"],

            "expires_at": invite["expires_at"],

            "created_at": invite["created_at"],

        }

    raise AuthError(
        "INVITE_CREATION_FAILED",
        "Не удалось создать пригласительный код.",
        500,
    )


# ============================================================
# АКТИВАЦИЯ ПРИГЛАСИТЕЛЬНОГО КОДА
# ============================================================

def redeem_invite(user_id, code):
    """
    Активирует приглашение одной транзакцией.

    Одноразовый код нельзя одновременно
    активировать на нескольких аккаунтах.
    """

    validate_telegram_id(user_id)

    user = get_user(user_id)

    require_not_blocked(user)

    if has_access(user):

        return {
            "success": True,
            "already_active": True,
        }

    allowed = check_rate_limit(

        scope_key=f"user:{user_id}",

        action="invite_activation",

        limit=config.MAX_INVITE_ATTEMPTS,

        window_seconds=config.INVITE_ATTEMPT_WINDOW,

    )

    if not allowed:

        raise AuthError(
            "INVITE_RATE_LIMITED",
            "Слишком много попыток. Попробуйте позже.",
            429,
        )

    normalized_code = normalize_invite_code(code)

    if not INVITE_PATTERN.fullmatch(normalized_code):

        raise AuthError(
            "INVALID_INVITE",
            "Код недействителен или истёк.",
            400,
        )

    code_hash = hash_invite_code(normalized_code)

    with db() as conn:

        # Блокируем строку пользователя на время операции.

        user = conn.execute(
            """
            SELECT *

            FROM rpg_users

            WHERE telegram_id = %s

            FOR UPDATE
            """,
            (user_id,),
        ).fetchone()

        require_not_blocked(user)

        if has_access(user):

            return {
                "success": True,
                "already_active": True,
            }

        # Проверяем и используем код атомарно.

        invite = conn.execute(
            """
            UPDATE rpg_invites

            SET used_count = used_count + 1

            WHERE code_hash = %s

            AND is_active = TRUE

            AND revoked_at IS NULL

            AND used_count < max_uses

            AND (

                expires_at IS NULL

                OR expires_at > clock_timestamp()

            )

            AND NOT EXISTS (

                SELECT 1

                FROM rpg_invite_uses

                WHERE invite_id = rpg_invites.id

                AND user_id = %s

            )

            RETURNING

                id,
                used_count,
                max_uses
            """,
            (
                code_hash,
                user_id,
            ),
        ).fetchone()

        if invite is None:

            raise AuthError(
                "INVALID_INVITE",
                "Код недействителен или истёк.",
                400,
            )

        conn.execute(
            """
            INSERT INTO rpg_invite_uses (

                invite_id,
                user_id

            )

            VALUES (%s, %s)
            """,
            (
                invite["id"],
                user_id,
            ),
        )

        conn.execute(
            """
            UPDATE rpg_users

            SET

                access_granted = TRUE,

                updated_at = NOW()

            WHERE telegram_id = %s
            """,
            (user_id,),
        )

    return {
        "success": True,
        "already_active": False,
    }


# ============================================================
# СПИСОК ПРИГЛАСИТЕЛЬНЫХ КОДОВ
# ============================================================

def list_invites(
    admin_id,
    limit=20,
    offset=0,
):

    require_admin(admin_id)

    limit = max(1, min(int(limit), 100))

    offset = max(0, int(offset))

    with db() as conn:

        rows = conn.execute(
            """
            SELECT

                id,

                code_hint,

                created_by,

                max_uses,

                used_count,

                is_active,

                created_at,

                expires_at,

                revoked_at,

                CASE

                    WHEN
                        revoked_at IS NOT NULL
                        OR is_active = FALSE

                    THEN 'revoked'

                    WHEN
                        expires_at IS NOT NULL
                        AND expires_at <= NOW()

                    THEN 'expired'

                    WHEN used_count >= max_uses

                    THEN 'exhausted'

                    ELSE 'active'

                END AS status

            FROM rpg_invites

            ORDER BY created_at DESC, id DESC

            LIMIT %s OFFSET %s
            """,
            (
                limit,
                offset,
            ),
        ).fetchall()

    return [dict(row) for row in rows]


# ============================================================
# ОТЗЫВ ПРИГЛАСИТЕЛЬНОГО КОДА
# ============================================================

def revoke_invite(
    admin_id,
    invite_id,
):

    require_admin(admin_id)

    if (
        type(invite_id) is not int
        or not 1 <= invite_id <= MAX_TELEGRAM_ID
    ):

        raise AuthError(
            "INVALID_INVITE_ID",
            "Некорректный номер кода.",
            400,
        )

    with db() as conn:

        result = conn.execute(
            """
            UPDATE rpg_invites

            SET

                is_active = FALSE,

                revoked_at = NOW()

            WHERE id = %s

            AND revoked_at IS NULL

            RETURNING id
            """,
            (invite_id,),
        ).fetchone()

        if result is None:

            raise AuthError(
                "INVITE_NOT_FOUND",
                "Код не найден или уже отозван.",
                404,
            )

        _write_admin_log(
            conn,
            admin_id,
            "REVOKE_INVITE",
            details={
                "invite_id": invite_id,
            },
        )

    return True


# ============================================================
# ПРЕДОСТАВЛЕНИЕ ДОСТУПА ВРУЧНУЮ
# ============================================================

def grant_access(
    admin_id,
    target_user_id,
):

    require_admin(admin_id)

    validate_telegram_id(target_user_id)

    with db() as conn:

        user = conn.execute(
            """
            INSERT INTO rpg_users (

                telegram_id,

                access_granted

            )

            VALUES (%s, TRUE)

            ON CONFLICT (telegram_id)

            DO UPDATE SET

                access_granted = TRUE,

                updated_at = NOW()

            RETURNING *
            """,
            (target_user_id,),
        ).fetchone()

        conn.execute(
            """
            INSERT INTO rpg_user_settings (
                user_id
            )

            VALUES (%s)

            ON CONFLICT (user_id)
            DO NOTHING
            """,
            (target_user_id,),
        )

        _write_admin_log(
            conn,
            admin_id,
            "GRANT_ACCESS",
            target_user_id,
        )

    return dict(user)


# ============================================================
# ОТЗЫВ ДОСТУПА
# ============================================================

def revoke_access(
    admin_id,
    target_user_id,
):

    require_admin(admin_id)

    validate_telegram_id(target_user_id)

    if is_admin(target_user_id):

        raise AuthError(
            "ADMIN_PROTECTED",
            "Нельзя отозвать доступ у владельца.",
            403,
        )

    with db() as conn:

        user = conn.execute(
            """
            UPDATE rpg_users

            SET

                access_granted = FALSE,

                updated_at = NOW()

            WHERE telegram_id = %s

            RETURNING *
            """,
            (target_user_id,),
        ).fetchone()

        if user is None:

            raise AuthError(
                "USER_NOT_FOUND",
                "Пользователь не найден.",
                404,
            )

        _write_admin_log(
            conn,
            admin_id,
            "REVOKE_ACCESS",
            target_user_id,
        )

    return dict(user)


# ============================================================
# БЛОКИРОВКА ПОЛЬЗОВАТЕЛЯ
# ============================================================

def block_user(
    admin_id,
    target_user_id,
    reason=None,
    duration_hours=None,
):

    require_admin(admin_id)

    validate_telegram_id(target_user_id)

    if is_admin(target_user_id):

        raise AuthError(
            "ADMIN_PROTECTED",
            "Нельзя заблокировать владельца игры.",
            403,
        )

    if duration_hours is not None:

        if (
            type(duration_hours) is not int
            or not 1 <= duration_hours <= 87600
        ):

            raise AuthError(
                "INVALID_BLOCK_DURATION",
                "Некорректная продолжительность блокировки.",
                400,
            )

    reason = clean_profile_text(
        reason,
        500,
    )

    with db() as conn:

        user = conn.execute(
            """
            INSERT INTO rpg_users (

                telegram_id,

                is_blocked,

                blocked_until,

                block_reason

            )

            VALUES (

                %s,

                TRUE,

                NOW() + (
                    %s::integer * INTERVAL '1 hour'
                ),

                %s

            )

            ON CONFLICT (telegram_id)

            DO UPDATE SET

                is_blocked = TRUE,

                blocked_until = EXCLUDED.blocked_until,

                block_reason = EXCLUDED.block_reason,

                updated_at = NOW()

            RETURNING *
            """,
            (
                target_user_id,
                duration_hours,
                reason,
            ),
        ).fetchone()

        _write_admin_log(
            conn,
            admin_id,
            "BLOCK_USER",
            target_user_id,
            details={
                "reason": reason,
                "duration_hours": duration_hours,
            },
        )

    return dict(user)


# ============================================================
# РАЗБЛОКИРОВКА ПОЛЬЗОВАТЕЛЯ
# ============================================================

def unblock_user(
    admin_id,
    target_user_id,
):

    require_admin(admin_id)

    validate_telegram_id(target_user_id)

    with db() as conn:

        user = conn.execute(
            """
            UPDATE rpg_users

            SET

                is_blocked = FALSE,

                blocked_until = NULL,

                block_reason = NULL,

                updated_at = NOW()

            WHERE telegram_id = %s

            RETURNING *
            """,
            (target_user_id,),
        ).fetchone()

        if user is None:

            raise AuthError(
                "USER_NOT_FOUND",
                "Пользователь не найден.",
                404,
            )

        _write_admin_log(
            conn,
            admin_id,
            "UNBLOCK_USER",
            target_user_id,
        )

    return dict(user)


# ============================================================
# СПИСОК ПОЛЬЗОВАТЕЛЕЙ
# ============================================================

def list_users(
    admin_id,
    limit=20,
    offset=0,
):

    require_admin(admin_id)

    limit = max(1, min(int(limit), 100))

    offset = max(0, int(offset))

    with db() as conn:

        rows = conn.execute(
            """
            SELECT

                telegram_id,

                username,

                first_name,

                last_name,

                access_granted,

                is_blocked,

                blocked_until,

                total_turns,

                total_stories,

                created_at,

                last_seen

            FROM rpg_users

            ORDER BY

                last_seen DESC,

                telegram_id DESC

            LIMIT %s OFFSET %s
            """,
            (
                limit,
                offset,
            ),
        ).fetchall()

    return [dict(row) for row in rows]


# ============================================================
# НАСТРОЙКИ УВЕДОМЛЕНИЙ
# ============================================================

def set_notifications(
    user_id,
    enabled,
):

    validate_telegram_id(user_id)

    if type(enabled) is not bool:

        raise AuthError(
            "INVALID_NOTIFICATION_SETTING",
            "Некорректная настройка уведомлений.",
            400,
        )

    with db() as conn:

        result = conn.execute(
            """
            UPDATE rpg_users

            SET

                notifications_enabled = %s,

                updated_at = NOW()

            WHERE telegram_id = %s

            RETURNING notifications_enabled
            """,
            (
                enabled,
                user_id,
            ),
        ).fetchone()

        if result is None:

            raise AuthError(
                "USER_NOT_FOUND",
                "Пользователь не найден.",
                404,
            )

    return result["notifications_enabled"]


# ============================================================
# ПЕРСОНАЛЬНЫЕ ЛИМИТЫ ИГРОКА
# ============================================================

def get_user_limits(user_id):

    validate_telegram_id(user_id)

    administrator = is_admin(user_id)

    return {

        "max_stories": (
            config.MAX_STORIES_ADMIN
            if administrator
            else config.MAX_STORIES_PER_USER
        ),

        "max_action_length": (
            config.MAX_ADMIN_ACTION_LENGTH
            if administrator
            else config.MAX_ACTION_LENGTH
        ),

        "daily_ai_limit": perks.daily_limit(
            user_id,
            config.ADMIN_DAILY_AI_LIMIT
            if administrator
            else config.USER_DAILY_AI_LIMIT,
        ),

        "max_savepoints": (
            config.MAX_SAVEPOINTS_PER_STORY
        ),

        "max_inventory_items": (
            config.MAX_INVENTORY_ITEMS
        ),

        "max_characters": (
            config.MAX_CHARACTERS_PER_STORY
        ),

        "ai_requests_per_minute": (
            config.USER_AI_LIMIT_PER_MINUTE
        ),

        "action_cooldown_seconds": (
            config.AI_ACTION_COOLDOWN_SECONDS
        ),

    }


# ============================================================
# ПЕРСОНАЛЬНАЯ СТАТИСТИКА
# ============================================================

def get_user_statistics(user_id):

    validate_telegram_id(user_id)

    with db() as conn:

        result = conn.execute(
            """
            SELECT

                (

                    SELECT COUNT(*)

                    FROM rpg_stories

                    WHERE owner_id = %s

                    AND deleted_at IS NULL

                ) AS stories,

                (

                    SELECT COUNT(*)

                    FROM rpg_stories

                    WHERE owner_id = %s

                    AND is_archived = TRUE

                    AND deleted_at IS NULL

                ) AS archived_stories,

                (

                    SELECT COUNT(*)

                    FROM rpg_stories

                    WHERE owner_id = %s

                    AND is_favorite = TRUE

                    AND deleted_at IS NULL

                ) AS favorite_stories,

                (

                    SELECT COUNT(*)

                    FROM rpg_stories

                    WHERE owner_id = %s

                    AND deleted_at IS NOT NULL

                ) AS deleted_stories,

                (

                    SELECT COALESCE(
                        SUM(total_turns),
                        0
                    )::bigint

                    FROM rpg_stories

                    WHERE owner_id = %s

                    AND deleted_at IS NULL

                ) AS total_turns,

                (

                    SELECT COUNT(*)

                    FROM rpg_achievements

                    WHERE user_id = %s

                ) AS achievements,

                (

                    SELECT COUNT(*)

                    FROM rpg_ai_usage

                    WHERE user_id = %s

                    AND created_at >= (

                        date_trunc(

                            'day',

                            NOW() AT TIME ZONE 'UTC'

                        ) AT TIME ZONE 'UTC'

                    )

                ) AS ai_requests_today
            """,
            (
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
                user_id,
            ),
        ).fetchone()

    return dict(result)
