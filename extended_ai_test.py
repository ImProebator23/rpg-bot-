import json
import os
import unittest

from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def require_test_environment():
    url = urlsplit(os.environ.get("DATABASE_URL", ""))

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
import game
import gemini
import inventory
import stories
import usage
import world_changes
import world_scene

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)

from scene import SceneError
from scene_test import sample_scene


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


def operation(kind, name, amount):
    return {
        "type": kind,
        "name": name,
        "amount": amount,
        "description": "Последствие действия игрока в текущей сцене.",
    }


def payload(changes, elapsed=15):
    data = sample_scene()
    data["world_changes"] = changes
    data["elapsed_minutes"] = elapsed
    return data


def response(changes, elapsed=15):
    return SimpleNamespace(
        text=json.dumps(
            payload(changes, elapsed),
            ensure_ascii=False,
        ),
        candidates=[
            SimpleNamespace(finish_reason="STOP")
        ],
        usage_metadata=SimpleNamespace(
            prompt_token_count=1200,
            candidates_token_count=600,
        ),
    )


class ExtendedSchemaTests(unittest.TestCase):
    def test_01_schema_version(self):
        self.assertEqual(world_scene.WORLD_SCHEMA_VERSION, 2)

    def test_02_operation_count(self):
        self.assertEqual(
            len(world_scene.WORLD_CHANGE_TYPES),
            20,
        )

    def test_03_engine_and_schema_match(self):
        self.assertEqual(
            set(world_changes.get_supported_operations()),
            set(world_scene.WORLD_CHANGE_TYPES),
        )

    def test_04_all_relationship_operations(self):
        for kind in world_scene.RELATIONSHIP_TYPES:
            with self.subTest(kind=kind):
                scene = world_scene.parse_world_scene(
                    payload([operation(kind, "Алиса", 5)])
                )

                self.assertEqual(
                    scene.world_changes[0].type,
                    kind,
                )

    def test_05_all_inventory_operations(self):
        for kind in extended_changes.INVENTORY_OPERATIONS:
            with self.subTest(kind=kind):
                scene = world_scene.parse_world_scene(
                    payload([operation(kind, "Меч", 1)])
                )

                self.assertEqual(
                    scene.world_changes[0].type,
                    kind,
                )

    def test_06_dictionary_input(self):
        data = payload([
            operation("change_respect", "Алиса", 5)
        ])

        result = world_scene.parse_world_scene(data)

        self.assertEqual(len(result.world_changes), 1)
        self.assertIn("world_changes", data)

    def test_07_json_input(self):
        data = payload([
            operation("consume_item", "Вода", 2)
        ])

        result = world_scene.parse_world_scene(
            json.dumps(data, ensure_ascii=False)
        )

        self.assertEqual(result.world_changes[0].amount, 2)

    def test_08_invalid_relationship(self):
        with self.assertRaises(SceneError):
            world_scene.parse_world_scene(
                payload([
                    operation("change_affection", "Алиса", 50)
                ])
            )

    def test_09_invalid_damage(self):
        with self.assertRaises(SceneError):
            world_scene.parse_world_scene(
                payload([
                    operation("damage_item", "Меч", 101)
                ])
            )

    def test_10_invalid_quantity(self):
        with self.assertRaises(SceneError):
            world_scene.parse_world_scene(
                payload([
                    operation("consume_item", "Вода", -1)
                ])
            )

    def test_11_conflicting_quantities(self):
        with self.assertRaises(SceneError):
            world_scene.parse_world_scene(
                payload([
                    operation("gain_item", "Вода", 2),
                    operation("consume_item", "Вода", 1),
                ])
            )

    def test_12_conflicting_equipment(self):
        with self.assertRaises(SceneError):
            world_scene.parse_world_scene(
                payload([
                    operation("equip_item", "Меч", 1),
                    operation("unequip_item", "Меч", 1),
                ])
            )

    def test_13_different_relationship_metrics(self):
        result = world_scene.parse_world_scene(
            payload([
                operation("change_trust", "Алиса", 3),
                operation("change_respect", "Алиса", 5),
                operation("change_sympathy", "Алиса", 2),
            ])
        )

        self.assertEqual(len(result.world_changes), 3)

    def test_14_private_changes(self):
        result = world_scene.parse_world_scene(
            payload([
                operation("consume_item", "Вода", 1)
            ])
        )

        self.assertNotIn(
            "world_changes",
            result.public_data(),
        )

        self.assertIn(
            "world_changes",
            result.storage_data(),
        )

    def test_15_original_schema_compatibility(self):
        result = world_scene.parse_world_scene(sample_scene())

        self.assertEqual(result.world_changes, [])

    def test_16_maximum_changes(self):
        changes = [
            operation("gain_item", f"Предмет {index}", 1)
            for index in range(8)
        ]

        result = world_scene.parse_world_scene(
            payload(changes)
        )

        self.assertEqual(len(result.world_changes), 8)

    def test_17_too_many_changes(self):
        changes = [
            operation("gain_item", f"Предмет {index}", 1)
            for index in range(9)
        ]

        with self.assertRaises(SceneError):
            world_scene.parse_world_scene(
                payload(changes)
            )

    def test_18_gemini_parser(self):
        result = gemini.parse_scene(
            json.dumps(
                payload([
                    operation("change_jealousy", "Алиса", 2)
                ]),
                ensure_ascii=False,
            )
        )

        self.assertEqual(
            result.world_changes[0].type,
            "change_jealousy",
        )


