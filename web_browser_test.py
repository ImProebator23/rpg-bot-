from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit
import unittest


ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
ARTIFACTS = ROOT / "web-artifacts"

TELEGRAM_SDK = "https://telegram.org/js/telegram-web-app.js"

THEMES = (
    "midnight",
    "telegram",
    "obsidian",
    "royal",
    "forest",
    "ocean",
    "crimson",
    "light",
)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


class LocalWebsite:
    def __init__(self):
        self.server = None
        self.thread = None
        self.origin = None

    def start(self):
        handler = partial(
            QuietHandler,
            directory=str(WEB)
        )

        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            handler
        )

        port = self.server.server_address[1]

        self.origin = f"http://127.0.0.1:{port}"

        self.thread = Thread(
            target=self.server.serve_forever,
            daemon=True
        )

        self.thread.start()

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()

        if self.thread:
            self.thread.join(timeout=5)


class BrowserEnvironment:
    def __init__(self):
        self.website = LocalWebsite()
        self.playwright = None
        self.browser = None

    def start(self):
        from playwright.sync_api import sync_playwright

        ARTIFACTS.mkdir(exist_ok=True)

        self.website.start()

        try:
            self.playwright = sync_playwright().start()

            self.browser = self.playwright.chromium.launch(
                headless=True
            )

        except Exception:
            self.stop()
            raise

    def stop(self):
        if self.browser:
            self.browser.close()

        if self.playwright:
            self.playwright.stop()

        self.website.stop()


class WebsiteBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.environment = BrowserEnvironment()
        cls.environment.start()

    @classmethod
    def tearDownClass(cls):
        cls.environment.stop()

    def setUp(self):
        self.context = self.environment.browser.new_context(
            viewport={"width": 1440, "height": 900},
            locale="ru-RU",
            service_workers="block"
        )

        self.addCleanup(self.context.close)

        self.errors = []
        self.external_requests = []

        # Меню при входе проверяется отдельно и не должно закрывать страницу.
        self.context.add_init_script(
            "sessionStorage.setItem('path_rpg_v4_start', 'seen')"
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(5000)

        self.page.on(
            "pageerror",
            lambda error: self.errors.append(str(error))
        )

        self.context.route("**/*", self.route_request)

        self.open_home()

    def tearDown(self):
        self.assertEqual(
            self.errors,
            [],
            "JavaScript errors detected"
        )

        self.assertEqual(
            self.external_requests,
            [],
            "Unexpected external requests"
        )

    def route_request(self, route):
        url = route.request.url

        if url == TELEGRAM_SDK:
            route.fulfill(
                status=200,
                content_type="application/javascript",
                body="window.Telegram = undefined;"
            )
            return

        if url.startswith(self.environment.website.origin + "/"):
            route.continue_()
            return

        self.external_requests.append(urlsplit(url).hostname)
        route.abort()

    def open_home(self):
        self.page.goto(
            self.environment.website.origin + "/index.html",
            wait_until="load"
        )

        self.page.wait_for_selector("#app", state="visible")

        self.wait_for_page("home")

    def wait_for_page(self, name):
        self.page.wait_for_function(
            "(name) => document.documentElement.dataset.page === name",
            arg=name
        )

        self.page.wait_for_selector(
            f"#page-{name}",
            state="visible"
        )

    def go(self, name):
        self.page.evaluate(
            "(name) => { location.hash = name; }",
            name
        )

        self.wait_for_page(name)

    def resize(self, width, height):
        self.page.set_viewport_size({
            "width": width,
            "height": height
        })

        self.page.evaluate(
            "() => new Promise(resolve => requestAnimationFrame(resolve))"
        )

    def assert_no_horizontal_overflow(self):
        dimensions = self.page.evaluate(
            """() => ({
                viewport: window.innerWidth,
                content: document.documentElement.scrollWidth
            })"""
        )

        self.assertLessEqual(
            dimensions["content"],
            dimensions["viewport"] + 1,
            str(dimensions)
        )

    def screenshot(self, filename):
        self.page.screenshot(
            path=str(ARTIFACTS / filename),
            full_page=True,
            animations="disabled"
        )

    def test_application_visible(self):
        self.assertTrue(
            self.page.locator("#app").is_visible()
        )

    def test_home_title(self):
        title = self.page.locator("#home-title").inner_text()

        self.assertIn("Каждый выбор", title)
        self.assertIn("меняет мир", title)

    def test_preview_status(self):
        self.assertEqual(
            self.page.locator("#connection-label").inner_text(),
            "Режим предпросмотра."
        )

    def test_desktop_sidebar(self):
        self.assertTrue(
            self.page.locator(".sidebar").is_visible()
        )

        self.assertFalse(
            self.page.locator(".bottom-nav").is_visible()
        )

    def test_mobile_menu(self):
        self.resize(390, 844)

        self.assertFalse(
            self.page.locator(".sidebar").is_visible()
        )

        self.assertTrue(
            self.page.locator(".bottom-nav").is_visible()
        )

    def test_desktop_navigation(self):
        for name in (
            "stories",
            "achievements",
            "profile",
            "settings",
            "home",
        ):
            with self.subTest(page=name):
                self.page.locator(
                    f'.sidebar [data-nav="{name}"]'
                ).click()

                self.wait_for_page(name)

    def test_mobile_navigation(self):
        self.resize(390, 844)

        for name in (
            "stories",
            "create",
            "achievements",
            "profile",
            "home",
        ):
            with self.subTest(page=name):
                self.page.locator(
                    f'.bottom-nav [data-nav="{name}"]'
                ).click()

                self.wait_for_page(name)

    def test_only_one_active_page(self):
        for name in (
            "home",
            "create",
            "stories",
            "settings",
            "profile",
            "achievements",
        ):
            with self.subTest(page=name):
                self.go(name)

                visible = self.page.locator(
                    "section[data-page]:not([hidden])"
                )

                self.assertEqual(visible.count(), 1)

    def test_unknown_page_redirect(self):
        self.page.evaluate(
            "() => { location.hash = 'unknown-page'; }"
        )

        self.page.wait_for_function(
            "() => location.hash === '#home'"
        )

    def test_admin_hidden_in_preview(self):
        self.assertFalse(
            self.page.locator("#admin-nav").is_visible()
        )

        self.go("profile")

        self.assertFalse(
            self.page.locator("#profile-admin-link").is_visible()
        )

    def test_admin_navigation_protected(self):
        self.go("profile")

        self.page.evaluate(
            "() => { location.hash = 'admin'; }"
        )

        self.wait_for_page("home")

        self.assertFalse(
            self.page.locator("#page-admin").is_visible()
        )

    def test_chat_requires_story(self):
        self.page.evaluate(
            "() => { location.hash = 'chat'; }"
        )

        self.wait_for_page("stories")

    def test_all_themes(self):
        self.go("settings")

        colors = set()

        for theme in THEMES:
            with self.subTest(theme=theme):
                button = self.page.locator(
                    f'[data-select-theme="{theme}"]'
                )

                button.click()

                selected = self.page.locator("html").get_attribute(
                    "data-theme"
                )

                self.assertEqual(selected, theme)
                self.assertEqual(
                    button.get_attribute("aria-pressed"),
                    "true"
                )

                color = self.page.evaluate(
                    """() => getComputedStyle(
                        document.documentElement
                    ).getPropertyValue("--bg").trim()"""
                )

                self.assertTrue(color.startswith("#"))
                colors.add(color.lower())

        self.assertEqual(len(colors), 8)

    def test_single_selected_theme(self):
        self.go("settings")

        self.page.locator(
            '[data-select-theme="ocean"]'
        ).click()

        self.assertEqual(
            self.page.locator(".theme-option.selected").count(),
            1
        )

    def test_light_theme_color_scheme(self):
        self.go("settings")

        self.page.locator(
            '[data-select-theme="light"]'
        ).click()

        scheme = self.page.evaluate(
            "() => getComputedStyle(document.documentElement).colorScheme"
        )

        self.assertIn("light", scheme)

    def test_theme_color_meta(self):
        self.go("settings")

        self.page.locator(
            '[data-select-theme="forest"]'
        ).click()

        color = self.page.locator(
            'meta[name="theme-color"]'
        ).get_attribute("content")

        self.assertEqual(color.lower(), "#0c1713")

    def test_font_size_control(self):
        self.go("settings")

        for size in (12, 16, 20, 24, 32):
            with self.subTest(size=size):
                self.page.locator("#font-size").fill(str(size))

                expected = f"{size}px"

                actual = self.page.locator(
                    ".reading-preview"
                ).evaluate(
                    "(element) => getComputedStyle(element).fontSize"
                )

                self.assertEqual(actual, expected)

    def test_animation_toggle(self):
        self.go("settings")

        toggle = self.page.locator("#animations-toggle")
        toggle.uncheck()

        self.assertEqual(
            self.page.locator("html").get_attribute(
                "data-animations"
            ),
            "false"
        )

        toggle.check()

        self.assertEqual(
            self.page.locator("html").get_attribute(
                "data-animations"
            ),
            "true"
        )

    def test_reduced_motion(self):
        self.page.emulate_media(reduced_motion="reduce")

        animation = self.page.locator(
            ".genre-card"
        ).first.evaluate(
            "(element) => getComputedStyle(element).animationName"
        )

        self.assertEqual(animation, "none")

    def test_all_home_genres(self):
        genres = (
            "fantasy",
            "historical",
            "science_fiction",
            "real_life",
            "romance",
            "survival",
        )

        for genre in genres:
            with self.subTest(genre=genre):
                self.go("home")

                self.page.locator(
                    f'[data-genre="{genre}"]'
                ).click()

                self.wait_for_page("create")

                self.assertEqual(
                    self.page.locator("#story-genre").input_value(),
                    genre
                )

    def test_story_action_counter(self):
        self.go("create")

        text = "Начинай 1941 год, 22 июня, 03:45."

        self.page.locator("#story-action").fill(text)

        self.assertEqual(
            self.page.locator("#story-action-count").inner_text(),
            f"{len(text)} / 2000"
        )

    def test_custom_story_creation_fields(self):
        self.go("create")

        self.page.locator("#story-title").fill(
            "Тестовая история"
        )

        self.page.locator("#story-genre").select_option(
            "historical"
        )

        self.page.locator("#story-difficulty").select_option(
            "realistic"
        )

        self.page.locator(
            ".advanced-settings summary"
        ).click()

        self.page.locator("#story-description").fill(
            "Проверка описания игрового мира."
        )

        self.page.locator("#story-style").select_option(
            "literary"
        )

        self.assertEqual(
            self.page.locator("#story-style").input_value(),
            "literary"
        )

    def test_preview_cannot_generate(self):
        self.go("create")

        self.assertTrue(
            self.page.locator("#create-story-button").is_disabled()
        )

    def test_story_folders(self):
        self.go("stories")

        for folder in (
            "favorites",
            "archive",
            "trash",
            "active",
        ):
            with self.subTest(folder=folder):
                button = self.page.locator(
                    f'[data-folder="{folder}"]'
                )

                button.click()

                self.assertEqual(
                    button.get_attribute("aria-pressed"),
                    "true"
                )

                self.assertEqual(
                    self.page.locator(
                        "#story-folders .active"
                    ).count(),
                    1
                )

    def test_toast_notification(self):
        self.page.evaluate(
            """async () => {
                const app = await import("./js/app.js");
                app.showToast("Проверка уведомления", "success");
            }"""
        )

        self.assertEqual(
            self.page.locator(".toast").inner_text(),
            "Проверка уведомления"
        )

    def test_toast_uses_text_only(self):
        self.page.evaluate(
            """async () => {
                const app = await import("./js/app.js");
                app.showToast("<strong>Текст</strong>");
            }"""
        )

        self.assertEqual(
            self.page.locator(".toast strong").count(),
            0
        )

        self.assertIn(
            "<strong>",
            self.page.locator(".toast").inner_text()
        )

    def test_toast_limit(self):
        self.page.evaluate(
            """async () => {
                const app = await import("./js/app.js");

                for (let i = 0; i < 10; i++) {
                    app.showToast("Проверка " + i);
                }
            }"""
        )

        self.assertEqual(
            self.page.locator(".toast").count(),
            4
        )

    def test_phone_widths(self):
        sizes = (
            (320, 568),
            (360, 800),
            (375, 812),
            (390, 844),
            (412, 915),
            (430, 932),
        )

        for width, height in sizes:
            with self.subTest(width=width, height=height):
                self.resize(width, height)
                self.assert_no_horizontal_overflow()

    def test_tablet_sizes(self):
        for width, height in (
            (768, 1024),
            (820, 1180),
            (1024, 768),
        ):
            with self.subTest(width=width):
                self.resize(width, height)
                self.assert_no_horizontal_overflow()

    def test_desktop_resolutions(self):
        for width, height in (
            (1280, 720),
            (1366, 768),
            (1440, 900),
            (1920, 1080),
        ):
            with self.subTest(width=width):
                self.resize(width, height)
                self.assert_no_horizontal_overflow()

    def test_mobile_pages_overflow(self):
        self.resize(390, 844)

        for name in (
            "home",
            "stories",
            "create",
            "profile",
            "settings",
            "achievements",
        ):
            with self.subTest(page=name):
                self.go(name)
                self.assert_no_horizontal_overflow()

    def test_landscape_screen(self):
        self.resize(844, 390)
        self.assert_no_horizontal_overflow()

    def test_screenshot_desktop_home(self):
        self.resize(1440, 900)
        self.screenshot("01-desktop-home.png")

    def test_screenshot_mobile_home(self):
        self.resize(390, 844)
        self.screenshot("02-mobile-home.png")

    def test_screenshot_create(self):
        self.resize(390, 844)
        self.go("create")

        self.page.locator(
            ".advanced-settings summary"
        ).click()

        self.screenshot("03-create-story.png")

    def test_screenshot_settings(self):
        self.resize(390, 844)
        self.go("settings")
        self.screenshot("04-mobile-settings.png")

    def test_screenshot_telegram_theme(self):
        self.go("settings")

        self.page.locator(
            '[data-select-theme="telegram"]'
        ).click()

        self.go("home")

        self.screenshot("05-telegram-theme.png")

    def test_screenshot_light_theme(self):
        self.go("settings")

        self.page.locator(
            '[data-select-theme="light"]'
        ).click()

        self.go("home")

        self.screenshot("06-light-theme.png")

    def test_screenshot_profile(self):
        self.resize(390, 844)
        self.go("profile")
        self.screenshot("07-mobile-profile.png")


if __name__ == "__main__":
    unittest.main(verbosity=2)
