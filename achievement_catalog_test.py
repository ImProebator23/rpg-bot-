import json
import unittest

from datetime import datetime, timezone

import achievement_catalog as catalog
import achievements


class AchievementCatalogTests(unittest.TestCase):

    def test_01_catalog_validation(self):
        self.assertTrue(catalog.validate_catalog())

    def test_02_catalog_size(self):
        self.assertEqual(len(catalog.ACHIEVEMENTS), 40)

    def test_03_unique_codes(self):
        codes = [
            item.code
            for item in catalog.ACHIEVEMENTS
        ]

        self.assertEqual(
            len(codes),
            len(set(codes)),
        )

    def test_04_unique_titles(self):
        titles = [
            item.title
            for item in catalog.ACHIEVEMENTS
        ]

        self.assertEqual(
            len(titles),
            len(set(titles)),
        )

    def test_05_rarity_levels(self):
        self.assertEqual(len(catalog.RARITIES), 5)

        self.assertEqual(
            set(catalog.RARITIES),
            {
                "common",
                "uncommon",
                "rare",
                "epic",
                "legendary",
            },
        )

    def test_06_rarity_points(self):
        self.assertEqual(
            catalog.RARITIES["common"]["points"],
            10,
        )

        self.assertEqual(
            catalog.RARITIES["legendary"]["points"],
            250,
        )

    def test_07_categories(self):
        self.assertEqual(len(catalog.CATEGORIES), 9)

        for item in catalog.ACHIEVEMENTS:
            self.assertIn(
                item.category,
                catalog.CATEGORIES,
            )

    def test_08_secret_count(self):
        secret = [
            item
            for item in catalog.ACHIEVEMENTS
            if item.secret
        ]

        self.assertEqual(len(secret), 4)

    def test_09_valid_targets(self):
        for item in catalog.ACHIEVEMENTS:
            self.assertIs(type(item.target), int)
            self.assertGreater(item.target, 0)

    def test_10_valid_points(self):
        for item in catalog.ACHIEVEMENTS:
            self.assertGreater(item.points, 0)

    def test_11_find_achievement(self):
        achievement = catalog.get_achievement("first_step")

        self.assertIsNotNone(achievement)
        self.assertEqual(achievement.title, "Первый шаг")

    def test_12_unknown_achievement(self):
        self.assertIsNone(
            catalog.get_achievement("does_not_exist")
        )

        self.assertIsNone(
            catalog.get_achievement(None)
        )

    def test_13_zero_progress(self):
        item = catalog.get_achievement("journey_100")

        progress = achievements.calculate_progress(
            item,
            {"total_turns": 0},
        )

        self.assertEqual(progress["percent"], 0)
        self.assertFalse(progress["completed"])

    def test_14_partial_progress(self):
        item = catalog.get_achievement("journey_100")

        progress = achievements.calculate_progress(
            item,
            {"total_turns": 45},
        )

        self.assertEqual(progress["current"], 45)
        self.assertEqual(progress["target"], 100)
        self.assertEqual(progress["percent"], 45)

    def test_15_completed_progress(self):
        item = catalog.get_achievement("journey_100")

        progress = achievements.calculate_progress(
            item,
            {"total_turns": 100},
        )

        self.assertTrue(progress["completed"])
        self.assertEqual(progress["percent"], 100)

    def test_16_progress_capped(self):
        item = catalog.get_achievement("journey_100")

        progress = achievements.calculate_progress(
            item,
            {"total_turns": 5000},
        )

        self.assertEqual(progress["current"], 100)
        self.assertEqual(progress["percent"], 100)

    def test_17_unlocked_progress_preserved(self):
        item = catalog.get_achievement("trust_100")

        progress = achievements.calculate_progress(
            item,
            {"max_trust": 0},
            unlocked=True,
        )

        self.assertTrue(progress["completed"])
        self.assertEqual(progress["percent"], 100)

    def test_18_secret_hidden(self):
        item = catalog.get_achievement("affection_100")

        result = achievements.public_achievement(
            item,
            {"max_affection": 40},
        )

        self.assertTrue(result["hidden"])
        self.assertTrue(result["secret"])
        self.assertIsNone(result["code"])
        self.assertIsNone(result["progress"])

    def test_19_secret_conditions_not_exposed(self):
        item = catalog.get_achievement("journey_5000")

        result = achievements.public_achievement(
            item,
            {"total_turns": 1200},
        )

        text = json.dumps(
            result,
            ensure_ascii=False,
        )

        self.assertNotIn(item.title, text)
        self.assertNotIn(item.description, text)
        self.assertNotIn(item.code, text)
        self.assertNotIn(item.metric, text)

    def test_20_secret_unlocked(self):
        item = catalog.get_achievement("affection_100")

        row = {
            "unlocked_at": datetime.now(timezone.utc),
        }

        result = achievements.public_achievement(
            item,
            {"max_affection": 100},
            row,
        )

        self.assertTrue(result["unlocked"])
        self.assertFalse(result["hidden"])
        self.assertEqual(result["code"], item.code)
        self.assertEqual(result["title"], item.title)
        self.assertEqual(result["progress"]["percent"], 100)

    def test_21_empty_statistics(self):
        result = achievements.build_achievement_statistics(
            {}
        )

        self.assertEqual(result["unlocked"], 0)
        self.assertEqual(result["points"], 0)
        self.assertEqual(result["percent"], 0)
        self.assertEqual(result["locked"], 40)

    def test_22_complete_statistics(self):
        unlocked = {
            item.code: {}
            for item in catalog.ACHIEVEMENTS
        }

        result = achievements.build_achievement_statistics(
            unlocked
        )

        self.assertEqual(result["unlocked"], 40)
        self.assertEqual(result["locked"], 0)
        self.assertEqual(result["percent"], 100)

        self.assertEqual(
            result["points"],
            result["maximum_points"],
        )

    def test_23_category_statistics(self):
        result = achievements.build_achievement_statistics(
            {
                "first_step": {},
                "journey_10": {},
                "first_item": {},
            }
        )

        self.assertEqual(
            result["categories"]["journey"]["unlocked"],
            2,
        )

        self.assertEqual(
            result["categories"]["inventory"]["unlocked"],
            1,
        )

    def test_24_rarity_statistics(self):
        result = achievements.build_achievement_statistics(
            {
                "first_step": {},
                "first_story": {},
                "journey_1000": {},
            }
        )

        self.assertEqual(
            result["rarities"]["common"]["unlocked"],
            2,
        )

        self.assertEqual(
            result["rarities"]["legendary"]["unlocked"],
            1,
        )

    def test_25_total_points(self):
        expected = sum(
            item.points
            for item in catalog.ACHIEVEMENTS
        )

        info = catalog.get_catalog_info()

        self.assertEqual(
            info["maximum_points"],
            expected,
        )

    def test_26_invalid_negative_progress(self):
        item = catalog.get_achievement("journey_100")

        with self.assertRaises(
            achievements.AchievementError
        ):
            achievements.calculate_progress(
                item,
                {"total_turns": -1},
            )

    def test_27_invalid_boolean_progress(self):
        item = catalog.get_achievement("journey_100")

        with self.assertRaises(
            achievements.AchievementError
        ):
            achievements.calculate_progress(
                item,
                {"total_turns": True},
            )

    def test_28_invalid_metrics(self):
        with self.assertRaises(
            achievements.AchievementError
        ):
            achievements.normalize_metrics({})

    def test_29_normalize_metrics(self):
        metrics = {
            metric: 0
            for metric in catalog.METRICS
        }

        result = achievements.normalize_metrics(metrics)

        self.assertEqual(result, metrics)

    def test_30_public_information(self):
        result = achievements.get_achievement_info()

        self.assertEqual(result["total"], 40)
        self.assertEqual(result["secret"], 4)
        self.assertEqual(result["rarity_levels"], 5)
        self.assertTrue(result["account_wide"])
        self.assertTrue(result["persistent_unlocks"])
        self.assertFalse(result["uses_ai_generation"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