class ExtendedGameTests(unittest.TestCase):
    counter = 900_000_000

    def setUp(self):
        type(self).counter += 1

        self.user_id = type(self).counter

        auth.register_user({
            "id": self.user_id,
            "first_name": "Игрок",
            "username": f"extended_ai_{self.user_id}",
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
            title="Расширенная интеграция игрового мира",
        )

        self.story_id = self.story["id"]

        self.character = characters.create_initial_character(
            self.user_id,
            self.story_id,
            name="Алиса",
            character_type="npc",
            description="Знакомая главного героя.",
        )

        limits = {
            "daily_ai_limit": 100,
            "ai_requests_per_minute": 100,
            "action_cooldown_seconds": 0,
        }

        limits_patch = patch.object(
            usage,
            "get_user_limits",
            return_value=limits,
        )

        limits_patch.start()
        self.addCleanup(limits_patch.stop)

    def add_item(self, name, quantity=1, **details):
        return inventory.add_initial_item(
            self.user_id,
            self.story_id,
            name,
            quantity=quantity,
            **details,
        )

    def start(self, changes):
        with patch.object(
            gemini,
            "request_generation",
            return_value=response(changes),
        ):
            return game.start_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Начинаю новую историю.",
            )

    def continue_turn(self, changes, revision):
        with patch.object(
            gemini,
            "request_generation",
            return_value=response(changes),
        ):
            return game.continue_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Продолжаю историю.",
                revision,
            )

    def regenerate(self, changes, revision):
        with patch.object(
            gemini,
            "request_generation",
            return_value=response(changes),
        ):
            return game.regenerate_game(
                self.user_id,
                self.story_id,
                uuid4(),
                revision,
            )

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

    def test_01_all_relationship_metrics(self):
        self.start([
            operation("change_trust", "Алиса", 5),
            operation("change_respect", "Алиса", 4),
            operation("change_sympathy", "Алиса", 3),
            operation("change_affection", "Алиса", 2),
            operation("change_hostility", "Алиса", 1),
            operation("change_jealousy", "Алиса", 2),
        ])

        row = self.get_relationship()

        self.assertEqual(row["trust"], 5)
        self.assertEqual(row["respect"], 4)
        self.assertEqual(row["sympathy"], 3)
        self.assertEqual(row["affection"], 2)
        self.assertEqual(row["hostility"], 1)
        self.assertEqual(row["jealousy"], 2)

    def test_02_relationship_regeneration(self):
        original = self.get_relationship()

        self.start([
            operation("change_respect", "Алиса", 6),
            operation("change_sympathy", "Алиса", 4),
        ])

        self.regenerate([], 1)

        self.assertEqual(
            self.get_relationship(),
            original,
        )

    def test_03_relationship_replacement(self):
        self.start([
            operation("change_respect", "Алиса", 8),
        ])

        self.regenerate([
            operation("change_respect", "Алиса", 3),
        ], 1)

        self.assertEqual(
            self.get_relationship()["respect"],
            3,
        )

    def test_04_gain_item(self):
        self.add_item("Вода", 3)

        self.start([
            operation("gain_item", "Вода", 2),
        ])

        self.assertEqual(
            self.get_item("Вода")["quantity"],
            5,
        )

    def test_05_consume_item(self):
        self.add_item("Вода", 5)

        self.start([
            operation("consume_item", "Вода", 2),
        ])

        self.assertEqual(
            self.get_item("Вода")["quantity"],
            3,
        )

    def test_06_money_regeneration(self):
        self.add_item(
            "Рубли",
            quantity=500,
            category="money",
        )

        self.start([
            operation("consume_item", "Рубли", 150),
        ])

        self.assertEqual(
            self.get_item("Рубли")["quantity"],
            350,
        )

        self.regenerate([], 1)

        self.assertEqual(
            self.get_item("Рубли")["quantity"],
            500,
        )

    def test_07_deleted_item_regeneration(self):
        self.add_item(
            "Кольцо",
            category="valuable",
            rarity="rare",
            properties={"material": "silver"},
        )

        original = self.get_item("Кольцо")

        self.start([
            operation("lose_item", "Кольцо", 1),
        ])

        self.assertIsNone(self.get_item("Кольцо"))

        self.regenerate([], 1)

        self.assertEqual(
            self.get_item("Кольцо"),
            original,
        )

    def test_08_item_damage(self):
        self.add_item(
            "Меч",
            durability=100,
            category="weapon",
        )

        self.start([
            operation("damage_item", "Меч", 25),
        ])

        self.assertEqual(
            self.get_item("Меч")["durability"],
            75,
        )

    def test_09_item_repair(self):
        self.add_item(
            "Меч",
            durability=40,
            category="weapon",
        )

        self.start([
            operation("repair_item", "Меч", 35),
        ])

        self.assertEqual(
            self.get_item("Меч")["durability"],
            75,
        )

    def test_10_equipment(self):
        self.add_item(
            "Меч",
            durability=100,
            category="weapon",
        )

        self.start([
            operation("equip_item", "Меч", 1),
        ])

        self.assertTrue(
            self.get_item("Меч")["is_equipped"]
        )

        self.regenerate([], 1)

        self.assertFalse(
            self.get_item("Меч")["is_equipped"]
