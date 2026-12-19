import json
import os
import unittest

from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def verify_environment():
    url = urlsplit(os.environ.get("DATABASE_URL", ""))

    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RPG_TEST_MODE") != "true"
        or url.scheme != "postgresql"
        or url.hostname != "127.0.0.1"
        or url.port != 5432
        or url.username != "rpg_test"
        or url.path != "/rpg_test_db"
        or url.query
        or url.fragment
    ):
        raise RuntimeError(
            "Требуется временная тестовая база GitHub."
        )


verify_environment()

import characters
import game
import gemini
import inventory
import memory
import relationships
import stories
import usage
import world_changes

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)
from scene import SceneError
from scene_test import sample_scene
from world_scene import (
    WorldScene,
    get_world_schema,
    parse_world_scene,
)


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


def npc_change(name="Алиса"):
    return {
        "type": "add_npc",
        "name": name,
        "description": "Врач из городской больницы.",
        "amount": 1,
    }


def item_change(name="Карманные часы", amount=1):
    return {
        "type": "add_item",
        "name": name,
        "description": "Старинные металлические часы.",
        "amount": amount,
    }


def trust_change(name="Алиса", amount=5):
    return {
        "type": "change_trust",
        "name": name,
        "description": "Герой помог персонажу.",
        "amount": amount,
    }


def response_with_changes(changes):
    data = sample_scene()
    data["world_changes"] = changes

    return SimpleNamespace(
        text=json.dumps(data, ensure_ascii=False),
        candidates=[
            SimpleNamespace(finish_reason="STOP")
        ],
        usage_metadata=SimpleNamespace(
            prompt_token_count=1200,
            candidates_token_count=600,
        ),
    )


class WorldSchemaTests(unittest.TestCase):
    def test_schema(self):
        schema = get_world_schema()

        self.assertIn("world_changes", schema["required"])
        self.assertEqual(
            schema["properties"]["world_changes"]["maxItems"],
            8,
        )

    def test_empty_changes(self):
        data = sample_scene()
        data["world_changes"] = []

        result = parse_world_scene(data)

        self.assertIsInstance(result, WorldScene)
        self.assertEqual(result.world_changes, [])

    def test_old_scene_compatibility(self):
        result = parse_world_scene(sample_scene())
        self.assertEqual(result.world_changes, [])

    def test_valid_changes(self):
        data = sample_scene()
        data["world_changes"] = [
            npc_change(),
            item_change(),
            trust_change(),
        ]

        result = parse_world_scene(data)
        self.assertEqual(len(result.world_changes), 3)

    def test_unknown_operation(self):
        data = sample_scene()
        change = npc_change()
        change["type"] = "unknown"
        data["world_changes"] = [change]

        with self.assertRaises(SceneError):
            parse_world_scene(data)

    def test_invalid_quantity(self):
        data = sample_scene()
        data["world_changes"] = [item_change(amount=100)]

        with self.assertRaises(SceneError):
            parse_world_scene(data)

    def test_negative_quantity(self):
        data = sample_scene()
        data["world_changes"] = [item_change(amount=-1)]

        with self.assertRaises(SceneError):
            parse_world_scene(data)

    def test_invalid_trust(self):
        data = sample_scene()
        data["world_changes"] = [trust_change(amount=50)]

        with self.assertRaises(SceneError):
            parse_world_scene(data)

    def test_duplicate_operation(self):
        data = sample_scene()
        data["world_changes"] = [
            npc_change("Алиса"),
            npc_change("АЛИСА"),
        ]

        with self.assertRaises(SceneError):
            parse_world_scene(data)

    def test_many_operations(self):
        data = sample_scene()
        data["world_changes"] = [
            npc_change(f"Персонаж {number}")
            for number in range(9)
        ]

        with self.assertRaises(SceneError):
            parse_world_scene(data)

    def test_extra_fields(self):
        data = sample_scene()
        change = npc_change()
        change["admin"] = True
        data["world_changes"] = [change]

        with self.assertRaises(SceneError):
            parse_world_scene(data)

    def test_internal_changes_not_public(self):
        data = sample_scene()
        data["world_changes"] = [npc_change()]

        scene = parse_world_scene(data)

        self.assertNotIn(
            "world_changes",
            scene.public_data(),
        )

    def test_gemini_parser(self):
        response = response_with_changes([npc_change()])
        scene = gemini.extract_scene(response)

        self.assertIsInstance(scene, WorldScene)
        self.assertEqual(len(scene.world_changes), 1)


