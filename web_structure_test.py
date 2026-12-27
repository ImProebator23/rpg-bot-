from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"

CSS_FILES = (
    "themes.css",
    "style.css",
    "animations.css",
    "mobile.css",
    "gamemap.css",
)

JS_FILES = (
    "config.js",
    "telegram.js",
    "api.js",
    "auth.js",
    "app.js",
)

THEMES = {
    "midnight",
    "telegram",
    "obsidian",
    "royal",
    "forest",
    "ocean",
    "crimson",
    "light",
}

PAGES = {
    "home",
    "create",
    "stories",
    "chat",
    "profile",
    "achievements",
    "settings",
    "admin",
}

GENRES = {
    "custom",
    "real_life",
    "historical",
    "alternative_history",
    "fantasy",
    "science_fiction",
    "cyberpunk",
    "survival",
    "post_apocalypse",
    "detective",
    "horror",
    "romance",
    "adventure",
    "military",
    "medieval",
    "space",
    "western",
    "pirates",
    "mythology",
    "superheroes",
    "steampunk",
    "wuxia",
    "spy",
    "crime",
    "business",
    "isekai",
    "ancient",
    "zombie",
}


def read_file(path):
    return path.read_text(encoding="utf-8")


class WebsiteParser(HTMLParser):
    def __init__(self):
        super().__init__()

        self.ids = []
        self.elements = {}
        self.pages = set()
        self.themes = set()
        self.folders = set()
        self.genres = set()
        self.stylesheets = []
        self.scripts = []
        self.inline_handlers = []
        self.labels = []
        self.icons = []
        self.options = {}
        self.current_select = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        element_id = attributes.get("id")

        if element_id:
            self.ids.append(element_id)
            self.elements[element_id] = attributes

        for name in attributes:
            if name.startswith("on"):
                self.inline_handlers.append(name)

        if tag == "section" and "data-page" in attributes:
            self.pages.add(attributes["data-page"])

        if "data-select-theme" in attributes:
            self.themes.add(attributes["data-select-theme"])

        if "data-folder" in attributes:
            self.folders.add(attributes["data-folder"])

        if "data-genre" in attributes:
            self.genres.add(attributes["data-genre"])

        if tag == "link" and attributes.get("rel") == "stylesheet":
            self.stylesheets.append(attributes.get("href"))

        if tag == "script":
            self.scripts.append(attributes)

        if tag == "label" and attributes.get("for"):
            self.labels.append(attributes["for"])

        if tag == "use":
            self.icons.append(attributes.get("href", ""))

        if tag == "select":
            self.current_select = element_id
            self.options[element_id] = set()

        if tag == "option" and self.current_select:
            self.options[self.current_select].add(
                attributes.get("value")
            )

    def handle_endtag(self, tag):
        if tag == "select":
            self.current_select = None


class WebsiteStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = read_file(WEB / "index.html")
        cls.parser = WebsiteParser()

        cls.parser.feed(cls.html)
        cls.parser.close()

        cls.javascript = {
            name: read_file(WEB / "js" / name)
            for name in JS_FILES
        }

        cls.css = {
            name: read_file(WEB / "css" / name)
            for name in CSS_FILES
        }

    def test_web_directory(self):
        self.assertTrue(WEB.is_dir())

    def test_index_exists(self):
        self.assertTrue((WEB / "index.html").is_file())

    def test_index_complete(self):
        self.assertTrue(
            self.html.strip().lower().endswith("</html>")
        )
        self.assertIn("</body>", self.html)

    def test_html_doctype(self):
        self.assertTrue(
            self.html.lstrip().lower().startswith("<!doctype html>")
        )

    def test_language(self):
        self.assertIn('lang="ru"', self.html)

    def test_charset(self):
        self.assertIn('charset="utf-8"', self.html.lower())

    def test_mobile_viewport(self):
        self.assertIn("width=device-width", self.html)
        self.assertIn("viewport-fit=cover", self.html)

    def test_zoom_not_disabled(self):
        self.assertNotIn("user-scalable=no", self.html)
        self.assertNotIn("maximum-scale=1", self.html)

    def test_no_duplicate_ids(self):
        duplicates = [
            name
            for name, count in Counter(self.parser.ids).items()
            if count > 1
        ]

        self.assertEqual(duplicates, [])

    def test_all_expected_pages(self):
        self.assertTrue(
            PAGES.issubset(self.parser.pages)
        )

    def test_all_css_files(self):
        for name in CSS_FILES:
            with self.subTest(name=name):
                self.assertTrue((WEB / "css" / name).is_file())
                self.assertGreater(len(self.css[name]), 500)

    def test_all_javascript_files(self):
        for name in JS_FILES:
            with self.subTest(name=name):
                self.assertTrue((WEB / "js" / name).is_file())
                self.assertGreater(len(self.javascript[name]), 500)

    def test_stylesheet_connections(self):
        expected = [
            f"./css/{name}"
            for name in CSS_FILES
        ]

        self.assertEqual(self.parser.stylesheets, expected)

    def test_telegram_sdk(self):
        sources = [
            script.get("src")
            for script in self.parser.scripts
        ]

        self.assertEqual(
            sources.count(
                "https://telegram.org/js/telegram-web-app.js"
            ),
            1
        )

    def test_application_module(self):
        scripts = [
            script
            for script in self.parser.scripts
            if script.get("src") == "./js/app.js"
        ]

        self.assertEqual(len(scripts), 1)
        self.assertEqual(scripts[0].get("type"), "module")

    def test_no_temporary_inline_javascript(self):
        for script in self.parser.scripts:
            self.assertTrue(script.get("src"))

    def test_no_inline_handlers(self):
        self.assertEqual(self.parser.inline_handlers, [])

    def test_all_themes(self):
        self.assertEqual(self.parser.themes, THEMES)

    def test_css_themes(self):
        for theme in THEMES:
            with self.subTest(theme=theme):
                self.assertIn(
                    f'data-theme="{theme}"',
                    self.css["themes.css"]
                )

    def test_default_theme(self):
        self.assertIn('data-theme="midnight"', self.html)

    def test_folders(self):
        self.assertEqual(
            self.parser.folders,
            {"active", "favorites", "archive", "trash"}
        )

    def test_genres(self):
        self.assertEqual(
            self.parser.options["story-genre"],
            GENRES
        )

    def test_home_genres_valid(self):
        self.assertEqual(len(self.parser.genres), 6)
        self.assertTrue(self.parser.genres.issubset(GENRES))

    def test_difficulty_options(self):
        self.assertEqual(
            self.parser.options["story-difficulty"],
            {"story", "easy", "normal", "hard", "realistic"}
        )

    def test_response_lengths(self):
        self.assertEqual(
            self.parser.options["story-length"],
            {"short", "medium", "long"}
        )

    def test_perspective_options(self):
        self.assertEqual(
            self.parser.options["story-perspective"],
            {"first", "second", "third"}
        )

    def test_style_options(self):
        self.assertEqual(
            self.parser.options["story-style"],
            {
                "balanced",
                "literary",
                "cinematic",
                "realistic",
                "atmospheric",
                "dynamic",
            }
        )

    def test_story_fields(self):
        required = {
            "story-title",
            "story-action",
            "story-action-count",
            "story-description",
            "story-genre",
            "story-style",
            "story-perspective",
            "story-length",
            "story-difficulty",
            "create-story-button",
        }

        self.assertTrue(required.issubset(self.parser.elements))

    def test_story_limits(self):
        expected = {
            "story-title": "100",
            "story-action": "2000",
            "story-description": "5000",
            "chat-input": "2000",
        }

        for name, maximum in expected.items():
            with self.subTest(name=name):
                self.assertEqual(
                    self.parser.elements[name]["maxlength"],
                    maximum
                )

    def test_chat_elements(self):
        required = {
            "chat-title",
            "chat-messages",
            "chat-input",
            "chat-send",
            "chat-regenerate",
            "chat-choices",
            "chat-scroll-down",
            "game-time",
            "game-location",
            "game-elapsed",
            "game-countdown",
        }

        self.assertTrue(required.issubset(self.parser.elements))

    def test_profile_elements(self):
        required = {
            "header-avatar",
            "header-name",
            "profile-name",
            "profile-avatar",
            "profile-username",
            "stat-stories",
            "stat-turns",
            "stat-achievements",
            "stat-generations",
        }

        self.assertTrue(required.issubset(self.parser.elements))

    def test_admin_hidden_initially(self):
        for name in (
            "admin-nav",
            "profile-admin-link",
            "page-admin",
        ):
            self.assertIn(
                "hidden",
                self.parser.elements[name]
            )

    def test_accessible_labels(self):
        for target in self.parser.labels:
            with self.subTest(target=target):
                self.assertIn(target, self.parser.elements)

    def test_svg_references(self):
        self.assertGreater(len(self.parser.icons), 5)

        for target in self.parser.icons:
            with self.subTest(target=target):
                self.assertTrue(target.startswith("#"))
                self.assertIn(target[1:], self.parser.elements)

    def test_css_braces(self):
        for name, source in self.css.items():
            with self.subTest(name=name):
                cleaned = re.sub(
                    r"/\*.*?\*/",
                    "",
                    source,
                    flags=re.DOTALL
                )

                self.assertEqual(
                    cleaned.count("{"),
                    cleaned.count("}")
                )

    def test_mobile_breakpoints(self):
        source = self.css["mobile.css"]

        for size in ("860px", "600px", "380px", "320px"):
            self.assertIn(size, source)

    def test_safe_areas(self):
        source = self.css["mobile.css"]

        self.assertIn("safe-area-inset-top", source)
        self.assertIn("safe-area-inset-bottom", source)
        self.assertIn("--tg-viewport-height", source)

    def test_reduced_motion(self):
        self.assertIn(
            "prefers-reduced-motion",
            self.css["animations.css"]
        )

    def test_local_javascript_imports(self):
        for name, source in self.javascript.items():
            imports = re.findall(
                r'from\s+["\'](\./[^"\']+)["\']',
                source
            )

            for imported in imports:
                with self.subTest(name=name, imported=imported):
                    self.assertTrue(
                        (WEB / "js" / imported).is_file()
                    )

    def test_no_legacy_admin_password(self):
        source = self.html + "\n".join(
            self.javascript.values()
        )

        self.assertNotIn("ADMIN_PASSWORD", source)
        self.assertNotIn("rpg_all_active_codes", source)
        self.assertNotIn("rpg_access_code", source)

    def test_no_unverified_telegram_identity(self):
        source = "\n".join(self.javascript.values())

        self.assertNotIn("initDataUnsafe", source)

    def test_no_provider_keys(self):
        source = self.html + "\n".join(
            self.javascript.values()
        )

        forbidden = (
            "GEMINI_API_KEY",
            "BOT_TOKEN",
            "DATABASE_URL",
            "WEBHOOK_SECRET",
        )

        for name in forbidden:
            self.assertNotIn(name, source)

    def test_no_direct_ai_requests(self):
        source = self.html + "\n".join(
            self.javascript.values()
        )

        self.assertNotIn("text.pollinations.ai", source)
        self.assertNotIn("generativelanguage.googleapis.com", source)
        self.assertNotIn("api.telegram.org/bot", source)

    def test_authentication_header(self):
        self.assertIn(
            "X-Telegram-Init-Data",
            self.javascript["api.js"]
        )

    def test_no_unsafe_html_in_modules(self):
        for name, source in self.javascript.items():
            with self.subTest(name=name):
                self.assertNotIn(".innerHTML =", source)
                self.assertNotIn("document.write(", source)
                self.assertNotIn("eval(", source)

    def test_request_protection(self):
        source = self.javascript["api.js"]

        self.assertIn("AbortController", source)
        self.assertIn("runExclusive", source)
        self.assertIn('cache: "no-store"', source)
        self.assertIn('redirect: "error"', source)

    def test_preview_mode_enabled(self):
        self.assertRegex(
            self.javascript["config.js"],
            r"previewMode\s*:\s*true"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
