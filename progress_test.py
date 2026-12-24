import os
import unittest

from urllib.parse import urlsplit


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
        raise RuntimeError("Требуется временная тестовая база.")


verify_environment()

import progress
import config
import inventory
import stories

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


class ProgressTests(unittest.TestCase):
    counter = 700000000

    def setUp(self):
        ProgressTests.counter += 3
        self.user = ProgressTests.counter
        self.friend = self.user + 1
        self.third = self.user + 2
        progress.ensure_schema()
        self.add_user(self.user, days_ago=2)
        self.story_id = stories.create_story(
            self.user, title="Проверка листа", genre="fantasy"
        )["id"]

    def add_user(self, user_id, days_ago=0):
        with db() as conn:
            conn.execute(
                "INSERT INTO rpg_users "
                "(telegram_id, first_name, access_granted, created_at) "
                "VALUES (%s, 'Игрок', TRUE, "
                "NOW() - %s * INTERVAL '1 day')",
                (user_id, days_ago),
            )

    def item(self, category, **extra):
        return inventory.add_initial_item(
            self.user, self.story_id, category, category=category, **extra
        )

    def test_new_sheet(self):
        data = progress.get_sheet(self.user, self.story_id)

        self.assertEqual(data["sheet"]["health"], 100)
        self.assertEqual(data["sheet"]["level"], 1)
        self.assertEqual(data["sheet"]["free_points"], 0)
        self.assertEqual(data["items"], [])

    def test_foreign_story_is_hidden(self):
        with self.assertRaises(stories.StoryError):
            progress.get_sheet(self.friend, self.story_id)

    def test_die_is_stable_and_in_range(self):
        rolls = [progress.server_die(1, "s", turn) for turn in range(400)]

        self.assertEqual(set(rolls), set(range(1, 21)))
        self.assertEqual(rolls[5], progress.server_die(1, "s", 5))

    def test_check_applies_cost_once(self):
        check = progress.prepare_check(
            self.user, self.story_id, "strength", 1
        )
        check["grade"] = "failure"
        progress.apply_check(check, 1)
        progress.apply_check(check, 1)
        sheet = progress.get_sheet(self.user, self.story_id)["sheet"]

        self.assertEqual((sheet["health"], sheet["energy"]), (90, 90))

    def test_use_potion_and_equip(self):
        potion = self.item("medicine", quantity=1)
        sword = self.item("weapon")
        progress.apply_check(
            {"grade": "critical_failure", "story_id": self.story_id}, 1
        )

        data = progress.use_item(self.user, self.story_id, potion["id"])
        self.assertEqual(data["sheet"]["health"], 100)
        self.assertEqual(len(data["items"]), 1)

        data = progress.equip_item(
            self.user, self.story_id, sword["id"], True
        )
        self.assertTrue(data["items"][0]["is_equipped"])

        with self.assertRaises(stories.StoryError):
            progress.use_item(self.user, self.story_id, sword["id"])

    def test_no_free_points(self):
        with self.assertRaises(stories.StoryError):
            progress.upgrade_stat(self.user, self.story_id, "agility")

    def test_two_level_referral(self):
        self.add_user(self.friend, days_ago=0)
        progress.record_referral(self.friend, self.user)
        progress.record_referral(self.friend, self.user)

        with db() as conn:
            conn.execute(
                "UPDATE rpg_users SET created_at = NOW() - INTERVAL '1 minute' "
                "WHERE telegram_id = %s",
                (self.friend,),
            )

        self.add_user(self.third)
        progress.record_referral(self.third, self.friend)
        data = progress.referral_summary(self.user)

        self.assertEqual(data["invited"], 1)
        self.assertEqual(data["invited_indirect"], 1)
        self.assertEqual(data["points"], 13)

    def test_old_account_and_self_are_not_counted(self):
        self.add_user(self.friend, days_ago=5)
        progress.record_referral(self.friend, self.user)
        progress.record_referral(self.user, self.user)

        self.assertEqual(progress.referral_summary(self.user)["invited"], 0)

    def test_parse_referrer(self):
        self.assertEqual(progress.parse_referrer("ref_42"), 42)
        self.assertIsNone(progress.parse_referrer("ref_x"))
        self.assertIsNone(progress.parse_referrer("PATH-1"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
