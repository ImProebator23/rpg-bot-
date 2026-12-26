import logging
import threading
import time
from dataclasses import dataclass

import httpx
from google import genai
from google.genai import errors, types

import config
import groq
import openrouter
from prompts import build_game_prompt, build_system_prompt
from scene import GameScene, SceneError
from world_scene import (
    WORLD_INSTRUCTIONS,
    get_world_schema as get_scene_schema,
    parse_world_scene as parse_scene,
)
logger = logging.getLogger(__name__)

PROVIDER = "google"

# Запасные модели: у каждой свой бесплатный лимит.
FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")

# Ошибки, при которых имеет смысл перейти к следующей модели.
SWITCH_MODEL_CODES = {
    "AI_LIMIT_REACHED",
    "AI_MODEL_UNAVAILABLE",
    "AI_TEMPORARY_ERROR",
}

_active = threading.BoundedSemaphore(
    config.AI_MAX_CONCURRENT_REQUESTS
)

_capacity = threading.BoundedSemaphore(
    config.AI_MAX_CONCURRENT_REQUESTS + config.AI_MAX_QUEUE_SIZE
)

_client_lock = threading.Lock()
_client = None


class AIError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status: int = 503,
        retryable: bool = False,
    ):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.retryable = retryable

    def to_dict(self) -> dict:
        return {
            "success": False,
            "error": {
                "code": self.code,
                "message": self.message,
                "retryable": self.retryable,
            },
        }


@dataclass(frozen=True)
class GenerationResult:
    scene: GameScene
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    duration_ms: int
    attempts: int

    def public_data(self) -> dict:
        return self.scene.public_data()


def get_model_name() -> str:
    model = (config.GEMINI_MODEL or "").strip()

    if not model:
        raise AIError(
            "AI_MODEL_NOT_CONFIGURED",
            "Модель искусственного интеллекта ещё не настроена.",
            503,
        )

    return model


def get_client():
    global _client

    with _client_lock:
        if _client is None:
            _client = genai.Client(
                api_key=config.GEMINI_API_KEY,
                http_options=types.HttpOptions(
                    timeout=config.AI_TIMEOUT_SECONDS * 1000,
                    retry_options=types.HttpRetryOptions(
                        attempts=1,
                    ),
                ),
            )

        return _client


def close_client():
    global _client

    with _client_lock:
        if _client is not None:
            _client.close()
            _client = None


def get_ai_status() -> dict:
    return {
        "provider": PROVIDER,
        "enabled": config.AI_ENABLED,
        "model_configured": bool(
            (config.GEMINI_MODEL or "").strip()
        ),
        "timeout_seconds": config.AI_TIMEOUT_SECONDS,
        "max_attempts": min(config.AI_MAX_RETRIES + 1, 3),
        "max_concurrent": config.AI_MAX_CONCURRENT_REQUESTS,
        "max_queue": config.AI_MAX_QUEUE_SIZE,
    }


def translate_api_error(code: int) -> AIError:
    if code == 400:
        return AIError(
            "AI_BAD_REQUEST",
            "Сервис ИИ отклонил параметры запроса.",
            502,
        )

    if code in (401, 403):
        return AIError(
            "AI_ACCESS_DENIED",
            "Сервис ИИ сейчас недоступен. Обратитесь к администратору.",
            503,
        )

    if code == 404:
        return AIError(
            "AI_MODEL_UNAVAILABLE",
            "Выбранная модель ИИ недоступна.",
            503,
        )

    if code == 429:
        return AIError(
            "AI_LIMIT_REACHED",
            "Достигнут лимит генерации. Повторите попытку позже.",
            429,
        )

    if code in (408, 500, 502, 503, 504):
        return AIError(
            "AI_TEMPORARY_ERROR",
            "Сервис ИИ временно перегружен.",
            503,
            True,
        )

    return AIError(
        "AI_PROVIDER_ERROR",
        "Не удалось получить ответ от сервиса ИИ.",
        502,
    )


