import json
import re
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

MAX_SCENE_JSON_LENGTH = 60000
MAX_PARAGRAPH_LENGTH = 3000
MAX_CHOICE_LENGTH = 300
MAX_FACT_LENGTH = 500

MARKDOWN_PATTERN = re.compile(
    r"```|`|\*\*|__|~~|!\[|"
    r"\[[^\]]+\]\([^)]+\)|"
    r"^\s{0,3}(?:#{1,6}\s|>\s|[-*+]\s)",
    re.MULTILINE,
)

CONTROL_PATTERN = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]"
)

CHOICE_PREFIX_PATTERN = re.compile(
    r"^\s*(?:(?:[1-4]|[А-Га-г]|[A-Da-d])[.)]\s*){1,2}"
)

TECHNICAL_ERROR_PATTERN = re.compile(
    r"^\s*(?:"
    r"\{\s*\"error\"\s*:|"
    r"error\s*[:{]|"
    r"invalid model or alias|"
    r"free limit reached|"
    r"resource_exhausted|"
    r"quota exceeded|"
    r"internal server error|"
    r"service unavailable|"
    r"bad_request|"
    r"traceback \(most recent call last\)"
    r")",
    re.IGNORECASE,
)


class SceneError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message

    def to_dict(self) -> dict:
        return {
            "success": False,
            "error": {
                "code": self.code,
                "message": self.message,
            },
        }


def clean_text(
    value: str,
    max_length: int,
    allow_empty: bool = False,
) -> str:
    if not isinstance(value, str):
        raise ValueError("Ожидалась строка.")

    if CONTROL_PATTERN.search(value):
        raise ValueError("Обнаружены недопустимые символы.")

    text = value.strip()

    if not text and not allow_empty:
        raise ValueError("Пустая строка недопустима.")

    if len(text) > max_length:
        raise ValueError("Превышена допустимая длина текста.")

    if MARKDOWN_PATTERN.search(text):
        raise ValueError("Markdown запрещён.")

    if TECHNICAL_ERROR_PATTERN.search(text):
        raise ValueError("Обнаружена техническая ошибка.")

    return text


def normalize_text(text: str) -> str:
    return " ".join(text.casefold().split()).rstrip(".!?…")


def require_unique(values: list[str]) -> list[str]:
    normalized = [normalize_text(value) for value in values]

    if len(normalized) != len(set(normalized)):
        raise ValueError("Обнаружены повторяющиеся элементы.")

    return values


def format_duration(minutes: int) -> str:
    if isinstance(minutes, bool) or not isinstance(minutes, int):
        raise ValueError("Время должно быть целым числом.")

    if minutes < 0:
        raise ValueError("Время не может быть отрицательным.")

    if minutes == 0:
        return "Менее минуты"

    days, remainder = divmod(minutes, 1440)
    hours, remaining_minutes = divmod(remainder, 60)

    parts = []

    if days:
        parts.append(f"{days} дн.")

    if hours:
        parts.append(f"{hours} ч.")

    if remaining_minutes:
        parts.append(f"{remaining_minutes} мин.")

    return " ".join(parts)


