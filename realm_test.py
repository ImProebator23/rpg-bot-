"""Проверки государства без базы и сети."""

import unittest

import realm
import realm_data
import war_data


def die(value):
    return lambda key: value


class RealmTests(unittest.TestCase):
    def make(self, year=1941, country="ru"):
        return realm.build("world", year, 0, country, "")

    def test_1941_has_the_government_and_organizations_of_1941(self):
        view = realm.present(self.make())
        names = {org["name"] for org in view["orgs"]}

        self.assertEqual(view["government"]["title"], "СССР")
        self.assertIn("1936", view["government"]["law"])
        self.assertIn("Антигитлеровская коалиция", names)
        self.assertNotIn("ООН", names)
        self.assertNotIn("НАТО", names)
        joined = {org["name"] for org in view["orgs"] if org["joined"]}
        self.assertIn("Антигитлеровская коалиция", joined)
        self.assertNotIn("Лига Наций", joined)

    def test_today_uses_modern_law(self):
        view = realm.present(self.make(2026))
        joined = {org["name"] for org in view["orgs"] if org["joined"]}

        self.assertIn("ООН", joined)
        self.assertIn("БРИКС", joined)
        self.assertEqual(len(view["government"]["chapters"]), 9)

    def test_every_era_and_genre_can_be_built(self):
        for year in (900, 1500, 1812, 1914, 1938, 1962, 2000, 2026):
            data = realm.build("world", year, 0, "custom", "Моя страна")
            realm.present(data)
            realm.step(data, die(10))

        for code, theme in war_data.THEMES.items():
            if code in ("politics", "history"):
                continue

            for era in range(len(realm.eras_of(code))):
                data = realm.build(
                    code, 0, era, next(iter(theme["roles"])), ""
                )
                realm.step(data, die(20))
                self.assertTrue(realm.describe(data))

    def test_catalogues_name_known_countries(self):
        known = set(realm_data.COUNTRIES) | {"*"}

        for org in realm_data.WORLD_ORGS.values():
            self.assertTrue({s[0] for s in org["spans"]} <= known)

        for law in realm_data.WORLD_LAWS.values():
            self.assertTrue(set(law["parties"]) <= known)

    def test_offers_applications_and_laws_work_alone(self):
        data = self.make(2026)
        other = realm.present(data)["sides"][0][0]
        realm.act(data, die(20), "propose", other, "trade")
        self.assertIn("trade", [t["kind"] for t in data["world"]["treaties"]])
        realm.act(data, die(20), "org_join", "", "eu")
        self.assertIn("ru", data["world"]["members"]["eu"])
        self.assertEqual(data["world"]["applications"], [])
        realm.bill(data, die(20), "law", "О связи", "Связь для всех")
        realm.bill(data, die(1), "amendment", "О сроках", "Новый срок")
        self.assertEqual([b["title"] for b in data["bills"]], ["О связи"])
        self.assertIn("О связи", realm.describe(data))
        realm.repeal(data, "О связи")
        self.assertEqual(data["bills"], [])

    def test_orders_apply_on_the_next_period(self):
        data = self.make(2026)
        realm.set_orders(data, {"infantry": 1}, "", 2)
        realm.step(data, die(10))

        self.assertEqual(data["period"], 2)
        self.assertEqual(data["orders"], {})
        self.assertEqual(len(data["sides"]["ru"]["state"]["queue"]), 1)

    def test_constitution_follows_the_era(self):
        soviet = str(realm.present(self.make(1941))["constitution"])
        modern = str(realm.present(self.make(2026))["constitution"])

        self.assertIn("одна партия", soviet)
        self.assertIn("СНК", str(realm.present(self.make(1941))) )
        self.assertIn("Источник власти — народ", modern)

    def test_amendment_needs_a_vote(self):
        data = self.make(2026)
        state = data["sides"]["ru"]["state"]
        funds = state["funds"]
        realm.amend(data, die(20), "c:2.1", "Новые права граждан", "people")
        self.assertEqual(data["texts"]["c:2.1"], "Новые права граждан")
        self.assertEqual(state["funds"], funds - 40)
        realm.amend(data, die(1), "c:1.1", "Совсем другой строй", "parliament")
        self.assertNotIn("c:1.1", data["texts"])
        state["funds"] = 500
        realm.amend(data, die(20), "c:new", "Право на связь", "parliament")
        realm.amend(data, die(20), "c:n1", "", "parliament")
        realm.amend(data, die(20), "c:2.1", "", "people")
        self.assertEqual(data["texts"], {})

        with self.assertRaises(realm.StoryError):
            realm.amend(data, die(20), "c:99.9", "Несуществующая", "people")

        with self.assertRaises(realm.StoryError):
            realm.amend(data, die(20), "o:nato:1", "Чужой устав", "")

    def test_charters_and_conventions_are_rewritten_by_members(self):
        data = self.make(2026)
        realm.amend(data, die(20), "o:un:1", "Новая цель организации", "")
        view = realm.present(data)
        un = next(o for o in view["orgs"] if o["code"] == "un")
        self.assertEqual(un["charter"][0]["text"], "Новая цель организации")
        law = view["laws"][0]["code"]

        if not view["laws"][0]["signed"]:
            realm.act(data, die(20), "law_join", "", law)

        realm.amend(data, die(20), f"l:{law}", "Новый текст конвенции", "")
        self.assertTrue(realm.present(data)["laws"][0]["changed"])

    def test_own_country_is_described_to_the_ai(self):
        data = realm.build("world", 1941, 0, "custom", "Моя")

        self.assertIn("новое государство", realm.describe(data))

    def test_votes_cannot_be_rerolled(self):
        data = self.make(2026)
        keys = []

        def record(key):
            keys.append(key)
            return 1

        for via in ("a", "b"):
            realm.amend(data, record, "o:un:1", "Новая цель организации", via)

        realm.bill(data, record, "law", "Первый", "")
        realm.bill(data, record, "law", "Второй", "")
        self.assertEqual(len(set(keys)), 2)

    def test_new_organization_has_a_clean_charter(self):
        data = self.make(2026)
        realm.found(data, die(1), "Клуб один", next(iter(realm.war_orgs.BONUSES)), "Цель", False)
        realm.amend(data, die(20), "o:own1:1", "Особая цель клуба", "")
        realm.act(data, die(20), "org_dissolve", "", "own1")
        data["sides"]["ru"]["state"]["funds"] = 500
        realm.found(data, die(1), "Клуб два", next(iter(realm.war_orgs.BONUSES)), "Цель", False)

        self.assertNotIn("o:own1:1", data["texts"])

    def test_advisors_always_answer(self):
        for year in (900, 1941, 2026):
            data = realm.build("world", year, 0, "custom", "Моя")
            advice = realm.present(data)["advisors"]["items"]
            self.assertEqual(len(advice), 6)
            self.assertTrue(all(item["text"] for item in advice))

    def test_advisors_are_hired_upgraded_and_dismissed(self):
        data = self.make(2026)
        state = data["sides"]["ru"]["state"]
        state["funds"] = 1000
        team = realm.present(data)["advisors"]
        self.assertEqual((team["slots"], team["used"], team["free"]), (3, 0, 3))
        self.assertTrue(all(item["next"] and item["cost"] == 60 for item in team["items"]))

        realm.present(data)
        data["world"]["sanctions"] = []
        before = realm.present(data)["income"]
        realm.act(data, die(10), "advisor_hire", "", "economy")
        self.assertEqual(state["funds"], 940)
        self.assertEqual(realm.present(data)["income"], before + 5)

        for _ in range(2):
            realm.act(data, die(10), "advisor_upgrade", "", "economy")

        economy = next(i for i in realm.present(data)["advisors"]["items"]
                       if i["code"] == "economy")
        self.assertEqual((economy["level"], economy["cost"], economy["next"]), (3, 0, ""))
        self.assertEqual(state["funds"], 1000 - 60 - 90 - 120)

        realm.act(data, die(10), "advisor_hire", "", "army")
        realm.act(data, die(10), "advisor_hire", "", "law")

        for action, code in (("advisor_hire", "intel"), ("advisor_hire", "army"),
                             ("advisor_upgrade", "economy"),
                             ("advisor_upgrade", "intel"),
                             ("advisor_fire", "intel"), ("advisor_hire", "bad")):
            funds = state["funds"]
            with self.assertRaises(realm.StoryError):
                realm.act(data, die(10), action, "", code)
            self.assertEqual(state["funds"], funds)

        army = state["army"]
        realm.step(data, die(10))
        self.assertEqual(state["army"], min(100, army + 2))

        realm.act(data, die(10), "advisor_fire", "", "army")
        self.assertEqual(realm.present(data)["advisors"]["free"], 1)

        state["funds"] = 0
        with self.assertRaises(realm.StoryError):
            realm.act(data, die(10), "advisor_hire", "", "intel")

        # Нанятые остаются после смены эпохи по сюжету.
        state["reforms"] = {"army": 1}
        realm.follow(data, "1941 год")
        fresh = data["sides"][data["country"]]["state"]
        self.assertEqual(fresh["advisors"], {"economy": 3, "law": 1})
        self.assertEqual(fresh["reforms"], {"army": 1})

    def test_counterintelligence_stops_raids(self):
        for counter, raided in ((40, True), (realm.realm_guide.GUARD, False)):
            data = self.make(2026)
            data["sides"]["ru"]["state"]["counter"] = counter
            rolls = []

            def roll(key):
                rolls.append(key)
                return 10

            realm.step(data, roll)
            self.assertEqual(any(k.startswith("raid:") for k in rolls), raided)

    def test_diplomacy_and_armies_follow_the_date(self):
        data = realm.build("world", 1941, 0, "de", "")
        data["date"], data["story_year"] = "15 июня 1941 года", 1941
        shown = realm.present(data)
        world = data["world"]
        self.assertIn({"sides": ["de", "ru"], "kind": "nonaggression"}, world["treaties"])
        self.assertEqual(world["wars"], [["de", "uk"]])
        self.assertNotIn("allies", [o["code"] for o in shown["orgs"]])
        self.assertEqual(data["sides"]["de"]["state"]["units"]["infantry"], 5)
        self.assertEqual(shown["units"]["cavalry"]["name"], "Танковый корпус")
        self.assertIn("7 309 000", " ".join(shown["reality"]["army"]))
        self.assertEqual(world["regions"]["r3"], "de")
        self.assertEqual(world["regions"]["r2"], "ru")
        self.assertTrue({"de", "ru", "us", "uk"} <= set(world["regions"].values()))

        # Свою сторону история не меняет сама, а только сообщает.
        data["date"] = "23 июня 1941 года"
        realm.present(data)
        self.assertNotIn(["de", "ru"], world["wars"])
        self.assertTrue(any("По истории" in line for line in data["log"]))

        other = realm.build("world", 1941, 0, "uk", "")
        other["date"] = "15 июня 1941 года"
        realm.present(other)
        other["date"] = "1 августа 1941 года"
        realm.present(other)
        self.assertIn(["de", "ru"], other["world"]["wars"])
        self.assertNotIn({"sides": ["de", "ru"], "kind": "nonaggression"},
                         other["world"]["treaties"])

    def test_war_blocks_treaties_and_can_end(self):
        data = realm.build("world", 1941, 0, "uk", "")
        realm.present(data)
        self.assertTrue(realm.at_war(data["world"], "uk", "de"))
        realm.act(data, die(20), "propose", "de", "trade")
        self.assertNotIn({"sides": ["uk", "de"], "kind": "trade"}, data["world"]["treaties"])
        realm.act(data, die(2), "peace", "de", "")
        self.assertTrue(realm.at_war(data["world"], "uk", "de"))
        realm.act(data, die(20), "peace", "de", "")
        self.assertFalse(realm.at_war(data["world"], "uk", "de"))
        realm.present(data)
        self.assertFalse(realm.at_war(data["world"], "uk", "de"))
        with self.assertRaises(realm.StoryError):
            realm.act(data, die(20), "peace", "de", "")

    def test_grand_strategy_turns(self):
        data = self.make(2026)
        state = data["sides"]["ru"]["state"]
        view = realm.present(data)["grand"]
        self.assertEqual(len(view["focuses"]), 13)
        g = state["grand"]
        mil = g["mil"]

        for action, kind in (("grand_focus", "i2"), ("grand_research", "x"),
                             ("grand_draft", "3"), ("grand_build", "x"),
                             ("grand_general", "x")):
            with self.assertRaises(realm.StoryError):
                realm.act(data, die(10), action, "", kind)

        realm.act(data, die(10), "grand_focus", "", "i1")
        realm.act(data, die(10), "grand_research", "", "weapons")
        realm.act(data, die(10), "grand_research", "", "industry")
        with self.assertRaises(realm.StoryError):
            realm.act(data, die(10), "grand_research", "", "defense")
        realm.act(data, die(10), "grand_build", "", "mil")
        realm.act(data, die(10), "grand_general", "", "attack")

        for _ in range(4):
            realm.step(data, die(10))

        self.assertIn("i1", g["done"])
        self.assertEqual(g["mil"], mil + 1)
        self.assertEqual(g["civ"], 5)
        self.assertEqual(g["tech"], {"weapons": 1, "industry": 1})
        self.assertGreaterEqual(g["bonus"]["attack"], 18)
        self.assertGreater(g["equipment"], 80)

        # Без снаряжения и людей войска не заказать.
        g["equipment"], state["funds"] = 0, 1000
        data["orders"] = {"build": {"infantry": 3}}
        have = state["units"]["infantry"]
        queued = len(state["queue"])
        realm.step(data, die(10))
        self.assertEqual(len(state["queue"]), queued)
        self.assertEqual(state["units"]["infantry"], have)
        self.assertEqual(state["funds"] >= 1000, True)

    def test_every_genre_has_grand_strategy(self):
        for genre in sorted(g for g in realm.THEMES if realm.eras_of(g)):
            data = realm.build(genre, 0, 0, "custom", "Моя сторона")
            view = realm.present(data)["grand"]
            self.assertEqual(len(view["needs"]), 4)
            realm.act(data, die(10), "grand_focus", "", "a1")
            realm.step(data, die(10))
            realm.step(data, die(10))
            self.assertIn("a1", data["sides"][data["country"]]["state"]["grand"]["done"])

    def test_every_section_explains_itself(self):
        data = self.make(2026)
        guide = realm.present(data)["guide"]

        for key in ("power", "constitution", "bills", "laws", "reforms",
                    "referendum", "diplomacy", "army", "orgs", "advisors", "log",
                    "focus", "industry", "research", "mobil"):
            self.assertTrue(guide[key], key)
            self.assertTrue(all(text.endswith(".") for text in guide[key]), key)

        self.assertIn("Свободно: 3", guide["advisors"][0])

    def test_year_is_read_from_the_story(self):
        self.assertEqual(realm.guess_year("Начинай 1941 год, 22 июня"), 1941)
        self.assertIsNone(realm.guess_year("Просто сказка"))
        self.assertEqual(realm.story_year("15 июня 1941 года, 22:00"), 1941)
        self.assertEqual(realm.story_year("882 год, утро"), 882)
        self.assertIsNone(realm.story_year("44 год до н. э."))
        self.assertIsNone(realm.story_year("Утро"))

    def test_state_follows_the_story_date(self):
        data = realm.build("world", 1991, 0, "ru", "")
        data["story_turns"] = 0
        data["sides"]["ru"]["state"]["funds"] = 777
        data["bills"].append({"type": "law", "title": "О связи", "text": "т", "period": 1})

        realm.follow(data, "15 июня 1941 года, 22:00")
        self.assertEqual(data["year"], 1941)
        self.assertEqual(data["sides"]["ru"]["name"], "СССР")
        self.assertEqual(data["sides"]["ru"]["state"]["funds"], 777)
        self.assertEqual(len(data["bills"]), 1)
        self.assertEqual(realm.present(data)["date"], "15 июня 1941 года, 22:00")

        realm.step(data, die(10))
        self.assertIn("— 15 июня 1941 года, 22:00 —", data["log"])
        self.assertFalse(any("Период" in line for line in data["log"]))

        # Любая пара лет даёт рабочее состояние.
        for year in (1, 882, 1700, 1812, 1914, 1945, 1946, 2026, 2100, 1941):
            realm.follow(data, f"{year} год")
            self.assertEqual(data["year"], year)
            realm.present(data)
            realm.describe(data)
            realm.step(data, die(20))

    def test_hero_is_read_only_when_named_clearly(self):
        cases = {
            "Адольф Гитлер. Начинай с недели до ВОВ.": "de",
            "Я — Иосиф Сталин, 1941 год": "ru",
            "Играю за Черчилля": "uk",
            "Ты президент Рузвельт.": "us",
            "Наполеон, начинай с 1812": "fr",
            "Играю за Германию с 1939": "de",
            "Я солдат и воюю против Гитлера": "",
            "Гитлер напал, а я простой врач": "",
            "Ленинград, 1941 год": "",
            "Я ленинградец": "",
            "Просто сказка": "",
        }

        for text, code in cases.items():
            self.assertEqual(realm.hero_country(text), code, text)

    def test_state_takes_the_side_of_the_hero(self):
        old = realm.build("world", 1941, 0, "ru", "")
        old["story_turns"] = 0
        old["bills"].append({"type": "law", "title": "О связи", "text": "т", "period": 1})
        self.assertTrue(realm.take_side(old, "de"))
        self.assertEqual(old["country"], "de")
        self.assertEqual(len(old["bills"]), 1)
        self.assertIn("Германи", realm.describe(old).splitlines()[0])
        self.assertFalse(realm.take_side(old, "de"))

        chosen = realm.build("world", 1941, 0, "ru", "")
        chosen["picked"] = True
        self.assertFalse(realm.take_side(chosen, "de"))

        story = {"genre": "historical", "game_time": "15 июня 1941 года", "total_turns": 1}
        made = realm.start_from_story(story, "de")
        self.assertEqual((made["country"], made["year"]), ("de", 1941))
        self.assertIsNone(realm.start_from_story(story, ""))
        self.assertIsNone(realm.start_from_story({**story, "genre": "fantasy"}, "de"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
