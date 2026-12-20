import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def check_test_environment():
    database_url = os.environ.get("DATABASE_URL", "")
    parsed = urlsplit(database_url)

    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RPG_TEST_MODE") != "true"
        or parsed.scheme != "postgresql"
        or parsed.hostname != "127.0.0.1"
        or parsed.port != 5432
        or parsed.username != "rpg_test"
        or parsed.path != "/rpg_test_db"
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError(
            "Timeline AI tests require an isolated test database."
        )


check_test_environment()

import auth
import game
import gemini
import stories
import timeline_changes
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


def operation(kind, name, amount, description=None):
    return {
        "type": kind,
        "name": name,
        "amount": amount,
        "description": description or (
            "Изменение произошло в результате событий текущей сцены."
        ),
    }


def quest(amount=120, name="Доставить донесение"):
    return operation(
        "add_quest",
        name,
        amount,
        "Необходимо доставить важное донесение адресату.",
    )


def event(amount=90, name="Прибытие подкрепления"):
    return operation(
        "schedule_event",
        name,
        amount,
        "К месту встречи должно прибыть подкрепление.",
    )


def progress(amount=50):
    return operation(
        "quest_progress",
        "Доставить донесение",
        amount,
        "Главный герой приблизился к выполнению задания.",
    )


def complete():
    return operation(
        "complete_quest",
        "Доставить донесение",
        100,
        "Донесение успешно передано адресату.",
    )


def fail():
    return operation(
        "fail_quest",
        "Доставить донесение",
        0,
        "Выполнение задания стало невозможным.",
    )


def scene_payload(changes=None, elapsed=15):
    data = sample_scene()
    data["elapsed_minutes"] = elapsed
    data["world_changes"] = changes if changes is not None else []
    return data


def parse_changes(changes):
    data = scene_payload(changes)
    raw = json.dumps(data, ensure_ascii=False)
    return world_scene.parse_world_scene(raw)


def mock_response(changes=None, elapsed=15):
    data = scene_payload(changes, elapsed)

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


