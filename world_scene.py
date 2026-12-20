import json

from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from scene import (
    GameScene,
    SceneError,
    clean_text,
    get_scene_schema,
    parse_scene,
    reject_constant,
    reject_duplicate_keys,
)


MAX_WORLD_CHANGES = 8
MAX_DELAY_MINUTES = 5_256_000
MAX_WORLD_RESPONSE_LENGTH = 60_000


WORLD_CHANGE_TYPES = (
    "add_npc",
    "add_item",
    "change_trust",
    "add_quest",
    "quest_progress",
    "complete_quest",
    "fail_quest",
    "schedule_event",
)


QUEST_CHANGE_TYPES = frozenset({
    "add_quest",
    "quest_progress",
    "complete_quest",
    "fail_quest",
})


WORLD_INSTRUCTIONS = """
СИСТЕМА ИЗМЕНЕНИЯ ИГРОВОГО МИРА

Верни обязательное поле world_changes.

Это массив структурированных изменений игрового мира.
Если изменений нет, верни пустой массив [].

Максимум 8 изменений на одну сцену.

Каждая операция содержит четыре поля:

type — тип операции.
name — точное название объекта.
description — содержательное описание или причина.
amount — целое число, зависящее от операции.

РАЗРЕШЕННЫЕ ОПЕРАЦИИ

1. add_npc

Создание нового значимого персонажа.
amount всегда равен 1.
Имя не длиннее 80 символов.
Не создавай самого игрока.
Не создавай повторно известных персонажей.
Не добавляй каждого случайного прохожего.

Персонажи должны иметь собственные мотивы,
интересы, характер и отношение к происходящему.

Учитывай ранее установленные особенности персонажей.

2. add_item

Получение нового предмета игроком.
amount от 1 до 20.

Добавляй только действительно полученные предметы.
Не добавляй предмет, который игрок просто увидел.
Не добавляй повторно уже имеющийся предмет.

Учитывай назначение предмета, его происхождение
и соответствие эпохе игрового мира.

3. change_trust

Изменение доверия существующего персонажа.
amount от -10 до 10, кроме нуля.

Используй точное имя персонажа.
Изменение должно иметь сюжетное обоснование.
Небольшие события обычно меняют доверие на 1–3.

Не меняй доверие без причины.
Не заставляй персонажа моментально менять отношение
к игроку после незначительного события.

4. add_quest

Создание нового активного задания.

name — краткое название цели.
description — суть задания и условия выполнения.
amount — количество игровых минут до крайнего срока
после окончания текущей сцены.

Если срока нет, amount равен 0.

Не создавай задание повторно.
Не превращай каждое бытовое действие в задание.
Не навязывай игроку необязательные цели.

Учитывай жанр, эпоху, обстановку и характер истории.

5. quest_progress

Изменение прогресса существующего активного задания.

amount — новый абсолютный процент выполнения от 1 до 99.
Это не прибавка к предыдущему значению.

Не уменьшай уже достигнутый прогресс.
Используй точное название существующего задания.

Изменение прогресса должно соответствовать
реальному продвижению игрока к цели.

6. complete_quest

Успешное завершение существующего задания.
amount всегда равен 100.

Используй только при фактическом выполнении цели.
Не завершай вместо игрока ещё не выполненные действия.

Учитывай сюжетные последствия успешного выполнения.

7. fail_quest

Провал существующего задания.
amount всегда равен 0.

Укажи конкретную сюжетную причину.
Не объявляй провал без обоснования.

Учитывай последствия провала для дальнейшей истории.

8. schedule_event

Планирование конкретного будущего события.

amount — положительное количество игровых минут
после окончания текущей сцены.

Примеры:

15 — через пятнадцать минут.
60 — через час.
1440 — через сутки.
10080 — через неделю.

В description укажи содержание будущего события.

Не дублируй уже запланированные события.
Не создавай событие, которое уже произошло.

ОБЩИЕ ПРАВИЛА

Не более одной операции с одним заданием за сцену.
Не повторяй одинаковые операции с одним объектом.

Не выдумывай идентификаторы базы данных.

Все названия и описания должны быть на языке истории.

Не добавляй технические сообщения в художественный текст.
Не выводи названия операций в повествовании.

Описание изменений должно соответствовать происходящему.

Учитывай существующие задания, события, предметы и NPC.

Не создавай игровые механики, неуместные для жанра.
Не превращай каждую историю в набор заданий.

В обычной жизни допустимы встречи, учёба, работа,
семейные события, отношения, путешествия и личные цели.

В исторических историях учитывай эпоху, технологии,
общественные нормы и доступные персонажам сведения.

В фантастике и фэнтези учитывай установленные
правила вымышленного мира.

Время должно течь логично и последовательно.

Максимальный срок новой операции — 5256000 минут.

Для спокойной сцены без значимых изменений
используй world_changes: [].
""".strip()


def normalize_name(value):
    return " ".join(value.strip().casefold().split())


