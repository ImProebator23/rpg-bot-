import json
import os
import unittest

from urllib.parse import urlsplit

from pydantic import ValidationError


def require_test_environment():
    url = urlsplit(
        os.environ.get("DATABASE_URL", "")
    )

    safe = (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RPG_TEST_MODE") == "true"
        and url.scheme == "postgresql"
        and url.hostname == "127.0.0.1"
        and url.port == 5432
        and url.username == "rpg_test"
        and url.path == "/rpg_test_db"
        and not url.query
        and not url.fragment
    )

    if not safe:
        raise RuntimeError(
            "Tests require an isolated GitHub Actions database."
        )


require_test_environment()

import auth
import characters
import extended_changes
import inventory
import inventory_changes
import relationship_changes
import stories

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)

from extended_changes import (
    ExtendedChange,
    ExtendedChangeError,
    apply_extended_changes,
    undo_extended_changes,
    validate_extended_changes,
)


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


def change(operation, name, amount):
    return {
        "type": operation,
        "name": name,
        "amount": amount,
        "description": "Последствие действия игрока в текущей сцене.",
    }


class ValidationTests(unittest.TestCase):
    def test_01_operation_count(self):
        result = extended_changes.get_extended_operations()

        self.assertEqual(result["total"], 13)
        self.assertEqual(len(result["relationships"]), 6)
        self.assertEqual(len(result["inventory"]), 7)

    def test_02_all_relationship_metrics(self):
        for operation in extended_changes.RELATIONSHIP_OPERATIONS:
            with self.subTest(operation=operation):
                result = ExtendedChange.model_validate(
                    change(operation, "Алиса", 5)
                )

                self.assertEqual(result.amount, 5)

    def test_03_negative_relationship(self):
        result = ExtendedChange.model_validate(
            change("change_respect", "Алиса", -5)
        )

        self.assertEqual(result.amount, -5)

    def test_04_zero_relationship(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("change_trust", "Алиса", 0)
            )

    def test_05_excessive_relationship(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("change_trust", "Алиса", 11)
            )

    def test_06_zero_quantity(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("consume_item", "Вода", 0)
            )

    def test_07_negative_quantity(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("gain_item", "Вода", -1)
            )

    def test_08_invalid_durability(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("damage_item", "Меч", 101)
            )

    def test_09_invalid_equipment_amount(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("equip_item", "Меч", 2)
            )

    def test_10_unknown_operation(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("unknown_operation", "Меч", 1)
            )

    def test_11_boolean_amount(self):
        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(
                change("gain_item", "Вода", True)
            )

    def test_12_duplicate_relationship(self):
        with self.assertRaises(ExtendedChangeError):
            validate_extended_changes([
                change("change_trust", "Алиса", 5),
                change("change_trust", "алиса", 3),
            ])

    def test_13_conflicting_quantity(self):
        with self.assertRaises(ExtendedChangeError):
            validate_extended_changes([
                change("gain_item", "Вода", 2),
                change("consume_item", "Вода", 1),
            ])

    def test_14_conflicting_equipment(self):
        with self.assertRaises(ExtendedChangeError):
            validate_extended_changes([
                change("equip_item", "Меч", 1),
                change("unequip_item", "Меч", 1),
            ])

    def test_15_different_metrics_allowed(self):
        result = validate_extended_changes([
            change("change_trust", "Алиса", 5),
            change("change_respect", "Алиса", 3),
        ])

        self.assertEqual(len(result), 2)

    def test_16_too_many_operations(self):
        changes = [
            change("gain_item", f"Предмет {index}", 1)
            for index in range(9)
        ]

        with self.assertRaises(ExtendedChangeError):
            validate_extended_changes(changes)

    def test_17_empty_operations(self):
        self.assertEqual(
            validate_extended_changes([]),
            [],
        )

    def test_18_extra_fields(self):
        data = change("gain_item", "Вода", 1)
        data["unexpected"] = "value"

        with self.assertRaises(ValidationError):
            ExtendedChange.model_validate(data)

    def test_19_conflicting_durability(self):
        with self.assertRaises(ExtendedChangeError):
            validate_extended_changes([
                change("damage_item", "Меч", 10),
                change("repair_item", "Меч", 5),
            ])

    def test_20_large_money_amount(self):
        result = ExtendedChange.model_validate(
            change("consume_item", "Рубли", 50_000)
        )

        self.assertEqual(result.amount, 50_000)


