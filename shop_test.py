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

import perks
import shop
import telegram_bot

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)
from stories import StoryError


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


class ShopTests(unittest.TestCase):
    counter = 900000000

    def setUp(self):
        ShopTests.counter += 1
        self.user = ShopTests.counter

        with db() as conn:
            conn.execute(
                "INSERT INTO rpg_users "
                "(telegram_id, first_name, access_granted) "
                "VALUES (%s, 'Покупатель', TRUE)",
                (self.user,),
            )

        env = patch.dict(os.environ, {"STARS_ENABLED": "true"})
        env.start()
        self.addCleanup(env.stop)

    def owned(self, item):
        items = shop.catalog(self.user)["items"]
        return next(x for x in items if x["id"] == item)["owned"]

    def test_disabled_by_default(self):
        with patch.dict(os.environ, {"STARS_ENABLED": ""}):
            self.assertFalse(shop.catalog(self.user)["stars_enabled"])

            with self.assertRaises(StoryError):
                shop.invoice(self.user, "theme_gold")

    def test_invoice_and_checks(self):
        params = shop.invoice(self.user, "theme_gold")
        payload = params["payload"]

        self.assertEqual(params["currency"], "XTR")
        self.assertIsNone(shop.check_payment(self.user, payload, "XTR", 50))
        self.assertTrue(shop.check_payment(self.user, payload, "XTR", 1))
        self.assertTrue(shop.check_payment(self.user + 1, payload, "XTR", 50))

    def test_payment_is_recorded_once(self):
        payload = f"hero_mage:{self.user}"

        for _ in range(2):
            self.assertTrue(
                shop.record_payment(self.user, payload, f"c{self.user}", 30)
            )

        self.assertTrue(self.owned("hero_mage"))
        self.assertEqual(shop.find_payment(f"c{self.user}")["stars"], 30)

    def test_no_bonus_no_redeem(self):
        with self.assertRaises(StoryError):
            shop.redeem(self.user, "theme_gold")

    def test_redeem_spends_bonus(self):
        with patch.object(
            shop.progress, "referral_summary", return_value={"points": 60}
        ):
            shop.redeem(self.user, "theme_blood")
            self.assertEqual(shop.catalog(self.user)["bonus"], 10)

        self.assertTrue(self.owned("theme_blood"))

    def test_elite_is_only_for_stars(self):
        with patch.object(
            shop.progress, "referral_summary", return_value={"points": 999}
        ):
            with self.assertRaises(StoryError):
                shop.redeem(self.user, "vip_pass")

    def test_vip_and_owner_limits(self):
        self.assertEqual(perks.daily_limit(self.user, 50), 50)
        shop.record_payment(
            self.user, f"vip_pass:{self.user}", f"v{self.user}", 250
        )
        self.assertEqual(perks.daily_limit(self.user, 50), 80)
        perks.set_limit(self.user, 5)
        self.assertEqual(perks.daily_limit(self.user, 50), 5)
        perks.set_limit(self.user, None)
        self.assertEqual(perks.daily_limit(self.user, 50), 80)

    def test_daily_reward_once_and_grant(self):
        self.assertEqual(shop.claim_daily(self.user), shop.DAILY_FIRST)

        with self.assertRaises(StoryError):
            shop.claim_daily(self.user)

        self.assertTrue(shop.grant(self.user, 100))
        catalog = shop.catalog(self.user)
        self.assertEqual(catalog["bonus"], 100 + shop.DAILY_FIRST)
        self.assertTrue(catalog["daily"]["claimed"])

    def test_successful_payment_message(self):
        message = {
            "from": {"id": self.user},
            "successful_payment": {
                "invoice_payload": f"theme_gold:{self.user}",
                "telegram_payment_charge_id": f"t{self.user}",
                "total_amount": 50,
            },
        }

        with patch.object(telegram_bot, "send_message"):
            self.assertTrue(telegram_bot.accept_payment(message))

        self.assertTrue(self.owned("theme_gold"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
