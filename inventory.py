from decimal import Decimal, InvalidOperation
from uuid import uuid4

from psycopg.types.json import Jsonb

import config
from characters import require_initial_setup
from database import db
from stories import (
    StoryError,
    require_story,
    validate_text,
    validate_uuid,
)


ITEM_CATEGORIES = {
    "other",
    "clothing",
    "equipment",
    "weapon",
    "armor",
    "food",
    "drink",
    "medicine",
    "document",
    "money",
    "tool",
    "resource",
    "book",
    "key",
    "valuable",
    "quest",
    "artifact",
    "electronic",
    "transport",
    "personal",
}

RARITIES = {
    "common",
    "uncommon",
    "rare",
    "epic",
    "legendary",
    "unique",
}

MAX_QUANTITY = 1000000


class InventoryError(StoryError):
    pass


def validate_quantity(quantity: int) -> int:
    if type(quantity) is not int or not 1 <= quantity <= MAX_QUANTITY:
        raise InventoryError(
            "INVALID_QUANTITY",
            "Некорректное количество предметов.",
        )

    return quantity


def validate_durability(value):
    if value is None:
        return None

    if type(value) is not int or not 0 <= value <= 100:
        raise InventoryError(
            "INVALID_DURABILITY",
            "Прочность должна быть от 0 до 100.",
        )

    return value


def validate_decimal(value, maximum, precision):
    if value is None:
        return None

    if isinstance(value, bool):
        raise InventoryError(
            "INVALID_NUMBER",
            "Некорректное числовое значение.",
        )

    try:
        number = Decimal(str(value))

        if not number.is_finite() or number < 0:
            raise InvalidOperation

        if number > Decimal(maximum):
            raise InvalidOperation

        return number.quantize(Decimal(precision))

    except (InvalidOperation, ValueError, TypeError):
        raise InventoryError(
            "INVALID_NUMBER",
            "Некорректный вес или стоимость.",
        ) from None


def validate_properties(properties):
    if properties is None:
        return {}

    if not isinstance(properties, dict) or len(properties) > 20:
        raise InventoryError(
            "INVALID_PROPERTIES",
            "Некорректные свойства предмета.",
        )

    result = {}

    for key, value in properties.items():
        key = validate_text(key, 80)

        if isinstance(value, str):
            result[key] = validate_text(
                value, 300, required=False
            )
        elif type(value) is int and abs(value) <= 1000000:
            result[key] = value
        elif type(value) is bool:
            result[key] = value
        else:
            raise InventoryError(
                "INVALID_PROPERTY",
                "Недопустимое свойство предмета.",
            )

    return result


def require_item(conn, story_id, item_id, lock=False):
    item_id = validate_uuid(item_id)

    query = """
        SELECT *
        FROM rpg_inventory
        WHERE id = %s AND story_id = %s
    """

    if lock:
        query += " FOR UPDATE"

    row = conn.execute(
        query,
        (item_id, story_id),
    ).fetchone()

    if not row:
        raise InventoryError(
            "ITEM_NOT_FOUND",
            "Предмет не найден.",
            404,
        )

    return row


def insert_item(
    conn,
    story: dict,
    name: str,
    quantity: int = 1,
    description: str = "",
    category: str = "other",
    rarity: str = "common",
    weight=None,
    price=None,
    durability=None,
    is_equipped: bool = False,
    properties=None,
    acquired_turn: int = 0,
) -> dict:
    if not config.FEATURE_INVENTORY:
        raise InventoryError(
            "INVENTORY_DISABLED",
            "Инвентарь отключён.",
            403,
        )

    name = validate_text(name, 150)
    description = validate_text(description, 1500, required=False)
    quantity = validate_quantity(quantity)
    durability = validate_durability(durability)
    properties = validate_properties(properties)

    weight = validate_decimal(
        weight, "999999999.999", "0.001"
    )

    price = validate_decimal(
        price, "9999999999999999.99", "0.01"
    )

    if not isinstance(category, str) or category not in ITEM_CATEGORIES:
        raise InventoryError(
            "INVALID_CATEGORY",
            "Неизвестная категория предмета.",
        )

    if not isinstance(rarity, str) or rarity not in RARITIES:
        raise InventoryError(
            "INVALID_RARITY",
            "Неизвестная редкость предмета.",
        )

    if type(is_equipped) is not bool:
        raise InventoryError(
            "INVALID_EQUIPMENT",
            "Некорректное состояние экипировки.",
        )

    if type(acquired_turn) is not int or acquired_turn < 0:
        raise InventoryError(
            "INVALID_TURN",
            "Некорректный номер хода.",
        )

    if is_equipped and durability == 0:
        raise InventoryError(
            "ITEM_BROKEN",
            "Нельзя экипировать сломанный предмет.",
        )

    row = conn.execute(
        """
        SELECT COUNT(*) AS total
        FROM rpg_inventory
        WHERE story_id = %s
        """,
        (story["id"],),
    ).fetchone()

    if row["total"] >= config.MAX_INVENTORY_ITEMS:
        raise InventoryError(
            "INVENTORY_FULL",
            "Инвентарь заполнен.",
            409,
        )

    return conn.execute(
        """
        INSERT INTO rpg_inventory (
            id, story_id, name, description,
            category, quantity, rarity,
            weight, price, durability,
            is_equipped, properties, acquired_turn
        )
        VALUES (
            %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s
        )
        RETURNING *
        """,
        (
            uuid4(),
            story["id"],
            name,
            description,
            category,
            quantity,
            rarity,
            weight,
            price,
            durability,
            is_equipped,
            Jsonb(properties),
            acquired_turn,
        ),
    ).fetchone()