class DatabaseChangeTests(unittest.TestCase):
    counter = 800_000_000

    def setUp(self):
        type(self).counter += 1

        self.user_id = type(self).counter

        auth.register_user({
            "id": self.user_id,
            "first_name": "Игрок",
            "username": f"extended_{self.user_id}",
            "language_code": "ru",
        })

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET access_granted = TRUE,
                    is_blocked = FALSE
                WHERE telegram_id = %s
                """,
                (self.user_id,),
            )

        self.story = stories.create_story(
            self.user_id,
            title="Проверка расширенного игрового мира",
        )

        self.story_id = self.story["id"]

        self.character = characters.create_initial_character(
            self.user_id,
            self.story_id,
            name="Алиса",
            character_type="npc",
            description="Знакомая главного героя.",
        )

    def add_item(self, name, quantity=1, **details):
        return inventory.add_initial_item(
            self.user_id,
            self.story_id,
            name,
            quantity=quantity,
            **details,
        )

    def apply(self, changes, turn=1):
        with db() as conn:
            story = stories.require_story(
                conn,
                self.user_id,
                self.story_id,
                lock=True,
            )

            return apply_extended_changes(
                conn,
                story,
                changes,
                turn,
            )

    def undo(self, journal, turn=1):
        with db() as conn:
            stories.require_story(
                conn,
                self.user_id,
                self.story_id,
                lock=True,
            )

            undo_extended_changes(
                conn,
                self.story_id,
                journal,
                turn,
            )

    def get_relationship(self):
        with db() as conn:
            return conn.execute(
                """
                SELECT *
                FROM rpg_relationships
                WHERE story_id = %s
                  AND character_id = %s
                """,
                (
                    self.story_id,
                    self.character["id"],
                ),
            ).fetchone()

    def get_item(self, name):
        with db() as conn:
            return conn.execute(
                """
                SELECT *
                FROM rpg_inventory
                WHERE story_id = %s
                  AND name = %s
                """,
                (self.story_id, name),
            ).fetchone()

    def test_01_trust(self):
        self.apply([
            change("change_trust", "Алиса", 5),
        ])

        self.assertEqual(
            self.get_relationship()["trust"],
            5,
        )

    def test_02_respect(self):
        self.apply([
            change("change_respect", "Алиса", 8),
        ])

        self.assertEqual(
            self.get_relationship()["respect"],
            8,
        )

    def test_03_sympathy(self):
        self.apply([
            change("change_sympathy", "Алиса", 4),
        ])

        self.assertEqual(
            self.get_relationship()["sympathy"],
            4,
        )

    def test_04_affection(self):
        self.apply([
            change("change_affection", "Алиса", 6),
        ])

        self.assertEqual(
            self.get_relationship()["affection"],
            6,
        )

    def test_05_hostility(self):
        self.apply([
            change("change_hostility", "Алиса", 9),
        ])

        self.assertEqual(
            self.get_relationship()["hostility"],
            9,
        )

    def test_06_jealousy(self):
        self.apply([
            change("change_jealousy", "Алиса", 3),
        ])

        self.assertEqual(
            self.get_relationship()["jealousy"],
            3,
        )

    def test_07_multiple_metrics(self):
        self.apply([
            change("change_trust", "Алиса", 5),
            change("change_respect", "Алиса", 7),
            change("change_sympathy", "Алиса", 3),
        ])

        row = self.get_relationship()

        self.assertEqual(row["trust"], 5)
        self.assertEqual(row["respect"], 7)
        self.assertEqual(row["sympathy"], 3)

    def test_08_relationship_restore(self):
        original = self.get_relationship()

        journal = self.apply([
            change("change_trust", "Алиса", 5),
            change("change_respect", "Алиса", 7),
            change("change_jealousy", "Алиса", 3),
        ])

        self.undo(journal)

        restored = self.get_relationship()

        self.assertEqual(original, restored)

    def test_09_relationship_minimum(self):
        journal = self.apply([
            change("change_trust", "Алиса", -5),
        ])

        self.assertEqual(journal, [])
        self.assertEqual(
            self.get_relationship()["trust"],
            0,
        )

    def test_10_relationship_maximum(self):
        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_relationships
                SET respect = 98
                WHERE story_id = %s
                  AND character_id = %s
                """,
                (
                    self.story_id,
                    self.character["id"],
                ),
            )

        self.apply([
            change("change_respect", "Алиса", 10),
        ])

        self.assertEqual(
            self.get_relationship()["respect"],
            100,
        )

    def test_11_unknown_character(self):
        journal = self.apply([
            change("change_trust", "Неизвестный", 5),
        ])

        self.assertEqual(journal, [])

    def test_12_gain_item(self):
        self.add_item("Вода", 3)

        self.apply([
            change("gain_item", "Вода", 2),
        ])

        self.assertEqual(
            self.get_item("Вода")["quantity"],
            5,
        )

    def test_13_consume_item(self):
        self.add_item("Вода", 5)

        self.apply([
            change("consume_item", "Вода", 2),
        ])

        self.assertEqual(
            self.get_item("Вода")["quantity"],
            3,
        )

    def test_14_consume_last_item(self):
        self.add_item("Вода", 1)

        self.apply([
            change("consume_item", "Вода", 1),
        ])

        self.assertIsNone(self.get_item("Вода"))

    def test_15_restore_deleted_item(self):
        self.add_item(
            "Старинное кольцо",
            quantity=1,
            rarity="rare",
            category="valuable",
            description="Старинное серебряное кольцо.",
            properties={"material": "silver"},
        )

        original = self.get_item("Старинное кольцо")

        journal = self.apply([
            change(
                "lose_item",
                "Старинное кольцо",
                1,
            ),
        ])

        self.assertIsNone(
            self.get_item("Старинное кольцо")
        )

        self.undo(journal)

        restored = self.get_item("Старинное кольцо")

        self.assertEqual(original, restored)

    def test_16_insufficient_quantity(self):
        self.add_item("Яблоко", 2)

        journal = self.apply([
            change("consume_item", "Яблоко", 5),
        ])

        self.assertEqual(journal, [])
        self.assertEqual(
            self.get_item("Яблоко")["quantity"],
            2,
        )

    def test_17_money(self):
        self.add_item(
            "Рубли",
            quantity=500,
            category="money",
        )

        journal = self.apply([
            change("consume_item", "Рубли", 150),
        ])

        self.assertEqual(
            self.get_item("Рубли")["quantity"],
            350,
        )

        self.undo(journal)

        self.assertEqual(
            self.get_item("Рубли")["quantity"],
            500,
        )

    def test_18_damage_item(self):
        self.add_item(
            "Меч",
            durability=90,
            category="weapon",
        )

        self.apply([
            change("damage_item", "Меч", 20),
        ])

        self.assertEqual(
            self.get_item("Меч")["durability"],
            70,
        )

    def test_19_repair_item(self):
        self.add_item(
            "Меч",
            durability=60,
            category="weapon",
        )

        self.apply([
            change("repair_item", "Меч", 30),
        ])

        self.assertEqual(
            self.get_item("Меч")["durability"],
            90,
        )

    def test_20_repair_maximum(self):
        self.add_item(
            "Меч",
            durability=95,
            category="weapon",
        )

        self.apply([
            change("repair_item", "Меч", 30),
        ])

        self.assertEqual(
            self.get_item("Меч")["durability"],
            100,
        )

    def test_21_equip_item(self):
        self.add_item(
            "Меч",
            durability=100,
            category="weapon",
        )

        self.apply([
            change("equip_item", "Меч", 1),
        ])

        self.assertTrue(
            self.get_item("Меч")["is_equipped"]
        )

    def test_22_unequip_item(self):
        self.add_item(
            "Меч",
            durability=100,
            category="weapon",
            is_equipped=True,
        )

        self.apply([
            change("unequip_item", "Меч", 1),
        ])

        self.assertFalse(
            self.get_item("Меч")["is_equipped"]
        )

    def test_23_break_item(self):
        self.add_item(
            "Меч",
            durability=15,
            category="weapon",
            is_equipped=True,
        )

        journal = self.apply([
            change("damage_item", "Меч", 30),
        ])

        item = self.get_item("Меч")

        self.assertEqual(item["durability"], 0)
        self.assertFalse(item["is_equipped"])

        self.undo(journal)

        item = self.get_item("Меч")

        self.assertEqual(item["durability"], 15)
        self.assertTrue(item["is_equipped"])

    def test_24_broken_item_not_equipped(self):
        self.add_item(
            "Меч",
            durability=0,
            category="weapon",
        )

        journal = self.apply([
            change("equip_item", "Меч", 1),
        ])

        self.assertEqual(journal, [])

        self.assertFalse(
            self.get_item("Меч")["is_equipped"]
        )

    def test_25_item_without_durability(self):
        self.add_item("Вода", 2)

        journal = self.apply([
            change("damage_item", "Вода", 20),
        ])

        self.assertEqual(journal, [])

    def test_26_unknown_item(self):
        journal = self.apply([
            change("consume_item", "Неизвестный предмет", 1),
        ])

        self.assertEqual(journal, [])

    def test_27_multiple_inventory_changes(self):
        self.add_item("Вода", 5)

        self.add_item(
            "Меч",
            durability=100,
            category="weapon",
        )

        original_water = self.get_item("Вода")
        original_sword = self.get_item("Меч")

        journal = self.apply([
            change("consume_item", "Вода", 2),
            change("damage_item", "Меч", 15),
            change("equip_item", "Меч", 1),
        ])

        self.assertEqual(len(journal), 3)

        self.undo(journal)

        self.assertEqual(
            self.get_item("Вода"),
            original_water,
        )

        self.assertEqual(
            self.get_item("Меч"),
            original_sword,
        )

    def test_28_combined_changes(self):
        self.add_item("Яблоко", 3)

        original_relation = self.get_relationship()
        original_item = self.get_item("Яблоко")

        journal = self.apply([
            change("consume_item", "Яблоко", 1),
            change("change_trust", "Алиса", 4),
            change("change_sympathy", "Алиса", 3),
        ])

        self.assertEqual(len(journal), 3)

        self.undo(journal)

        self.assertEqual(
            self.get_relationship(),
            original_relation,
        )

        self.assertEqual(
            self.get_item("Яблоко"),
            original_item,
        )

    def test_29_serializable_journal(self):
        self.add_item("Яблоко", 3)

        journal = self.apply([
            change("consume_item", "Яблоко", 1),
            change("change_trust", "Алиса", 4),
        ])

        serialized = json.dumps(
            journal,
            ensure_ascii=False,
        )

        restored = json.loads(serialized)

        self.undo(restored)

        self.assertEqual(
            self.get_item("Яблоко")["quantity"],
            3,
        )

    def test_30_invalid_undo_operation(self):
        with self.assertRaises(ExtendedChangeError):
            self.undo([
                {"type": "unknown_operation"}
            ])

    def test_31_wrong_turn_rejected(self):
        self.add_item("Вода", 3)

        journal = self.apply([
            change("consume_item", "Вода", 1),
        ])

        with self.assertRaises(
            inventory_changes.InventoryChangeError
        ):
            self.undo(journal, turn=2)

        self.assertEqual(
            self.get_item("Вода")["quantity"],
            2,
        )

    def test_32_story_isolation(self):
        self.add_item("Вода", 3)

        journal = self.apply([
            change("consume_item", "Вода", 1),
        ])

        other_story = stories.create_story(
            self.user_id,
            title="Вторая история",
        )

        with self.assertRaises(
            inventory_changes.InventoryChangeError
        ):
            with db() as conn:
                undo_extended_changes(
                    conn,
                    other_story["id"],
                    journal,
                    1,
                )

        self.assertEqual(
            self.get_item("Вода")["quantity"],
            2,
        )

    def test_33_transaction_rollback(self):
        self.add_item("Вода", 3)

        original_item = self.get_item("Вода")
        original_relation = self.get_relationship()

        with self.assertRaises(RuntimeError):
            with db() as conn:
                story = stories.require_story(
                    conn,
                    self.user_id,
                    self.story_id,
                    lock=True,
                )

                apply_extended_changes(
                    conn,
                    story,
                    [
                        change("consume_item", "Вода", 2),
                        change("change_trust", "Алиса", 7),
                    ],
                    1,
                )

                raise RuntimeError("Simulated test failure")

        self.assertEqual(
            self.get_item("Вода"),
            original_item,
        )

        self.assertEqual(
            self.get_relationship(),
            original_relation,
        )

    def test_34_relationship_wrong_story(self):
        journal = self.apply([
            change("change_trust", "Алиса", 5),
        ])

        other_story = stories.create_story(
            self.user_id,
            title="Отдельная история",
        )

        with self.assertRaises(
            relationship_changes.RelationshipChangeError
        ):
            with db() as conn:
                undo_extended_changes(
                    conn,
                    other_story["id"],
                    journal,
                    1,
                )

        self.assertEqual(
            self.get_relationship()["trust"],
            5,
        )

    def test_35_case_insensitive_name(self):
        self.add_item("Бутылка воды", 4)

        self.apply([
            change(
                "consume_item",
                "бутылка   воды",
                1,
            ),
        ])

        self.assertEqual(
            self.get_item("Бутылка воды")["quantity"],
            3,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
