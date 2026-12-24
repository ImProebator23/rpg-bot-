"""Резервный ИИ-шлюз OpenRouter (бесплатные модели)."""

import json
import logging
import os

import httpx

import config

logger = logging.getLogger(__name__)

URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODEL = "openrouter/free"


def api_key():
    return os.getenv("OPENROUTER_API_KEY", "").strip()


def model_name():
    return os.getenv("OPENROUTER_MODEL", "").strip() or DEFAULT_MODEL


def configured():
    return bool(api_key())


def strip_fence(text):
    """Некоторые модели оборачивают JSON в ```json ... ```."""

    text = text.strip()
    start = text.find("{")
    end = text.rfind("}")

    return text[start:end + 1] if 0 <= start < end else text


def request_scene(system_prompt, game_prompt, schema):
    """Возвращает (текст JSON, входные токены, выходные) или None."""

    instructions = (
        system_prompt
        + "\n\nОтветь только одним объектом JSON по этой схеме:\n"
        + json.dumps(schema, ensure_ascii=False)
    )

    try:
        response = httpx.post(
            URL,
            headers={"Authorization": f"Bearer {api_key()}"},
            json={
                "model": model_name(),
                "messages": [
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": game_prompt},
                ],
                "temperature": config.AI_TEMPERATURE,
                "max_tokens": config.AI_MAX_OUTPUT_TOKENS,
                "response_format": {"type": "json_object"},
            },
            timeout=config.AI_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        data = response.json()
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}

        return (
            strip_fence(text),
            int(usage.get("prompt_tokens") or 0),
            int(usage.get("completion_tokens") or 0),
        )
    except (httpx.HTTPError, ValueError, KeyError, IndexError,
            TypeError, AttributeError) as error:
        logger.warning("OpenRouter error: %s", type(error).__name__)

        return None