def extract_scene(response) -> GameScene:
    candidates = getattr(response, "candidates", None)

    if not candidates:
        raise AIError(
            "AI_NO_RESPONSE",
            "Не удалось сформировать сцену. Измените действие.",
            422,
        )

    candidate = candidates[0]
    reason = getattr(candidate, "finish_reason", None)
    reason = getattr(reason, "value", reason)

    if reason == "MAX_TOKENS":
        raise AIError(
            "AI_TRUNCATED",
            "Ответ оказался слишком длинным и был прерван.",
            502,
        )

    if reason in {
        "SAFETY",
        "BLOCKLIST",
        "PROHIBITED_CONTENT",
        "RECITATION",
        "SPII",
    }:
        raise AIError(
            "AI_CONTENT_BLOCKED",
            "Сервис ИИ не смог обработать это действие. "
            "Попробуйте изменить формулировку.",
            422,
        )

    if reason not in (None, "STOP"):
        raise AIError(
            "AI_INTERRUPTED",
            "Генерация сцены была прервана.",
            502,
        )

    try:
        text = response.text
    except (ValueError, AttributeError):
        text = None

    if not text:
        raise AIError(
            "AI_EMPTY_RESPONSE",
            "ИИ вернул пустой ответ.",
            502,
        )

    try:
        return parse_scene(text)
    except SceneError as exc:
        raise AIError(
            "AI_INVALID_SCENE",
            "ИИ вернул некорректную сцену. История не изменена.",
            502,
        ) from exc


def request_generation(
    model: str,
    system_prompt: str,
    game_prompt: str,
):
    options = {}

    # Gemini 3 по умолчанию долго рассуждает перед ответом.
    if model.startswith("gemini-3"):
        options["thinking_config"] = types.ThinkingConfig(
            thinking_level="low",
        )

    try:
        return get_client().models.generate_content(
            model=model,
            contents=game_prompt,
            config=types.GenerateContentConfig(
                system_instruction=(
                    system_prompt + "\n\n" + WORLD_INSTRUCTIONS
                ),
                temperature=config.AI_TEMPERATURE,
                max_output_tokens=config.AI_MAX_OUTPUT_TOKENS,
                response_mime_type="application/json",
                response_schema=get_scene_schema(),
                candidate_count=1,
                **options,
            ),
        )
    except errors.APIError as exc:
        error = translate_api_error(int(exc.code or 0))
        logger.warning(
            "Gemini API error: %s model=%s http=%s detail=%s",
            error.code,
            model,
            exc.code,
            str(getattr(exc, "message", ""))[:500],
        )
        raise error from None
    except (httpx.TimeoutException, TimeoutError):
        raise AIError(
            "AI_TIMEOUT",
            "Сервис ИИ не успел ответить.",
            504,
            True,
        ) from None
    except (httpx.TransportError, ConnectionError):
        raise AIError(
            "AI_CONNECTION_ERROR",
            "Не удалось соединиться с сервисом ИИ.",
            503,
            True,
        ) from None


def extract_usage(response) -> tuple[int, int]:
    usage = getattr(response, "usage_metadata", None)

    if usage is None:
        return 0, 0

    input_tokens = int(
        getattr(usage, "prompt_token_count", 0) or 0
    )

    output_tokens = int(
        getattr(usage, "candidates_token_count", 0) or 0
    )

    return max(0, input_tokens), max(0, output_tokens)


def generate_backup(system_prompt, game_prompt, started):
    """Последняя попытка через запасные ИИ. None, если не получилось."""

    for name, backup in (("groq", groq), ("openrouter", openrouter)):
        if not backup.configured():
            continue

        result = backup.request_scene(
            system_prompt + "\n\n" + WORLD_INSTRUCTIONS,
            game_prompt,
            get_scene_schema(),
        )

        if result is None:
            continue

        text, input_tokens, output_tokens = result

        try:
            scene = parse_scene(text)
        except SceneError:
            logger.warning("Backup provider %s: invalid scene", name)
            continue

        return GenerationResult(
            scene=scene,
            provider=name,
            model=backup.model_name()[:100],
            input_tokens=max(0, input_tokens),
            output_tokens=max(0, output_tokens),
            duration_ms=int((time.monotonic() - started) * 1000),
            attempts=1,
        )

    return None


