"""Тесты фронта и особых дел жанров. База и сеть не нужны."""

import unittest

import front
import genre_quests
import realm


def die(value):
    return lambda key: value


class FrontTests(unittest.TestCase):
    def make(self, year=1941, country="de"):
        data = realm.build("world", year, 0, country, "")
        realm.front_view(data)
        return data

    def mine(self, data):
        return [d for d in data["front"]["divs"] if d["side"] == data["country"]]

    def test_every_map_has_provinces(self):
        for year in (-1000, 1, 500, 1200, 1914, 1941, 1950, 2026):
            cells, near, _ = front.atlas(front.map_key(year))
            self.assertGreater(len(cells), 1200)
            self.assertTrue(all(name in near[other] for name in near for other in near[name]))

    def test_front_opens_with_armies_on_own_land(self):
        data = self.make()
        state = data["front"]

        for side in data["sides"]:
            self.assertEqual(front.owner(state, state["home"][side]), side)
            self.assertTrue(all(front.owner(state, d["cell"]) == side
                                for d in state["divs"] if d["side"] == side))

    def test_neutral_land_is_closed_and_war_opens_it(self):
        data = self.make()
        state = data["front"]
        data["world"]["wars"], data["world"]["treaties"] = [], []
        division = self.mine(data)[0]
        target = state["home"]["ru"]

        with self.assertRaises(realm.StoryError):
            realm.front_act(data, die(10), "move", {"ids": [division["id"]], "to": target})

        realm.act(data, die(10), "declare", "ru", "")
        realm.front_act(data, die(10), "move", {"ids": [division["id"]], "to": target})
        self.assertEqual(division["to"], target)
        before = division["cell"]
        realm.step(data, die(10))
        self.assertNotEqual(division["cell"], before)

    def test_bad_orders_change_nothing(self):
        data = self.make()
        stock = data["sides"]["de"]["state"]["grand"]
        before = (len(self.mine(data)), stock["equipment"], stock["pp"])

        for action, value in (
            ("move", {"ids": [], "to": "0:0"}), ("move", {"ids": ["x"], "to": "0:0"}),
            ("move", {"ids": [10 ** 9], "to": "0:0"}), ("deploy", {"t": 99}),
            ("deploy", {"t": "0"}), ("template", {"parts": [], "name": "а"}),
            ("template", {"parts": [["inf"]], "name": "а"}),
            ("template", {"parts": ["inf"] * 7, "name": "а"}),
            ("drop_template", {"t": 0}), ("air", {"mission": "x"}),
            ("deal", {"mission": "annex"}), ("zzz", {}),
        ):
            with self.assertRaises(realm.StoryError, msg=(action, value)):
                realm.front_act(data, die(10), action, value)

        self.assertEqual(before, (len(self.mine(data)), stock["equipment"], stock["pp"]))

    def test_designer_and_deployment(self):
        data = self.make()
        stock = data["sides"]["de"]["state"]["grand"]
        stock["equipment"], stock["manpower"], stock["pp"] = 100, 100, 50
        realm.front_act(data, die(10), "template", {"parts": ["arm", "arm", "eng"], "name": "Клин"})
        view = realm.front_view(data)
        self.assertEqual(view["templates"][2]["attack"], 15)
        self.assertEqual(view["templates"][2]["speed"], 2)
        count = len(self.mine(data))
        realm.front_act(data, die(10), "deploy", {"t": 2})
        self.assertEqual(len(self.mine(data)), count + 1)
        self.assertEqual((stock["equipment"], stock["manpower"], stock["pp"]), (86, 97, 40))

    def test_capitulation_opens_conference(self):
        data = self.make()
        state = data["front"]
        data["world"]["wars"] = [["de", "ru"]]

        for name in front.lands(state)["ru"]:
            front.take(state, "de", name)

        state["divs"] = [d for d in state["divs"] if d["side"] != "ru"]
        realm.step(data, die(10))
        self.assertEqual(state["conference"], "ru")
        funds = data["sides"]["de"]["state"]["funds"]
        realm.front_act(data, die(10), "deal", {"mission": "reparations"})
        self.assertGreater(data["sides"]["de"]["state"]["funds"], funds)
        self.assertNotIn(["de", "ru"], data["world"]["wars"])
        self.assertEqual(front.taken(state, "de", "ru"), [])

    def test_white_peace_returns_land(self):
        data = self.make()
        state = data["front"]
        data["world"]["wars"] = [["de", "ru"]]
        name = front.lands(state)["ru"][0]
        front.take(state, "de", name)
        realm.act(data, die(20), "peace", "ru", "")
        self.assertEqual(front.owner(state, name), "ru")

    def test_encircled_divisions_lose_spirit(self):
        data = self.make()
        state = data["front"]
        division = self.mine(data)[0]
        division["cell"] = front.lands(state)["ru"][50]
        realm.step(data, die(10))
        self.assertLess(division["org"], 100)

    def test_genre_front_and_quests(self):
        for genre in sorted(g for g in realm.THEMES if realm.eras_of(g)):
            data = realm.build(genre, 0, 0, "custom", "Моя сторона")
            view = realm.front_view(data)
            self.assertIsNone(view["map"])
            self.assertTrue(all(s["divisions"] for s in view["sides"]), genre)
            realm.step(data, die(10))

    def test_team_and_base(self):
        data = realm.build("fantasy", 0, 0, "custom", "Моя")
        state = data["sides"]["custom"]["state"]
        state["funds"] = 500
        realm.act(data, die(10), "quest_hire", "", "0")
        person = state["quests"]["people"][0]
        realm.act(data, die(10), "quest_go", "", f"{person['id']}:0")

        with self.assertRaises(realm.StoryError):
            realm.act(data, die(10), "quest_go", "", f"{person['id']}:0")

        funds = state["funds"]
        self.assertTrue(genre_quests.turn(state, "fantasy", die(1)))
        self.assertEqual(state["funds"], funds + 35)
        realm.act(data, die(10), "quest_go", "", f"{person['id']}:2")
        genre_quests.turn(state, "fantasy", die(20))
        self.assertTrue(person["hurt"])

        base = {"funds": 500, "grand": {"manpower": 0, "equipment": 0, "pp": 0}}
        genre_quests.act(base, "space", "quest_build", "equipment", die(10))
        genre_quests.turn(base, "space", die(10))
        self.assertEqual(base["grand"]["equipment"], 5)
        self.assertIsNone(genre_quests.view(base, "history"))

    def test_every_genre_has_its_own_team_and_base(self):
        genres = set(realm.THEMES) - {"politics", "history"}
        self.assertEqual(set(genre_quests.GENRES), genres)

        for key in ("team", "base"):
            titles = [spec[key] for spec in genre_quests.GENRES.values()]
            self.assertEqual(len(titles), len(set(titles)))

        for genre, spec in genre_quests.GENRES.items():
            self.assertEqual((len(spec["roles"]), len(spec["jobs"]), len(spec["items"])),
                             (5, 3, 4), genre)


if __name__ == "__main__":
    unittest.main()
