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

Враждебность 