class GameScene(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    paragraphs: list[str] = Field(
        min_length=3,
        max_length=5,
        description="От трёх до пяти абзацев повествования.",
    )

    choices: list[str] = Field(
        min_length=4,
        max_length=4,
        description="Четыре различных действия без нумерации.",
    )

    location: str = Field(
        min_length=1,
        max_length=250,
        description="Текущее местоположение игрока.",
    )

    game_time: str = Field(
        min_length=1,
        max_length=120,
        description="Игровые дата и время.",
    )

    elapsed_minutes: int = Field(
        ge=0,
        le=52560000,
        description="Прошедшее игровое время в минутах.",
    )

    next_event: str = Field(
        max_length=250,
        description="Название события или пустая строка.",
    )

    minutes_to_event: int = Field(
        ge=-1,
        le=52560000,
        description="Минуты до события или -1.",
    )

    important_facts: list[str] = Field(
        max_length=10,
        description="Новые факты для долговременной памяти.",
    )

    scene_summary: str = Field(
        min_length=10,
        max_length=1200,
        description="Краткое описание событий сцены.",
    )

    @field_validator("paragraphs")
    @classmethod
    def validate_paragraphs(cls, values: list[str]) -> list[str]:
        paragraphs = []

        for value in values:
            text = clean_text(value, MAX_PARAGRAPH_LENGTH)

            if len(text) < 30:
                raise ValueError("Абзац слишком короткий.")

            # Переносы строк разрешены: в режиме сводки раздел
            # состоит из нескольких строк.
            text = text.replace("\r\n", "\n").replace("\r", "\n")

            paragraphs.append(text)

        return require_unique(paragraphs)

    @field_validator("choices")
    @classmethod
    def validate_choices(cls, values: list[str]) -> list[str]:
        choices = []

        for value in values:
            text = clean_text(value, MAX_CHOICE_LENGTH)

            if "\n" in text or "\r" in text:
                raise ValueError("Вариант должен занимать одну строку.")

            text = CHOICE_PREFIX_PATTERN.sub("", text).strip()

            if len(text) < 2:
                raise ValueError("Вариант действия слишком короткий.")

            choices.append(text)

        return require_unique(choices)

    @field_validator("location")
    @classmethod
    def validate_location(cls, value: str) -> str:
        return clean_text(value, 250)

    @field_validator("game_time")
    @classmethod
    def validate_game_time(cls, value: str) -> str:
        return clean_text(value, 120)

    @field_validator("next_event")
    @classmethod
    def validate_next_event(cls, value: str) -> str:
        return clean_text(value, 250, allow_empty=True)

    @field_validator("scene_summary")
    @classmethod
    def validate_summary(cls, value: str) -> str:
        return clean_text(value, 1200)

    @field_validator("important_facts")
    @classmethod
    def validate_facts(cls, values: list[str]) -> list[str]:
        facts = [
            clean_text(value, MAX_FACT_LENGTH)
            for value in values
        ]
        return require_unique(facts)

    @model_validator(mode="after")
    def validate_event(self):
        if self.next_event and self.minutes_to_event < 0:
            raise ValueError("Не указано время до события.")

        if not self.next_event and self.minutes_to_event != -1:
            raise ValueError("Отсутствует название события.")

        return self

    @property
    def narrative(self) -> str:
        return "\n\n".join(self.paragraphs)

    @property
    def elapsed_text(self) -> str:
        return format_duration(self.elapsed_minutes)

    @property
    def countdown_text(self) -> str | None:
        if self.minutes_to_event < 0:
            return None

        if self.minutes_to_event == 0:
            return "Событие наступило"

        return format_duration(self.minutes_to_event)

    def public_data(self) -> dict[str, Any]:
        return {
            "content": self.narrative,
            "paragraphs": self.paragraphs,
            "choices": self.choices,
            "location": self.location,
            "game_time": self.game_time,
            "elapsed_minutes": self.elapsed_minutes,
            "elapsed_text": self.elapsed_text,
            "next_event": self.next_event or None,
            "minutes_to_event": (
                self.minutes_to_event
                if self.minutes_to_event >= 0
                else None
            ),
            "countdown_text": self.countdown_text,
        }

    def storage_data(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


def reject_duplicate_keys(pairs: list[tuple]) -> dict:
    result = {}

    for key, value in pairs:
        if key in result:
            raise ValueError("Повторяющийся ключ JSON.")
        result[key] = value

    return result


def reject_constant(value: str):
    raise ValueError(f"Недопустимое значение JSON: {value}")


def parse_scene(raw: str | dict) -> GameScene:
    if isinstance(raw, str):
        if not raw.strip():
            raise SceneError(
                "EMPTY_RESPONSE",
                "ИИ вернул пустой ответ.",
            )

        if len(raw) > MAX_SCENE_JSON_LENGTH:
            raise SceneError(
                "RESPONSE_TOO_LARGE",
                "Ответ ИИ превышает допустимый размер.",
            )

        try:
            data = json.loads(
                raw,
                object_pairs_hook=reject_duplicate_keys,
                parse_constant=reject_constant,
            )
        except (ValueError, RecursionError) as exc:
            raise SceneError(
                "INVALID_JSON",
                "ИИ вернул некорректный формат ответа.",
            ) from exc

    elif isinstance(raw, dict):
        data = raw

    else:
        raise SceneError(
            "INVALID_RESPONSE_TYPE",
            "Неизвестный формат ответа ИИ.",
        )

    if not isinstance(data, dict):
        raise SceneError(
            "INVALID_SCENE",
            "Ответ должен содержать игровую сцену.",
        )

    if "error" in data:
        raise SceneError(
            "PROVIDER_ERROR",
            "Сервис генерации вернул ошибку.",
        )

    try:
        return GameScene.model_validate(data)
    except ValidationError as exc:
        raise SceneError(
            "INVALID_SCENE",
            "Ответ ИИ не соответствует структуре игровой сцены.",
        ) from exc


def get_scene_schema() -> dict:
    string = {"type": "string"}

    properties = {
        "paragraphs": {
            "type": "array",
            "items": string.copy(),
            "minItems": 3,
            "maxItems": 5,
        },
        "choices": {
            "type": "array",
            "items": string.copy(),
            "minItems": 4,
            "maxItems": 4,
        },
        "location": {"type": "string"},
        "game_time": {"type": "string"},
        "elapsed_minutes": {"type": "integer"},
        "next_event": {"type": "string"},
        "minutes_to_event": {"type": "integer"},
        "important_facts": {
            "type": "array",
            "items": string.copy(),
            "maxItems": 10,
        },
        "scene_summary": {"type": "string"},
    }

    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
    }
