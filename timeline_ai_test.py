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
import game
import gemini
import stories
import timeline_changes
import usage

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)

from scene import SceneError
from scene_test import sample_scene

from world_scene import (
    WORLD_CHANGE_TYPES,
    get_world_schema,
    parse_world_scene,
)


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


def operation(kind, name, amount, description=None):
    return {
        "type": kind,
        "name": name,
        "description": (
            description
            or "Изменение связано с развитием текущей истории."
        ),
        "amount": amount,
    }


def quest(amount=120, name="Доставить донесение"):
    return operation(
        "add_quest",
        name,
        amount,
        "Передать важное донесение командиру подразделения.",
    )


def event(amount=90, name="Прибытие подкрепления"):
    return operation(
        "schedule_event",
        name,
        amount,
        "К месту встречи должно прибыть подкрепление.",
    )


def progress(amount=50, name="Доставить донесение"):
    return operation(
        "quest_progress",
        name,
        amount,
    )


def complete(name="Доставить донесение"):
    return operation(
        "complete_quest",
        name,
        100,
    )


def fail(name="Доставить донесение"):
    return operation(
        "fail_quest",
        name,
        0,
    )


def scene_payload(changes, elapsed=15):
    data = sample_scene()
    data["world_changes"] = changes
    data["elapsed_minutes"] = elapsed
    return data


def parse_changes(changes):
    return parse_world_scene(
        json.dumps(
            scene_payload(changes),
            ensure_ascii=False,
        )
    )


