import json
import unittest

from unittest.mock import patch
from uuid import uuid4

import restore_test as fixtures

import restore_storage
import savepoint_restore as restore
import savepoints
import stories

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)
from game_calendar_test import operation


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


class RecoveryTests(unittest.TestCase):

    counter = 1_500_000_000

    register_player = fixtures.RestoreTests.register_player
    setUp = fixtures.RestoreTests.setUp
    start = fixtures.RestoreTests.start
    continue_turn = fixtures.RestoreTests.continue_turn
    save = fixtures.RestoreTests.save
    listing = fixtures.RestoreTests.listing
    raw_snapshot = fixtures.RestoreTests.raw_snapshot
    get_story = fixtures.RestoreTests.get_story
    load = fixtures.RestoreTests.load
    capture = fixtures.RestoreTests.capture
    regenerate = fixtures.RestoreTests.regenerate

    def recovery_status(self):
        return restore.get_recovery_status(
            self.user_id,
            self.story_id,
        )

    def undo(self, recovery_id, confirmed=True):
        return restore.undo_last_restore(
            self.user_id,
            self.story_id,
            recovery_id,
            expected_revision=self.get_story()["revision"],
            confirmed=confirmed,
        )

    def recovery_count(self):
        with db() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS total "
                "FROM rpg_savepoints "
                "WHERE story_id = %s "
                "AND is_automatic = TRUE "
                "AND snapshot->>'recovery_kind' = %s",
                (
                    self.story_id,
                    restore_storage.RECOVERY_KIND,
                ),
            ).fetchone()

            return row["total"]

    def prepare_recovery(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("add_item", "Вода", 5),
            operation("add_quest", "Доставить письмо", 60),
            operation("schedule_event", "Встреча", 60),
        ])

        saved = self.save()

        self.continue_turn(
            elapsed=90,
            changes=[
                operation("change_trust", "Алиса", 5),
                operation("consume_item", "Вода", 2),
            ],
        )

        original = self.capture()

        loaded = self.load(saved)

        return saved, loaded, original

    def test_01_no_recovery_initially(self):
        self.start()

        status = self.recovery_status()

        self.assertFalse(status["available"])
        self.assertIsNone(status["recovery"])

    def test_02_backup_created(self):
        _, loaded, _ = self.prepare_recovery()

        status = self.recovery_status()

        self.assertTrue(status["available"])
        self.assertTrue(loaded["recovery_available"])

        self.assertEqual(
            status["recovery"]["id"],
            loaded["recovery_id"],
        )

    def test_03_only_one_backup(self):
        saved, _, _ = self.prepare_recovery()

        self.load(saved)
        self.load(saved)

        self.assertEqual(self.recovery_count(), 1)

    def test_04_backup_not_in_manual_list(self):
        self.prepare_recovery()

        listing = self.listing()

        self.assertEqual(listing["total"], 1)
        self.assertEqual(listing["slots_used"], 1)

    def test_05_restore_original_world(self):
        _, loaded, original = self.prepare_recovery()

        result = self.undo(
            loaded["recovery_id"]
        )

        self.assertTrue(result["success"])
        self.assertTrue(result["recovery"])

        restored = self.capture()

        for key in savepoints.SNAPSHOT_TABLES:
            with self.subTest(table=key):
                self.assertEqual(
                    restored[key],
                    original[key],
                )

    def test_06_restore_original_clock(self):
        _, loaded, original = self.prepare_recovery()

        result = self.undo(
            loaded["recovery_id"]
        )

        self.assertEqual(
            result["game_minutes"],
            original["story"]["game_minutes"],
        )

        self.assertEqual(
            result["game_time"],
            original["story"]["game_time"],
        )

    def test_07_restore_original_inventory(self):
        _, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        inventory = self.capture()["inventory"]

        self.assertEqual(inventory[0]["quantity"], 3)

    def test_08_restore_original_relationship(self):
        _, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        relationships = self.capture()["relationships"]

        self.assertEqual(relationships[0]["trust"], 5)

    def test_09_restore_original_consequences(self):
        _, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        world = self.capture()

        self.assertEqual(
            world["quests"][0]["status"],
            "failed",
        )

        self.assertEqual(
            world["events"][0]["status"],
            "completed",
        )

    def test_10_backup_removed_after_undo(self):
        _, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        self.assertEqual(self.recovery_count(), 0)

        self.assertFalse(
            self.recovery_status()["available"]
        )

    def test_11_repeated_undo_rejected(self):
        _, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        with self.assertRaises(restore.RestoreError):
            self.undo(loaded["recovery_id"])

    def test_12_confirmation_required(self):
        _, loaded, _ = self.prepare_recovery()

        with self.assertRaises(restore.RestoreError):
            self.undo(
                loaded["recovery_id"],
                confirmed=False,
            )

        self.assertTrue(
            self.recovery_status()["available"]
        )

    def test_13_wrong_recovery_identifier(self):
        self.prepare_recovery()

        with self.assertRaises(restore.RestoreError):
            self.undo(uuid4())

    def test_14_recovery_expires_after_new_turn(self):
        _, loaded, _ = self.prepare_recovery()

        self.continue_turn(elapsed=10)

        status = self.recovery_status()

        self.assertFalse(status["available"])

        with self.assertRaises(restore.RestoreError):
            self.undo(loaded["recovery_id"])

    def test_15_wrong_revision_rejected(self):
        _, loaded, _ = self.prepare_recovery()

        with self.assertRaises(stories.StoryError):
            restore.undo_last_restore(
                self.user_id,
                self.story_id,
                loaded["recovery_id"],
                expected_revision=1,
                confirmed=True,
            )

    def test_16_other_user_denied(self):
        _, loaded, _ = self.prepare_recovery()

        other_user = self.register_player()

        with self.assertRaises(stories.StoryError):
            restore.undo_last_restore(
                other_user,
                self.story_id,
                loaded["recovery_id"],
                expected_revision=loaded["revision"],
                confirmed=True,
            )

    def test_17_failed_undo_rolls_back(self):
        _, loaded, _ = self.prepare_recovery()

        before = self.capture()

        with patch.object(
            restore_storage,
            "delete_recovery_copy",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.undo(loaded["recovery_id"])

        self.assertEqual(self.capture(), before)

        self.assertTrue(
            self.recovery_status()["available"]
        )

    def test_18_failed_load_preserves_previous_backup(self):
        saved, loaded, _ = self.prepare_recovery()

        with patch.object(
            restore_storage,
            "apply_snapshot",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.load(saved)

        status = self.recovery_status()

        self.assertEqual(
            status["recovery"]["id"],
            loaded["recovery_id"],
        )

    def test_19_recovery_increases_revision(self):
        _, loaded, _ = self.prepare_recovery()

        result = self.undo(
            loaded["recovery_id"]
        )

        self.assertEqual(
            result["revision"],
            loaded["revision"] + 1,
        )

    def test_20_continue_after_recovery(self):
        _, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        self.continue_turn(elapsed=15)

        story = self.get_story()

        self.assertEqual(story["total_turns"], 3)
        self.assertEqual(story["game_minutes"], 120)

    def test_21_regeneration_after_recovery(self):
        _, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        result = self.regenerate(elapsed=10)

        self.assertEqual(result["turn_number"], 2)
        self.assertEqual(result["game_minutes"], 25)

        current = self.capture()

        self.assertEqual(
            current["events"][0]["status"],
            "pending",
        )

        self.assertEqual(
            current["quests"][0]["status"],
            "active",
        )

    def test_22_recovery_public_data(self):
        self.prepare_recovery()

        status = self.recovery_status()

        serialized = json.dumps(
            status,
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn('"snapshot"', serialized)
        self.assertNotIn("world_undo", serialized)
        self.assertNotIn("timeline_undo", serialized)
        self.assertNotIn("before_turn", serialized)

    def test_23_manual_savepoint_remains(self):
        saved, loaded, _ = self.prepare_recovery()

        self.undo(loaded["recovery_id"])

        listing = self.listing()

        self.assertEqual(listing["total"], 1)

        self.assertEqual(
            listing["items"][0]["id"],
            saved["id"],
        )

    def test_24_old_backup_identifier_rejected(self):
        saved, loaded, _ = self.prepare_recovery()

        replacement = self.load(saved)

        self.assertNotEqual(
            loaded["recovery_id"],
            replacement["recovery_id"],
        )

        with self.assertRaises(restore.RestoreError):
            self.undo(loaded["recovery_id"])

        self.assertTrue(
            self.recovery_status()["available"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