class TimelineSchemaTests(unittest.TestCase):

    def assert_invalid(self, changes):
        with self.assertRaises(SceneError):
            parse_changes(changes)

    def test_01_schema(self):
        schema = world_scene.get_world_schema()

        self.assertEqual(len(schema["required"]), 10)
        self.assertIn("world_changes", schema["required"])

        changes = schema["properties"]["world_changes"]

        self.assertEqual(changes["maxItems"], 8)

        operations = (
            changes["items"]["properties"]["type"]["enum"]
        )

        self.assertEqual(
            len(operations),
            len(set(operations)),
        )

        self.assertEqual(
            set(operations),
            set(world_scene.WORLD_CHANGE_TYPES),
        )

        base_operations = {
            "add_npc",
            "add_item",
            "change_trust",
            "add_quest",
            "quest_progress",
            "complete_quest",
            "fail_quest",
            "schedule_event",
        }

        self.assertTrue(
            base_operations.issubset(set(operations))
        )

        self.assertEqual(
            set(operations),
            set(world_changes.get_supported_operations()),
        )

    def test_02_add_quest(self):
        scene = parse_changes([quest()])

        self.assertEqual(len(scene.world_changes), 1)
        self.assertEqual(scene.world_changes[0].type, "add_quest")
        self.assertEqual(scene.world_changes[0].amount, 120)

    def test_03_quest_without_deadline(self):
        scene = parse_changes([quest(0)])

        self.assertEqual(scene.world_changes[0].amount, 0)

    def test_04_negative_deadline(self):
        self.assert_invalid([quest(-1)])

    def test_05_excessive_deadline(self):
        self.assert_invalid([quest(5_256_001)])

    def test_06_valid_progress(self):
        scene = parse_changes([progress(75)])

        self.assertEqual(scene.world_changes[0].amount, 75)

    def test_07_zero_progress(self):
        self.assert_invalid([progress(0)])

    def test_08_full_progress_requires_completion(self):
        self.assert_invalid([progress(100)])

    def test_09_complete_quest(self):
        scene = parse_changes([complete()])

        self.assertEqual(
            scene.world_changes[0].type,
            "complete_quest",
        )

        self.assertEqual(scene.world_changes[0].amount, 100)

    def test_10_invalid_completion(self):
        change = complete()
        change["amount"] = 50

        self.assert_invalid([change])

    def test_11_fail_quest(self):
        scene = parse_changes([fail()])

        self.assertEqual(
            scene.world_changes[0].type,
            "fail_quest",
        )

        self.assertEqual(scene.world_changes[0].amount, 0)

    def test_12_invalid_failure(self):
        change = fail()
        change["amount"] = 1

        self.assert_invalid([change])

    def test_13_schedule_event(self):
        scene = parse_changes([event(90)])

        self.assertEqual(
            scene.world_changes[0].type,
            "schedule_event",
        )

        self.assertEqual(scene.world_changes[0].amount, 90)

    def test_14_zero_event_delay(self):
        self.assert_invalid([event(0)])

    def test_15_excessive_event_delay(self):
        self.assert_invalid([event(5_256_001)])

    def test_16_duplicate_quests(self):
        self.assert_invalid([
            quest(),
            quest(),
        ])

    def test_17_conflicting_quest_operations(self):
        self.assert_invalid([
            complete(),
            fail(),
        ])

        self.assert_invalid([
            quest(),
            progress(50),
        ])

    def test_18_maximum_changes(self):
        changes = [
            quest(60, f"Задание номер {number}")
            for number in range(8)
        ]

        scene = parse_changes(changes)

        self.assertEqual(len(scene.world_changes), 8)

        changes.append(event())

        self.assert_invalid(changes)

    def test_19_old_scene_compatibility(self):
        data = sample_scene()
        data.pop("world_changes", None)

        scene = world_scene.parse_world_scene(data)

        self.assertEqual(scene.world_changes, [])

        raw = json.dumps(data, ensure_ascii=False)

        second_scene = world_scene.parse_world_scene(raw)

        self.assertEqual(second_scene.world_changes, [])

    def test_20_private_world_changes(self):
        scene = parse_changes([
            quest(),
            event(),
        ])

        public = scene.public_data()
        stored = scene.storage_data()

        self.assertNotIn("world_changes", public)
        self.assertIn("world_changes", stored)
        self.assertEqual(len(stored["world_changes"]), 2)


