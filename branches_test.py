import json
import unittest

from unittest.mock import patch
from uuid import uuid4

import restore_test as fixtures

import branch_storage
import config
import savepoints
import stories
import story_branches as branches
import turns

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


class BranchTests(unittest.TestCase):

    counter = 1_600_000_000

    register_player = fixtures.RestoreTests.register_player
    setUp = fixtures.RestoreTests.setUp
    start = fixtures.RestoreTests.start
    continue_turn = fixtures.RestoreTests.continue_turn
    save = fixtures.RestoreTests.save
    listing = fixtures.RestoreTests.listing
    get_story = fixtures.RestoreTests.get_story
    capture = fixtures.RestoreTests.capture
    regenerate = fixtures.RestoreTests.regenerate
    load = fixtures.RestoreTests.load

    def create_branch(
        self,
        title="Альтернативная история",
        savepoint_id=None,
    ):
        story = self.get_story()

        return branches.create_branch(
            self.user_id,
            self.story_id,
            title,
            expected_revision=story["revision"],
            savepoint_id=savepoint_id,
        )

    def capture_branch(self, branch_id):
        original_id = self.story_id

        try:
            self.story_id = branch_id
            return self.capture()
        finally:
            self.story_id = original_id

    def get_branch_story(self, branch_id):
        return stories.get_story(
            self.user_id,
            branch_id,
        )

    def test_01_information(self):
        info = branches.get_branch_info()

        self.assertTrue(info["enabled"])
        self.assertTrue(info["from_current_story"])
        self.assertTrue(info["from_manual_savepoint"])
        self.assertTrue(info["nested_branches"])

    def test_02_empty_story_rejected(self):
        with self.assertRaises(branches.BranchError):
            self.create_branch()

    def test_03_create_branch(self):
        self.start()

        result = self.create_branch()

        self.assertTrue(result["success"])

        self.assertNotEqual(
            result["branch"]["id"],
            str(self.story_id),
        )

        self.assertEqual(
            result["branch"]["parent_story_id"],
            str(self.story_id),
        )

    def test_04_original_preserved(self):
        self.start()

        before = self.capture()

        self.create_branch()

        self.assertEqual(self.capture(), before)

    def test_05_calendar_copied(self):
        self.start()

        self.continue_turn(elapsed=60)

        result = self.create_branch()

        branch = self.get_branch_story(
            result["branch"]["id"]
        )

        self.assertEqual(branch["game_minutes"], 75)

        self.assertEqual(
            branch["world_settings"]["calendar_start"],
            "1941-06-22T03:45",
        )

        self.assertIn("05:00", branch["game_time"])

    def test_06_messages_copied(self):
        self.start()
        self.continue_turn()

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        original = self.capture()

        self.assertEqual(len(branch["messages"]), 4)

        for source, copied in zip(
            original["messages"],
            branch["messages"],
        ):
            self.assertNotEqual(source["id"], copied["id"])
            self.assertEqual(source["content"], copied["content"])
            self.assertEqual(source["role"], copied["role"])

    def test_07_characters_copied(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        original = self.capture()

        self.assertEqual(
            branch["characters"][0]["name"],
            "Алиса",
        )

        self.assertNotEqual(
            original["characters"][0]["id"],
            branch["characters"][0]["id"],
        )

    def test_08_relationships_remapped(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
            operation("change_respect", "Алиса", 4),
        ])

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        character = branch["characters"][0]
        relationship = branch["relationships"][0]

        self.assertEqual(
            relationship["character_id"],
            character["id"],
        )

        self.assertEqual(relationship["trust"], 5)
        self.assertEqual(relationship["respect"], 4)

    def test_09_inventory_copied(self):
        self.start([
            operation("add_item", "Вода", 5),
        ])

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        original = self.capture()

        self.assertEqual(
            branch["inventory"][0]["quantity"],
            5,
        )

        self.assertNotEqual(
            original["inventory"][0]["id"],
            branch["inventory"][0]["id"],
        )

    def test_10_quests_copied(self):
        self.start([
            operation("add_quest", "Доставить письмо", 120),
        ])

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        quest = branch["quests"][0]

        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["deadline_game_minutes"], 135)

    def test_11_events_copied(self):
        self.start([
            operation("schedule_event", "Встреча", 60),
        ])

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        event = branch["events"][0]

        self.assertEqual(event["status"], "pending")
        self.assertEqual(event["scheduled_game_minutes"], 75)

    def test_12_memories_copied(self):
        self.start()

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        original = self.capture()

        self.assertEqual(
            len(branch["memories"]),
            len(original["memories"]),
        )

        self.assertEqual(
            branch["story"]["memory_summary"],
            original["story"]["memory_summary"],
        )

    def test_13_branch_from_savepoint(self):
        self.start()

        saved = self.save()

        self.continue_turn(elapsed=180)

        result = self.create_branch(
            savepoint_id=saved["id"],
        )

        branch = self.get_branch_story(
            result["branch"]["id"]
        )

        self.assertEqual(branch["total_turns"], 1)
        self.assertEqual(branch["game_minutes"], 15)

        self.assertEqual(
            self.get_story()["game_minutes"],
            195,
        )

    def test_14_manual_savepoints_not_copied(self):
        self.start()

        self.save()

        result = self.create_branch()

        listing = savepoints.list_savepoints(
            self.user_id,
            result["branch"]["id"],
        )

        self.assertEqual(listing["total"], 0)
        self.assertEqual(self.listing()["total"], 1)

    def test_15_undo_journal_not_copied(self):
        self.start([
            operation("add_item", "Ключ", 1),
        ])

        result = self.create_branch()

        branch = self.capture_branch(
            result["branch"]["id"]
        )

        for message in branch["messages"]:
            metadata = message["metadata"]

            self.assertNotIn("before_turn", metadata)
            self.assertNotIn("world_undo", metadata)
            self.assertNotIn("timeline_undo", metadata)

    def test_16_preview(self):
        self.start()

        preview = branches.preview_branch(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(preview["turn_number"], 1)
        self.assertTrue(preview["can_create"])
        self.assertTrue(preview["preserve_original"])

    def test_17_preview_saved_story(self):
        self.start()

        saved = self.save()

        self.continue_turn()

        preview = branches.preview_branch(
            self.user_id,
            self.story_id,
            saved["id"],
        )

        self.assertEqual(preview["source_kind"], "savepoint")
        self.assertEqual(preview["turn_number"], 1)
        self.assertEqual(preview["game_minutes"], 15)

    def test_18_list_branches(self):
        self.start()

        self.create_branch("Первый путь")
        self.create_branch("Второй путь")

        result = branches.list_branches(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(result["total"], 2)

        titles = {
            item["title"]
            for item in result["items"]
        }

        self.assertEqual(
            titles,
            {"Первый путь", "Второй путь"},
        )

    def test_19_invalid_title(self):
        self.start()

        with self.assertRaises(stories.StoryError):
            self.create_branch("   ")

    def test_20_long_title(self):
        self.start()

        with self.assertRaises(stories.StoryError):
            self.create_branch("А" * 101)

    def test_21_wrong_revision(self):
        self.start()

        with self.assertRaises(stories.StoryError):
            branches.create_branch(
                self.user_id,
                self.story_id,
                "Устаревшая ветка",
                expected_revision=0,
            )

    def test_22_other_owner_denied(self):
        self.start()

        another = self.register_player()

        with self.assertRaises(stories.StoryError):
            branches.create_branch(
                another,
                self.story_id,
                "Чужая ветка",
                expected_revision=1,
            )

    def test_23_nonexistent_savepoint(self):
        self.start()

        with self.assertRaises(stories.StoryError):
            self.create_branch(
                savepoint_id=uuid4(),
            )

    def test_24_story_limit(self):
        self.start()

        with patch.object(
            branches,
            "get_user_limits",
            return_value={"max_stories": 1},
        ):
            with self.assertRaises(branches.BranchError):
                self.create_branch()

    def test_25_disabled_branches(self):
        self.start()

        with patch.object(
            config,
            "FEATURE_STORY_BRANCHES",
            False,
        ):
            with self.assertRaises(branches.BranchError):
                self.create_branch()

    def test_26_active_turn_rejected(self):
        self.start()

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
                self.create_branch()

        finally:
            turns.fail_turn(
                self.user_id,
                self.story_id,
                request_id,
                "TEST_FINISHED",
            )

    def test_27_transaction_rollback(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        before = self.capture()

        with patch.object(
            branch_storage,
            "verify_branch_storage",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.create_branch()

        self.assertEqual(self.capture(), before)

        listing = branches.list_branches(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(listing["total"], 0)

    def test_28_public_data(self):
        self.start()

        result = self.create_branch()

        serialized = json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn('"snapshot"', serialized)
        self.assertNotIn("world_undo", serialized)
        self.assertNotIn("timeline_undo", serialized)
        self.assertNotIn("before_turn", serialized)

    def test_29_branch_has_own_revision(self):
        self.start()
        self.continue_turn()
        self.continue_turn()

        result = self.create_branch()

        self.assertEqual(
            result["branch"]["revision"],
            1,
        )

        self.assertEqual(
            result["branch"]["total_turns"],
            3,
        )

        self.assertEqual(
            self.get_story()["revision"],
            3,
        )

    def test_30_new_branch_not_archived(self):
        self.start()

        result = self.create_branch()

        self.assertFalse(result["branch"]["is_archived"])
        self.assertFalse(result["branch"]["is_favorite"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
