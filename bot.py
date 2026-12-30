"""Путь: Бесконечная RPG 4.0 — главный сервер приложения."""

import argparse
import atexit
import logging
import os
import signal
import sys
import threading
import time
import uuid

from datetime import datetime, timezone

from flask import Flask, g, jsonify, request, send_from_directory
from flask_cors import CORS
from waitress import serve
from werkzeug.exceptions import HTTPException

import config
import security
from api_login import client_address

from database import (
    cleanup_expired_records,
    close_database,
    database_health,
    get_database_statistics,
    initialize_database,
    open_database,
)

from telegram_bot import (
    get_webhook_status,
    register_telegram_routes,
    setup_telegram_bot,
    telegram_api,
)


# ============================================================
# ЖУРНАЛИРОВАНИЕ
# ============================================================

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)

logger = logging.getLogger("rpg.server")

logging.getLogger("urllib3").setLevel(logging.WARNING)
logging.getLogger("requests").setLevel(logging.WARNING)
logging.getLogger("waitress").setLevel(logging.INFO)
logging.getLogger("psycopg.pool").setLevel(logging.WARNING)


# ============================================================
# СОСТОЯНИЕ СЕРВЕРА
# ============================================================

START_TIME = time.monotonic()

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

# Игровые страницы: свои файлы и скрипт Telegram. Разрешено открытие
# внутри Telegram Web, где Mini App работает во фрейме.
WEB_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://telegram.org; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: https:; "
    "connect-src 'self' https://rpg-bot-iq7g.onrender.com "
    "https://nominatim.openstreetmap.org https://overpass-api.de "
    "https://maps.mail.ru; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org"
)

DATABASE_READY = threading.Event()
TELEGRAM_READY = threading.Event()
SERVER_READY = threading.Event()
SHUTDOWN_REQUESTED = threading.Event()

shutdown_lock = threading.Lock()

database_opened = False
shutdown_completed = False


# ============================================================
# РЕЖИМ РАБОТЫ TELEGRAM
# ============================================================

# По умолчанию Webhook не регистрируется.
# Включаем его только после проверки нового сервера.

TELEGRAM_WEBHOOK_ENABLED = config.env_bool(
    "TELEGRAM_WEBHOOK_ENABLED",
    False,
)


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

def utc_now():
    return datetime.now(timezone.utc)


def uptime_seconds():
    return int(time.monotonic() - START_TIME)


def log_separator():
    logger.info("=" * 58)


def log_startup():
    log_separator()
    logger.info("ПУТЬ: БЕСКОНЕЧНАЯ RPG")
    logger.info("Версия: %s", config.APP_VERSION)
    logger.info("Python: %s", sys.version.split()[0])
    logger.info("Сервер: Waitress")
    logger.info("Порт: %s", config.PORT)
    logger.info("Потоков сервера: %s", config.SERVER_THREADS)
    logger.info("Максимум подключений PostgreSQL: %s", config.DB_POOL_MAX)
    logger.info(
        "Режим Telegram: %s",
        "Webhook" if TELEGRAM_WEBHOOK_ENABLED else "Проверка без Webhook",
    )
    log_separator()


# ============================================================
# СОЗДАНИЕ FLASK-ПРИЛОЖЕНИЯ
# ============================================================

def create_app():
    app = Flask(__name__)

    app.config.update(
        DEBUG=False,
        TESTING=False,
        PROPAGATE_EXCEPTIONS=False,
        MAX_CONTENT_LENGTH=config.MAX_IMPORT_SIZE,
        JSON_SORT_KEYS=False,
    )

    app.json.ensure_ascii = False
    app.json.sort_keys = False

    configure_cors(app)
    configure_request_handlers(app)
    configure_error_handlers(app)
    register_system_routes(app)

    # Telegram Webhook.
    register_telegram_routes(app)

    logger.info("Flask-приложение создано")

    return app


# ============================================================
# ПОДКЛЮЧЕНИЕ САЙТА NETLIFY
# ============================================================

def configure_cors(app):
    CORS(
        app,
        resources={
            r"/api/.*": {
                "origins": [config.FRONTEND_ORIGIN],
                "methods": [
                    "GET",
                    "POST",
                    "PUT",
                    "PATCH",
                    "DELETE",
                    "OPTIONS",
                ],
                "allow_headers": [
                    "Content-Type",
                    "X-Telegram-Init-Data",
                    "Authorization",
                    "X-Request-ID",
                    "Idempotency-Key",
                ],
                "expose_headers": [
                    "X-Request-ID",
                    "Retry-After",
                ],
                "supports_credentials": False,
                "max_age": 600,
            }
        },
    )

    logger.info("CORS настроен для игрового сайта")