class WorldIntegrationTests(unittest.TestCase):
    counter = 500000000

    def setUp(self):
        WorldIntegrationTests.counter += 1
        self.user = WorldIntegrationTests.counter

        with db() as conn:
            conn.execute(
                """
                INSERT INTO rpg_users
                    (telegram_id, first_name, access_granted)
                VALUES (%s, %s, TRUE)
                """,
                (self.user, "Тестовый игрок"),
            )

        self.story = stories.create_story(
            self.user,
            title="Тест игрового мира",
            genre="historical",
        )

        self.story_id = self.story["id"]

        limiter = patch.object(
            usage,
            "get_user_limits",
            return_value={
                "daily_ai_limit": 100,
                "ai_requests_per_minute": 100,
                "action_cooldown_seconds": 0,
            },
        )

        limiter.start()
        self.addCleanup(limiter.stop)

        mocked = patch.object(
            gemini,
            "request_generation",
            return_value=response_with_changes([]),
        )

        self.generator = mocked.start()
        self.addCleanup(mocked.stop)

    def start(self, changes):
        self.generator.return_value = response_with_changes(
            changes
        )

        return game.start_game(
            self.user,
            self.story_id,
            uuid4(),
            "Начинай 1941 год 22 июня",
        )

    def continue_story(self, changes, revision=1):
        self.generator.return_value = response_with_changes(
            changes
        )

        return game.continue_game(
            self.user,
            self.story_id,
            uuid4(),
            "Продолжить приключение.",
            revision,
        )

    def regenerate(self, changes, revision=1):
        self.generator.return_value = response_with_changes(
            changes
        )

        return game.regenerate_game(
            self.user,
            self.story_id,
            uuid4(),
            revision,
        )

    def get_characters(self):
        return characters.list_characters(
            self.user,
            self.story_id,
        )

    def get_inventory(self):
        return inventory.list_inventory(
            self.user,
            self.story_id,
        )

    def test_automatic_npc(self):
        self.start([npc_change()])

        result = self.get_characters()

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Алиса")
        self.assertEqual(result[0]["first_met_turn"], 1)

    def test_automatic_item(self):
        self.start([item_change(amount=3)])

        result = self.get_inventory()

        self.assertEqual(result["slots_used"], 1)
        self.assertEqual(result["total_quantity"], 3)

    def test_automatic_relationship(self):
        self.start([
            npc_change(),
            trust_change(amount=7),
        ])

        result = self.get_characters()
        self.assertEqual(result[0]["trust"], 7)

    def test_later_trust_change(self):
        self.start([npc_change()])

        self.continue_story([
            trust_change(amount=8)
        ])

        result = self.get_characters()
        self.assertEqual(result[0]["trust"], 8)

    def test_trust_decrease(self):
        self.start([
            npc_change(),
            trust_change(amount=8),
        ])

        self.continue_story([
            trust_change(amount=-3)
        ])

        self.assertEqual(
            self.get_characters()[0]["trust"],
            5,
        )

    def test_duplicate_npc(self):
        self.start([npc_change()])
        self.continue_story([npc_change("АЛИСА")])

        self.assertEqual(len(self.get_characters()), 1)

    def test_duplicate_item(self):
        self.start([item_change()])
        self.continue_story([item_change()])

        self.assertEqual(
            self.get_inventory()["slots_used"],
            1,
        )

    def test_unknown_character(self):
        self.start([
            trust_change("Неизвестный персонаж")
        ])

        self.assertEqual(self.get_characters(), [])

    def test_regeneration_removes_npc(self):
        self.start([npc_change()])
        self.regenerate([])

        self.assertEqual(self.get_characters(), [])

    def test_regeneration_removes_item(self):
        self.start([item_change()])
        self.regenerate([])

        self.assertEqual(
            self.get_inventory()["slots_used"],
            0,
        )

    def test_regeneration_replaces_character(self):
        self.start([npc_change("Алиса")])
        self.regenerate([npc_change("Мария")])

        result = self.get_characters()

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"], "Мария")

    def test_regeneration_restores_trust(self):
        self.start([npc_change()])

        self.continue_story([
            trust_change(amount=9)
        ])

        self.assertEqual(
            self.get_characters()[0]["trust"],
            9,
        )

        self.regenerate([], revision=2)

        self.assertEqual(
            self.get_characters()[0]["trust"],
            0,
        )

    def test_multiple_regenerations(self):
        self.start([
            npc_change("Алиса"),
            item_change("Часы"),
        ])

        self.regenerate([
            npc_change("Мария"),
            item_change("Письмо"),
        ], revision=1)

        self.regenerate([
            npc_change("Ольга"),
            item_change("Книга"),
        ], revision=2)

        people = self.get_characters()
        items = self.get_inventory()["items"]

        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]["name"], "Ольга")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], "Книга")

    def test_previous_turn_preserved(self):
        self.start([
            npc_change("Алиса"),
            item_change("Часы"),
        ])

        self.continue_story([
            npc_change("Мария"),
            item_change("Книга"),
        ])

        self.regenerate([], revision=2)

        people = self.get_characters()
        items = self.get_inventory()["items"]

        self.assertEqual(len(people), 1)
        self.assertEqual(people[0]["name"], "Алиса")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], "Часы")

    def test_failed_regeneration_preserves_world(self):
        self.start([
            npc_change(),
            item_change(),
        ])

        self.generator.side_effect = gemini.AIError(
            "AI_LIMIT_REACHED",
            "Тестовая ошибка.",
            429,
        )

        with self.assertRaises(gemini.AIError):
            game.regenerate_game(
                self.user,
                self.story_id,
                uuid4(),
                1,
            )

        self.assertEqual(len(self.get_characters()), 1)
        self.assertEqual(
            self.get_inventory()["slots_used"],
            1,
        )

    def test_database_rollback(self):
        self.start([
            npc_change("Алиса"),
            item_change("Часы"),
        ])

        with patch.object(
            memory,
            "save_scene_memories",
            side_effect=RuntimeError("Simulated error"),
        ):
            with self.assertRaises(game.GameError):
                self.regenerate([
                    npc_change("Мария"),
                    item_change("Книга"),
                ])

        people = self.get_characters()
        items = self.get_inventory()["items"]

        self.assertEqual(people[0]["name"], "Алиса")
        self.assertEqual(items[0]["name"], "Часы")

        story = stories.get_story(
            self.user,
            self.story_id,
        )

        self.assertEqual(story["revision"], 1)

    def test_memory_receives_world(self):
        self.start([
            npc_change(),
            item_change(),
        ])

        context = memory.get_game_context(
            self.story_id,
            self.user,
        )

        self.assertEqual(len(context["characters"]), 1)
        self.assertEqual(len(context["inventory"]), 1)

    def test_invalid_world_not_saved(self):
        self.generator.return_value = response_with_changes([
            item_change(amount=1000)
        ])

        with self.assertRaises(gemini.AIError):
            game.start_game(
                self.user,
                self.story_id,
                uuid4(),
                "Начать историю",
            )

        history = stories.get_history(
            self.user,
            self.story_id,
        )

        self.assertEqual(history["items"], [])
        self.assertEqual(
            self.get_inventory()["slots_used"],
            0,
        )

    def test_relationship_history_restoration(self):
        self.start([npc_change()])
        self.continue_story([trust_change()])

        person = self.get_characters()[0]

        before = relationships.get_relationship(
            self.user,
            self.story_id,
            person["id"],
        )

        self.assertEqual(len(before["important_events"]), 1)

        self.regenerate([], revision=2)

        after = relationships.get_relationship(
            self.user,
            self.story_id,
            person["id"],
        )

        self.assertEqual(after["important_events"], [])

    def test_unknown_undo_operation(self):
        with self.assertRaises(world_changes.WorldChangeError):
            with db() as conn:
                world_changes.undo_world_changes(
                    conn,
                    self.story_id,
                    [{"type": "unknown"}],
                    1,
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
