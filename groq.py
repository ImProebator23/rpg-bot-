"""Второй бесплатный ИИ: Groq. Включается переменной GROQ_API_KEY."""

import json
import logging
import os

import httpx

import config
from openrouter import strip_fence

logger = logging.getLogger(__name__)

URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "openai/gpt-oss-120b"
# Бесплатный тариф ограничен примерно 8000 токенов в минуту.
TOKENS_PER_MINUTE = 8000
ANSWER_TOKENS = 3000
CHARS_PER_TOKEN = 2.4


def api_key():
    return os.getenv("GROQ_API_KEY", "").strip()


def model_name():
    return os.getenv("GROQ_MODEL", "").strip() or DEFAULT_MODEL


def configured():
    return bool(api_key())


def shorten(text, limit):
    """Оставляет начало (сеттинг) и конец (последние события и действие)."""

    if len(text) <= limit:
        return text

    head = limit // 3

    return f"{text[:head]}\n…\n{text[-(limit - head - 3):]}"


def request_scene(system_prompt, game_prompt, schema):
    """Возвращает (текст JSON, входные токены, выходные) или None."""

    instructions = (
        system_prompt
        + "\n\nОтветь только одним объектом JSON по этой схеме:\n"
        + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
    )
    room = int(
        (TOKENS_PER_MINUTE - ANSWER_TOKENS) * CHARS_PER_TOKEN
    ) - len(instructions)

    if room < 1500:
        logger.warning("Groq: инструкции не помещаются в бесплатный лимит")

        return None

    try:
        response = httpx.post(
            URL,
            headers={"Authorization": f"Bearer {api_key()}"},
            json={
                "model": model_name(),
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": shorten(game_prompt, room)},
                ],
                "temperature": config.AI_TEMPERATURE,
                "max_completion_tokens": ANSWER_TOKENS,
                "reasoning_effort": "low",
                "response_format": {"type": "json_object"},
            },
            timeout=config.AI_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage") or {}

        return (
            strip_fence(data["choices"][0]["message"]["content"]),
            int(usage.get("prompt_tokens") or 0),
            int(usage.get("completion_tokens") or 0),
        )
    except (httpx.HTTPError, ValueError, KeyError, IndexError,
            TypeError, AttributeError) as error:
        logger.warning("Groq error: %s", type(error).__name__)

        return None
