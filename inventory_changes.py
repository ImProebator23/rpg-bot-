import json

from uuid import UUID

import config
import inventory

from stories import StoryError


class InventoryChangeError(StoryError):
    pass


INVENTORY_OPERATIONS = frozenset({
    "gain_item",
    "consume_item",
    "lose_item",
    "damage_item",
    "repair_item",
    "equip_item",
    "unequip_item",
})


QUANTITY_OPERATIONS = frozenset({
    "gain_item",
    "consume_item",
    "lose_item",
})


DURABILITY_OPERATIONS = frozenset({
    "damage_item",
    "repair_item",
})


EQUIPMENT_OPERATIONS = frozenset({
    "equip_item",
    "unequip_item",
})


MAX_QUANTITY_CHANGE = 1_000_000
MAX_ITEM_QUANTITY = 1_000_000
MAX_DURABILITY_CHANGE = 100


def normalize_name(value):
    return " ".join(value.strip().casefold().split())


def invalid_change():
    return InventoryChangeError(
        "INVALID_INVENTORY_CHANGE",
        "Некорректное изменение инвентаря.",
        400,
    )


def invalid_undo():
    return InventoryChangeError(
        "INVALID_INVENTORY_UNDO",
        "Не удалось восстановить предмет.",
        409,
    )


def parse_identifier(value):
    try:
        return UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        raise invalid_undo() from None


def validate_operation(operation, amount):
    if not isinstance(operation, str):
        raise invalid_change()

    if operation not in INVENTORY_OPERATIONS:
        raise invalid_change()

    if type(amount) is not int:
        raise invalid_change()

    if operation in QUANTITY_OPERATIONS:
        if not 1 <= amount <= MAX_QUANTITY_CHANGE:
            raise invalid_change()

    elif operation in DURABILITY_OPERATIONS:
        if not 1 <= amount <= MAX_DURABILITY_CHANGE:
            raise invalid_change()

    elif operation in EQUIPMENT_OPERATIONS:
        if amount != 1:
            raise invalid_change()

    return True


def find_item(conn, story_id, name):
    if not isinstance(name, str):
        raise invalid_change()

    name = name.strip()

    if not name or len(name) > 150:
        raise invalid_change()

    rows = conn.execute(
        """
        SELECT id, name
        FROM rpg_inventory
        WHERE story_id = %s
        ORDER BY created_at, id
        """,
        (story_id,),
    ).fetchall()

    target = normalize_name(name)

    matches = [
        row for row in rows
        if normalize_name(row["name"]) == target
    ]

    if len(matches) != 1:
        return None

    return inventory.require_item(
        conn,
        story_id,
        matches[0]["id"],
        lock=True,
    )


def capture_item(conn, story_id, item_id, turn_number):
    row = conn.execute(
        """
        SELECT row_to_json(i)::text AS item_json
        FROM rpg_inventory AS i
        WHERE i.story_id = %s
          AND i.id = %s
        FOR UPDATE
        """,
        (story_id, item_id),
    ).fetchone()

    if row is None:
        raise invalid_undo()

    return {
        "type": "restore_inventory_item",
        "story_id": str(story_id),
        "item_id": str(item_id),
        "turn": turn_number,
        "item_json": row["item_json"],
        "deleted": False,
    }


def apply_quantity_change(
    conn,
    story_id,
    item,
    operation,
    amount,
):
    quantity = item["quantity"]

    if operation == "gain_item":
        if quantity + amount > MAX_ITEM_QUANTITY:
            return False

        inventory.change_quantity(
            conn,
            story_id,
            item["id"],
            amount,
        )

        return True

    if operation in {"consume_item", "lose_item"}:
        if amount > quantity:
            return False

        inventory.change_quantity(
            conn,
            story_id,
            item["id"],
            -amount,
        )

        return True

    raise invalid_change()


def apply_durability_change(
    conn,
    story_id,
    item,
    operation,
    amount,
):
    durability = item["durability"]

    if durability is None:
        return False

    if operation == "damage_item":
        if durability <= 0:
            return False

        delta = -amount

    elif operation == "repair_item":
        if durability >= 100:
            return False

        delta = amount

    else:
        raise invalid_change()

    inventory.change_durability(
        conn,
        story_id,
        item["id"],
        delta,
    )

    return True


def apply_equipment_change(
    conn,
    story_id,
    item,
    operation,
):
    if operation == "equip_item":
        if item["is_equipped"]:
            return False

        if item["durability"] == 0:
            return False

        enabled = True

    elif operation == "unequip_item":
        if not item["is_equipped"]:
            return False

        enabled = False

    else:
        raise invalid_change()

    inventory.set_equipped(
        conn,
        story_id,
        item["id"],
        enabled,
    )

    return True


