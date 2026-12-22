"""
Путь: Бесконечная RPG 4.0
Центральная конфигурация приложения.

Все секретные значения загружаются
из Environment Variables на Render.
"""

import os

from urllib.parse import urlsplit

from dotenv import load_dotenv


# На Render приоритет имеют переменные окружения.
# Локальный .env используется только для разработки.

load_dotenv(override=False)


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

def required_env(name: str) -> str:
    """Получение обязательной переменной окружения."""

    value = os.getenv(name, "").strip()

    if not value:
        raise RuntimeError(
            f"Не задана обязательная переменная: {name}"
        )

    return value


def env_bool(name: str, default: bool = False) -> bool:
    """Чтение логического параметра."""

    value = os.getenv(name)

    if value is None:
        return default

    normalized = value.strip().lower()

    if normalized in ("1", "true", "yes", "on"):
        return True

    if normalized in ("0", "false", "no", "off"):
        return False

    raise RuntimeError(
        f"Некорректное логическое значение: {name}"
    )


def env_int(
    name: str,
    default: int,
    minimum: int = 0,
    maximum: int = 1_000_000
) -> int:
    """Чтение числа с проверкой допустимого диапазона."""

    try:
        value = int(os.getenv(name, str(default)))

    except ValueError:
        raise RuntimeError(
            f"Переменная {name} должна быть числом"
        ) from None

    if not minimum <= value <= maximum:
        raise RuntimeError(
            f"Значение {name} вне допустимого диапазона"
        )

    return value


def validate_https_url(value: str, name: str) -> str:
    """Проверка публичного HTTPS-адреса."""

    parsed = urlsplit(value)

    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError(
            f"Некорректный HTTPS-адрес: {name}"
        )

    return value.rstrip("/")


# ============================================================
# ОБЩИЕ НАСТРОЙКИ ПРИЛОЖЕНИЯ
# ============================================================

APP_NAME = "Путь: Бесконечная RPG"

APP_VERSION = "4.0.0"

APP_LANGUAGE = "ru"

APP_TIMEZONE = "UTC"

PORT = env_int(
    "PORT",
    default=8080,
    minimum=1,
    maximum=65535
)

HOST = "0.0.0.0"

DEBUG = False

LOG_LEVEL = os.getenv(
    "LOG_LEVEL",
    "INFO"
).upper()

SERVER_THREADS = env_int(
    "SERVER_THREADS",
    default=6,
    minimum=2,
    maximum=24
)


# ============================================================
# TELEGRAM
# ============================================================

BOT_TOKEN = required_env("BOT_TOKEN")

ADMIN_ID = env_int(
    "ADMIN_ID",
    default=0,
    minimum=1,
    maximum=9_223_372_036_854_775_807
)

WEBHOOK_SECRET = required_env("WEBHOOK_SECRET")

WEBHOOK_PATH = "/telegram/webhook"


def validate_webhook_secret():
    allowed = (
        "abcdefghijklmnopqrstuvwxyz"
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        "0123456789_-"
    )

    if not 32 <= len(WEBHOOK_SECRET) <= 256:
        raise RuntimeError(
            "WEBHOOK_SECRET должен содержать "
            "от 32 до 256 символов"
        )

    if any(
        symbol not in allowed
        for symbol in WEBHOOK_SECRET
    ):
        raise RuntimeError(
            "WEBHOOK_SECRET содержит недопустимые символы"
        )


validate_webhook_secret()


TELEGRAM_AUTH_MAX_AGE = env_int(
    "TELEGRAM_AUTH_MAX_AGE",
    default=3600,
    minimum=60,
    maximum=86400
)


# ============================================================
# АДРЕСА ПРИЛОЖЕНИЯ
# ============================================================

WEB_APP_URL = validate_https_url(
    required_env("WEB_APP_URL"),
    "WEB_APP_URL"
)

server_url_value = (
    os.getenv("SERVER_URL", "").strip()
    or os.getenv("RENDER_EXTERNAL_URL", "").strip()
)

SERVER_URL = validate_https_url(
    server_url_value,
    "SERVER_URL"
)

WEBHOOK_URL = SERVER_URL + WEBHOOK_PATH

