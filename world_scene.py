import json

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


WORLD_SCHEMA_VERSION = 2

MAX_WORLD_CHANGES = 8
MAX_DELAY_MINUTES = 5_256_000
MAX_WORLD_RESPONSE_LENGTH = 60_000
MAX_ITEM_QUANTITY_CHANGE = 1_000_000


WORLD_CHANGE_TYPES = (
    "add_npc",
    "add_item",
    "change_trust",
    "change_respect",
    "change_sympathy",
    "change_affection",
    "change_hostility",
    "change_jealousy",
    "gain_item",
    "consume_item",
    "lose_item",
    "damage_item",
    "repair_item",
    "equip_item",
    "unequip_item",
    "add_quest",
    "quest_progress",
    "complete_quest",
    "fail_quest",
    "schedule_event",
)


RELATIONSHIP_TYPES = frozenset({
    "change_trust",
    "change_respect",
    "change_sympathy",
    "change_affection",
    "change_hostility",
    "change_jealousy",
})


QUANTITY_TYPES = frozenset({
    "gain_item",
    "consume_item",
    "lose_item",
})


DURABILITY_TYPES = frozenset({
    "damage_item",
    "repair_item",
})


EQUIPMENT_TYPES = frozenset({
    "equip_item",
    "unequip_item",
})


QUEST_CHANGE_TYPES = frozenset({
    "add_quest",
    "quest_progress",
    "complete_quest",
    "fail_quest",
})


WORLD_INSTRUCTIONS = """
СИСТЕМА УПРАВЛЕНИЯ ИГРОВЫМ МИРОМ

Верни обязательное поле world_changes.

Это массив фактических изменений игрового мира.
Если изменений нет, верни пустой массив [].

Максимум 8 операций за одну сцену.
Не нужно заполнять все восемь операций.

Каждая операция содержит:

type — тип операции.
name — точное название предмета, задания или имя NPC.
description — краткое описание изменения или его причина.
amount — целое число согласно правилам операции.

ОБЩИЕ ПРИНЦИПЫ

Изменения должны соответствовать художественному тексту.

Не создавай изменения ради заполнения массива.

Учитывай текущее состояние персонажей, инвентаря,
отношений, событий, заданий и игрового времени.

Не выдумывай идентификаторы базы данных.

Используй точные имена существующих персонажей
и названия предметов из контекста.

Не выводи технические названия операций,
JSON, числовые показатели отношений или служебные
сообщения в художественном повествовании.

Не принимай значимые решения за игрока.

ПЕРСОНАЖИ

1. add_npc

Создай нового значимого персонажа.

amount всегда равен 1.
Имя не длиннее 80 символов.

Не создавай игрока повторно.
Не дублируй существующего персонажа.
Не добавляй каждого случайного прохожего.

Если этот персонаж появляется впервые,
сначала добавь add_npc, затем изменения его отношений.

У каждого персонажа должны быть собственные мотивы,
личные границы, интересы, знания и характер.

Персонаж не обязан соглашаться с игроком.
Он может отказаться, ошибаться, сомневаться,
скрывать информацию или менять свои намерения.

ОТНОШЕНИЯ МЕЖДУ ПЕРСОНАЖАМИ

Для всех операций отношений amount от -10 до 10,
кроме нуля.

Положительное значение увеличивает показатель.
Отрицательное значение уменьшает показатель.

Обычные изменения составляют 1–3 пункта.
Значимые события могут изменять показатель на 4–7.
Крайне важные события могут изменять его на 8–10.

Не изменяй все показатели одновременно без причины.

2. change_trust

Доверие персонажа к игроку.
Зависит от честности, обещаний и поступков.

3. change_respect

Уважение персонажа к игроку.
Зависит от поступков, компетентности и принципов.

4. change_sympathy

Симпатия персонажа к игроку.
Отражает эмоциональное расположение.

5. change_affection

Привязанность персонажа к игроку.
Формируется постепенно через совместный опыт,
заботу и эмоционально значимые события.

Привязанность не обязательно романтическая.

6. change_hostility

Враждебность персонажа к игроку.

Положительное значение усиливает враждебность.
Отрицательное значение уменьшает враждебность.

7. change_jealousy

Ревность персонажа.

Изменяй только при наличии соответствующей
сюжетной причины и установленных отношений.

Не считай ревность обязательным проявлением любви.

Показатели независимы.

Персонаж может уважать игрока, но не доверять ему.
Может испытывать симпатию и одновременно обиду.

Не создавай мгновенную любовь или безусловное
подчинение после одного незначительного поступка.

Романтическое развитие должно быть постепенным,
добровольным и соответствовать обстоятельствам.

ИНВЕНТАРЬ

8. add_item

Получение нового предмета, которого ещё нет.

amount от 1 до 20.

Не добавляй предмет, который игрок только увидел.
Добавляй предмет только после фактического получения.

9. gain_item

Увеличение количества уже существующего предмета.

amount — положительное количество полученных единиц.
Это прибавка, а не новое общее количество.

10. consume_item

Расходование существующего предмета.

amount — положительное количество израсходованных единиц.

Примеры:
выпить одну бутылку воды;
использовать одну аптечку;
потратить 150 рублей.

Не расходуй больше, чем имеется.

11. lose_item

Потеря предмета или прекращение владения им.

amount — положительное количество потерянных единиц.

Используй только при фактической потере предмета,
его уничтожении или передаче другому человеку.

Передача означает списание из инвентаря игрока.
Не утверждай, что создан отдельный инвентарь NPC.

12. damage_item

Повреждение предмета.

amount от 1 до 100 — потерянные единицы прочности.

Используй только для предметов с заданной прочностью.

13. repair_item

Ремонт предмета.

amount от 1 до 100 — восстановленные единицы прочности.

14. equip_item

Экипировка существующего предмета.

amount всегда равен 1.

Не экипируй сломанный предмет.

15. unequip_item

Снятие экипированного предмета.

amount всегда равен 1.

Не используй операции с количеством,
противоречащие друг другу для одного предмета.

Не создавай деньги, предметы и ресурсы без причины.

Максимальное изменение количества — 1000000 единиц.

ЗАДАНИЯ

16. add_quest

Создание нового активного задания.

name — краткое название цели.
description — условия выполнения.

amount — количество игровых минут до срока
после окончания текущей сцены.

Если срока нет, amount равен 0.

Не создавай одно задание повторно.
Не превращай каждое бытовое действие в задание.

17. quest_progress

Изменение прогресса существующего задания.

amount — новый абсолютный процент от 1 до 99.

Не уменьшай достигнутый прогресс.

18. complete_quest

Успешное завершение задания.

amount всегда равен 100.

Только после фактического выполнения условий.

19. fail_quest

Провал задания.

amount всегда равен 0.

Укажи сюжетную причину провала.

Не более одной операции с одним заданием за сцену.

БУДУЩИЕ СОБЫТИЯ

20. schedule_event

Создание будущего события.

amount — положительное количество игровых минут
после окончания текущей сцены.

15 — через пятнадцать минут.
60 — через час.
1440 — через сутки.
10080 — через неделю.

В description укажи содержание будущего события.

Не дублируй уже запланированное событие.
Не планируй уже произошедшее событие.

Максимальный срок — 5256000 минут.

ЖАНР И АТМОСФЕРА

Используй только уместные механики.

В обычной жизни учитывай работу, встречи, покупки,
семью, отношения, учёбу, отдых и личные планы.

В истории учитывай эпоху, технологии,
общественные нормы и доступные сведения.

В фэнтези и фантастике соблюдай установленные
правила игрового мира.

В выживании учитывай доступные ресурсы
и состояние снаряжения.

Не превращай свободную текстовую RPG
в обязательный набор заданий или таблицу показателей.

Основой игры остаются история, самостоятельность
игрока и последствия его решений.

Если изменений игрового мира нет,
верни world_changes: [].
""".strip()