def apply_inventory_operation(
    conn,
    story,
    change,
    turn_number,
):
    if not config.FEATURE_INVENTORY:
        return None

    if type(turn_number) is not int or turn_number < 1:
        raise invalid_change()

    validate_operation(
        change.type,
        change.amount,
    )

    story_id = story["id"]

    item = find_item(
        conn,
        story_id,
        change.name,
    )

    if item is None:
        return None

    undo = capture_item(
        conn,
        story_id,
        item["id"],
        turn_number,
    )

    if change.type in QUANTITY_OPERATIONS:
        applied = apply_quantity_change(
            conn,
            story_id,
            item,
            change.type,
            change.amount,
        )

        if (
            applied
            and change.type in {"consume_item", "lose_item"}
            and change.amount == item["quantity"]
        ):
            undo["deleted"] = True

    elif change.type in DURABILITY_OPERATIONS:
        applied = apply_durability_change(
            conn,
            story_id,
            item,
            change.type,
            change.amount,
        )

    elif change.type in EQUIPMENT_OPERATIONS:
        applied = apply_equipment_change(
            conn,
            story_id,
            item,
            change.type,
        )

    else:
        raise invalid_change()

    if not applied:
        return None

    return undo


def validate_item_snapshot(entry, story_id, turn_number):
    if not isinstance(entry, dict):
        raise invalid_undo()

    if entry.get("type") != "restore_inventory_item":
        raise invalid_undo()

    if entry.get("story_id") != str(story_id):
        raise invalid_undo()

    if entry.get("turn") != turn_number:
        raise invalid_undo()

    if type(entry.get("deleted")) is not bool:
        raise invalid_undo()

    item_id = parse_identifier(
        entry.get("item_id")
    )

    raw = entry.get("item_json")

    if not isinstance(raw, str) or not raw:
        raise invalid_undo()

    try:
        data = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        raise invalid_undo() from None

    if not isinstance(data, dict):
        raise invalid_undo()

    if data.get("id") != str(item_id):
        raise invalid_undo()

    if data.get("story_id") != str(story_id):
        raise invalid_undo()

    quantity = data.get("quantity")

    if type(quantity) is not int:
        raise invalid_undo()

    if not 1 <= quantity <= MAX_ITEM_QUANTITY:
        raise invalid_undo()

    durability = data.get("durability")

    if durability is not None:
        if type(durability) is not int:
            raise invalid_undo()

        if not 0 <= durability <= 100:
            raise invalid_undo()

    if type(data.get("is_equipped")) is not bool:
        raise invalid_undo()

    return item_id, raw


def restore_inventory_item(
    conn,
    story_id,
    entry,
    turn_number,
):
    item_id, raw = validate_item_snapshot(
        entry,
        story_id,
        turn_number,
    )

    existing = conn.execute(
        """
        SELECT id
        FROM rpg_inventory
        WHERE story_id = %s
          AND id = %s
        FOR UPDATE
        """,
        (story_id, item_id),
    ).fetchone()

    if entry["deleted"]:
        if existing is not None:
            raise invalid_undo()

        row = conn.execute(
            """
            INSERT INTO rpg_inventory
            SELECT restored.*
            FROM json_populate_record(
                NULL::rpg_inventory,
                %s::json
            ) AS restored
            WHERE restored.id = %s
              AND restored.story_id = %s
            ON CONFLICT (id) DO NOTHING
            RETURNING id
            """,
            (raw, item_id, story_id),
        ).fetchone()

    else:
        if existing is None:
            raise invalid_undo()

        row = conn.execute(
            """
            UPDATE rpg_inventory AS current_item
            SET quantity = restored.quantity,
                durability = restored.durability,
                is_equipped = restored.is_equipped,
                updated_at = restored.updated_at
            FROM json_populate_record(
                NULL::rpg_inventory,
                %s::json
            ) AS restored
            WHERE current_item.id = %s
              AND current_item.story_id = %s
              AND restored.id = current_item.id
              AND restored.story_id = current_item.story_id
            RETURNING current_item.id
            """,
            (raw, item_id, story_id),
        ).fetchone()

    if row is None:
        raise invalid_undo()


def get_inventory_operation_label(operation):
    labels = {
        "gain_item": "Получение предмета",
        "consume_item": "Использование предмета",
        "lose_item": "Потеря предмета",
        "damage_item": "Повреждение предмета",
        "repair_item": "Ремонт предмета",
        "equip_item": "Экипировка",
        "unequip_item": "Снятие экипировки",
    }

    if operation not in labels:
        raise invalid_change()

    return labels[operation]
