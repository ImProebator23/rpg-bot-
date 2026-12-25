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

import coop
import stories
import strategy

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)

SECRET = "Тайно перебросить третью танковую бригаду к южной переправе ночью"


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


def verdict(prompt):
    # Нарочно «болтливый» мастер: повторяет секрет в новостях и чужом докладе.
    return {
        "game_date": "2 марта, 06:00",
        "news": f"Мир насторожен.\n{SECRET}",
        "reports": {"ru": f"Генштаб: {SECRET}", "us": f"Пентагон.\n{SECRET}"},
        "effects": {"ru": {"army": 99, "economy": "много"}},
    }


class StrategyTests(unittest.TestCase):
    counter = 950000000

    def setUp(self):
        StrategyTests.counter += 3
        self.owner = StrategyTests.counter
        self.friend = self.owner + 1
        self.outsider = self.owner + 2
        strategy.ensure_schema()

        with db() as conn:
            for user_id in (self.owner, self.friend, self.outsider):
                conn.execute(
                    "INSERT INTO rpg_users "
                    "(telegram_id, first_name, access_granted) "
                    "VALUES (%s, 'Игрок', TRUE)",
                    (user_id,),
                )

        self.story = str(stories.create_story(
            self.owner, title="Кризис 2030", genre="custom"
        )["id"])
        coop.open_room(self.owner, self.story)
        coop.join_room(
            self.friend, coop.room_view(self.owner, self.story)["code"]
        )
        strategy.create(self.owner, self.story, "politics")
        strategy.choose_country(self.owner, self.story, "ru", "")
        strategy.choose_country(self.friend, self.story, "us", "")
        strategy.start(self.owner, self.story)

    def play(self, target=""):
        self.assertFalse(strategy.submit_orders(
            self.owner, self.story, 1, {"army": SECRET},
            "Мы за мир.", "",
        ))
        self.assertTrue(strategy.submit_orders(
            self.friend, self.story, 1, {"economy": "Ввести санкции"},
            "", target,
        ))

        with patch.object(strategy, "ask_master", side_effect=verdict):
            strategy.resolve(self.friend, self.story, 1)

    def test_orders_are_hidden_before_and_after_resolve(self):
        strategy.submit_orders(
            self.owner, self.story, 1, {"army": SECRET}, "", ""
        )
        self.assertNotIn(
            "танковую", str(strategy.view(self.friend, self.story))
        )

    def test_leak_is_scrubbed_from_news_and_foreign_report(self):
        self.play()
        mine = strategy.view(self.owner, self.story)
        theirs = strategy.view(self.friend, self.story)

        self.assertEqual(mine["turn"], 2)
        self.assertIn("танковую", mine["history"][0]["report"])
        self.assertNotIn("танковую", str(theirs))
        self.assertIn("Мы за мир.", theirs["history"][0]["news"])
        self.assertEqual(mine["me"]["state"]["army"], 90)
        self.assertEqual(mine["world"]["regions"]["r1"], "ru")

    def test_organizations_and_law_are_saved(self):
        strategy.diplomacy(
            self.owner, self.story, "org_upgrade", "", "un"
        )
        mine = strategy.view(self.owner, self.story)
        self.assertEqual(mine["me"]["state"]["funds"], 60)

        strategy.found_org(
            self.friend, self.story, "Наш клуб", "prestige", "Дружба", False
        )
        orgs = strategy.view(self.owner, self.story)["world"]["orgs"]
        by_code = {org["code"]: org for org in orgs}

        self.assertEqual(by_code["un"]["level"], 2)
        self.assertEqual(by_code["own1"]["members"], ["us"])
        self.play()
        self.assertIn(
            "Наш клуб",
            strategy.view(self.friend, self.story)["history"][0]["news"],
        )

    def test_reform_and_referendum_are_saved(self):
        strategy.diplomacy(
            self.owner, self.story, "reform_decree", "", "army"
        )
        strategy.diplomacy(
            self.friend, self.story, "ref_custom", "", "Открыть границы?"
        )
        self.assertEqual(
            strategy.view(self.owner, self.story)["world"]["reform"]["area"],
            "army",
        )
        self.play()
        news = strategy.view(self.owner, self.story)["history"][0]["news"]
        self.assertIn("Открыть границы?", news)

    def test_successful_spy_sees_orders(self):
        with patch.object(strategy.progress, "server_die", return_value=20):
            self.play(target="ru")

        report = strategy.view(self.friend, self.story)["history"][0]["report"]
        self.assertIn("Перехвачено", report)
        self.assertIn("танковую", report)

    def test_caught_spy_is_reported_to_target(self):
        with patch.object(strategy.progress, "server_die", return_value=1):
            self.play(target="ru")

        report = strategy.view(self.owner, self.story)["history"][0]["report"]
        self.assertIn("Контрразведка поймала", report)

    def test_private_dispatch_and_outsider(self):
        strategy.send_dispatch(self.owner, self.story, "us", "Переговоры?")
        self.assertEqual(
            len(strategy.view(self.friend, self.story)["dispatches"]), 1
        )

        with self.assertRaises(stories.StoryError):
            strategy.view(self.outsider, self.story)

    def test_failed_master_keeps_orders(self):
        strategy.submit_orders(
            self.owner, self.story, 1, {"army": SECRET}, "", ""
        )

        with patch.object(
            strategy, "ask_master",
            side_effect=stories.StoryError("AI_UNAVAILABLE", "нет", 503),
        ):
            with self.assertRaises(stories.StoryError):
                strategy.resolve(self.owner, self.story, 1, forced=True)

        data = strategy.view(self.owner, self.story)
        self.assertEqual(data["turn"], 1)
        self.assertFalse(data["resolving"])
        self.assertEqual(data["me"]["orders"]["army"], SECRET)

    def test_treaty_is_private_and_build_is_paid(self):
        strategy.diplomacy(
            self.owner, self.story, "propose", "us", "trade"
        )
        strategy.diplomacy(
            self.friend, self.story, "accept", "ru", "trade"
        )
        self.assertEqual(
            len(strategy.view(self.owner, self.story)["world"]["treaties"]), 1
        )

        strategy.submit_orders(
            self.owner, self.story, 1, {}, "", "", {"air": 1}, "r5", 3
        )

        with patch.object(strategy, "ask_master", side_effect=verdict):
            strategy.resolve(self.owner, self.story, 1, forced=True)

        data = strategy.view(self.owner, self.story)
        self.assertEqual(data["me"]["state"]["queue"][0]["unit"], "air")
        self.assertNotIn(
            "Эскадрилья",
            str(strategy.view(self.friend, self.story)["history"]),
        )

    def test_genre_selects_the_setting(self):
        story = str(stories.create_story(
            self.owner, title="Эльфы", genre="fantasy"
        )["id"])
        coop.open_room(self.owner, story)
        strategy.create(self.owner, story, "politics")
        data = strategy.view(self.owner, story)

        self.assertIn("elves", data["setting"]["roles"])

    def test_country_is_unique(self):
        with self.assertRaises(stories.StoryError):
            strategy.choose_country(self.friend, self.story, "ru", "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