class WorldChange(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    type: Literal[
        "add_npc",
        "add_item",
        "change_trust",
        "add_quest",
        "quest_progress",
        "complete_quest",
        "fail_quest",
        "schedule_event",
    ]

    name: str = Field(
        min_length=1,
        max_length=150,
    )

    description: str = Field(
        min_length=1,
        max_length=500,
    )

    amount: int = Field(
        ge=-10,
        le=MAX_DELAY_MINUTES,
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        value = clean_text(value, 150)

        if "\n" in value or "\r" in value:
            raise ValueError(
                "Название должно занимать одну строку."
            )

        return value

    @field_validator("description")
    @classmethod
    def validate_description(cls, value):
        return clean_text(value, 500)

    @model_validator(mode="after")
    def check_operation(self):
        if self.type == "add_npc":
            if self.amount != 1:
                raise ValueError(
                    "Для персонажа amount должен быть равен 1."
                )

            if len(self.name) > 80:
                raise ValueError(
                    "Слишком длинное имя персонажа."
                )

        elif self.type == "add_item":
            if not 1 <= self.amount <= 20:
                raise ValueError(
                    "Количество предметов должно быть от 1 до 20."
                )

        elif self.type == "change_trust":
            if self.amount == 0 or not -10 <= self.amount <= 10:
                raise ValueError(
                    "Неверное изменение доверия."
                )

            if len(self.name) > 80:
                raise ValueError(
                    "Слишком длинное имя персонажа."
                )

        elif self.type == "add_quest":
            if not 0 <= self.amount <= MAX_DELAY_MINUTES:
                raise ValueError(
                    "Неверный срок выполнения задания."
                )

        elif self.type == "quest_progress":
            if not 1 <= self.amount <= 99:
                raise ValueError(
                    "Прогресс задания должен быть от 1 до 99."
                )

        elif self.type == "complete_quest":
            if self.amount != 100:
                raise ValueError(
                    "Завершённое задание должно иметь прогресс 100."
                )

        elif self.type == "fail_quest":
            if self.amount != 0:
                raise ValueError(
                    "Для провала задания amount должен быть равен 0."
                )

        elif self.type == "schedule_event":
            if not 1 <= self.amount <= MAX_DELAY_MINUTES:
                raise ValueError(
                    "Событие должно быть запланировано на будущее."
                )

        return self


class WorldScene(GameScene):
    world_changes: list[WorldChange] = Field(
        default_factory=list,
        max_length=MAX_WORLD_CHANGES,
    )

    @field_validator("world_changes")
    @classmethod
    def validate_world_changes(cls, changes):
        seen = set()

        for change in changes:
            operation = change.type

            if operation in QUEST_CHANGE_TYPES:
                operation = "quest"

            key = (
                operation,
                normalize_name(change.name),
            )

            if key in seen:
                raise ValueError(
                    "Повторяющееся изменение игрового мира."
                )

            seen.add(key)

        return changes


def get_world_schema():
    schema = get_scene_schema()

    schema["properties"]["world_changes"] = {
        "type": "array",
        "maxItems": MAX_WORLD_CHANGES,
        "items": {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "enum": list(WORLD_CHANGE_TYPES),
                },
                "name": {
                    "type": "string",
                },
                "description": {
                    "type": "string",
                },
                "amount": {
                    "type": "integer",
                },
            },
            "required": [
                "type",
                "name",
                "description",
                "amount",
            ],
        },
    }

    if "world_changes" not in schema["required"]:
        schema["required"].append("world_changes")

    return schema


def invalid_world_response(message):
    return SceneError(
        "INVALID_WORLD_CHANGES",
        message,
    )


def serialize_world_data(data):
    try:
        result = json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )

    except (
        ValueError,
        TypeError,
        OverflowError,
        RecursionError,
    ):
        raise invalid_world_response(
            "Некорректная структура игрового мира."
        ) from None

    if len(result) > MAX_WORLD_RESPONSE_LENGTH:
        raise invalid_world_response(
            "Ответ игрового мира слишком большой."
        )

    return result


def load_world_data(raw):
    if isinstance(raw, dict):
        raw = serialize_world_data(raw)

    elif not isinstance(raw, str):
        raise invalid_world_response(
            "Ответ игрового мира должен быть JSON-строкой "
            "или словарём."
        )

    if len(raw) > MAX_WORLD_RESPONSE_LENGTH:
        raise invalid_world_response(
            "Ответ игрового мира слишком большой."
        )

    if not raw.strip():
        raise invalid_world_response(
            "Получен пустой ответ игрового мира."
        )

    try:
        data = json.loads(
            raw,
            object_pairs_hook=reject_duplicate_keys,
            parse_constant=reject_constant,
        )

    except SceneError:
        raise

    except (
        ValueError,
        TypeError,
        RecursionError,
    ):
        raise invalid_world_response(
            "ИИ вернул некорректный JSON игрового мира."
        ) from None

    if not isinstance(data, dict):
        raise invalid_world_response(
            "Ответ игрового мира должен быть объектом JSON."
        )

    return data


def parse_world_scene(raw):
    data = load_world_data(raw)

    changes = data.pop("world_changes", [])

    if not isinstance(changes, list):
        raise invalid_world_response(
            "Изменения игрового мира должны быть массивом."
        )

    if len(changes) > MAX_WORLD_CHANGES:
        raise invalid_world_response(
            "Слишком много изменений игрового мира."
        )

    base_raw = serialize_world_data(data)

    base_scene = parse_scene(base_raw)

    try:
        result = WorldScene.model_validate({
            **base_scene.model_dump(),
            "world_changes": changes,
        })

    except SceneError:
        raise

    except (
        ValidationError,
        ValueError,
        TypeError,
    ):
        raise invalid_world_response(
            "ИИ вернул некорректные изменения игрового мира."
        ) from None

    return result