# ============================================================
# ОБРАБОТКА ВХОДЯЩИХ ЗАПРОСОВ
# ============================================================

def configure_request_handlers(app):

    def request_allowed():
        # Обмен положениями идёт часто и без базы: у него свой счётчик,
        # чтобы друзья из одной сети не заблокировали себе всю игру.
        if request.path == "/api/bunker/live":
            return security.allow(f"live:{client_address()}", limit=security.LIVE_REQUESTS)

        return security.allow(client_address())

    @app.before_request
    def before_request():
        g.request_id = uuid.uuid4().hex
        g.request_started = time.monotonic()

        # Не принимаем новые запросы при завершении работы.

        if SHUTDOWN_REQUESTED.is_set():
            return error_response(
                "SERVER_SHUTDOWN",
                "Сервер завершает работу.",
                503,
            )

        # Для будущего импорта историй предусмотрен
        # отдельный увеличенный лимит.

        if request.path == "/api/stories/import":
            request.max_content_length = config.MAX_IMPORT_SIZE
        else:
            request.max_content_length = config.MAX_REQUEST_SIZE

        content_length = request.content_length

        if (
            content_length is not None
            and content_length > request.max_content_length
        ):
            return error_response(
                "REQUEST_TOO_LARGE",
                "Превышен допустимый размер запроса.",
                413,
            )

        # В режиме проверки не обрабатываем Webhook.

        if request.path == config.WEBHOOK_PATH:
            if not TELEGRAM_WEBHOOK_ENABLED:
                return jsonify({"ok": False}), 503

            if not DATABASE_READY.is_set():
                return jsonify({"ok": False}), 503

        if (
            request.path.startswith("/api/")
            and request.path != "/api/health"
            and request.method != "OPTIONS"
            and not request_allowed()
        ):
            return error_response(
                "TOO_MANY_REQUESTS",
                "Слишком много запросов. Подожди минуту.",
                429,
            )

        # Запросы к игровому API разрешаются только
        # после успешной инициализации сервера.

        if (
            request.path.startswith("/api/")
            and request.path != "/api/health"
            and request.method != "OPTIONS"
            and not SERVER_READY.is_set()
        ):
            return error_response(
                "SERVER_NOT_READY",
                "Сервер запускается. Попробуйте немного позже.",
                503,
            )

    @app.after_request
    def after_request(response):
        request_id = getattr(g, "request_id", None)

        if request_id:
            response.headers["X-Request-ID"] = request_id

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
        response.headers["Referrer-Policy"] = "no-referrer"

        response.headers["Permissions-Policy"] = (
            "camera=(), microphone=(), geolocation=()"
        )

        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )

        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"

        if g.get("web_page") and response.status_code < 400:
            response.headers["Content-Security-Policy"] = (
                WEB_CONTENT_SECURITY_POLICY
            )
            response.headers.pop("X-Frame-Options", None)
            # Микрофон нужен голосовому чату «Бункера» — только своей странице.
            response.headers["Permissions-Policy"] = (
                "camera=(), microphone=(self), geolocation=()"
            )

        started = getattr(g, "request_started", None)

        if started is not None:
            duration = time.monotonic() - started

            if duration > 10:
                logger.warning(
                    "Медленный запрос: endpoint=%s, время=%.2f сек., id=%s",
                    request.endpoint or "unknown",
                    duration,
                    request_id,
                )

        return response


# ============================================================
# СТАНДАРТНЫЙ ФОРМАТ ОТВЕТОВ
# ============================================================

def success_response(data=None, status=200):
    return jsonify({
        "success": True,
        "data": data,
    }), status


def error_response(code, message, status=400):
    request_id = getattr(g, "request_id", None)

    return jsonify({
        "success": False,
        "error": {
            "code": code,
            "message": message,
            "request_id": request_id,
        },
    }), status


# ============================================================
# СИСТЕМНЫЕ МАРШРУТЫ
# ============================================================