def add_initial_item(
    user_id: int,
    story_id,
    name: str,
    **details,
) -> dict:
    allowed = {
        "quantity",
        "description",
        "category",
        "rarity",
        "weight",
        "price",
        "durability",
        "is_equipped",
        "properties",
    }

    if set(details) - allowed:
        raise InventoryError(
            "INVALID_ITEM_FIELDS",
            "Неизвестные параметры предмета.",
        )

    with db() as conn:
        story = require_initial_setup(
            conn, user_id, story_id
        )

        return insert_item(
            conn,
            story,
            name=name,
            **details,
        )


def get_item(user_id: int, story_id, item_id) -> dict:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        return require_item(
            conn,
            story["id"],
            item_id,
        )


def list_inventory(user_id: int, story_id) -> dict:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

        items = conn.execute(
            """
            SELECT *
            FROM rpg_inventory
            WHERE story_id = %s
            ORDER BY
                is_equipped DESC,
                category ASC,
                name ASC,
                id ASC
            LIMIT %s
            """,
            (
                story["id"],
                config.MAX_INVENTORY_ITEMS,
            ),
        ).fetchall()

    total_quantity = sum(
        item["quantity"] for item in items
    )

    total_weight = sum(
        (
            (item["weight"] or Decimal("0"))
            * item["quantity"]
            for item in items
        ),
        Decimal("0"),
    )

    total_price = sum(
        (
            (item["price"] or Decimal("0"))
            * item["quantity"]
            for item in items
        ),
        Decimal("0"),
    )

    return {
        "items": items,
        "slots_used": len(items),
        "slots_max": config.MAX_INVENTORY_ITEMS,
        "total_quantity": total_quantity,
        "known_weight": str(total_weight),
        "known_value": str(total_price),
        "equipped_count": sum(
            1 for item in items if item["is_equipped"]
        ),
    }


def change_quantity(
    conn,
    story_id,
    item_id,
    amount: int,
):
    if type(amount) is not int or amount == 0:
        raise InventoryError(
            "INVALID_AMOUNT",
            "Некорректное изменение количества.",
        )

    item = require_item(
        conn,
        story_id,
        item_id,
        lock=True,
    )

    new_quantity = item["quantity"] + amount

    if new_quantity < 0:
        raise InventoryError(
            "NOT_ENOUGH_ITEMS",
            "Недостаточно предметов.",
            409,
        )

    if new_quantity == 0:
        conn.execute(
            """
            DELETE FROM rpg_inventory
            WHERE id = %s AND story_id = %s
            """,
            (item["id"], story_id),
        )

        return None

    validate_quantity(new_quantity)

    return conn.execute(
        """
        UPDATE rpg_inventory
        SET quantity = %s,
            updated_at = NOW()
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (new_quantity, item["id"], story_id),
    ).fetchone()


def set_equipped(
    conn,
    story_id,
    item_id,
    enabled: bool,
) -> dict:
    if type(enabled) is not bool:
        raise InventoryError(
            "INVALID_EQUIPMENT",
            "Некорректное состояние экипировки.",
        )

    item = require_item(
        conn,
        story_id,
        item_id,
        lock=True,
    )

    if enabled and item["durability"] == 0:
        raise InventoryError(
            "ITEM_BROKEN",
            "Предмет сломан.",
            409,
        )

    return conn.execute(
        """
        UPDATE rpg_inventory
        SET is_equipped = %s,
            updated_at = NOW()
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (enabled, item["id"], story_id),
    ).fetchone()


def change_durability(
    conn,
    story_id,
    item_id,
    amount: int,
) -> dict:
    if type(amount) is not int or not -100 <= amount <= 100:
        raise InventoryError(
            "INVALID_DURABILITY_CHANGE",
            "Некорректное изменение прочности.",
        )

    item = require_item(
        conn,
        story_id,
        item_id,
        lock=True,
    )

    if item["durability"] is None:
        raise InventoryError(
            "NO_DURABILITY",
            "У предмета нет показателя прочности.",
        )

    durability = max(
        0,
        min(100, item["durability"] + amount),
    )

    equipped = (
        item["is_equipped"] and durability > 0
    )

    return conn.execute(
        """
        UPDATE rpg_inventory
        SET durability = %s,
            is_equipped = %s,
            updated_at = NOW()
        WHERE id = %s AND story_id = %s
        RETURNING *
        """,
        (
            durability,
            equipped,
            item["id"],
            story_id,
        ),
    ).fetchone()