def generate_scene(
    action: str,
    context: dict,
    mode: str = "continue",
    genre: str = "custom",
    difficulty: str = "normal",
    response_length: str = "medium",
    style: str = "balanced",
    perspective: str = "second",
    previous_scene: str = "",
) -> GenerationResult:
    if not config.AI_ENABLED:
        raise AIError(
            "AI_DISABLED",
            "Генерация временно отключена администратором.",
        )

    if not isinstance(action, str) or not action.strip():
        raise AIError(
            "EMPTY_ACTION",
            "Введите действие персонажа.",
            400,
        )

    if len(action) > config.MAX_ADMIN_ACTION_LENGTH:
        raise AIError(
            "ACTION_TOO_LONG",
            "Действие превышает допустимую длину.",
            400,
        )

    model = get_model_name()

    system_prompt = build_system_prompt(
        genre=genre,
        difficulty=difficulty,
        response_length=response_length,
        style=style,
        perspective=perspective,
    )

    game_prompt = build_game_prompt(
        action=action,
        context=context,
        mode=mode,
        previous_scene=previous_scene,
    )

    if len(game_prompt) > config.AI_MAX_CONTEXT_CHARACTERS:
        raise AIError(
            "AI_CONTEXT_TOO_LARGE",
            "Игровой контекст превышает допустимый размер.",
            422,
        )

    if not _capacity.acquire(blocking=False):
        raise AIError(
            "AI_QUEUE_FULL",
            "Очередь генерации заполнена. Попробуйте немного позже.",
            503,
        )

    acquired = False
    started = time.monotonic()

    try:
        acquired = _active.acquire(
            timeout=min(config.AI_TIMEOUT_SECONDS, 15)
        )

        if not acquired:
            raise AIError(
                "AI_QUEUE_TIMEOUT",
                "Все места генерации заняты. Попробуйте позже.",
                503,
            )

        max_attempts = min(config.AI_MAX_RETRIES + 1, 3)

        models = [model]

        if model.startswith("gemini-"):
            models += [name for name in FALLBACK_MODELS if name != model]

        for current in models:
            for attempt in range(1, max_attempts + 1):
                try:
                    response = request_generation(
                        model=current,
                        system_prompt=system_prompt,
                        game_prompt=game_prompt,
                    )

                    scene = extract_scene(response)
                    input_tokens, output_tokens = extract_usage(response)

                    return GenerationResult(
                        scene=scene,
                        provider=PROVIDER,
                        model=current,
                        input_tokens=input_tokens,
                        output_tokens=output_tokens,
                        duration_ms=int(
                            (time.monotonic() - started) * 1000
                        ),
                        attempts=attempt,
                    )

                except AIError as exc:
                    if exc.retryable and attempt < max_attempts:
                        delay = min(
                            config.AI_RETRY_DELAY_SECONDS
                            * (2 ** (attempt - 1)),
                            15,
                        )

                        logger.warning(
                            "Retrying AI generation: attempt=%s code=%s",
                            attempt + 1,
                            exc.code,
                        )

                        time.sleep(delay)
                        continue

                    if exc.code not in SWITCH_MODEL_CODES:
                        raise

                    if current == models[-1]:
                        if groq.configured() or openrouter.configured():
                            backup_result = generate_backup(
                                system_prompt, game_prompt, started
                            )

                            if backup_result is not None:
                                return backup_result

                        raise

                    logger.warning(
                        "Switching AI model: %s failed with %s",
                        current,
                        exc.code,
                    )
                    break

        raise AIError(
            "AI_GENERATION_FAILED",
            "Не удалось создать продолжение истории.",
        )

    except AIError:
        raise
    except Exception as exc:
        logger.error(
            "Unexpected AI error type: %s",
            type(exc).__name__,
        )
        raise AIError(
            "AI_INTERNAL_ERROR",
            "Произошла ошибка генерации. История не изменена.",
            502,
        ) from None
    finally:
        if acquired:
            _active.release()

        _capacity.release()