def register_system_routes(app):

    def web_file(folder, name):
        g.web_page = True
        return send_from_directory(os.path.join(WEB_DIR, folder), name)

    @app.get("/css/<path:name>")
    def web_css(name):
        return web_file("css", name)

    @app.get("/js/<path:name>")
    def web_js(name):
        return web_file("js", name)

    @app.get("/manifest.webmanifest")
    def web_manifest():
        return web_file("", "manifest.webmanifest")

    @app.get("/icon.svg")
    def web_icon():
        return web_file("", "icon.svg")

    @app.get("/icon-192.png")
    def web_icon_small():
        return web_file("", "icon-192.png")

    @app.get("/icon-512.png")
    def web_icon_large():
        return web_file("", "icon-512.png")

    @app.get("/history/<path:name>")
    def web_history(name):
        return web_file("history", name)

    @app.get("/sw.js")
    def web_service_worker():
        return web_file("", "sw.js")

    @app.get("/world.json")
    def web_world_data():
        return web_file("", "world.json")

    @app.get("/world")
    def web_world():
        return web_file("", "world.html")

    @app.get("/studio")
    def web_studio():
        return web_file("", "studio.html")

    @app.get("/library.json")
    def web_library_data():
        return web_file("", "library.json")

    @app.get("/library")
    def web_library():
        return web_file("", "library.html")

    @app.get("/offline")
    def web_offline():
        return web_file("", "offline.html")

    @app.get("/")
    def index():
        # Браузер и Telegram получают игру, служебные проверки — статус.
        if "text/html" in request.headers.get("Accept", ""):
            return web_file("", "index.html")

        return jsonify({
            "name": config.APP_NAME,
            "version": config.APP_VERSION,
            "status": "online" if SERVER_READY.is_set() else "starting",
        })

    @app.get("/health")
    def health():
        """
        Простая проверка состояния процесса.

        Не выполняет запросы к PostgreSQL и Gemini.
        """

        if SHUTDOWN_REQUESTED.is_set():
            return jsonify({
                "status": "stopping",
            }), 503

        ready = SERVER_READY.is_set()

        return jsonify({
            "status": "ok" if ready else "starting",
            "version": config.APP_VERSION,
        }), 200 if ready else 503

    @app.get("/ready")
    def readiness():
        """
        Проверка готовности сервера к работе.
        """

        ready = (
            SERVER_READY.is_set()
            and DATABASE_READY.is_set()
            and not SHUTDOWN_REQUESTED.is_set()
        )

        return jsonify({
            "ready": ready,
        }), 200 if ready else 503

    @app.get("/api/health")
    def api_health():
        """
        Публичная проверка доступности сервера.

        Не раскрывает секреты, настройки подключения,
        Telegram ID владельца или статистику игроков.
        """

        ready = SERVER_READY.is_set()

        return jsonify({
            "success": ready,
            "data": {
                "name": config.APP_NAME,
                "version": config.APP_VERSION,
                "status": "online" if ready else "starting",
                "database_initialized": DATABASE_READY.is_set(),
                "telegram_initialized": TELEGRAM_READY.is_set(),
                "server_time": utc_now().isoformat(),
            },
        }), 200 if ready else 503

    @app.get("/api/version")
    def api_version():
        return success_response({
            "name": config.APP_NAME,
            "version": config.APP_VERSION,
            "language": config.APP_LANGUAGE,
        })


# ============================================================
# ОБРАБОТКА ОШИБОК
# ============================================================