def mock_response(changes, elapsed=15):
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
    def test_01_schema(self):
        schema = get_world_schema()

        self.assertEqual(len(schema["required"]), 10)
        self.assertIn("world_changes", schema["required"])

        changes = schema["properties"]["world_changes"]

        self.assertEqual(changes["maxItems"], 8)

        types = changes["items"]["properties"]["type"]["enum"]

        self.assertEqual(
            set(types),
            set(WORLD_CHANGE_TYPES),
        )

        self.assertEqual(len(types), 8)

    def test_02_create_quest(self):
        scene = parse_changes([quest()])

        self.assertEqual(
            scene.world_changes[0].type,
            "add_quest",
        )

    def test_03_quest_without_deadline(self):
        scene = parse_changes([quest(0)])

        self.assertEqual(
            scene.world_changes[0].amount,
            0,
        )

    def test_04_progress(self):
        scene = parse_changes([progress(75)])

        self.assertEqual(
            scene.world_changes[0].amount,
            75,
        )

    def test_05_completion(self):
        scene = parse_changes([complete()])

        self.assertEqual(
            scene.world_changes[0].amount,
            100,
        )

    def test_06_failure(self):
        scene = parse_changes([fail()])

        self.assertEqual(
            scene.world_changes[0].type,
            "fail_quest",
        )

    def test_07_schedule_event(self):
        scene = parse_changes([event(1440)])

        self.assertEqual(
            scene.world_changes[0].amount,
            1440,
        )

    def test_08_negative_deadline(self):
        with self.assertRaises(SceneError):
            parse_changes([quest(-1)])

    def test_09_invalid_progress(self):
        for value in (0, 100, 101, -1):
            with self.subTest(value=value):
                with self.assertRaises(SceneError):
                    parse_changes([progress(value)])

    def test_10_invalid_event_delay(self):
        for value in (0, -1, 5_256_001):
            with self.subTest(value=value):
                with self.assertRaises(SceneError):
                    parse_changes([event(value)])

    def test_11_invalid_completion(self):
        with self.assertRaises(SceneError):
            parse_changes([
                operation(
                    "complete_quest",
                    "Найти ключ",
                    50,
                )
            ])

    def test_12_invalid_failure(self):
        with self.assertRaises(SceneError):
            parse_changes([
                operation(
                    "fail_quest",
                    "Найти ключ",
                    100,
                )
            ])

    def test_13_conflicting_quest_changes(self):
        with self.assertRaises(SceneError):
            parse_changes([
                progress(40),
                complete(),
            ])

    def test_14_duplicate_quests(self):
        with self.assertRaises(SceneError):
            parse_changes([
                quest(),
                quest(name="доставить донесение"),
            ])

    def test_15_unknown_operation(self):
        with self.assertRaises(SceneError):
            parse_changes([
                operation(
                    "delete_everything",
                    "Неизвестная операция",
                    1,
                )
            ])

    def test_16_hidden_changes(self):
        scene = parse_changes([quest(), event()])

        self.assertNotIn(
            "world_changes",
            scene.public_data(),
        )

        self.assertIn(
            "world_changes",
            scene.storage_data(),
        )

    def test_17_old_scene_compatibility(self):
        data = sample_scene()

        scene = parse_world_scene(
            json.dumps(data, ensure_ascii=False)
        )

        self.assertEqual(scene.world_changes, [])

    def test_18_boolean_amount(self):
        change = quest()
        change["amount"] = True

        with self.assertRaises(SceneError):
            parse_changes([change])

    def test_19_too_many_operations(self):
        changes = [
            quest(name=f"Задание номер {index}")
            for index in range(9)
        ]

        with self.assertRaises(SceneError):
            parse_changes(changes)

    def test_20_mixed_operations(self):
        scene = parse_changes([
            quest(),
            event(),
            operation("add_npc", "Алиса", 1),
            operation("add_item", "Карта", 1),
        ])

        self.assertEqual(len(scene.world_changes), 4)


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
            title="Испытание хронологии",
            genre="historical",
        )

        self.story_id = self.story["id"]

        limits = {
            "daily_ai_limit": 100,
            "ai_requests_per_minute": 100,
            "action_cooldown_seconds": 0,
        }

        self.limits_patch = patch.object(
            usage,
            "get_user_limits",
            return_value=limits,
        )

        self.limits_patch.start()
        self.addCleanup(self.limits_patch.stop)

    def start(self, changes, elapsed=15):
        with patch.object(
            gemini,
            "request_generation",
            return_value=mock_response(changes, elapsed),
        ):
            return game.start_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Начинай историю 22 июня 1941 года.",
            )

    def continue_turn(self, changes, revision, elapsed=15):
        with patch.object(
            gemini,
            "request_generation",
            return_value=mock_response(changes, elapsed),
        ):
            return game.continue_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Продолжаю путь к месту назначения.",
                revision,
            )

    def regenerate(self, changes, revision, elapsed=15):
        with patch.object(
            gemini,
            "request_generation",
            return_value=mock_response(changes, elapsed),
        ):
            return game.regenerate_game(
                self.user_id,
                self.story_id,
                uuid4(),
                revision,
            )

    def get_quests(self):
        with db() as conn:
            return conn.execute(
                """
                SELECT *
                FROM rpg_quests
                WHERE story_id = %s
                ORDER BY created_at, id
                """,
                (self.story_id,),
            ).fetchall()

    def get_events(self):
        with db() as conn:
            return conn.execute(
                """
                SELECT *
                FROM rpg_events
                WHERE story_id = %s
                ORDER BY scheduled_game_minutes, id
                """,
                (self.story_id,),
            ).fetchall()

    def test_01_automatic_quest(self):
        result = self.start([quest()])

        rows = self.get_quests()

        self.assertEqual(result["revision"], 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "active")
        self.assertEqual(rows[0]["progress"], 0)
        self.assertEqual(rows[0]["started_turn"], 1)

        self.assertEqual(
            rows[0]["deadline_game_minutes"],
            135,
        )

    def test_02_automatic_event(self):
        self.start([event()])

        rows = self.get_events()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "pending")

        self.assertEqual(
            rows[0]["scheduled_game_minutes"],
            105,
        )

    def test_03_create_both(self):
        self.start([quest(), event()])

        self.assertEqual(len(self.get_quests()), 1)
        self.assertEqual(len(self.get_events()), 1)

    def test_04_no_deadline(self):
        self.start([quest(0)])

        self.assertIsNone(
            self.get_quests()[0]["deadline_game_minutes"]
        )

    def test_05_progress(self):
        self.start([quest()])
        self.continue_turn([progress(45)], 1)

        row = self.get_quests()[0]

        self.assertEqual(row["progress"], 45)
        self.assertEqual(row["status"], "active")

    def test_06_progress_not_decreased(self):
        self.start([quest()])
        self.continue_turn([progress(70)], 1)
        self.continue_turn([progress(20)], 2)

        self.assertEqual(
            self.get_quests()[0]["progress"],
            70,
        )

    def test_07_complete(self):
        self.start([quest()])
        self.continue_turn([complete()], 1)

        row = self.get_quests()[0]

        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["progress"], 100)
        self.assertEqual(row["completed_turn"], 2)

    def test_08_fail(self):
        self.start([quest()])
        self.continue_turn([fail()], 1)

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

    def test_09_duplicate_quest(self):
        self.start([quest()])
        self.continue_turn([quest()], 1)

        self.assertEqual(len(self.get_quests()), 1)

    def test_10_unknown_quest(self):
        self.start([])
        self.continue_turn([progress(50)], 1)

        self.assertEqual(self.get_quests(), [])

    def test_11_regenerate_removes_quest(self):
        self.start([quest()])

        result = self.regenerate([], 1)

        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["turn_number"], 1)
        self.assertEqual(self.get_quests(), [])

    def test_12_regenerate_removes_event(self):
        self.start([event()])
        self.regenerate([], 1)

        self.assertEqual(self.get_events(), [])

    def test_13_regenerate_restores_progress(self):
        self.start([quest()])
        self.continue_turn([progress(60)], 1)
        self.regenerate([progress(30)], 2)

        row = self.get_quests()[0]

        self.assertEqual(row["progress"], 30)
        self.assertEqual(row["status"], "active")

    def test_14_regenerate_completion(self):
        self.start([quest()])
        self.continue_turn([progress(35)], 1)
        self.continue_turn([complete()], 2)

        self.assertEqual(
            self.get_quests()[0]["status"],
            "completed",
        )

        self.regenerate([], 3)

        row = self.get_quests()[0]

        self.assertEqual(row["progress"], 35)
        self.assertEqual(row["status"], "active")
        self.assertIsNone(row["completed_turn"])

    def test_15_regenerate_failure(self):
        self.start([quest()])
        self.continue_turn([fail()], 1)
        self.regenerate([], 2)

        row = self.get_quests()[0]

        self.assertEqual(row["status"], "active")
        self.assertEqual(row["progress"], 0)

    def test_16_regenerate_event_time(self):
        self.start([event(60)], elapsed=15)

        self.regenerate(
            [event(120)],
            1,
            elapsed=30,
        )

        rows = self.get_events()

        self.assertEqual(len(rows), 1)

        self.assertEqual(
            rows[0]["scheduled_game_minutes"],
            150,
        )

    def test_17_repeated_regeneration(self):
        self.start([quest(), event()])

        self.regenerate(
            [quest(60), event(30)],
            1,
        )

        self.regenerate(
            [quest(180), event(90)],
            2,
        )

        self.assertEqual(len(self.get_quests()), 1)
        self.assertEqual(len(self.get_events()), 1)

        self.assertEqual(
            self.get_quests()[0]["deadline_game_minutes"],
            195,
        )

    def test_18_combined_world(self):
        self.start([
            quest(),
            event(),
            operation("add_npc", "Алиса", 1),
            operation("add_item", "Карта", 1),
        ])

        self.assertEqual(len(self.get_quests()), 1)
        self.assertEqual(len(self.get_events()), 1)

        with db() as conn:
            characters = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_characters
                WHERE story_id = %s
                """,
                (self.story_id,),
            ).fetchone()

            items = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_inventory
                WHERE story_id = %s
                """,
                (self.story_id,),
            ).fetchone()

        self.assertEqual(characters["total"], 1)
        self.assertEqual(items["total"], 1)

        self.regenerate([], 1)

        self.assertEqual(self.get_quests(), [])
        self.assertEqual(self.get_events(), [])

        with db() as conn:
            remaining = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM rpg_characters
                     WHERE story_id = %s) AS characters,
                    (SELECT COUNT(*) FROM rpg_inventory
                     WHERE story_id = %s) AS items
                """,
                (self.story_id, self.story_id),
            ).fetchone()

        self.assertEqual(remaining["characters"], 0)
        self.assertEqual(remaining["items"], 0)

    def test_19_transaction_rollback(self):
        self.start([quest(), event()])

        previous_quest = self.get_quests()[0]
        previous_event = self.get_events()[0]

        with patch.object(
            timeline_changes,
            "apply_timeline_change",
            side_effect=RuntimeError("Simulated failure"),
        ):
            with self.assertRaises(stories.StoryError):
                self.regenerate(
                    [quest(60)],
                    1,
                )

        current_quest = self.get_quests()[0]
        current_event = self.get_events()[0]

        self.assertEqual(
            previous_quest["id"],
            current_quest["id"],
        )

        self.assertEqual(
            previous_event["id"],
            current_event["id"],
        )

        story = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(story["revision"], 1)

    def test_20_zero_elapsed_time(self):
        self.start(
            [quest(60), event(30)],
            elapsed=0,
        )

        self.assertEqual(
            self.get_quests()[0]["deadline_game_minutes"],
            60,
        )

        self.assertEqual(
            self.get_events()[0]["scheduled_game_minutes"],
            30,
        )

    def test_21_story_isolation(self):
        self.start([quest(), event()])

        other_story = stories.create_story(
            self.user_id,
            title="Другая история",
        )

        with db() as conn:
            rows = timeline_changes.find_active_quests(
                conn,
                other_story["id"],
                "Доставить донесение",
            )

            pending = timeline_changes.get_pending_events(
                conn,
                other_story["id"],
            )

        self.assertEqual(rows, [])
        self.assertEqual(pending, [])

    def test_22_unchanged_world(self):
        self.start([])
        self.continue_turn([], 1)

        self.assertEqual(self.get_quests(), [])
        self.assertEqual(self.get_events(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
