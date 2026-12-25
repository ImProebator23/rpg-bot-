"""Проверки правил стратегии без базы и сети."""

import unittest

import war_world
from war_data import GENRE_THEMES, THEMES, STATS


def side(theme, name, orders=None):
    state = {key: 50 for key in STATS}

    return {
        "name": name,
        "state": war_world.prepare_state(state, theme),
        "orders": orders or {},
    }


class ThemeTests(unittest.TestCase):
    def test_every_genre_has_a_complete_theme(self):
        for theme in THEMES.values():
            self.assertEqual(len(theme["regions"]), 8)
            self.assertEqual(len(theme["units"]), 4)
            self.assertGreaterEqual(len(theme["roles"]), 4)

            for role in theme["roles"].values():
                self.assertEqual(len(role["offices"]), 5)
                self.assertEqual(len(role["stats"]), 6)

        self.assertTrue(set(GENRE_THEMES.values()) <= set(THEMES))


class WorldTests(unittest.TestCase):
    def setUp(self):
        self.theme = THEMES["politics"]
        self.world = war_world.empty_world(self.theme)
        war_world.add_player(self.world, "ru")
        war_world.add_player(self.world, "us")
        self.players = {
            "ru": side(self.theme, "Россия"),
            "us": side(self.theme, "США"),
        }

    def act(self, me, action, target="", kind=""):
        war_world.diplomacy(
            self.world, me, action, target, kind, self.players, 1
        )

    def run_turn(self, turn=1, value=10):
        return war_world.process(
            self.world, self.theme, turn, self.players, lambda _: value
        )

    def test_production_costs_money_and_takes_time(self):
        self.players["ru"]["orders"] = {"build": {"air": 1}}
        self.run_turn(1)
        state = self.players["ru"]["state"]

        self.assertNotIn("air", state["units"])
        self.players["ru"]["orders"] = {}
        self.run_turn(2)
        self.run_turn(3)
        self.assertEqual(state["units"]["air"], 1)

    def test_cannot_build_beyond_funds(self):
        self.players["ru"]["orders"] = {"build": {"fleet": 10}}
        _, notes = self.run_turn()

        self.assertGreaterEqual(self.players["ru"]["state"]["funds"], 0)
        self.assertIn("Не хватило", " ".join(notes["ru"]))

    def test_strong_attack_takes_neutral_land(self):
        self.players["ru"]["orders"] = {
            "attack": {"region": "r5", "force": 3}
        }
        self.run_turn()

        self.assertEqual(self.world["regions"]["r5"], "ru")

    def test_breaking_a_pact_costs_prestige(self):
        self.act("ru", "propose", "us", "nonaggression")
        self.act("us", "accept", "ru", "nonaggression")
        self.players["ru"]["orders"] = {
            "attack": {"region": "r3", "force": 3}
        }
        events, _ = self.run_turn()

        self.assertIn("нарушает", " ".join(events))
        self.assertEqual(self.players["ru"]["state"]["prestige"], 35)
        self.assertEqual(self.world["treaties"], [])

    def test_offer_needs_the_other_side(self):
        self.act("ru", "propose", "us", "trade")

        with self.assertRaises(war_world.RuleError):
            self.act("ru", "accept", "us", "trade")

    def test_sanctions_cut_income(self):
        state = self.players["us"]["state"]
        before = war_world.income("us", state, self.world, 1)
        self.act("ru", "sanction", "us")

        self.assertLess(war_world.income("us", state, self.world, 1), before)

    def test_veto_blocks_resolution(self):
        self.act("ru", "resolution", "us", "condemn")
        self.act("us", "vote", kind="no")
        events, _ = self.run_turn(value=20)

        self.assertIn("ВЕТО", events[0])

    def test_ceasefire_passes_and_is_enforced(self):
        self.act("ru", "resolution", "us", "ceasefire")
        self.act("us", "vote", kind="yes")
        self.players["ru"]["orders"] = {
            "attack": {"region": "r5", "force": 1}
        }
        events, _ = self.run_turn(value=20)

        self.assertIn("перемирие", " ".join(events))


if __name__ == "__main__":
    unittest.main(verbosity=2)
