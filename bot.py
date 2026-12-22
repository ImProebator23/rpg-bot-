"""
Путь: Бесконечная RPG 4.0
Главный сервер: Telegram Webhook, REST API, раздача Web App и интеграция с ИИ
"""

import os
import sys
import json
import time
import hmac
import hashlib
import logging
from urllib.parse import parse_qsl, unquote
import requests
from flask import Flask, request, jsonify, send_from_directory

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("rpg-bot")

# ----------------------------------------------------------------------
# Конфигурация окружения
# ----------------------------------------------------------------------
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
SERVER_URL = os.environ.get("SERVER_URL", "https://rpg-bot-iq7g.onrender.com").rstrip("/")
WEB_APP_URL = os.environ.get("WEB_APP_URL", SERVER_URL).rstrip("/")
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "rpg-v4-secret-token").strip()
TELEGRAM_WEBHOOK_ENABLED = os.environ.get("TELEGRAM_WEBHOOK_ENABLED", "true").lower() == "true"
ADMIN_ID = int(os.environ.get("ADMIN_ID", 0)) if os.environ.get("ADMIN_ID", "0").isdigit() else 0

# Ключи ИИ и модель
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
DEFAULT_MODEL = os.environ.get("OPENROUTER_MODEL") or os.environ.get("AI_MODEL") or "google/gemini-2.0-flash-exp:free"

# ----------------------------------------------------------------------
# Создание Flask приложения с раздачей папки web/
# ----------------------------------------------------------------------
app = Flask(__name__, static_folder="web", static_url_path="")

# ----------------------------------------------------------------------
# База данных PostgreSQL (Neon)
# ----------------------------------------------------------------------
def get_db_connection():
    if not DATABASE_URL:
        return None
    try:
        import psycopg2
        return psycopg2.connect(DATABASE_URL)
    except Exception as e:
        logger.error(f"Database connection error: {e}")
        return None

