import json
import os
import unittest

from copy import deepcopy
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def check_test_environment():
    parsed = urlsplit(os.environ.get("DATABASE_URL", ""))

    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RPG_TEST_MODE") != "true"
        or parsed.scheme != "postgresql"
        or parsed.hostname != "127.0.0.1"
        or parsed.port != 5432
        or parsed.username != "rpg_test"
        or parsed.password != "local_test_password"
        or parsed.path != "/rpg_test_db"
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("Isolated PostgreSQL required.")


check_test_environment()

import auth
import config
import game
import gemini
import savepoints
import stories
import turns
import usage

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)
from game_calendar_test import (
    make_result,
    operation,
)


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


class SavepointTests(unittest.TestCase):

    counter = 1_300_000_000

    def register_player(self):
        type(self).counter += 1

        user_id = type(self).counter

        auth.register_user({
            "id": user_id,
            "first_name": "Игрок",
            "username": f"savepoint_{user_id}",
            "language_code": "ru",
        })

        with db() as conn:
            conn.execute(
                "UPDATE rpg_users "
                "SET access_granted = TRUE, "
                "is_blocked = FALSE, "
                "blocked_until = NULL "
                "WHERE telegram_id = %s",
                (user_id,),
            )

        return user_id

    def setUp(self):
        self.user_id = self.register_player()

        self.story = stories.create_story(
            self.user_id,
            title="Испытание сохранений",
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

    def start(self, changes=None):
        result = make_result(
            elapsed=15,
            changes=changes,
        )

        with patch.object(
            gemini,
            "generate_scene",
            return_value=result,
        ):
            return game.start_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Начинай 1941 год, 22 июня, 03:45.",
            )

    def continue_turn(self, elapsed=30, changes=None):
        story = stories.get_story(
            self.user_id,
            self.story_id,
        )

        result = make_result(
            elapsed=elapsed,
            changes=changes,
        )

        with patch.object(
            gemini,
            "generate_scene",
            return_value=result,
        ):
            return game.continue_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Продолжаю движение.",
                story["revision"],
            )

    def save(self, title="Контрольная точка"):
        return savepoints.create_savepoint(
            self.user_id,
            self.story_id,
            title,
            description="Тестовое сохранение.",
        )

    def listing(self):
        return savepoints.list_savepoints(
            self.user_id,
            self.story_id,
        )

    def raw_snapshot(self, savepoint_id):
        with db() as conn:
            row = savepoints.require_savepoint(
                conn,
                self.story_id,
                savepoint_id,
            )

            return row["snapshot"]

    def test_01_information(self):
        info = savepoints.get_savepoint_info()

        self.assertEqual(info["version"], 1)
        self.assertTrue(info["manual_savepoints"])
        self.assertEqual(len(info["snapshot_tables"]), 7)
        self.assertFalse(info["restore_enabled"])

    def test_02_empty_list(self):
        result = self.listing()

        self.assertEqual(result["items"], [])
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["slots_used"], 0)

    def test_03_empty_story_rejected(self):
        with self.assertRaises(savepoints.SavepointError):
            self.save()

    def test_04_create_savepoint(self):
        self.start()

        saved = self.save()

        self.assertEqual(saved["title"], "Контрольная точка")
        self.assertEqual(saved["turn_number"], 1)
        self.assertEqual(saved["slots_used"], 1)
        self.assertFalse(saved["is_automatic"])

    def test_05_savepoint_calendar(self):
        self.start()

        saved = self.save()

        self.assertEqual(saved["game_minutes"], 15)
        self.assertIn("04:00", saved["game_time"])

        snapshot = self.raw_snapshot(saved["id"])

        self.assertEqual(
            snapshot["story"]["world_settings"]["calendar_start"],
            "1941-06-22T03:45",
        )

    def test_06_messages_saved(self):
        self.start()
        self.continue_turn()

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        self.assertEqual(len(snapshot["messages"]), 4)

        self.assertEqual(
            saved["statistics"]["messages"],
            4,
        )

    def test_07_characters_saved(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        self.assertEqual(len(snapshot["characters"]), 1)

        self.assertEqual(
            snapshot["characters"][0]["name"],
            "Алиса",
        )

    def test_08_relationships_saved(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
            operation("change_sympathy", "Алиса", 4),
        ])

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        relationship = snapshot["relationships"][0]

        self.assertEqual(relationship["trust"], 5)
        self.assertEqual(relationship["sympathy"], 4)

    def test_09_inventory_saved(self):
        self.start([
            operation("add_item", "Карманные часы", 1),
            operation("add_item", "Бутылка воды", 3),
        ])

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        self.assertEqual(len(snapshot["inventory"]), 2)

        quantities = {
            item["name"]: item["quantity"]
            for item in snapshot["inventory"]
        }

        self.assertEqual(quantities["Бутылка воды"], 3)
        self.assertEqual(quantities["Карманные часы"], 1)

    def test_10_quests_saved(self):
        self.start([
            operation("add_quest", "Доставить письмо", 120),
        ])

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        self.assertEqual(len(snapshot["quests"]), 1)

        self.assertEqual(
            snapshot["quests"][0]["deadline_game_minutes"],
            135,
        )

    def test_11_events_saved(self):
        self.start([
            operation("schedule_event", "Встреча", 90),
        ])

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        self.assertEqual(len(snapshot["events"]), 1)

        self.assertEqual(
            snapshot["events"][0]["scheduled_game_minutes"],
            105,
        )

    def test_12_memories_saved(self):
        self.start()

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        self.assertGreater(len(snapshot["memories"]), 0)

        self.assertTrue(
            snapshot["story"]["memory_summary"]
        )

    def test_13_combined_snapshot(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
            operation("add_item", "Ключ", 1),
            operation("add_quest", "Найти дверь", 120),
            operation("schedule_event", "Прибытие гостя", 60),
        ])

        saved = self.save()

        statistics = saved["statistics"]

        self.assertEqual(statistics["characters"], 1)
        self.assertEqual(statistics["relationships"], 1)
        self.assertEqual(statistics["inventory"], 1)
        self.assertEqual(statistics["quests"], 1)
        self.assertEqual(statistics["events"], 1)
        self.assertEqual(statistics["messages"], 2)

    def test_14_savepoint_is_independent(self):
        self.start([
            operation("add_item", "Вода", 5),
        ])

        saved = self.save()

        original = self.raw_snapshot(saved["id"])

        self.continue_turn(
            changes=[
                operation("consume_item", "Вода", 2),
            ]
        )

        current = self.raw_snapshot(saved["id"])

        self.assertEqual(current, original)

        self.assertEqual(
            current["inventory"][0]["quantity"],
            5,
        )

        self.assertEqual(
            current["story"]["total_turns"],
            1,
        )

    def test_15_multiple_savepoints(self):
        self.start()

        self.save("Первое сохранение")

        self.continue_turn()

        self.save("Второе сохранение")

        result = self.listing()

        self.assertEqual(result["total"], 2)

        self.assertEqual(
            {
                item["turn_number"]
                for item in result["items"]
            },
            {1, 2},
        )

    def test_16_get_savepoint(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        result = savepoints.get_savepoint(
            self.user_id,
            self.story_id,
            saved["id"],
        )

        self.assertTrue(result["compatible"])
        self.assertEqual(result["turn_difference"], 1)
        self.assertGreater(result["size_bytes"], 0)

    def test_17_rename_savepoint(self):
        self.start()

        saved = self.save()

        renamed = savepoints.rename_savepoint(
            self.user_id,
            self.story_id,
            saved["id"],
            "Перед важной встречей",
            "Сохранение перед разговором.",
        )

        self.assertEqual(
            renamed["title"],
            "Перед важной встречей",
        )

        self.assertEqual(
            renamed["description"],
            "Сохранение перед разговором.",
        )

    def test_18_delete_requires_confirmation(self):
        self.start()

        saved = self.save()

        with self.assertRaises(savepoints.SavepointError):
            savepoints.delete_savepoint(
                self.user_id,
                self.story_id,
                saved["id"],
            )

        self.assertEqual(self.listing()["total"], 1)

    def test_19_delete_savepoint(self):
        self.start()

        saved = self.save()

        result = savepoints.delete_savepoint(
            self.user_id,
            self.story_id,
            saved["id"],
            confirmed=True,
        )

        self.assertTrue(result["deleted"])
        self.assertEqual(self.listing()["total"], 0)

        story = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(story["total_turns"], 1)

    def test_20_savepoint_limit(self):
        self.start()

        with patch.object(
            savepoints,
            "get_user_limits",
            return_value={"max_savepoints": 2},
        ):
            self.save("Первое")
            self.save("Второе")

            with self.assertRaises(savepoints.SavepointError):
                self.save("Третье")

            self.assertEqual(self.listing()["total"], 2)

    def test_21_other_user_access_denied(self):
        self.start()

        saved = self.save()

        another_user = self.register_player()

        with self.assertRaises(stories.StoryError):
            savepoints.get_savepoint(
                another_user,
                self.story_id,
                saved["id"],
            )

    def test_22_other_user_delete_denied(self):
        self.start()

        saved = self.save()

        another_user = self.register_player()

        with self.assertRaises(stories.StoryError):
            savepoints.delete_savepoint(
                another_user,
                self.story_id,
                saved["id"],
                confirmed=True,
            )

        self.assertEqual(self.listing()["total"], 1)

    def test_23_other_story_rejected(self):
        self.start()

        saved = self.save()

        another = stories.create_story(
            self.user_id,
            title="Другая история",
        )

        with self.assertRaises(savepoints.SavepointError):
            savepoints.get_savepoint(
                self.user_id,
                another["id"],
                saved["id"],
            )

    def test_24_wrong_revision(self):
        self.start()

        with self.assertRaises(savepoints.SavepointError):
            savepoints.create_savepoint(
                self.user_id,
                self.story_id,
                "Устаревшая версия",
                expected_revision=0,
            )

    def test_25_active_turn_rejected(self):
        self.start()

        request_id = uuid4()

        turns.reserve_turn(
            user_id=self.user_id,
            story_id=self.story_id,
            request_id=request_id,
            action="Осматриваюсь.",
            expected_revision=1,
            mode="continue",
        )

        try:
            with self.assertRaises(stories.StoryError):
                self.save()

        finally:
            turns.fail_turn(
                self.user_id,
                self.story_id,
                request_id,
                "TEST_FINISHED",
            )

    def test_26_empty_title(self):
        self.start()

        with self.assertRaises(stories.StoryError):
            self.save("   ")

    def test_27_long_title(self):
        self.start()

        with self.assertRaises(stories.StoryError):
            self.save("А" * 101)

    def test_28_disabled_savepoints(self):
        self.start()

        with patch.object(config, "FEATURE_SAVEPOINTS", False):
            with self.assertRaises(savepoints.SavepointError):
                self.save()

    def test_29_snapshot_size_limit(self):
        self.start()

        with patch.object(
            savepoints,
            "MAX_SNAPSHOT_BYTES",
            10,
        ):
            with self.assertRaises(savepoints.SavepointError):
                self.save()

        self.assertEqual(self.listing()["total"], 0)

    def test_30_invalid_snapshot_version(self):
        self.start()

        saved = self.save()

        snapshot = deepcopy(
            self.raw_snapshot(saved["id"])
        )

        snapshot["version"] = 999

        with self.assertRaises(savepoints.SavepointError):
            savepoints.validate_savepoint_snapshot(
                snapshot,
                self.story,
            )

    def test_31_invalid_snapshot_owner(self):
        self.start()

        saved = self.save()

        snapshot = deepcopy(
            self.raw_snapshot(saved["id"])
        )

        snapshot["owner_id"] = 99999999

        with self.assertRaises(savepoints.SavepointError):
            savepoints.validate_savepoint_snapshot(
                snapshot,
                self.story,
            )

    def test_32_invalid_message_story(self):
        self.start()

        saved = self.save()

        snapshot = deepcopy(
            self.raw_snapshot(saved["id"])
        )

        snapshot["messages"][0]["story_id"] = str(uuid4())

        with self.assertRaises(savepoints.SavepointError):
            savepoints.validate_savepoint_snapshot(
                snapshot,
                self.story,
            )

    def test_33_public_data_hides_snapshot(self):
        self.start()

        saved = self.save()

        listing = self.listing()

        serialized = json.dumps(
            [saved, listing],
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn('"snapshot"', serialized)
        self.assertNotIn("world_undo", serialized)
        self.assertNotIn("timeline_undo", serialized)
        self.assertNotIn("before_turn", serialized)

    def test_34_savepoint_does_not_change_story(self):
        self.start()

        before = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.save()

        after = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(before, after)

    def test_35_transaction_rollback(self):
        self.start()

        with patch.object(
            savepoints,
            "public_savepoint",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.save()

        self.assertEqual(self.listing()["total"], 0)

    def test_36_json_roundtrip(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("add_item", "Ключ", 1),
            operation("schedule_event", "Встреча", 60),
        ])

        saved = self.save()

        snapshot = self.raw_snapshot(saved["id"])

        restored = json.loads(
            json.dumps(
                snapshot,
                ensure_ascii=False,
                allow_nan=False,
            )
        )

        validated = savepoints.validate_savepoint_snapshot(
            restored,
            self.story,
        )

        self.assertEqual(validated, snapshot)


if __name__ == "__main__":
    unittest.main(verbosity=2)