class TimelineGameTests(unittest.TestCase):

    counter = 700_000_000

    def setUp(self):
        type(self).counter += 1
        self.user_id = type(self).counter

        auth.register_user({
            "id": self.user_id,
            "first_name": "Игрок",
            "username": f"timeline_{self.user_id}",
            "language_code": "ru",
        })

        with db() as conn:
            conn.execute(
                "UPDATE rpg_users "
                "SET access_granted = TRUE, "
                "is_blocked = FALSE, "
                "blocked_until = NULL "
                "WHERE telegram_id = %s",
                (self.user_id,),
            )

        self.story = stories.create_story(
            self.user_id,
            title="Испытание временной шкалы",
            genre="historical",
        )

        self.story_id = self.story["id"]

        limits = patch.object(
            usage,
            "get_user_limits",
            return_value={
                "daily_ai_limit": 100,
                "ai_requests_per_minute": 100,
                "action_cooldown_seconds": 0,
            },
        )

        limits.start()
        self.addCleanup(limits.stop)

    def start(self, changes=None, elapsed=15):
        response = mock_response(changes, elapsed)

        with patch.object(
            gemini,
            "request_generation",
            return_value=response,
        ):
            return game.start_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Начинай 22 июня 1941 года.",
            )

    def continue_turn(self, changes=None, elapsed=15):
        story = stories.get_story(
            self.user_id,
            self.story_id,
        )

        response = mock_response(changes, elapsed)

        with patch.object(
            gemini,
            "request_generation",
            return_value=response,
        ):
            return game.continue_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Продолжаю движение к месту назначения.",
                story["revision"],
            )

    def regenerate(self, changes=None, elapsed=15):
        story = stories.get_story(
            self.user_id,
            self.story_id,
        )

        response = mock_response(changes, elapsed)

        with patch.object(
            gemini,
            "request_generation",
            return_value=response,
        ):
            return game.regenerate_game(
                self.user_id,
                self.story_id,
                uuid4(),
                story["revision"],
            )

    def get_story(self):
        return stories.get_story(
            self.user_id,
            self.story_id,
        )

    def get_quests(self):
        with db() as conn:
            return conn.execute(
                "SELECT * FROM rpg_quests "
                "WHERE story_id = %s "
                "ORDER BY created_at, id",
                (self.story_id,),
            ).fetchall()

    def get_events(self):
        with db() as conn:
            return conn.execute(
                "SELECT * FROM rpg_events "
                "WHERE story_id = %s "
                "ORDER BY created_at, id",
                (self.story_id,),
            ).fetchall()

    def get_world_counts(self):
        with db() as conn:
            characters = conn.execute(
                "SELECT COUNT(*) AS total "
                "FROM rpg_characters "
                "WHERE story_id = %s",
                (self.story_id,),
            ).fetchone()

            items = conn.execute(
                "SELECT COUNT(*) AS total "
                "FROM rpg_inventory "
                "WHERE story_id = %s",
                (self.story_id,),
            ).fetchone()

            return (
                characters["total"],
                items["total"],
            )

    def test_01_create_quest(self):
        result = self.start([quest(120)])

        self.assertEqual(result["status"], "completed")

        rows = self.get_quests()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["title"], "Доставить донесение")
        self.assertEqual(rows[0]["status"], "active")
        self.assertEqual(rows[0]["progress"], 0)
        self.assertEqual(rows[0]["deadline_game_minutes"], 135)
        self.assertEqual(rows[0]["started_turn"], 1)

    def test_02_create_quest_without_deadline(self):
        self.start([quest(0)])

        rows = self.get_quests()

        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["deadline_game_minutes"])

    def test_03_create_event(self):
        self.start([event(90)])

        rows = self.get_events()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "pending")
        self.assertEqual(
            rows[0]["title"],
            "Прибытие подкрепления",
        )
        self.assertEqual(rows[0]["scheduled_game_minutes"], 105)

    def test_04_combined_quest_and_event(self):
        self.start([
            quest(120),
            event(90),
        ])

        self.assertEqual(len(self.get_quests()), 1)
        self.assertEqual(len(self.get_events()), 1)

        self.assertEqual(
            self.get_story()["game_minutes"],
            15,
        )

    def test_05_update_progress(self):
        self.start([quest()])

        self.continue_turn([progress(45)])

        rows = self.get_quests()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["progress"], 45)
        self.assertEqual(rows[0]["status"], "active")

    def test_06_progress_cannot_decrease(self):
        self.start([quest()])

        self.continue_turn([progress(70)])
        self.continue_turn([progress(30)])

        rows = self.get_quests()

        self.assertEqual(rows[0]["progress"], 70)

    def test_07_complete_quest(self):
        self.start([quest()])

        self.continue_turn([complete()])

        rows = self.get_quests()

        self.assertEqual(rows[0]["status"], "completed")
        self.assertEqual(rows[0]["progress"], 100)
        self.assertEqual(rows[0]["completed_turn"], 2)

    def test_08_fail_quest(self):
        self.start([quest()])

        self.continue_turn([fail()])

        rows = self.get_quests()

        self.assertEqual(rows[0]["status"], "failed")

    def test_09_duplicate_quest_is_ignored(self):
        self.start([quest(120)])

        original = self.get_quests()[0]

        self.continue_turn([quest(240)])

        rows = self.get_quests()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], original["id"])

        self.assertEqual(
            rows[0]["deadline_game_minutes"],
            original["deadline_game_minutes"],
        )

    def test_10_duplicate_event_is_ignored(self):
        self.start([event(90)], elapsed=15)

        original = self.get_events()[0]

        self.continue_turn([event(75)], elapsed=15)

        rows = self.get_events()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], original["id"])
        self.assertEqual(rows[0]["scheduled_game_minutes"], 105)

    def test_11_unknown_quest_is_ignored(self):
        self.start([progress(50)])

        self.assertEqual(len(self.get_quests()), 0)

        self.continue_turn([complete()])

        self.assertEqual(len(self.get_quests()), 0)

        self.continue_turn([fail()])

        self.assertEqual(len(self.get_quests()), 0)

    def test_12_regeneration_removes_quest(self):
        self.start([quest()])

        self.assertEqual(len(self.get_quests()), 1)

        result = self.regenerate([])

        self.assertTrue(result["regenerated"])
        self.assertEqual(len(self.get_quests()), 0)
        self.assertEqual(self.get_story()["total_turns"], 1)

    def test_13_regeneration_removes_event(self):
        self.start([event()])

        self.assertEqual(len(self.get_events()), 1)

        self.regenerate([])

        self.assertEqual(len(self.get_events()), 0)
        self.assertEqual(self.get_story()["total_turns"], 1)

    def test_14_regeneration_restores_progress(self):
        self.start([quest()])

        original = self.get_quests()[0]

        self.continue_turn([progress(60)])

        self.assertEqual(
            self.get_quests()[0]["progress"],
            60,
        )

        self.regenerate([])

        restored = self.get_quests()[0]

        self.assertEqual(restored["id"], original["id"])
        self.assertEqual(restored["progress"], 0)
        self.assertEqual(restored["status"], "active")

    def test_15_regeneration_restores_completed_quest(self):
        self.start([quest()])

        self.continue_turn([progress(40)])
        self.continue_turn([complete()])

        self.assertEqual(
            self.get_quests()[0]["status"],
            "completed",
        )

        self.regenerate([])

        restored = self.get_quests()[0]

        self.assertEqual(restored["status"], "active")
        self.assertEqual(restored["progress"], 40)
        self.assertIsNone(restored["completed_turn"])

    def test_16_regeneration_restores_failed_quest(self):
        self.start([quest()])

        self.continue_turn([fail()])

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

        self.regenerate([])

        restored = self.get_quests()[0]

        self.assertEqual(restored["status"], "active")
        self.assertEqual(restored["progress"], 0)

    def test_17_regeneration_recalculates_time(self):
        self.start([
            quest(120),
            event(90),
        ], elapsed=15)

        self.regenerate([
            quest(120),
            event(90),
        ], elapsed=30)

        quests = self.get_quests()
        events = self.get_events()

        self.assertEqual(len(quests), 1)
        self.assertEqual(len(events), 1)

        self.assertEqual(
            quests[0]["deadline_game_minutes"],
            150,
        )

        self.assertEqual(
            events[0]["scheduled_game_minutes"],
            120,
        )

        self.assertEqual(self.get_story()["game_minutes"], 30)

    def test_18_repeated_regeneration(self):
        self.start([
            quest(120),
            event(90),
        ], elapsed=15)

        self.regenerate([
            quest(120),
            event(90),
        ], elapsed=30)

        self.regenerate([
            quest(150),
            event(60),
        ], elapsed=45)

        quests = self.get_quests()
        events = self.get_events()

        self.assertEqual(len(quests), 1)
        self.assertEqual(len(events), 1)

        self.assertEqual(
            quests[0]["deadline_game_minutes"],
            195,
        )

        self.assertEqual(
            events[0]["scheduled_game_minutes"],
            105,
        )

        story = self.get_story()

        self.assertEqual(story["game_minutes"], 45)
        self.assertEqual(story["total_turns"], 1)
        self.assertEqual(story["revision"], 3)

    def test_19_combined_world_changes(self):
        self.start([
            operation(
                "add_npc",
                "Алиса",
                1,
                "Связная, ожидающая героя у вокзала.",
            ),
            operation(
                "add_item",
                "Запечатанный конверт",
                1,
                "Внутри находится важное донесение.",
            ),
            quest(120),
            event(90),
        ])

        characters, items = self.get_world_counts()

        self.assertEqual(characters, 1)
        self.assertEqual(items, 1)
        self.assertEqual(len(self.get_quests()), 1)
        self.assertEqual(len(self.get_events()), 1)

        self.regenerate([])

        characters, items = self.get_world_counts()

        self.assertEqual(characters, 0)
        self.assertEqual(items, 0)
        self.assertEqual(len(self.get_quests()), 0)
        self.assertEqual(len(self.get_events()), 0)

    def test_20_transaction_rollback(self):
        self.start([
            quest(120),
            event(90),
        ])

        original_quest = self.get_quests()[0]
        original_event = self.get_events()[0]
        original_story = self.get_story()

        with patch.object(
            timeline_changes,
            "apply_timeline_change",
            side_effect=RuntimeError(
                "Intentional timeline rollback test"
            ),
        ):
            with self.assertRaises(stories.StoryError):
                self.regenerate([
                    quest(180),
                    event(120),
                ])

        quests = self.get_quests()
        events = self.get_events()
        story = self.get_story()

        self.assertEqual(len(quests), 1)
        self.assertEqual(len(events), 1)

        self.assertEqual(
            quests[0]["id"],
            original_quest["id"],
        )

        self.assertEqual(
            events[0]["id"],
            original_event["id"],
        )

        self.assertEqual(
            story["revision"],
            original_story["revision"],
        )

        self.assertEqual(
            story["game_minutes"],
            original_story["game_minutes"],
        )

        self.assertEqual(
            story["total_turns"],
            original_story["total_turns"],
        )

    def test_21_zero_elapsed_time(self):
        self.start([
            quest(60),
            event(30),
        ], elapsed=0)

        quests = self.get_quests()
        events = self.get_events()

        self.assertEqual(len(quests), 1)
        self.assertEqual(len(events), 1)

        self.assertEqual(
            quests[0]["deadline_game_minutes"],
            60,
        )

        self.assertEqual(
            events[0]["scheduled_game_minutes"],
            30,
        )

        self.assertEqual(
            self.get_story()["game_minutes"],
            0,
        )

    def test_22_story_isolation(self):
        original_story_id = self.story_id

        self.start([
            quest(120),
            event(90),
        ])

        original_quest = self.get_quests()[0]
        original_event = self.get_events()[0]

        second_story = stories.create_story(
            self.user_id,
            title="Другая независимая история",
            genre="adventure",
        )

        self.story_id = second_story["id"]

        self.assertEqual(len(self.get_quests()), 0)
        self.assertEqual(len(self.get_events()), 0)

        self.start([
            quest(240),
            event(180),
        ])

        self.assertEqual(len(self.get_quests()), 1)
        self.assertEqual(len(self.get_events()), 1)

        self.regenerate([])

        self.assertEqual(len(self.get_quests()), 0)
        self.assertEqual(len(self.get_events()), 0)

        self.story_id = original_story_id

        quests = self.get_quests()
        events = self.get_events()

        self.assertEqual(len(quests), 1)
        self.assertEqual(len(events), 1)

        self.assertEqual(
            quests[0]["id"],
            original_quest["id"],
        )

        self.assertEqual(
            events[0]["id"],
            original_event["id"],
        )

        self.assertEqual(
            quests[0]["deadline_game_minutes"],
            135,
        )

        self.assertEqual(
            events[0]["scheduled_game_minutes"],
            105,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