frontend = urlsplit(WEB_APP_URL)

FRONTEND_ORIGIN = (
    f"{frontend.scheme}://{frontend.netloc}"
)


# ============================================================
# БАЗА ДАННЫХ POSTGRESQL NEON
# ============================================================

DATABASE_URL = required_env("DATABASE_URL")


def validate_database_url():
    parsed = urlsplit(DATABASE_URL)

    if parsed.scheme not in ("postgres", "postgresql"):
        raise RuntimeError(
            "DATABASE_URL должна начинаться с postgresql://"
        )

    if not parsed.hostname:
        raise RuntimeError(
            "В DATABASE_URL отсутствует адрес сервера"
        )

    if not parsed.username or not parsed.password:
        raise RuntimeError(
            "В DATABASE_URL отсутствуют данные подключения"
        )

    if not parsed.path.strip("/"):
        raise RuntimeError(
            "В DATABASE_URL отсутствует название базы"
        )


validate_database_url()


DB_POOL_MIN = 0

DB_POOL_MAX = env_int(
    "DB_POOL_MAX",
    default=4,
    minimum=1,
    maximum=10
)

DB_CONNECT_TIMEOUT = 15

DB_POOL_TIMEOUT = 20

DB_MAX_IDLE = 120

DB_STATEMENT_TIMEOUT_MS = 30000


# ============================================================
# GOOGLE GEMINI
# ============================================================

GEMINI_API_KEY = required_env("GEMINI_API_KEY")

# Предпочтительная модель.
# Перед подключением Gemini проверим её доступность
# в текущем API и бесплатном тарифе.

GEMINI_MODEL = os.getenv(
    "GEMINI_MODEL",
    ""
).strip() or "gemini-3.8-flash"

AI_ENABLED = env_bool(
    "AI_ENABLED",
    True
)

AI_TIMEOUT_SECONDS = 60

AI_MAX_RETRIES = 2

AI_RETRY_DELAY_SECONDS = 3

AI_TEMPERATURE = 0.85

AI_MAX_OUTPUT_TOKENS = 8192

AI_MAX_CONTEXT_CHARACTERS = 24000

AI_MAX_CONCURRENT_REQUESTS = 2

AI_MAX_QUEUE_SIZE = 10


# ============================================================
# ПАМЯТЬ ИГРОВОГО МИРА
# ============================================================

MEMORY_ENABLED = True

MEMORY_RECENT_MESSAGES = 12

MEMORY_MAX_CHARACTERS = 6000

MEMORY_MAX_IMPORTANT_FACTS = 40

MEMORY_MAX_ACTIVE_CHARACTERS = 10

MEMORY_MAX_ACTIVE_QUESTS = 15

MEMORY_SUMMARY_INTERVAL = 8


# ============================================================
# НАСТРОЙКИ РЕГИСТРАЦИИ
# ============================================================

REGISTRATION_OPEN = env_bool(
    "REGISTRATION_OPEN",
    False
)

INVITE_REQUIRED = not REGISTRATION_OPEN

INVITE_EXPIRATION_DAYS = env_int(
    "INVITE_EXPIRATION_DAYS",
    default=7,
    minimum=1,
    maximum=365
)

INVITE_DEFAULT_USES = 1

INVITE_MAX_USES = 100

MAX_INVITE_ATTEMPTS = 5

INVITE_ATTEMPT_WINDOW = 300


# ============================================================
# ИГРОВЫЕ ЛИМИТЫ
# ============================================================

MAX_STORIES_PER_USER = env_int(
    "MAX_STORIES_PER_USER",
    default=10,
    minimum=1,
    maximum=100
)

MAX_STORIES_ADMIN = 50

MAX_ACTION_LENGTH = 2000

MAX_ADMIN_ACTION_LENGTH = 5000

MAX_STORY_TITLE_LENGTH = 100

MAX_CHARACTER_NAME_LENGTH = 80

MAX_CHARACTER_DESCRIPTION_LENGTH = 2000

MAX_STORY_DESCRIPTION_LENGTH = 5000

MAX_CHARACTERS_PER_STORY = 100

MAX_INVENTORY_ITEMS = 150

