"""Библиотека и офлайн-режим: файлы на месте и не устарели."""

import os
import re
import unittest

import build_library

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def read(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as file:
        return file.read()


class LibraryTests(unittest.TestCase):
    def test_library_file_is_current(self):
        current = read("library.json").replace("\r\n", "\n")

        self.assertEqual(
            current, build_library.dump(),
            "Запусти: python build_library.py",
        )

    def test_every_country_period_has_a_constitution(self):
        data = build_library.library()

        for country in data["countries"]:
            self.assertTrue(country["url"].startswith("http"))

            for period in country["periods"]:
                self.assertGreaterEqual(len(period["constitution"]), 8)

    def test_everything_saved_for_offline_exists(self):
        worker = read("sw.js")
        files = re.findall(r'"\./([^"]*)"', worker.split("const FILES")[1]
                           .split("];")[0])

        for name in files:
            path = name if "." in name else f"{name}.html"
            self.assertTrue(os.path.isfile(os.path.join(WEB, path)), name)

    def test_offline_pages_import_only_saved_modules(self):
        saved = read("sw.js")

        for name in ("offline.js", "library.js", "offline-engine.js", "studio.js",
                     "world.js", "page.js", "globe.js"):
            for module in re.findall(r'from "\./([^"]+)"', read("js", name)):
                self.assertIn(f"./js/{module}", saved)


if __name__ == "__main__":
    unittest.main(verbosity=2)
