"""Вход в игру из браузера и программы для ПК по одноразовому коду бота.

Код выдаёт только бот своему же собеседнику, поэтому подсунуть чужому
игроку «свой» вход нельзя. В базе лежат лишь отпечатки кодов и ключей.
"""

import hashlib
import secrets

import auth

from database import db

ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CODE_LENGTH = 10
CODE_MINUTES = 5
SESSION_DAYS = 30
MAX_SESSIONS = 5

_ready = False


class LoginError(Exception):
    def __init__(self, code, message, status=401):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def ensure_schema():
    global _ready

    if _ready:
        return

    with db() as conn:
        for table, key in (
            ("rpg_web_codes", "code_hash"),
            ("rpg_web_sessions", "token_hash"),
        ):
            conn.execute(
                f"CREATE TABLE IF NOT EXISTS {table} ("
                f"{key} TEXT PRIMARY KEY, "
                "user_id BIGINT NOT NULL REFERENCES rpg_users(telegram_id) "
                "ON DELETE CASCADE, "
                "created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), "
                "expires_at TIMESTAMPTZ NOT NULL)"
            )

    _ready = True


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def clean_code(value):
    return "".join(c for c in str(value).upper() if c in ALPHABET)


def issue_code(user_id):
    """Новый код вида XXXXX-XXXXX; прежние коды игрока гаснут."""

    ensure_schema()
    code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))

    with db() as conn:
        conn.execute(
            "DELETE FROM rpg_web_codes WHERE user_id = %s "
            "OR expires_at < NOW()",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO rpg_web_codes (code_hash, user_id, expires_at) "
            "VALUES (%s, %s, NOW() + make_interval(mins => %s))",
            (digest(code), user_id, CODE_MINUTES),
        )

    return f"{code[:5]}-{code[5:]}"


def redeem(value, address):
    """Меняет код на ключ входа. Код одноразовый."""

    ensure_schema()

    if not auth.check_rate_limit(
        scope_key=f"web:{address}", action="web_login",
        limit=10, window_seconds=600,
    ):
        raise LoginError(
            "TOO_MANY_ATTEMPTS", "Слишком много попыток. Подожди 10 минут.",
            429,
        )

    code = clean_code(value)
    token = secrets.token_urlsafe(32)

    with db() as conn:
        row = conn.execute(
            "DELETE FROM rpg_web_codes WHERE code_hash = %s "
            "AND expires_at > NOW() RETURNING user_id",
            (digest(code),),
        ).fetchone()

        if not row:
            raise LoginError(
                "INVALID_CODE", "Код неверный или устарел. Возьми новый: /login",
                400,
            )

        conn.execute(
            "INSERT INTO rpg_web_sessions (token_hash, user_id, expires_at) "
            "VALUES (%s, %s, NOW() + make_interval(days => %s))",
            (digest(token), row["user_id"], SESSION_DAYS),
        )
        # Не больше нескольких входов одновременно: старые гаснут.
        conn.execute(
            "DELETE FROM rpg_web_sessions WHERE expires_at < NOW() OR "
            "(user_id = %s AND token_hash NOT IN ("
            "SELECT token_hash FROM rpg_web_sessions WHERE user_id = %s "
            "ORDER BY created_at DESC LIMIT %s))",
            (row["user_id"], row["user_id"], MAX_SESSIONS),
        )

    return token


def authenticate(token, require_game_access=True):
    ensure_schema()

    with db() as conn:
        user = conn.execute(
            "SELECT u.* FROM rpg_web_sessions s "
            "JOIN rpg_users u ON u.telegram_id = s.user_id "
            "WHERE s.token_hash = %s AND s.expires_at > NOW()",
            (digest(token),),
        ).fetchone()

    if not user:
        raise LoginError("WEB_SESSION_EXPIRED", "Вход устарел. Войди заново.")

    auth.require_not_blocked(user)

    if require_game_access:
        auth.require_game_available(user)

    return user


def logout_all(user_id):
    ensure_schema()

    with db() as conn:
        conn.execute(
            "DELETE FROM rpg_web_sessions WHERE user_id = %s", (user_id,)
        )
        conn.execute(
            "DELETE FROM rpg_web_codes WHERE user_id = %s", (user_id,)
        )