MAX_SAVEPOINTS_PER_STORY = 10

MAX_HISTORY_PAGE_SIZE = 100

DEFAULT_HISTORY_PAGE_SIZE = 30

TRASH_RETENTION_DAYS = 7


# ============================================================
# ЛИМИТЫ ЗАПРОСОВ К ИИ
# ============================================================

# Это внутренние ограничения приложения.
# Они не гарантируют наличие соответствующей
# бесплатной квоты у провайдера.

USER_DAILY_AI_LIMIT = env_int(
    "USER_DAILY_AI_LIMIT",
    default=30,
    minimum=1,
    maximum=10000
)

ADMIN_DAILY_AI_LIMIT = env_int(
    "ADMIN_DAILY_AI_LIMIT",
    default=100,
    minimum=1,
    maximum=10000
)

GLOBAL_DAILY_AI_LIMIT = env_int(
    "GLOBAL_DAILY_AI_LIMIT",
    default=150,
    minimum=1,
    maximum=100000
)

USER_AI_LIMIT_PER_MINUTE = 5

AI_ACTION_COOLDOWN_SECONDS = 3


# ============================================================
# ИГРОВЫЕ ВОЗМОЖНОСТИ
# ============================================================

FEATURE_CLOUD_SAVES = True

FEATURE_INVENTORY = True

FEATURE_CHARACTERS = True

FEATURE_RELATIONSHIPS = True

FEATURE_QUESTS = True

FEATURE_GAME_TIME = True

FEATURE_ACHIEVEMENTS = True

FEATURE_SAVEPOINTS = True

FEATURE_STORY_BRANCHES = True

FEATURE_CUSTOM_ACTIONS = True

FEATURE_REGENERATION = True

FEATURE_EXPORT = True

FEATURE_IMPORT = True


# ============================================================
# МЕДИА — БУДУЩИЕ ОБНОВЛЕНИЯ
# ============================================================

FEATURE_IMAGE_GENERATION = False

FEATURE_VIDEO_GENERATION = False

FEATURE_LOCAL_GENERATOR = False

FEATURE_GALLERY = False


# ============================================================
# НАСТРОЙКИ СЕРВЕРА
# ============================================================

MAINTENANCE_MODE = env_bool(
    "MAINTENANCE_MODE",
    False
)

MAX_REQUEST_SIZE = 256 * 1024

MAX_IMPORT_SIZE = 2 * 1024 * 1024

API_RATE_LIMIT_PER_MINUTE = 90

ADMIN_RATE_LIMIT_PER_MINUTE = 180


# ============================================================
# БЕЗОПАСНАЯ ПУБЛИЧНАЯ КОНФИГУРАЦИЯ
# ============================================================

def public_config() -> dict:
    """
    Возвращает только те настройки,
    которые разрешено отправлять интерфейсу.

    Никаких токенов, паролей и секретных ключей.
    """

    return {
        "name": APP_NAME,
        "version": APP_VERSION,
        "language": APP_LANGUAGE,

        "registration_open": REGISTRATION_OPEN,

        "limits": {
            "stories": MAX_STORIES_PER_USER,
            "action_length": MAX_ACTION_LENGTH,
            "story_title_length": MAX_STORY_TITLE_LENGTH,
            "savepoints": MAX_SAVEPOINTS_PER_STORY
        },

        "features": {
            "cloud_saves": FEATURE_CLOUD_SAVES,

            "inventory": FEATURE_INVENTORY,

            "characters": FEATURE_CHARACTERS,

            "relationships": FEATURE_RELATIONSHIPS,

            "quests": FEATURE_QUESTS,

            "game_time": FEATURE_GAME_TIME,

            "achievements": FEATURE_ACHIEVEMENTS,

            "savepoints": FEATURE_SAVEPOINTS,

            "story_branches": FEATURE_STORY_BRANCHES,

            "custom_actions": FEATURE_CUSTOM_ACTIONS,

            "regeneration": FEATURE_REGENERATION,

            "images": FEATURE_IMAGE_GENERATION,

            "videos": FEATURE_VIDEO_GENERATION,

            "gallery": FEATURE_GALLERY
        }
    }
