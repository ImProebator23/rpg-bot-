import json
import unittest

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import branches_test as fixtures

import achievement_catalog
import achievements
import config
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


class AchievementTests(unittest.TestCase):

    counter = 1_800_000_000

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

    def check(self):
        return achievements.check_achievements(
            self.user_id
        )

    def earned_codes(self):
        with db() as conn:
            rows = conn.execute(
                """
                SELECT achievement_code
                FROM rpg_achievements
                WHERE user_id = %s
                """,
                (self.user_id,),
            ).fetchall()

        return {
            row["achievement_code"]
            for row in rows
        }

    def metrics(self):
        with db() as conn:
            return achievements.load_achievement_metrics(
                conn,
                self.user_id,
            )

    def set_turn_count(self, value):
        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET total_turns = %s
                WHERE telegram_id = %s
                """,
                (
                    value,
                    self.user_id,
                ),
            )

    def set_relationship(self, trust=0, affection=0):
        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_relationships
                SET trust = %s,
                    affection = %s,
                    updated_at = NOW()
                WHERE story_id = %s
                """,
                (
                    trust,
                    affection,
                    self.story_id,
                ),
            )

    def test_01_first_story(self):
        result = self.check()

        self.assertTrue(result["success"])

        self.assertIn(
            "first_story",
            self.earned_codes(),
        )

    def test_02_first_turn(self):
        self.start()
        self.check()

        self.assertIn(
            "first_step",
            self.earned_codes(),
        )

    def test_03_duplicate_protection(self):
        self.start()

        first = self.check()
        second = self.check()

        self.assertGreater(first["new_count"], 0)
        self.assertEqual(second["new_count"], 0)
        self.assertEqual(second["new_points"], 0)

    def test_04_first_character(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        self.check()

        self.assertIn(
            "first_npc",
            self.earned_codes(),
        )

    def test_05_first_item(self):
        self.start([
            operation("add_item", "Вода", 5),
        ])

        self.check()

        self.assertIn(
            "first_item",
            self.earned_codes(),
        )

    def test_06_inventory_slots_not_quantity(self):
        self.start([
            operation("add_item", "Вода", 20),
        ])

        self.check()

        self.assertEqual(
            self.metrics()["inventory_slots"],
            1,
        )

        self.assertNotIn(
            "inventory_10",
            self.earned_codes(),
        )

    def test_07_first_quest(self):
        self.start([
            operation("add_quest", "Доставить письмо", 120),
        ])

        self.check()

        self.assertIn(
            "first_quest",
            self.earned_codes(),
        )

    def test_08_completed_quest(self):
        self.start([
            operation("add_quest", "Найти ключ", 120),
        ])

        self.continue_turn(
            elapsed=10,
            changes=[
                operation("complete_quest", "Найти ключ", 100),
            ],
        )

        self.check()

        self.assertIn(
            "complete_quest",
            self.earned_codes(),
        )

    def test_09_failed_quest_not_completed(self):
        self.start([
            operation("add_quest", "Найти ключ", 30),
        ])

        self.continue_turn(elapsed=60)

        self.check()

        self.assertNotIn(
            "complete_quest",
            self.earned_codes(),
        )

    def test_10_first_event(self):
        self.start([
            operation("schedule_event", "Встреча", 30),
        ])

        self.continue_turn(elapsed=60)

        self.check()

        self.assertIn(
            "first_event",
            self.earned_codes(),
        )

    def test_11_pending_event_not_counted(self):
        self.start([
            operation("schedule_event", "Встреча", 120),
        ])

        self.check()

        self.assertNotIn(
            "first_event",
            self.earned_codes(),
        )

    def test_12_manual_savepoint(self):
        self.start()
        self.save()

        self.check()

        self.assertIn(
            "first_save",
            self.earned_codes(),
        )

    def test_13_first_branch(self):
        self.start()

        self.create_branch("Альтернативный путь")

        self.check()

        self.assertIn(
            "first_branch",
            self.earned_codes(),
        )

    def test_14_three_branches(self):
        self.start()

        self.create_branch("Первый путь")
        self.create_branch("Второй путь")
        self.create_branch("Третий путь")

        self.check()

        self.assertIn(
            "branches_3",
            self.earned_codes(),
        )

    def test_15_copied_items_not_multiplied(self):
        self.start([
            operation("add_item", "Ключ", 1),
            operation("add_item", "Вода", 5),
        ])

        self.create_branch("Первый путь")
        self.create_branch("Второй путь")

        self.assertEqual(
            self.metrics()["inventory_slots"],
            2,
        )

    def test_16_copied_npcs_not_multiplied(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("add_npc", "Виктор", 1),
        ])

        self.create_branch("Первый путь")
        self.create_branch("Второй путь")

        self.check()

        self.assertEqual(
            self.metrics()["characters"],
            2,
        )

        self.assertNotIn(
            "characters_5",
            self.earned_codes(),
        )

    def test_17_copied_turns_not_multiplied(self):
        self.start()

        before = self.metrics()["total_turns"]

        self.create_branch("Альтернативная реальность")

        after = self.metrics()["total_turns"]

        self.assertEqual(before, after)

    def test_18_day_in_game(self):
        self.start()

        self.continue_turn(elapsed=1440)

        self.check()

        self.assertIn(
            "game_day",
            self.earned_codes(),
        )

    def test_19_year_in_game(self):
        self.start()

        self.continue_turn(elapsed=525600)

        self.check()

        codes = self.earned_codes()

        self.assertIn("game_day", codes)
        self.assertIn("game_week", codes)
        self.assertIn("game_month", codes)
        self.assertIn("game_year", codes)

    def test_20_trust_achievement(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        self.set_relationship(trust=100)

        self.check()

        codes = self.earned_codes()

        self.assertIn("trust_25", codes)
        self.assertIn("trust_75", codes)
        self.assertIn("trust_100", codes)

    def test_21_secret_relationship(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        self.set_relationship(affection=100)

        self.check()

        self.assertIn(
            "affection_100",
            self.earned_codes(),
        )

    def test_22_secret_remains_hidden(self):
        result = achievements.list_achievements(
            self.user_id
        )

        hidden = [
            item
            for item in result["items"]
            if item["hidden"]
        ]

        self.assertEqual(len(hidden), 4)

        for item in hidden:
            self.assertIsNone(item["code"])
            self.assertIsNone(item["progress"])
            self.assertEqual(
                item["title"],
                "Секретное достижение",
            )

    def test_23_large_turn_count(self):
        self.set_turn_count(5000)

        self.check()

        codes = self.earned_codes()

        self.assertIn("journey_10", codes)
        self.assertIn("journey_50", codes)
        self.assertIn("journey_100", codes)
        self.assertIn("journey_500", codes)
        self.assertIn("journey_1000", codes)
        self.assertIn("journey_5000", codes)

    def test_24_progress_percentage(self):
        self.set_turn_count(37)

        result = achievements.list_achievements(
            self.user_id
        )

        item = next(
            entry
            for entry in result["items"]
            if entry["code"] == "journey_100"
        )

        self.assertEqual(item["progress"]["current"], 37)
        self.assertEqual(item["progress"]["percent"], 37)
        self.assertFalse(item["unlocked"])

    def test_25_persistent_after_relationship_change(self):
        self.start([
            operation("add_npc", "Алиса", 1),
        ])

        self.set_relationship(trust=100)

        self.check()

        self.set_relationship(trust=0)

        self.check()

        self.assertIn(
            "trust_100",
            self.earned_codes(),
        )

    def test_26_persistent_after_regeneration(self):
        self.start([
            operation("add_item", "Часы", 1),
        ])

        self.check()

        self.regenerate(elapsed=5)

        self.assertEqual(
            self.capture()["inventory"],
            [],
        )

        self.check()

        self.assertIn(
            "first_item",
            self.earned_codes(),
        )

    def test_27_persistent_after_restore(self):
        self.start()

        saved = self.save()

        self.continue_turn(
            changes=[
                operation("add_npc", "Виктор", 1),
            ]
        )

        self.check()

        self.load(saved)

        self.assertEqual(
            self.capture()["characters"],
            [],
        )

        self.check()

        self.assertIn(
            "first_npc",
            self.earned_codes(),
        )

    def test_28_persistent_after_deletion(self):
        self.start([
            operation("add_item", "Ключ", 1),
        ])

        self.check()

        stories.delete_story(
            self.user_id,
            self.story_id,
        )

        stories.permanently_delete_story(
            self.user_id,
            self.story_id,
            confirmed=True,
        )

        self.check()

        self.assertIn(
            "first_item",
            self.earned_codes(),
        )

    def test_29_other_player_isolated(self):
        self.start([
            operation("add_item", "Вода", 5),
        ])

        self.check()

        other = self.register_player()

        result = achievements.list_achievements(
            other,
            status="unlocked",
        )

        codes = {
            item["code"]
            for item in result["items"]
        }

        self.assertNotIn("first_item", codes)
        self.assertNotIn("first_step", codes)

    def test_30_category_filter(self):
        self.start()

        result = achievements.list_achievements(
            self.user_id,
            category="journey",
        )

        self.assertGreater(result["total"], 0)

        for item in result["items"]:
            self.assertEqual(item["category"], "journey")

    def test_31_rarity_filter(self):
        result = achievements.list_achievements(
            self.user_id,
            rarity="legendary",
        )

        self.assertGreater(result["total"], 0)

        for item in result["items"]:
            self.assertEqual(item["rarity"], "legendary")

    def test_32_status_filter(self):
        self.start()

        unlocked = achievements.list_achievements(
            self.user_id,
            status="unlocked",
        )

        locked = achievements.list_achievements(
            self.user_id,
            status="locked",
        )

        self.assertEqual(
            unlocked["total"] + locked["total"],
            40,
        )

        for item in unlocked["items"]:
            self.assertTrue(item["unlocked"])

        for item in locked["items"]:
            self.assertFalse(item["unlocked"])

    def test_33_invalid_filters(self):
        for argument in (
            {"category": "invalid"},
            {"rarity": "invalid"},
            {"status": "invalid"},
            {"category": []},
            {"rarity": None},
        ):
            with self.subTest(argument=argument):
                with self.assertRaises(
                    achievements.AchievementError
                ):
                    achievements.list_achievements(
                        self.user_id,
                        **argument,
                    )

    def test_34_recent_achievements(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("add_item", "Ключ", 1),
        ])

        result = achievements.get_recent_achievements(
            self.user_id,
            limit=2,
        )

        self.assertEqual(len(result["items"]), 2)
        self.assertGreaterEqual(result["total"], 4)

    def test_35_statistics(self):
        self.start()

        result = achievements.get_achievement_statistics(
            self.user_id
        )

        self.assertEqual(result["total"], 40)
        self.assertGreaterEqual(result["unlocked"], 2)
        self.assertGreaterEqual(result["points"], 20)

    def test_36_concurrent_awards(self):
        self.start([
            operation("add_item", "Ключ", 1),
        ])

        def run_check(number):
            return achievements.check_achievements(
                self.user_id
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(run_check, [1, 2])
            )

        received = sum(
            result["new_count"]
            for result in results
        )

        codes = self.earned_codes()

        self.assertEqual(received, len(codes))
        self.assertIn("first_item", codes)

        repeated = self.check()

        self.assertEqual(repeated["new_count"], 0)

    def test_37_database_rollback(self):
        self.start([
            operation("add_item", "Ключ", 1),
        ])

        original_insert = achievements.insert_achievement

        calls = []

        def failing_insert(conn, user_id, achievement):
            calls.append(achievement.code)

            if len(calls) == 2:
                raise RuntimeError("Intentional rollback")

            return original_insert(
                conn,
                user_id,
                achievement,
            )

        with patch.object(
            achievements,
            "insert_achievement",
            side_effect=failing_insert,
        ):
            with self.assertRaises(RuntimeError):
                self.check()

        self.assertEqual(self.earned_codes(), set())

        result = self.check()

        self.assertGreater(result["new_count"], 0)

    def test_38_disabled_feature(self):
        with patch.object(
            config,
            "FEATURE_ACHIEVEMENTS",
            False,
        ):
            with self.assertRaises(
                achievements.AchievementError
            ):
                self.check()

    def test_39_no_ai_usage(self):
        self.start()

        def usage_count():
            with db() as conn:
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS total
                    FROM rpg_ai_usage
                    WHERE user_id = %s
                    """,
                    (self.user_id,),
                ).fetchone()

            return row["total"]

        before = usage_count()

        with patch("gemini.generate_scene") as generate:
            self.check()

        generate.assert_not_called()

        self.assertEqual(usage_count(), before)

    def test_40_public_json(self):
        self.start()

        result = achievements.list_achievements(
            self.user_id
        )

        serialized = json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn("telegram_id", serialized)
        self.assertNotIn("owner_id", serialized)
        self.assertNotIn("before_turn", serialized)
        self.assertNotIn("world_undo", serialized)

    def test_41_all_metrics_available(self):
        metrics = self.metrics()

        self.assertEqual(
            set(metrics),
            set(achievement_catalog.METRICS),
        )

        for value in metrics.values():
            self.assertIs(type(value), int)
            self.assertGreaterEqual(value, 0)

    def test_42_story_unchanged_by_achievements(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("add_item", "Вода", 5),
        ])

        before = self.capture()

        self.check()

        achievements.list_achievements(
            self.user_id
        )

        after = self.capture()

        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
