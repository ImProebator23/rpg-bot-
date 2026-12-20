import unittest

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import branches_test as fixtures

import branch_storage
import savepoints
import stories
import story_branches as branches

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


class BranchIntegrationTests(unittest.TestCase):

    counter = 1_700_000_000

    register_player = fixtures.BranchTests.register_player
    setUp = fixtures.BranchTests.setUp
    start = fixtures.BranchTests.start
    continue_turn = fixtures.BranchTests.continue_turn
    save = fixtures.BranchTests.save
    listing = fixtures.BranchTests.listing
    get_story = fixtures.BranchTests.get_story
    capture = fixtures.BranchTests.capture
    regenerate = fixtures.BranchTests.regenerate
    load = fixtures.BranchTests.load
    create_branch = fixtures.BranchTests.create_branch
    capture_branch = fixtures.BranchTests.capture_branch
    get_branch_story = fixtures.BranchTests.get_branch_story

    def prepare_world(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
            operation("add_item", "Вода", 5),
            operation("add_quest", "Доставить письмо", 60),
            operation("schedule_event", "Встреча", 60),
        ])

        original_id = self.story_id

        created = self.create_branch(
            "Альтернативный путь"
        )

        branch_id = created["branch"]["id"]

        return original_id, branch_id

    def test_01_independent_time(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(elapsed=120)

        branch = self.get_story()

        self.story_id = original_id

        original = self.get_story()

        self.assertEqual(branch["game_minutes"], 135)
        self.assertEqual(original["game_minutes"], 15)

    def test_02_independent_messages(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn()
        self.continue_turn()

        branch = self.capture()

        self.story_id = original_id

        original = self.capture()

        self.assertEqual(len(branch["messages"]), 6)
        self.assertEqual(len(original["messages"]), 2)

    def test_03_independent_inventory(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(
            changes=[
                operation("consume_item", "Вода", 3),
            ]
        )

        branch = self.capture()

        self.story_id = original_id

        original = self.capture()

        self.assertEqual(
            branch["inventory"][0]["quantity"],
            2,
        )

        self.assertEqual(
            original["inventory"][0]["quantity"],
            5,
        )

    def test_04_independent_relationships(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(
            changes=[
                operation("change_trust", "Алиса", 7),
                operation("change_sympathy", "Алиса", 4),
            ]
        )

        branch = self.capture()

        self.story_id = original_id

        original = self.capture()

        self.assertEqual(
            branch["relationships"][0]["trust"],
            12,
        )

        self.assertEqual(
            original["relationships"][0]["trust"],
            5,
        )

        self.assertEqual(
            original["relationships"][0]["sympathy"],
            0,
        )

    def test_05_independent_quests(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(elapsed=90)

        branch = self.capture()

        self.story_id = original_id

        original = self.capture()

        self.assertEqual(
            branch["quests"][0]["status"],
            "failed",
        )

        self.assertEqual(
            original["quests"][0]["status"],
            "active",
        )

    def test_06_independent_events(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(elapsed=90)

        branch = self.capture()

        self.story_id = original_id

        original = self.capture()

        self.assertEqual(
            branch["events"][0]["status"],
            "completed",
        )

        self.assertEqual(
            original["events"][0]["status"],
            "pending",
        )

    def test_07_independent_characters(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(
            changes=[
                operation("add_npc", "Виктор", 1),
            ]
        )

        branch = self.capture()

        self.story_id = original_id

        original = self.capture()

        self.assertEqual(len(branch["characters"]), 2)
        self.assertEqual(len(original["characters"]), 1)

    def test_08_nested_branch(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(elapsed=15)

        child = self.create_branch(
            "Третий вариант истории"
        )

        family = branches.get_branch_family(
            self.user_id,
            child["branch"]["id"],
        )

        self.assertEqual(family["depth"], 2)

        self.assertEqual(
            family["ancestors"][0]["id"],
            str(original_id),
        )

        self.assertEqual(
            family["ancestors"][1]["id"],
            str(branch_id),
        )

    def test_09_sibling_branches(self):
        self.start()

        first = self.create_branch("Первый вариант")
        second = self.create_branch("Второй вариант")

        family = branches.get_branch_family(
            self.user_id,
            first["branch"]["id"],
        )

        self.assertEqual(len(family["siblings"]), 1)

        self.assertEqual(
            family["siblings"][0]["id"],
            second["branch"]["id"],
        )

    def test_10_parent_children(self):
        self.start()

        self.create_branch("Первый путь")
        self.create_branch("Второй путь")
        self.create_branch("Третий путь")

        family = branches.get_branch_family(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(family["children_count"], 3)
        self.assertEqual(family["depth"], 0)

    def test_11_regeneration_after_new_turn(self):
        original_id, branch_id = self.prepare_world()

        original = self.capture()

        self.story_id = branch_id

        self.continue_turn(
            elapsed=90,
            changes=[
                operation("consume_item", "Вода", 3),
            ],
        )

        result = self.regenerate(elapsed=10)

        self.assertEqual(result["game_minutes"], 25)

        branch = self.capture()

        self.assertEqual(
            branch["inventory"][0]["quantity"],
            5,
        )

        self.assertEqual(
            branch["quests"][0]["status"],
            "active",
        )

        self.story_id = original_id

        self.assertEqual(self.capture(), original)

    def test_12_branch_savepoints(self):
        original_id, branch_id = self.prepare_world()

        self.story_id = branch_id

        self.continue_turn(elapsed=20)

        saved = self.save("Сохранение ветки")

        self.assertEqual(
            saved["story_id"],
            str(branch_id),
        )

        self.assertEqual(self.listing()["total"], 1)

        self.story_id = original_id

        self.assertEqual(self.listing()["total"], 0)

    def test_13_restore_inside_branch(self):
        original_id, branch_id = self.prepare_world()

        original = self.capture()

        self.story_id = branch_id

        self.continue_turn(elapsed=10)

        saved = self.save()

        self.continue_turn(elapsed=120)

        self.load(saved)

        branch = self.get_story()

        self.assertEqual(branch["game_minutes"], 25)

        self.story_id = original_id

        self.assertEqual(self.capture(), original)

    def test_14_original_can_continue(self):
        original_id, branch_id = self.prepare_world()

        branch_before = self.capture_branch(branch_id)

        self.story_id = original_id

        self.continue_turn(
            elapsed=90,
            changes=[
                operation("consume_item", "Вода", 4),
            ],
        )

        branch_after = self.capture_branch(branch_id)

        self.assertEqual(branch_before, branch_after)

    def test_15_source_savepoint_deletion(self):
        self.start()

        saved = self.save()

        created = self.create_branch(
            savepoint_id=saved["id"],
        )

        savepoints.delete_savepoint(
            self.user_id,
            self.story_id,
            saved["id"],
            confirmed=True,
        )

        self.story_id = created["branch"]["id"]

        self.continue_turn(elapsed=15)

        self.assertEqual(
            self.get_story()["game_minutes"],
            30,
        )

    def test_16_story_usage_counter(self):
        self.start()

        def get_counts():
            with db() as conn:
                return conn.execute(
                    "SELECT total_stories, total_turns "
                    "FROM rpg_users "
                    "WHERE telegram_id = %s",
                    (self.user_id,),
                ).fetchone()

        before = get_counts()

        self.create_branch()

        after = get_counts()

        self.assertEqual(
            after["total_stories"],
            before["total_stories"] + 1,
        )

        self.assertEqual(
            after["total_turns"],
            before["total_turns"],
        )

    def test_17_no_ai_usage_for_branch(self):
        self.start()

        def get_usage():
            with db() as conn:
                row = conn.execute(
                    "SELECT COUNT(*) AS total "
                    "FROM rpg_ai_usage "
                    "WHERE user_id = %s",
                    (self.user_id,),
                ).fetchone()

                return row["total"]

        before = get_usage()

        self.create_branch()

        self.assertEqual(get_usage(), before)

    def test_18_foreign_savepoint_rejected(self):
        self.start()

        saved = self.save()

        another = self.create_branch()

        self.story_id = another["branch"]["id"]

        with self.assertRaises(stories.StoryError):
            self.create_branch(
                savepoint_id=saved["id"],
            )

    def test_19_archived_source_rejected(self):
        self.start()

        stories.set_archived(
            self.user_id,
            self.story_id,
            True,
        )

        with self.assertRaises(stories.StoryError):
            self.create_branch()

    def test_20_deleted_source_rejected(self):
        self.start()

        stories.delete_story(
            self.user_id,
            self.story_id,
        )

        with self.assertRaises(stories.StoryError):
            branches.create_branch(
                self.user_id,
                self.story_id,
                "Недоступная ветка",
                expected_revision=1,
            )

    def test_21_concurrent_story_limit(self):
        self.start()

        story_id = self.story_id
        user_id = self.user_id

        def create(number):
            try:
                branches.create_branch(
                    user_id,
                    story_id,
                    f"Одновременная ветка {number}",
                    expected_revision=1,
                )

                return True

            except branches.BranchError as exc:
                if exc.code != "STORY_LIMIT":
                    raise

                return False

        with patch.object(
            branches,
            "get_user_limits",
            return_value={"max_stories": 2},
        ):
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(
                    pool.map(create, [1, 2])
                )

        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 1)

        listing = branches.list_branches(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(listing["total"], 1)

    def test_22_failure_preserves_original(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("add_item", "Часы", 1),
        ])

        original = self.capture()

        with patch.object(
            branch_storage,
            "insert_branch_story",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.create_branch()

        self.assertEqual(self.capture(), original)

        listing = branches.list_branches(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(listing["total"], 0)

    def test_23_all_identifiers_are_independent(self):
        original_id, branch_id = self.prepare_world()

        original = self.capture()
        copied = self.capture_branch(branch_id)

        for key in savepoints.SNAPSHOT_TABLES:
            with self.subTest(table=key):
                original_ids = {
                    row["id"]
                    for row in original[key]
                }

                copied_ids = {
                    row["id"]
                    for row in copied[key]
                }

                self.assertTrue(
                    original_ids.isdisjoint(copied_ids)
                )

                for row in copied[key]:
                    self.assertEqual(
                        row["story_id"],
                        str(branch_id),
                    )

    def test_24_multiple_independent_endings(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
        ])

        first = self.create_branch("Дружеский путь")
        second = self.create_branch("Конфликтный путь")

        original_id = self.story_id

        self.story_id = first["branch"]["id"]

        self.continue_turn(
            changes=[
                operation("change_trust", "Алиса", 5),
            ]
        )

        first_world = self.capture()

        self.story_id = second["branch"]["id"]

        self.continue_turn(
            changes=[
                operation("change_trust", "Алиса", -5),
            ]
        )

        second_world = self.capture()

        self.story_id = original_id

        original = self.capture()

        self.assertEqual(
            first_world["relationships"][0]["trust"],
            10,
        )

        self.assertEqual(
            second_world["relationships"][0]["trust"],
            0,
        )

        self.assertEqual(
            original["relationships"][0]["trust"],
            5,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
