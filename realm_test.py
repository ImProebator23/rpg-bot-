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
        self.assertEqual(data["world"]["treaties"][0]["kind"], "trade")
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

    def test_year_is_read_from_the_story(self):
        self.assertEqual(realm.guess_year("Начинай 1941 год, 22 июня"), 1941)
        self.assertIsNone(realm.guess_year("Просто сказка"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