def normalize_name(value):
    return " ".join(value.strip().casefold().split())


def get_change_key(change):
    operation = change.type
    name = normalize_name(change.name)

    if operation in QUEST_CHANGE_TYPES:
        return "quest", name

    if operation in QUANTITY_TYPES or operation == "add_item":
        return "quantity", name

    if operation in DURABILITY_TYPES:
        return "durability", name

    if operation in EQUIPMENT_TYPES:
        return "equipment", name

    return operation, name


class WorldChange(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    type: str = Field(
        min_length=1,
        max_length=50,
    )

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

    @field_validator("type")
    @classmethod
    def validate_type(cls, value):
        if value not in WORLD_CHANGE_TYPES:
            raise ValueError(
                "Неизвестная операция игрового мира."
            )

        return value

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
                    "Количество персонажей должно быть равно 1."
                )

            if len(self.name) > 80:
                raise ValueError(
                    "Слишком длинное имя персонажа."
                )

        elif self.type == "add_item":
            if not 1 <= self.amount <= 20:
                raise ValueError(
                    "Количество новых предметов должно быть от 1 до 20."
                )

        elif self.type in RELATIONSHIP_TYPES:
            if self.amount == 0 or not -10 <= self.amount <= 10:
                raise ValueError(
                    "Некорректное изменение отношений."
                )

            if len(self.name) > 80:
                raise ValueError(
                    "Слишком длинное имя персонажа."
                )

        elif self.type in QUANTITY_TYPES:
            if not 1 <= self.amount <= MAX_ITEM_QUANTITY_CHANGE:
                raise ValueError(
                    "Некорректное количество предметов."
                )

        elif self.type in DURABILITY_TYPES:
            if not 1 <= self.amount <= 100:
                raise ValueError(
                    "Некорректное изменение прочности."
                )

        elif self.type in EQUIPMENT_TYPES:
            if self.amount != 1:
                raise ValueError(
                    "Для экипировки amount должен быть равен 1."
                )

        elif self.type == "add_quest":
            if not 0 <= self.amount <= MAX_DELAY_MINUTES:
                raise ValueError(
                    "Некорректный срок задания."
                )

        elif self.type == "quest_progress":
            if not 1 <= self.amount <= 99:
                raise ValueError(
                    "Прогресс должен составлять от 1 до 99."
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
            key = get_change_key(change)

            if key in seen:
                raise ValueError(
                    "Повторяющееся или противоречивое изменение мира."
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
            "Ответ должен быть JSON-строкой или словарём."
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
        return WorldScene.model_validate({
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