def configure_error_handlers(app):

    @app.errorhandler(400)
    def bad_request(error):
        return error_response(
            "BAD_REQUEST",
            "Некорректный запрос.",
            400,
        )

    @app.errorhandler(401)
    def unauthorized(error):
        return error_response(
            "UNAUTHORIZED",
            "Необходима авторизация.",
            401,
        )

    @app.errorhandler(403)
    def forbidden(error):
        return error_response(
            "FORBIDDEN",
            "Недостаточно прав для выполнения действия.",
            403,
        )

    @app.errorhandler(404)
    def not_found(error):
        return error_response(
            "NOT_FOUND",
            "Запрашиваемый ресурс не найден.",
            404,
        )

    @app.errorhandler(405)
    def method_not_allowed(error):
        return error_response(
            "METHOD_NOT_ALLOWED",
            "Данный метод запроса не поддерживается.",
            405,
        )

    @app.errorhandler(413)
    def request_too_large(error):
        return error_response(
            "REQUEST_TOO_LARGE",
            "Размер запроса превышает допустимый лимит.",
            413,
        )

    @app.errorhandler(415)
    def unsupported_media_type(error):
        return error_response(
            "UNSUPPORTED_MEDIA_TYPE",
            "Неподдерживаемый формат данных.",
            415,
        )

    @app.errorhandler(429)
    def too_many_requests(error):
        return error_response(
            "TOO_MANY_REQUESTS",
            "Слишком много запросов. Попробуйте позже.",
            429,
        )

    @app.errorhandler(503)
    def unavailable(error):
        return error_response(
            "SERVICE_UNAVAILABLE",
            "Сервис временно недоступен.",
            503,
        )

    @app.errorhandler(Exception)
    def unexpected_error(error):
        if isinstance(error, HTTPException):
            return error_response(
                "HTTP_ERROR",
                "Не удалось выполнить запрос.",
                error.code or 500,
            )

        logger.error(
            "Внутренняя ошибка: type=%s, endpoint=%s, id=%s",
            type(error).__name__,
            request.endpoint or "unknown",
            getattr(g, "request_id", "unknown"),
        )

        return error_response(
            "INTERNAL_SERVER_ERROR",
            "Внутренняя ошибка сервера. Попробуйте позже.",
            500,
        )


# ============================================================
# ИНИЦИАЛИЗАЦИЯ POSTGRESQL
# ============================================================

def setup_database():
    global database_opened

    log_separator()
    logger.info("Подключение к PostgreSQL (Neon)")

    if not database_opened:
        open_database()
        database_opened = True

    attempts = 3

    for attempt in range(1, attempts + 1):
        try:
            logger.info(
                "Проверка подключения PostgreSQL: %s/%s",
                attempt,
                attempts,
            )

            if not database_health():
                raise RuntimeError("DATABASE_UNAVAILABLE")

            logger.info("Подключение к PostgreSQL успешно")
            logger.info("Проверка структуры базы данных")

            initialize_database()

            logger.info("Структура базы данных готова")

            stats = get_database_statistics()

            logger.info("Пользователей: %s", stats["total_users"])
            logger.info("Историй: %s", stats["total_stories"])
            logger.info("Сообщений: %s", stats["total_messages"])
            logger.info("Персонажей: %s", stats["total_characters"])
            logger.info("Активных приглашений: %s", stats["active_invites"])

            DATABASE_READY.set()

            logger.info("PostgreSQL инициализирована успешно")
            log_separator()

            return

        except Exception as exc:
            logger.error(
                "Ошибка инициализации PostgreSQL: %s",
                type(exc).__name__,
            )

            sqlstate = getattr(exc, "sqlstate", None)

            if sqlstate:
                logger.error("Код ошибки PostgreSQL: %s", sqlstate)

            if attempt >= attempts:
                raise RuntimeError(
                    "DATABASE_INITIALIZATION_FAILED"
                ) from None

            logger.warning("Повторная попытка через 5 секунд")

            if SHUTDOWN_REQUESTED.wait(5):
                raise RuntimeError("SERVER_SHUTDOWN")


# ============================================================
# ОЧИСТКА СЛУЖЕБНЫХ ДАННЫХ
# ============================================================

def run_database_cleanup():
    if not DATABASE_READY.is_set():
        return

    try:
        results = cleanup_expired_records()

        logger.info(
            "Удалено старых счётчиков запросов: %s",
            results["rate_limits"],
        )

        logger.info(
            "Удалено старых обновлений Telegram: %s",
            results["telegram_updates"],
        )

        logger.info(
            "Завершено зависших игровых запросов: %s",
            results["expired_turns"],
        )

        logger.info(
            "Удалено старых служебных запросов: %s",
            results["old_turn_requests"],
        )

    except Exception as exc:
        logger.warning(
            "Не удалось выполнить очистку: %s",
            type(exc).__name__,
        )


# ============================================================
# ПРОВЕРКА TELEGRAM
# ============================================================

def check_telegram_connection():
    logger.info("Проверка подключения к Telegram Bot API")

    info = telegram_api("getMe")

    if not isinstance(info, dict):
        raise RuntimeError("INVALID_TELEGRAM_RESPONSE")

    if not info.get("is_bot"):
        raise RuntimeError("INVALID_TELEGRAM_BOT")

    logger.info(
        "Telegram-бот подтверждён: @%s",
        info.get("username", "unknown"),
    )

    return info