def init_database():
    conn = get_db_connection()
    if not conn:
        logger.warning("No DATABASE_URL configured, running in ephemeral mode.")
        return
    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id BIGINT PRIMARY KEY,
                    username VARCHAR(255),
                    first_name VARCHAR(255),
                    last_name VARCHAR(255),
                    role VARCHAR(50) DEFAULT 'user',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS stories (
                    id SERIAL PRIMARY KEY,
                    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
                    title VARCHAR(255) NOT NULL,
                    genre VARCHAR(50) DEFAULT 'fantasy',
                    difficulty VARCHAR(50) DEFAULT 'classic',
                    custom_prompt TEXT,
                    is_favorite BOOLEAN DEFAULT FALSE,
                    is_archived BOOLEAN DEFAULT FALSE,
                    is_deleted BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id SERIAL PRIMARY KEY,
                    story_id INT REFERENCES stories(id) ON DELETE CASCADE,
                    role VARCHAR(20) NOT NULL,
                    content TEXT NOT NULL,
                    choices JSONB DEFAULT '[]'::jsonb,
                    dice_roll INT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS invite_codes (
                    code VARCHAR(50) PRIMARY KEY,
                    bonus_tokens INT DEFAULT 25000,
                    is_used BOOLEAN DEFAULT FALSE,
                    used_by BIGINT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            conn.commit()
            logger.info("Database tables verified.")
    except Exception as e:
        logger.error(f"Database init error: {e}")
    finally:
        conn.close()

# ----------------------------------------------------------------------
# Генерация текста ИИ (с автоматической заменой gpt-6-luna)
# ----------------------------------------------------------------------
def sanitize_model(requested_model):
    """Предотвращает ошибки с несуществующими моделями вроде gpt-6-luna"""
    if not requested_model or "luna" in str(requested_model).lower() or "gpt-6" in str(requested_model).lower():
        return DEFAULT_MODEL
    return requested_model

def call_ai(prompt, system_instruction="Ты гейм-мастер атмосферной литературной RPG на русском языке."):
    # 1. Попытка через Google Gemini API
    if GEMINI_API_KEY:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={GEMINI_API_KEY}"
            payload = {
                "contents": [{"parts": [{"text": f"{system_instruction}\n\nХод игрока: {prompt}"}]}],
                "generationConfig": {"temperature": 0.8, "maxOutputTokens": 1000}
            }
            res = requests.post(url, json=payload, timeout=25)
            if res.status_code == 200:
                data = res.json()
                return data["candidates"][0]["content"]["parts"][0]["text"]
            logger.warning(f"Gemini API status {res.status_code}: {res.text}")
        except Exception as e:
            logger.error(f"Gemini API call failed: {e}")

    # 2. Попытка через OpenRouter
    if OPENROUTER_API_KEY:
        try:
            url = "https://openrouter.ai/api/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            }
            model_to_use = sanitize_model(DEFAULT_MODEL)
            payload = {
                "model": model_to_use,
                "messages": [
                    {"role": "system", "content": system_instruction},
                    {"role": "user", "content": prompt}
                ]
            }
            res = requests.post(url, headers=headers, json=payload, timeout=25)
            if res.status_code == 200:
                return res.json()["choices"][0]["message"]["content"]
            logger.warning(f"OpenRouter status {res.status_code}: {res.text}")
        except Exception as e:
            logger.error(f"OpenRouter call failed: {e}")

    # Fallback на случай отсутствия ключей
    return (
        f"Вы делаете шаг вперёд: «{prompt}».\n\n"
        "Тени вокруг сгущаются, и холодный ветер доносит шёпот из глубины руин. "
        "Ваш клинок слегка подрагивает в ножнах, чувствуя приближающуюся опасность. "
        "Что вы предпримете дальше?"
    )

# ----------------------------------------------------------------------
# Валидация Telegram WebApp InitData
# ----------------------------------------------------------------------
def validate_telegram_init_data(init_data: str):
    if not BOT_TOKEN or not init_data:
        return None
    try:
        vals = dict(parse_qsl(init_data, keep_blank_values=True))
        if "hash" not in vals:
            return None
        check_hash = vals.pop("hash")
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(vals.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if calculated_hash == check_hash:
            return json.loads(unquote(vals.get("user", "{}")))
    except Exception as e:
        logger.warning(f"InitData validation error: {e}")
    return None

def get_current_user():
    init_data = request.headers.get("X-Telegram-Init-Data") or request.json.get("initData", "") if request.is_json else ""
    user_data = validate_telegram_init_data(init_data)
    if user_data:
        return user_data
    # Гостевой режим для тестирования
    return {
        "id": 100001,
        "username": "traveler_guest",
        "first_name": "Странник",
        "role": "user"
    }

# ----------------------------------------------------------------------
# CORS Заголовки
# ----------------------------------------------------------------------
@app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-Telegram-Init-Data, X-Request-ID"
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
    return response

# ----------------------------------------------------------------------
# Раздача статики SPA сайта из папки web/
# ----------------------------------------------------------------------
@app.route("/")
def serve_index():
    return send_from_directory("web", "index.html")

@app.route("/<path:path>")
def serve_static_files(path):
    web_dir = os.path.join(app.root_path, "web")
    file_path = os.path.join(web_dir, path)
    if os.path.exists(file_path) and not os.path.isdir(file_path):
        return send_from_directory("web", path)
    return send_from_directory("web", "index.html")

# ----------------------------------------------------------------------
# Проверка здоровья
# ----------------------------------------------------------------------
@app.route("/health")
@app.route("/api/health")
def health_check():
    return jsonify({"status": "ok", "версия": "4.0.0", "app": "Путь 4.0"})

# ----------------------------------------------------------------------
# REST API: Авторизация
# ----------------------------------------------------------------------
@app.route("/api/auth/session", methods=["POST", "OPTIONS"])
def auth_session():
    if request.method == "OPTIONS":
        return "", 204
    user = get_current_user()
    return jsonify({
        "success": True,
        "user": user,
        "profile": {"level": 1, "experience": 100, "storiesCount": 1, "messagesCount": 5},
        "usage": {"dailyTokensUsed": 0, "dailyTokensLimit": 100000, "tokensRemaining": 100000, "canGenerate": True}
    })

# ----------------------------------------------------------------------
# REST API: Истории
# ----------------------------------------------------------------------
@app.route("/api/stories", methods=["GET", "POST", "OPTIONS"])
def handle_stories():
    if request.method == "OPTIONS":
        return "", 204

    user = get_current_user()
    user_id = user.get("id", 100001)

    if request.method == "POST":
        data = request.json or {}
        title = data.get("title", "Новое приключение").strip()
        genre = data.get("genre", "fantasy")
        difficulty = data.get("difficulty", "classic")
        custom_prompt = data.get("customPrompt", "")

        conn = get_db_connection()
        story_id = int(time.time())
        if conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO stories (user_id, title, genre, difficulty, custom_prompt) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                        (user_id, title, genre, difficulty, custom_prompt)
                    )
                    story_id = cur.fetchone()[0]
                    conn.commit()
            except Exception as e:
                logger.error(f"Create story DB error: {e}")
            finally:
                conn.close()

        # Стартовое сообщение пролога
        prologue = call_ai(f"Начало истории: {title}. Жанр: {genre}. Предыстория: {custom_prompt or 'Герой отправляется в путь'}")

        return jsonify({
            "success": True,
            "story": {
                "id": story_id,
                "title": title,
                "genre": genre,
                "difficulty": difficulty,
                "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "firstMessage": prologue
            }
        })

    # GET запрос списка историй
    folder = request.args.get("folder", "active")
    return jsonify({
        "success": True,
        "stories": [
            {
                "id": 1,
                "title": "Тени Забытого Города",
                "genre": "fantasy",
                "difficulty": "classic",
                "isFavorite": folder == "favorites",
                "isArchived": folder == "archive",
                "isDeleted": folder == "trash",
                "updatedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "messagesCount": 3
            }
        ],
        "pagination": {"page": 1, "totalPages": 1, "totalItems": 1}
    })

# ----------------------------------------------------------------------
# REST API: Игровой чат и ходы ИИ (с защитой от gpt-6-luna)
# ----------------------------------------------------------------------
@app.route("/api/chat", methods=["POST", "OPTIONS"])
@app.route("/api/chat/<int:story_id>/action", methods=["POST", "OPTIONS"])
@app.route("/api/stories/<int:story_id>/messages", methods=["POST", "OPTIONS"])
def handle_chat_turn(story_id=1):
    if request.method == "OPTIONS":
        return "", 204

    data = request.json or {}
    player_action = data.get("message") or data.get("action") or data.get("content") or "Осмотреться"

    # Генерация ответа через рабочую модель
    ai_response = call_ai(player_action)

    return jsonify({
        "success": True,
        "message": ai_response,
        "choices": ["Продолжить путь", "Остановиться и изучить окружение", "Приготовить оружие"],
        "diceRoll": None
    })

# ----------------------------------------------------------------------
# Telegram Webhook и обработчик команд
# ----------------------------------------------------------------------
@app.route("/webhook", methods=["POST"])
@app.route("/api/webhook", methods=["POST"])
def telegram_webhook():
    update = request.get_json(force=True, silent=True) or {}
    message = update.get("message") or {}
    text = message.get("text", "").strip()
    chat_id = message.get("chat", {}).get("id")

    if chat_id and text.startswith("/start"):
        keyboard = {
            "inline_keyboard": [
                [{"text": "🎮 Начать игру (Путь 4.0)", "web_app": {"url": WEB_APP_URL}}],
                [{"text": "🌐 Открыть в браузере", "url": WEB_APP_URL}]
            ]
        }
        welcome_text = (
            "⚔️ **Добро пожаловать в «Путь: Бесконечная RPG 4.0»!**\n\n"
            "Текстовая литературная ролевая игра под управлением искусственного интеллекта.\n"
            "Любой мир, нелинейный сюжет и полная свобода действий.\n\n"
            "Нажмите кнопку ниже, чтобы начать своё приключение:"
        )
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
        requests.post(url, json={
            "chat_id": chat_id,
            "text": welcome_text,
            "parse_mode": "Markdown",
            "reply_markup": keyboard
        }, timeout=10)

    return jsonify({"ok": True})

def setup_telegram():
    """Регистрирует вебхук и настраивает кнопку Mini App в Telegram"""
    if not BOT_TOKEN:
        return
    try:
        # Установка вебхука
        if TELEGRAM_WEBHOOK_ENABLED and SERVER_URL:
            wh_url = f"{SERVER_URL}/webhook"
            requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/setWebhook", json={
                "url": wh_url,
                "secret_token": WEBHOOK_SECRET
            }, timeout=10)
            logger.info(f"Telegram webhook set to {wh_url}")

        # Установка кнопки меню Web App внизу слева
        menu_button = {
            "type": "web_app",
            "text": "Играть",
            "web_app": {"url": WEB_APP_URL}
        }
        requests.post(f"https://api.telegram.org/bot{BOT_TOKEN}/setChatMenuButton", json={
            "menu_button": menu_button
        }, timeout=10)
        logger.info(f"Chat menu button set to {WEB_APP_URL}")
    except Exception as e:
        logger.error(f"Failed to setup Telegram bot: {e}")

# ----------------------------------------------------------------------
# Точка входа
# ----------------------------------------------------------------------
init_database()
setup_telegram()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    try:
        from waitress import serve
        logger.info(f"Starting Waitress on port {port}...")
        serve(app, host="0.0.0.0", port=port)
    except ImportError:
        logger.info(f"Starting Flask development server on port {port}...")
        app.run(host="0.0.0.0", port=port)
