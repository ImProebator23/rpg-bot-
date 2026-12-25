"""Проверки правил стратегии без базы и сети."""

import unittest

import war_orgs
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
        # −15 за пакт и ещё −5 за Устав ООН.
        self.assertEqual(self.players["ru"]["state"]["prestige"], 30)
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


class OrgTests(unittest.TestCase):
    def setUp(self):
        self.theme = THEMES["politics"]
        self.world = war_world.empty_world(self.theme)
        self.players = {}

        for code, name in (("ru", "Россия"), ("us", "США"), ("fr", "Франция")):
            war_world.add_player(self.world, code)
            self.players[code] = side(self.theme, name)

        war_orgs.ensure(self.world, self.theme, self.players)

    def act(self, me, action, target="", key=""):
        war_orgs.act(
            self.world, self.theme, me, action, target, key, self.players
        )

    def test_initial_membership_is_realistic(self):
        self.assertEqual(war_orgs.members(self.world, "nato"), ["us", "fr"])
        self.assertEqual(war_orgs.members(self.world, "brics"), ["ru"])
        self.assertNotIn("us", war_orgs.members(self.world, "who"))
        self.assertIn("ru", war_orgs.members(self.world, "un"))
        self.assertNotIn("us", self.world["laws"]["unclos"])

    def test_catalogues_are_consistent(self):
        for code in ("politics", "history"):
            theme = THEMES[code]

            for org in theme["orgs"].values():
                self.assertIn(org["bonus"], war_orgs.BONUSES)
                self.assertTrue(set(org["members"]) - {"*"}
                                <= set(theme["roles"]))

            for law in theme["laws"].values():
                self.assertTrue(set(law["parties"]) <= set(theme["roles"]))

        self.assertNotIn("orgs", THEMES["fantasy"])

    def test_joining_needs_every_player_member(self):
        self.act("ru", "org_join", key="nato")
        self.act("us", "org_accept", "ru", "nato")
        self.assertNotIn("ru", war_orgs.members(self.world, "nato"))
        self.act("fr", "org_accept", "ru", "nato")
        self.assertIn("ru", war_orgs.members(self.world, "nato"))

    def test_outsider_cannot_decide(self):
        self.act("fr", "org_join", key="brics")

        with self.assertRaises(war_orgs.OrgError):
            self.act("us", "org_accept", "fr", "brics")

    def test_upgrade_costs_money_and_stops_at_maximum(self):
        self.players["us"]["state"]["funds"] = 1000

        for _ in range(war_orgs.MAX_LEVEL - 1):
            self.act("us", "org_upgrade", key="nato")

        self.assertEqual(self.players["us"]["state"]["funds"], 600)
        self.assertEqual(
            war_orgs.bonus(self.world, self.theme, "fr", "defense"), 5
        )

        with self.assertRaises(war_orgs.OrgError):
            self.act("us", "org_upgrade", key="nato")

    def test_own_organization(self):
        war_orgs.create(
            self.world, self.theme, "ru", "Новый союз", "income", "Торговля",
            True, self.players,
        )
        self.assertEqual(war_orgs.members(self.world, "own1"), ["ru"])
        self.assertEqual(self.players["ru"]["state"]["funds"], 20)
        self.act("fr", "org_join", key="own1")
        self.act("ru", "org_accept", "fr", "own1")
        self.assertIn("fr", war_orgs.members(self.world, "own1"))
        self.act("ru", "org_dissolve", key="own1")
        self.assertNotIn("own1", war_orgs.catalogue(self.world, self.theme))

    def test_attack_gives_grounds_for_court(self):
        with self.assertRaises(war_orgs.OrgError):
            self.act("fr", "sue", "ru")

        war_orgs.violation(self.world, "ru", "fr")
        self.act("fr", "sue", "ru")
        before = self.players["fr"]["state"]["funds"]
        self.act("ru", "court_accept", "fr")

        self.assertEqual(self.players["fr"]["state"]["funds"], before + 50)
        self.assertEqual(self.world["cases"], [])
        self.assertEqual(self.world["violations"], [])

    def test_attack_on_ally_and_un_member_is_punished(self):
        target = next(
            k for k, v in self.world["regions"].items() if v == "fr"
        )
        self.players["us"]["orders"] = {
            "attack": {"region": target, "force": 1}
        }
        events, _ = war_world.process(
            self.world, self.theme, 1, self.players, lambda key: 10
        )
        text = " ".join(events)

        self.assertIn("НАТО", text)
        self.assertIn("Устав ООН", text)
        self.assertIn({"by": "us", "against": "fr"}, self.world["violations"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
