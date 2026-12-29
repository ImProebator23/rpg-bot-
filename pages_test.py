"""Новые страницы: всё для установки и офлайн-версии на месте."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as file:
        return file.read()


class PagesTests(unittest.TestCase):
    def test_server_serves_every_page_and_icon(self):
        server = read("bot.py")

        for path in ("/world", "/world.json", "/studio", "/library",
                     "/offline", "/sw.js", "/icon-192.png", "/icon-512.png"):
            self.assertIn(f'@app.get("{path}")', server)

    def test_city_map_hosts_are_allowed(self):
        server = read("bot.py")
        screen = read("web", "js", "citymap.js")

        for host in ("https://nominatim.openstreetmap.org",
                     "https://overpass-api.de", "https://maps.mail.ru"):
            self.assertIn(host, screen)
            self.assertIn(host, server)

        # Картам положен адрес сайта и подпись об источнике.
        tiles = read("web", "js", "tilemap.js")
        self.assertIn('referrerPolicy = "origin"', tiles)
        self.assertIn("участники OpenStreetMap", tiles)

    def test_city_genres_have_no_war_screen(self):
        screen = read("web", "js", "cityplay.js")

        for word in ("openFront", "openRealm", "globe", "Армия", "Заводы", "Призыв"):
            self.assertNotIn(word, screen)

        self.assertIn("showCity(storyId, genre)", read("web", "js", "gamemap.js"))

    def test_offline_program_opens_existing_pages(self):
        program = read("desktop", "offline.js")

        for page in ("offline", "library", "studio", "world"):
            self.assertIn(f"{page}.html", program)
            self.assertTrue(os.path.isfile(
                os.path.join(ROOT, "web", f"{page}.html")))

    def test_download_links_match_the_build(self):
        build = read(".github", "workflows", "desktop-build.yml")
        screen = read("web", "js", "install.js")

        for name in ("PathRPG-online.exe", "PathRPG-offline.exe"):
            self.assertIn(name, build)
            self.assertIn(name, screen)

    def test_world_map_is_complete(self):
        world = json.loads(read("web", "world.json"))

        self.assertGreater(len(world["countries"]), 170)

        for country in world["countries"]:
            self.assertTrue(country["name"])
            self.assertTrue(all(len(r) % 2 == 0 for r in country["rings"]))

    def test_chat_map_is_wired(self):
        self.assertIn('id="chat-map"', read("web", "index.html"))
        self.assertIn("css/gamemap.css", read("web", "index.html"))
        self.assertIn("initializeGameMap()", read("web", "js", "app.js"))

    @unittest.skipUnless(shutil.which("node"), "нет node")
    def test_fiction_worlds_are_stable_and_playable(self):
        script = """
            const {buildWorld} = await import("./gameworld.mjs");
            const sides = [["a", "Альфа"], ["b", "Бета"], ["c", "Гамма"]];
            const out = [];
            for (let i = 0; i < 300; i += 1) {
                const world = buildWorld(`story-${i}`, sides, [{name: "Форт", owner: "⚑ Бета"}]);
                const again = buildWorld(`story-${i}`, sides, [{name: "Форт", owner: "⚑ Бета"}]);
                const bad = world.countries.some((c) => c.label.some((n) => !Number.isFinite(n)) ||
                    c.rings.some((r) => r.length !== 8 || r.some((n) => !Number.isFinite(n))));
                out.push([bad, JSON.stringify(world) === JSON.stringify(again),
                    world.countries.length, world.countries[0].rings.length,
                    world.cities.some((city) => city[0] === "Форт" && city[4] === "b")]);
            }
            console.log(JSON.stringify(out));
        """
        # Копия с расширением .mjs читается любой версией node.
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(os.path.join(ROOT, "web", "js", "gameworld.js"),
                        os.path.join(folder, "gameworld.mjs"))
            done = subprocess.run(
                ["node", "--input-type=module", "-e", script],
                cwd=folder, capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)

        for bad, same, countries, cells, fort in json.loads(done.stdout):
            self.assertFalse(bad)
            self.assertTrue(same)
            self.assertEqual(countries, 12)
            self.assertGreater(cells, 0)
            self.assertTrue(fort)

    def test_era_maps_exist_and_are_in_russian(self):
        era = read("web", "js", "era.js")
        self.assertIn('@app.get("/history/<path:name>")', read("bot.py"))

        for key in ("bc500", "1900", "1938", "1941", "1945", "1960", "2010"):
            self.assertIn(f'"{key}"', era)
            world = json.loads(read("web", "history", f"{key}.json"))
            self.assertGreater(len(world["countries"]), 60)

        names = {c["name"] for c in json.loads(
            read("web", "history", "1900.json"))["countries"]}
        self.assertIn("Российская империя", names)
        self.assertIn("Османская империя", names)

        war = {c["name"] for c in json.loads(
            read("web", "history", "1941.json"))["countries"]}
        self.assertIn("Франция (под Германией)", war)
        self.assertNotIn("Латвия", war)

    @unittest.skipUnless(shutil.which("node"), "нет node")
    def test_year_picks_the_right_map(self):
        script = """
            const e = await import("./era.mjs");
            const dates = ["15 июня 1941 года, 22:00", "1900 год", "1 марта 1943 г.",
                "24 декабря 1991 года", "44 год до н. э.", "12.05.2026 10:00", "Утро"];
            console.log(JSON.stringify(dates.map((d) => [e.storyYear(d), e.snapshotFor(e.storyYear(d))])));
        """
        with tempfile.TemporaryDirectory() as folder:
            shutil.copy(os.path.join(ROOT, "web", "js", "era.js"),
                        os.path.join(folder, "era.mjs"))
            done = subprocess.run(
                ["node", "--input-type=module", "-e", script],
                cwd=folder, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [
            [1941, "1941"], [1900, "1900"], [1943, "1941"], [1991, "1960"],
            [-44, "bc500"], [2026, None], [None, None]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