# ============================================================
# ИНИЦИАЛИЗАЦИЯ TELEGRAM
# ============================================================

def initialize_telegram():
    log_separator()

    if not TELEGRAM_WEBHOOK_ENABLED:
        check_telegram_connection()

        TELEGRAM_READY.set()

        logger.info("Проверка Telegram успешно завершена")
        logger.info("Webhook отключён для безопасного тестирования")
        logger.info("Команды и меню Telegram не изменялись")

        log_separator()
        return

    logger.info("Подключение Telegram Webhook")

    setup_telegram_bot(enable_webhook=True)

    status = get_webhook_status()

    if not status.get("configured"):
        raise RuntimeError("WEBHOOK_CONFIGURATION_FAILED")

    TELEGRAM_READY.set()

    logger.info("Telegram Webhook успешно подключён")

    logger.info(
        "Ожидающих обновлений Telegram: %s",
        status.get("pending_updates", 0),
    )

    log_separator()


# ============================================================
# ПРОВЕРКА КОНФИГУРАЦИИ ИИ
# ============================================================

def check_ai_configuration():
    logger.info("Проверка конфигурации искусственного интеллекта")

    if not config.AI_ENABLED:
        logger.warning("Генерация ИИ отключена настройками")
        return

    if config.GEMINI_MODEL:
        logger.info("Модель Gemini указана")
    else:
        logger.info("Модель Gemini будет выбрана позднее")

    logger.info("Модуль генерации Gemini ещё не подключён")
    logger.info("Запросы к Gemini на этом этапе не выполняются")


# ============================================================
# ИНИЦИАЛИЗАЦИЯ СЕРВЕРА
# ============================================================

def initialize_server():
    log_startup()

    setup_database()
    run_database_cleanup()
    check_ai_configuration()
    initialize_telegram()

    if SHUTDOWN_REQUESTED.is_set():
        raise RuntimeError("SERVER_SHUTDOWN")

    SERVER_READY.set()

    log_separator()
    logger.info("СЕРВЕР RPG 4.0 ГОТОВ К РАБОТЕ")
    logger.info("База данных: подключена")
    logger.info("Telegram Bot API: доступен")

    if TELEGRAM_WEBHOOK_ENABLED:
        logger.info("Telegram Webhook: активен")
    else:
        logger.info("Telegram Webhook: тестовый режим")

    logger.info("Игровой ИИ: ожидает подключения")
    logger.info("Игровой API: ожидает подключения")
    log_separator()


# ============================================================
# ЗАВЕРШЕНИЕ РАБОТЫ
# ============================================================

def shutdown_server():
    global shutdown_completed
    global database_opened

    with shutdown_lock:
        if shutdown_completed:
            return

        shutdown_completed = True
        SHUTDOWN_REQUESTED.set()

        SERVER_READY.clear()
        TELEGRAM_READY.clear()
        DATABASE_READY.clear()

        logger.info("Завершение работы сервера")

        if database_opened:
            try:
                close_database()
                database_opened = False
                logger.info("Подключения PostgreSQL закрыты")

            except Exception as exc:
                logger.warning(
                    "Ошибка закрытия PostgreSQL: %s",
                    type(exc).__name__,
                )

        logger.info(
            "Время работы сервера: %s сек.",
            uptime_seconds(),
        )

        logger.info("Сервер остановлен")


def handle_shutdown_signal(signum, frame):
    logger.info("Получен сигнал завершения: %s", signum)
    SHUTDOWN_REQUESTED.set()
    raise SystemExit(0)


def register_shutdown_handlers():
    atexit.register(shutdown_server)

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, handle_shutdown_signal)
        signal.signal(signal.SIGINT, handle_shutdown_signal)


# ============================================================
# ЗАПУСК
# ============================================================

def main():
    # api_app импортирует create_app из "bot", поэтому при запуске
    # "python bot.py" нужно, чтобы это был тот же самый модуль.
    sys.modules.setdefault("bot", sys.modules[__name__])

    from api_app import create_api_app

    register_shutdown_handlers()

    application = create_api_app()

    initialize_server()

    from backup import start_backup_thread

    start_backup_thread(SHUTDOWN_REQUESTED)

    serve(
        application,
        host="0.0.0.0",
        port=config.PORT,
        threads=config.SERVER_THREADS,
    )


if __name__ == "__main__":
    main()
