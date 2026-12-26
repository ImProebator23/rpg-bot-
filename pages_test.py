"""Новые страницы: всё для установки и офлайн-версии на месте."""

import json
import os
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
