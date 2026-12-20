import json
import unittest

from unittest.mock import patch
from uuid import uuid4

import savepoints_test as fixtures

import game
import gemini
import restore_storage
import savepoint_restore as restore
import savepoints
import stories
import turns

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


class RestoreTests(unittest.TestCase):

    counter = 1_400_000_000

    register_player = fixtures.SavepointTests.register_player
    setUp = fixtures.SavepointTests.setUp
    start = fixtures.SavepointTests.start
    continue_turn = fixtures.SavepointTests.continue_turn
    save = fixtures.SavepointTests.save
    listing = fixtures.SavepointTests.listing
    raw_snapshot = fixtures.SavepointTests.raw_snapshot

    def get_story(self):
        return stories.get_story(
            self.user_id,
            self.story_id,
        )

    def load(self, saved, confirmed=True):
        return restore.restore_savepoint(
            self.user_id,
            self.story_id,
            saved["id"],
            self.get_story()["revision"],
            confirmed=confirmed,
        )

    def capture(self):
        with db() as conn:
            story = stories.require_story(
                conn,
                self.user_id,
                self.story_id,
                lock=True,
            )

            return savepoints.build_savepoint_snapshot(
                conn,
                story,
            )

    def regenerate(self, elapsed=5):
        current = self.get_story()

        result = make_result(elapsed=elapsed)

        with patch.object(
            gemini,
            "generate_scene",
            return_value=result,
        ):
            return game.regenerate_game(
                self.user_id,
                self.story_id,
                uuid4(),
                current["revision"],
            )

    def test_01_information(self):
        info = restore.get_restore_info()

        self.assertTrue(info["restore_enabled"])
        self.assertTrue(info["automatic_backup"])
        self.assertTrue(info["confirmation_required"])
        self.assertEqual(len(info["restore_tables"]), 7)

    def test_02_preview(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        preview = restore.preview_savepoint_restore(
            self.user_id,
            self.story_id,
            saved["id"],
        )

        self.assertEqual(preview["current"]["turn_number"], 2)
        self.assertEqual(preview["target"]["turn_number"], 1)
        self.assertEqual(preview["turn_difference"], 1)

        self.assertEqual(
            preview["time_difference_minutes"],
            30,
        )

    def test_03_preview_does_not_change_story(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        before = self.capture()

        restore.preview_savepoint_restore(
            self.user_id,
            self.story_id,
            saved["id"],
        )

        self.assertEqual(self.capture(), before)

    def test_04_restore_turn(self):
        self.start()

        saved = self.save()

        self.continue_turn()
        self.continue_turn()

        result = self.load(saved)

        self.assertTrue(result["restored"])
        self.assertEqual(result["turn_number"], 1)
        self.assertEqual(self.get_story()["total_turns"], 1)

    def test_05_restore_calendar(self):
        self.start()

        saved = self.save()

        self.continue_turn(elapsed=180)

        result = self.load(saved)

        self.assertEqual(result["game_minutes"], 15)
        self.assertIn("04:00", result["game_time"])

        story = self.get_story()

        self.assertEqual(
            story["world_settings"]["calendar_start"],
            "1941-06-22T03:45",
        )

    def test_06_restore_messages(self):
        self.start()

        saved = self.save()

        original = self.raw_snapshot(saved["id"])

        self.continue_turn()
        self.continue_turn()

        self.load(saved)

        restored = self.capture()

        self.assertEqual(
            restored["messages"],
            original["messages"],
        )

    def test_07_restore_characters(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        saved = self.save()

        self.continue_turn(
            changes=[
                operation("add_npc", "Виктор", 1),
            ]
        )

        self.load(saved)

        restored = self.capture()

        self.assertEqual(len(restored["characters"]), 1)

        self.assertEqual(
            restored["characters"][0]["name"],
            "Алиса",
        )

    def test_08_restore_relationships(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
        ])

        saved = self.save()

        self.continue_turn(
            changes=[
                operation("change_trust", "Алиса", 7),
                operation("change_affection", "Алиса", 4),
            ]
        )

        self.load(saved)

        relationship = self.capture()["relationships"][0]

        self.assertEqual(relationship["trust"], 5)
        self.assertEqual(relationship["affection"], 0)

    def test_09_restore_inventory(self):
        self.start([
            operation("add_item", "Вода", 5),
        ])

        saved = self.save()

        self.continue_turn(
            changes=[
                operation("consume_item", "Вода", 3),
            ]
        )

        self.load(saved)

        inventory = self.capture()["inventory"]

        self.assertEqual(len(inventory), 1)
        self.assertEqual(inventory[0]["quantity"], 5)

    def test_10_restore_deleted_item(self):
        self.start([
            operation("add_item", "Старинный ключ", 1),
        ])

        saved = self.save()

        self.continue_turn(
            changes=[
                operation("lose_item", "Старинный ключ", 1),
            ]
        )

        self.assertEqual(len(self.capture()["inventory"]), 0)

        self.load(saved)

        self.assertEqual(len(self.capture()["inventory"]), 1)

    def test_11_restore_expired_quest(self):
        self.start([
            operation("add_quest", "Доставить письмо", 60),
        ])

        saved = self.save()

        self.continue_turn(elapsed=90)

        self.assertEqual(
            self.capture()["quests"][0]["status"],
            "failed",
        )

        self.load(saved)

        quest = self.capture()["quests"][0]

        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["deadline_game_minutes"], 75)

    def test_12_restore_completed_event(self):
        self.start([
            operation("schedule_event", "Начало встречи", 60),
        ])

        saved = self.save()

        self.continue_turn(elapsed=90)

        self.assertEqual(
            self.capture()["events"][0]["status"],
            "completed",
        )

        self.load(saved)

        event = self.capture()["events"][0]

        self.assertEqual(event["status"], "pending")
        self.assertIsNone(event["processed_at"])

    def test_13_restore_memories(self):
        self.start()

        saved = self.save()

        original = self.raw_snapshot(saved["id"])

        self.continue_turn()
        self.continue_turn()

        self.load(saved)

        current = self.capture()

        self.assertEqual(
            current["memories"],
            original["memories"],
        )

        self.assertEqual(
            current["story"]["memory_summary"],
            original["story"]["memory_summary"],
        )

    def test_14_restore_complete_world(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
            operation("add_item", "Часы", 1),
            operation("add_quest", "Найти письмо", 60),
            operation("schedule_event", "Встреча", 90),
        ])

        saved = self.save()

        original = self.raw_snapshot(saved["id"])

        self.continue_turn(
            elapsed=120,
            changes=[
                operation("lose_item", "Часы", 1),
                operation("change_trust", "Алиса", -3),
                operation("add_npc", "Виктор", 1),
            ],
        )

        self.load(saved)

        restored = self.capture()

        for key in savepoints.SNAPSHOT_TABLES:
            with self.subTest(table=key):
                self.assertEqual(
                    restored[key],
                    original[key],
                )

    def test_15_revision_increases(self):
        self.start()

        saved = self.save()

        self.continue_turn()
        self.continue_turn()

        previous = self.get_story()["revision"]

        result = self.load(saved)

        self.assertEqual(
            result["revision"],
            previous + 1,
        )

    def test_16_continue_after_restore(self):
        self.start()

        saved = self.save()

        self.continue_turn(elapsed=120)

        self.load(saved)

        self.continue_turn(elapsed=10)

        story = self.get_story()

        self.assertEqual(story["total_turns"], 2)
        self.assertEqual(story["game_minutes"], 25)

    def test_17_regenerate_after_restore(self):
        self.start()

        self.continue_turn(elapsed=30)

        saved = self.save()

        self.continue_turn(elapsed=90)

        self.load(saved)

        result = self.regenerate(elapsed=10)

        self.assertEqual(result["turn_number"], 2)
        self.assertEqual(result["game_minutes"], 25)

    def test_18_manual_savepoints_preserved(self):
        self.start()

        first = self.save("Первая точка")

        self.continue_turn()

        self.save("Вторая точка")

        self.load(first)

        listing = self.listing()

        self.assertEqual(listing["total"], 2)

    def test_19_missing_confirmation(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        with self.assertRaises(restore.RestoreError):
            self.load(saved, confirmed=False)

        self.assertEqual(self.get_story()["total_turns"], 2)

    def test_20_wrong_revision(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        with self.assertRaises(stories.StoryError):
            restore.restore_savepoint(
                self.user_id,
                self.story_id,
                saved["id"],
                expected_revision=1,
                confirmed=True,
            )

    def test_21_other_user_denied(self):
        self.start()

        saved = self.save()

        another_user = self.register_player()

        with self.assertRaises(stories.StoryError):
            restore.restore_savepoint(
                another_user,
                self.story_id,
                saved["id"],
                expected_revision=1,
                confirmed=True,
            )

    def test_22_missing_savepoint(self):
        self.start()

        with self.assertRaises(stories.StoryError):
            restore.restore_savepoint(
                self.user_id,
                self.story_id,
                uuid4(),
                expected_revision=1,
                confirmed=True,
            )

    def test_23_busy_story_rejected(self):
        self.start()

        saved = self.save()

        request_id = uuid4()

        turns.reserve_turn(
            user_id=self.user_id,
            story_id=self.story_id,
            request_id=request_id,
            action="Продолжаю.",
            expected_revision=1,
            mode="continue",
        )

        try:
            with self.assertRaises(stories.StoryError):
                self.load(saved)

        finally:
            turns.fail_turn(
                self.user_id,
                self.story_id,
                request_id,
                "TEST_FINISHED",
            )

    def test_24_transaction_rollback(self):
        self.start([
            operation("add_item", "Ключ", 1),
        ])

        saved = self.save()

        self.continue_turn()

        original = self.capture()

        with patch.object(
            restore_storage,
            "restore_story_rows",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.load(saved)

        self.assertEqual(self.capture(), original)

    def test_25_failure_after_insertion(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        saved = self.save()

        self.continue_turn()

        original = self.capture()

        with patch.object(
            restore_storage,
            "verify_restored_rows",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.load(saved)

        self.assertEqual(self.capture(), original)

    def test_26_story_isolation(self):
        self.start()

        saved = self.save()

        another = stories.create_story(
            self.user_id,
            title="Независимая история",
        )

        original_id = self.story_id

        self.story_id = another["id"]

        self.start([
            operation("add_item", "Книга", 1),
        ])

        other_before = self.capture()

        self.story_id = original_id

        self.continue_turn()
        self.load(saved)

        self.story_id = another["id"]

        self.assertEqual(self.capture(), other_before)

    def test_27_public_result_hides_internal_data(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        result = self.load(saved)

        serialized = json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn("world_undo", serialized)
        self.assertNotIn("timeline_undo", serialized)
        self.assertNotIn("before_turn", serialized)
        self.assertNotIn('"snapshot"', serialized)

    def test_28_account_statistics_preserved(self):
        self.start()

        saved = self.save()

        self.continue_turn()
        self.continue_turn()

        def statistics():
            with db() as conn:
                return conn.execute(
                    "SELECT total_turns, total_stories "
                    "FROM rpg_users "
                    "WHERE telegram_id = %s",
                    (self.user_id,),
                ).fetchone()

        before = statistics()

        self.load(saved)

        self.assertEqual(statistics(), before)

    def test_29_ai_usage_preserved(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        def usage_count():
            with db() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS total "
                    "FROM rpg_ai_usage "
                    "WHERE user_id = %s",
                    (self.user_id,),
                ).fetchone()

                return row["total"]

        before = usage_count()

        self.load(saved)

        self.assertEqual(usage_count(), before)

    def test_30_repeated_load(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        for _ in range(3):
            result = self.load(saved)

            self.assertEqual(result["turn_number"], 1)
            self.assertEqual(result["game_minutes"], 15)

        self.assertEqual(
            len(self.capture()["messages"]),
            2,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
