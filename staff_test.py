import os
import unittest

from unittest.mock import patch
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

import auth
import config
import shop
import staff
import telegram_bot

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


class StaffTests(unittest.TestCase):
    counter = 970000000

    def setUp(self):
        StaffTests.counter += 2
        self.helper = StaffTests.counter
        self.player = self.helper + 1
        self.owner = config.ADMIN_ID

        with db() as conn:
            for user_id in (self.helper, self.player):
                conn.execute(
                    "INSERT INTO rpg_users (telegram_id, first_name) "
                    "VALUES (%s, 'Тест')",
                    (user_id,),
                )

        staff.reset_cache()

    def send(self, user_id, command, *args):
        with patch.object(telegram_bot, "send_message") as send, \
                patch.object(telegram_bot, "telegram_api"):
            telegram_bot.bot_staff.handle(
                telegram_bot, {"telegram_id": user_id}, command, list(args)
            )

        return send

    def test_only_owner_appoints(self):
        staff.add_admin(self.owner, self.helper)
        self.assertTrue(auth.is_admin(self.helper))

        with self.assertRaises(staff.StaffError):
            staff.add_admin(self.helper, self.player)

        self.assertFalse(auth.is_admin(self.player))

    def test_removal_takes_effect_at_once(self):
        staff.add_admin(self.owner, self.helper)
        self.assertTrue(auth.is_admin(self.helper))
        staff.remove_admin(self.owner, self.helper)

        self.assertFalse(auth.is_admin(self.helper))

    def test_appointment_needs_confirmation(self):
        self.send(self.owner, "addadmin", str(self.helper))
        self.assertFalse(auth.is_admin(self.helper))
        self.send(self.owner, "addadmin", str(self.helper), "yes")
        self.assertTrue(auth.is_admin(self.helper))

    def test_player_cannot_use_staff_commands(self):
        with self.assertRaises(auth.AuthError):
            self.send(self.player, "admins")

    def test_helper_cannot_block_owner(self):
        staff.add_admin(self.owner, self.helper)

        with self.assertRaises(auth.AuthError):
            auth.block_user(self.helper, self.owner)

    def test_gift_once(self):
        self.assertTrue(shop.gift(self.player, "theme_gold"))
        self.assertFalse(shop.gift(self.player, "theme_gold"))

    def test_diagnostics_hides_secrets(self):
        text = telegram_bot.bot_staff.diagnostics()

        self.assertNotIn(str(config.BOT_TOKEN), text)
        self.assertIn("База данных", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
