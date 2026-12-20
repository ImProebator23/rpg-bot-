from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

import inventory_changes
import relationship_changes

from scene import clean_text
from stories import StoryError


class ExtendedChangeError(StoryError):
    pass


RELATIONSHIP_OPERATIONS = frozenset(
    relationship_changes.RELATIONSHIP_OPERATIONS
)

INVENTORY_OPERATIONS = frozenset(
    inventory_changes.INVENTORY_OPERATIONS
)

EXTENDED_OPERATIONS = (
    RELATIONSHIP_OPERATIONS
    | INVENTORY_OPERATIONS
)

EXTENDED_UNDO_OPERATIONS = frozenset({
    "restore_full_relationship",
    "restore_inventory_item",
})

MAX_EXTENDED_CHANGES = 8


def normalize_name(value):
    return " ".join(value.strip().casefold().split())


def invalid_operation():
    return ExtendedChangeError(
        "INVALID_EXTENDED_OPERATION",
        "Некорректная операция игрового мира.",
        400,
    )


def invalid_journal():
    return ExtendedChangeError(
        "INVALID_EXTENDED_JOURNAL",
        "Не удалось восстановить состояние игрового мира.",
        409,
    )


class ExtendedChange(BaseModel):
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
        le=1_000_000,
    )

    @field_validator("type")
    @classmethod
    def validate_type(cls, value):
        if value not in EXTENDED_OPERATIONS:
            raise ValueError(
                "Неизвестная операция."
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
    def validate_operation(self):
        if self.type in RELATIONSHIP_OPERATIONS:
            if len(self.name) > 80:
                raise ValueError(
                    "Слишком длинное имя персонажа."
                )

            if self.amount == 0:
                raise ValueError(
                    "Изменение отношений не может быть нулевым."
                )

            if not -10 <= self.amount <= 10:
                raise ValueError(
                    "Изменение отношений должно быть от -10 до 10."
                )

        elif self.type in inventory_changes.QUANTITY_OPERATIONS:
            if not 1 <= self.amount <= 1_000_000:
                raise ValueError(
                    "Некорректное количество предметов."
                )

        elif self.type in inventory_changes.DURABILITY_OPERATIONS:
            if not 1 <= self.amount <= 100:
                raise ValueError(
                    "Некорректное изменение прочности."
                )

        elif self.type in inventory_changes.EQUIPMENT_OPERATIONS:
            if self.amount != 1:
                raise ValueError(
                    "Для экипировки amount должен быть равен 1."
                )

        return self


def validate_extended_change(change):
    if isinstance(change, ExtendedChange):
        return change

    if isinstance(change, dict):
        return ExtendedChange.model_validate(change)

    if isinstance(change, BaseModel):
        return ExtendedChange.model_validate(
            change.model_dump()
        )

    raise invalid_operation()


def get_operation_key(change):
    name = normalize_name(change.name)

    if change.type in RELATIONSHIP_OPERATIONS:
        return change.type, name

    if change.type in inventory_changes.QUANTITY_OPERATIONS:
        return "quantity", name

    if change.type in inventory_changes.DURABILITY_OPERATIONS:
        return "durability", name

    if change.type in inventory_changes.EQUIPMENT_OPERATIONS:
        return "equipment", name

    raise invalid_operation()


def validate_extended_changes(changes):
    if not isinstance(changes, list):
        raise invalid_operation()

    if len(changes) > MAX_EXTENDED_CHANGES:
        raise invalid_operation()

    validated = []
    seen = set()

    for raw_change in changes:
        change = validate_extended_change(raw_change)

        key = get_operation_key(change)

        if key in seen:
            raise ExtendedChangeError(
                "DUPLICATE_EXTENDED_OPERATION",
                "Повторяющееся или противоречивое изменение.",
                400,
            )

        seen.add(key)
        validated.append(change)

    return validated


def apply_extended_change(
    conn,
    story,
    change,
    turn_number,
):
    change = validate_extended_change(change)

    if change.type in RELATIONSHIP_OPERATIONS:
        return relationship_changes.apply_relationship_operation(
            conn,
            story,
            change,
            turn_number,
        )

    if change.type in INVENTORY_OPERATIONS:
        return inventory_changes.apply_inventory_operation(
            conn,
            story,
            change,
            turn_number,
        )

    raise invalid_operation()


def apply_extended_changes(
    conn,
    story,
    changes,
    turn_number,
):
    validated = validate_extended_changes(changes)

    journal = []

    for change in validated:
        undo = apply_extended_change(
            conn,
            story,
            change,
            turn_number,
        )

        if undo is not None:
            journal.append(undo)

    return journal


def undo_extended_change(
    conn,
    story_id,
    entry,
    turn_number,
):
    if not isinstance(entry, dict):
        raise invalid_journal()

    operation = entry.get("type")

    if operation == "restore_full_relationship":
        relationship_changes.restore_relationship(
            conn,
            story_id,
            entry,
            turn_number,
        )
        return

    if operation == "restore_inventory_item":
        inventory_changes.restore_inventory_item(
            conn,
            story_id,
            entry,
            turn_number,
        )
        return

    raise invalid_journal()


def undo_extended_changes(
    conn,
    story_id,
    journal,
    turn_number,
):
    if not isinstance(journal, list):
        raise invalid_journal()

    if len(journal) > MAX_EXTENDED_CHANGES:
        raise invalid_journal()

    for entry in reversed(journal):
        undo_extended_change(
            conn,
            story_id,
            entry,
            turn_number,
        )


def get_extended_operations():
    return {
        "relationships": sorted(RELATIONSHIP_OPERATIONS),
        "inventory": sorted(INVENTORY_OPERATIONS),
        "total": len(EXTENDED_OPERATIONS),
        "max_changes": MAX_EXTENDED_CHANGES,
    }
