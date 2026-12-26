import json
from urllib.parse import urlsplit
import unittest

from web_browser_test import (
    BrowserEnvironment,
    TELEGRAM_SDK,
    WEB,
    ARTIFACTS,
)


FAKE_INIT_DATA = "query_id=local_test&user=test&hash=local_test"

FAKE_TELEGRAM = """
window.Telegram = {
    WebApp: {
        initData: "query_id=local_test&user=test&hash=local_test",
        viewportHeight: 844,
        viewportStableHeight: 844,

        safeAreaInset: {
            top: 0,
            bottom: 0,
            left: 0,
            right: 0
        },

        contentSafeAreaInset: {
            top: 0,
            bottom: 0,
            left: 0,
            right: 0
        },

        ready() {},
        expand() {},
        close() {},
        onEvent() {},
        offEvent() {},
        setHeaderColor() {},
        setBackgroundColor() {},
        setBottomBarColor() {},
        enableClosingConfirmation() {},
        disableClosingConfirmation() {},

        isVersionAtLeast() {
            return true;
        },

        BackButton: {
            show() {},
            hide() {},
            onClick(handler) {
                window.__backHandler = handler;
            },
            offClick() {
                window.__backHandler = null;
            }
        },

        HapticFeedback: {
            notificationOccurred() {},
            selectionChanged() {},
            impactOccurred() {}
        }
    }
};
"""


class WebsiteAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.environment = BrowserEnvironment()
        cls.environment.start()

        cls.config_source = (
            WEB / "js" / "config.js"
        ).read_text(encoding="utf-8")

        if "previewMode: true" not in cls.config_source:
            raise RuntimeError(
                "Expected development preview mode."
            )

    @classmethod
    def tearDownClass(cls):
        cls.environment.stop()

    def setUp(self):
        self.context = self.environment.browser.new_context(
            viewport={"width": 1280, "height": 850},
            locale="ru-RU",
            service_workers="block"
        )

        self.addCleanup(self.context.close)

        # Меню при входе проверяется отдельно и не должно закрывать страницу.
        self.context.add_init_script(
            "sessionStorage.setItem('path_rpg_v4_start', 'seen')"
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(6000)

        self.errors = []
        self.external_requests = []
        self.requests = []

        self.admin = False
        self.granted = True
        self.maintenance = False
        self.connected_telegram = True
        self.session_error = None
        self.invalid_session = False
        self.first_name = "Тестовый игрок"

        self.custom_responses = {}

        self.page.on(
            "pageerror",
            lambda error: self.errors.append(str(error))
        )

        self.context.route("**/*", self.route_request)

    def tearDown(self):
        self.assertEqual(self.errors, [])
        self.assertEqual(self.external_requests, [])

    def success(self, route, data, status=200):
        route.fulfill(
            status=status,
            content_type="application/json",
            body=json.dumps({
                "success": True,
                "data": data,
                "request_id": "local-test-request"
            })
        )

    def failure(self, route, status, code, message):
        route.fulfill(
            status=status,
            content_type="application/json",
            body=json.dumps({
                "success": False,
                "error": {
                    "code": code,
                    "message": message,
                },
                "request_id": "local-test-request",
            })
        )

    def session_data(self):
        return {
            "authenticated": True,
            "profile": {
                "telegram_id": "999000001",
                "first_name": self.first_name,
                "last_name": "",
                "username": "test_player",
                "is_admin": self.admin,
                "access_granted": self.granted,
                "notifications_enabled": False,
            },
            "access": {
                "granted": self.granted,
                "invite_required": not self.granted,
                "maintenance": self.maintenance,
                "can_play": (
                    self.granted and
                    (not self.maintenance or self.admin)
                ),
            },
            "configuration": {
                "name": "Путь: Бесконечная RPG",
                "version": "4.0.0",
                "language": "ru",
                "features": {
                    "cloud_saves": True,
                    "achievements": True,
                    "regeneration": True,
                },
            },
            "limits": {
                "max_action_length": 5000 if self.admin else 2000,
                "max_stories": 50 if self.admin else 10,
            },
        }

    def route_request(self, route):
        request = route.request
        url = request.url
        origin = self.environment.website.origin
        parsed = urlsplit(url)

        if url == TELEGRAM_SDK:
            source = (
                FAKE_TELEGRAM
                if self.connected_telegram
                else "window.Telegram = undefined;"
            )

            route.fulfill(
                status=200,
                content_type="application/javascript",
                body=source
            )
            return

        if url == origin + "/js/config.js":
            config = self.config_source.replace(
                "previewMode: true",
                "previewMode: false",
                1
            )

            route.fulfill(
                status=200,
                content_type="application/javascript",
                body=config
            )
            return

        if url.startswith(origin + "/"):
            route.continue_()
            return

        if (
            parsed.scheme == "https" and
            parsed.hostname == "rpg-bot-iq7g.onrender.com" and
            parsed.path.startswith("/api/")
        ):
            self.handle_api(route)
            return

        self.external_requests.append(parsed.hostname)
        route.abort()

    def handle_api(self, route):
        request = route.request
        path = urlsplit(request.url).path
        method = request.method

        cors = {
            "Access-Control-Allow-Origin":
                self.environment.website.origin,

            "Access-Control-Allow-Methods":
                "GET, POST, PATCH, DELETE, OPTIONS",

            "Access-Control-Allow-Headers":
                "Content-Type, X-Telegram-Init-Data, X-Request-ID",

            "Cache-Control": "no-store",
        }

        if method == "OPTIONS":
            route.fulfill(
                status=204,
                headers=cors
            )
            return

        headers = request.headers

        body = None

        if request.post_data:
            try:
                body = request.post_data_json
            except Exception:
                body = None

        self.requests.append({
            "path": path,
            "method": method,
            "headers": headers,
            "body": body,
            "url": request.url,
        })

        def send(data, status=200):
            route.fulfill(
                status=status,
                headers=cors,
                content_type="application/json",
                body=json.dumps({
                    "success": True,
                    "data": data,
                    "request_id": "local-test-request",
                })
            )

        def error(status, code, message):
            route.fulfill(
                status=status,
                headers=cors,
                content_type="application/json",
                body=json.dumps({
                    "success": False,
                    "error": {
                        "code": code,
                        "message": message,
                    },
                    "request_id": "local-test-request",
                })
            )

        if headers.get("x-telegram-init-data") != FAKE_INIT_DATA:
            error(401, "AUTH_REQUIRED", "Требуется авторизация.")
            return

        if path in self.custom_responses:
            response = self.custom_responses[path]

            if callable(response):
                response = response()

            if response == "network_error":
                route.abort()
                return

            if response == "invalid_json":
                route.fulfill(
                    status=200,
                    headers=cors,
                    content_type="application/json",
                    body="{broken json"
                )
                return

            if response == "html":
                route.fulfill(
                    status=200,
                    headers=cors,
                    content_type="text/html",
                    body="<html>Unexpected response</html>"
                )
                return

            status, result = response

            if status >= 400:
                error(
                    status,
                    result["code"],
                    result["message"]
                )
            else:
                send(result, status)

            return

        if path == "/api/session":
            if self.session_error:
                error(*self.session_error)
                return

            if self.invalid_session:
                send({"authenticated": True})
                return

            send(self.session_data())
            return

        if path == "/api/settings":
            send({
                "settings": {
                    "theme": "ocean",
                    "font_size": 18,
                    "animations": True,
                    "haptic_feedback": True,
                    "sound_enabled": False,
                    "auto_scroll": True,
                    "show_timestamps": True,
                    "response_length": "long",
                }
            })
            return

        if path == "/api/account/usage":
            send({
                "daily_limit": 30,
                "used_today": 7,
                "remaining_today": 23,
            })
            return

        if path == "/api/access/activate":
            if body == {"code": "PATH-AAAAA-BBBBB-CCCCC"}:
                self.granted = True

                send({
                    "activated": True,
                    "access_granted": True,
                    "can_play": True,
                    "maintenance": False,
                })
                return

            error(
                400,
                "INVALID_INVITE",
                "Код приглашения недействителен."
            )
            return

        error(404, "NOT_FOUND", "Маршрут не найден.")

    def open_app(self):
        self.page.goto(
            self.environment.website.origin + "/index.html",
            wait_until="load"
        )

    def wait_for_app(self):
        self.page.wait_for_selector(
            "#app",
            state="visible"
        )

        self.page.wait_for_function(
            "() => document.documentElement.dataset.page === 'home'"
        )

    def open_connected(self):
        self.open_app()
        self.wait_for_app()

    def wait_for_state_text(self, text):
        self.page.wait_for_function(
            """(text) => {
                const screen = document.getElementById(
                    "account-state-screen"
                );

                return screen &&
                    !screen.hidden &&
                    screen.innerText.includes(text);
            }""",
            arg=text
        )

    def count_requests(self, path):
        return sum(
            item["path"] == path
            for item in self.requests
        )

    def call_api(self, method, path, body=None, attempts=1):
        return self.page.evaluate(
            """async ({method, path, body, attempts}) => {
                const {request} = await import("./js/api.js");

                try {
                    const options = {method, attempts};

                    if (body !== null) {
                        options.body = body;
                    }

                    const data = await request(path, options);

                    return {success: true, data};
                } catch (error) {
                    return {
                        success: false,
                        code: error.code,
                        status: error.status,
                        message: error.message
                    };
                }
            }""",
            {
                "method": method,
                "path": path,
                "body": body,
                "attempts": attempts,
            }
        )

    def test_authenticated_player(self):
        self.open_connected()

        self.assertEqual(
            self.page.locator("#header-name").inner_text(),
            "Тестовый игрок"
        )

    def test_connected_status(self):
        self.open_connected()

        self.assertEqual(
            self.page.locator("#connection-label").inner_text(),
            "Подключено"
        )

    def test_session_request(self):
        self.open_connected()

        self.assertEqual(
            self.count_requests("/api/session"),
            1
        )

    def test_private_auth_header(self):
        self.open_connected()

        self.assertGreaterEqual(len(self.requests), 3)

        for item in self.requests:
            self.assertEqual(
                item["headers"].get("x-telegram-init-data"),
                FAKE_INIT_DATA
            )

            self.assertNotIn(
                FAKE_INIT_DATA,
                item["url"]
            )

    def test_request_identifiers(self):
        self.open_connected()

        ids = [
            item["headers"].get("x-request-id")
            for item in self.requests
        ]

        self.assertTrue(all(ids))
        self.assertEqual(len(ids), len(set(ids)))

    def test_settings_loaded(self):
        self.open_connected()

        self.assertEqual(
            self.page.locator("html").get_attribute(
                "data-theme"
            ),
            "ocean"
        )

        self.assertEqual(
            self.page.locator("#font-size").input_value(),
            "18"
        )

    def test_usage_loaded(self):
        self.open_connected()

        self.assertEqual(
            self.page.locator(
                "#stat-generations"
            ).text_content(),
            "23"
        )

    def test_default_story_response_length(self):
        self.open_connected()

        self.assertEqual(
            self.page.locator("#story-length").input_value(),
            "long"
        )

    def test_player_action_limit(self):
        self.open_connected()

        self.assertEqual(
            self.page.locator("#story-action").get_attribute(
                "maxlength"
            ),
            "2000"
        )

    def test_admin_action_limit(self):
        self.admin = True

        self.open_connected()

        self.assertEqual(
            self.page.locator("#chat-input").get_attribute(
                "maxlength"
            ),
            "5000"
        )

    def test_regular_player_admin_hidden(self):
        self.open_connected()

        self.assertFalse(
            self.page.locator("#admin-nav").is_visible()
        )

    def test_administrator_visible(self):
        self.admin = True

        self.open_connected()

        self.assertTrue(
            self.page.locator("#admin-nav").is_visible()
        )

    def test_administrator_navigation(self):
        self.admin = True

        self.open_connected()

        self.page.locator("#admin-nav").click()

        self.page.wait_for_selector(
            "#page-admin",
            state="visible"
        )

    def test_maintenance(self):
        self.maintenance = True

        self.open_app()

        self.wait_for_state_text(
            "Технические работы"
        )

        self.assertFalse(
            self.page.locator("#app").is_visible()
        )

    def test_admin_maintenance_bypass(self):
        self.admin = True
        self.maintenance = True

        self.open_connected()

        self.assertTrue(
            self.page.locator("#admin-nav").is_visible()
        )

    def test_invite_required(self):
        self.granted = False

        self.open_app()

        self.page.wait_for_selector("#invite-code")

        self.assertFalse(
            self.page.locator("#app").is_visible()
        )

    def test_invite_activation(self):
        self.granted = False

        self.open_app()

        self.page.locator("#invite-code").fill(
            "PATH-AAAAA-BBBBB-CCCCC"
        )

        self.page.locator(
            '#account-state-screen button[type="submit"]'
        ).click()

        self.wait_for_app()

        self.assertEqual(
            self.count_requests("/api/access/activate"),
            1
        )

    def test_invalid_invite(self):
        self.granted = False

        self.open_app()

        self.page.locator("#invite-code").fill(
            "INVALID-CODE"
        )

        self.page.locator(
            '#account-state-screen button[type="submit"]'
        ).click()

        self.wait_for_state_text(
            "Код приглашения недействителен."
        )

        self.assertFalse(
            self.page.locator("#app").is_visible()
        )

    def test_missing_telegram(self):
        self.connected_telegram = False

        self.open_app()

        self.wait_for_state_text("Telegram")

        self.assertEqual(len(self.requests), 0)

    def test_invalid_session(self):
        self.invalid_session = True

        self.open_app()

        self.wait_for_state_text(
            "некорректные данные аккаунта"
        )

    def test_expired_session(self):
        self.session_error = (
            401,
            "AUTH_EXPIRED",
            "Истёк срок авторизации."
        )

        self.open_app()

        self.wait_for_state_text(
            "Необходимо войти заново"
        )

    def test_blocked_player(self):
        self.session_error = (
            403,
            "USER_BLOCKED",
            "Доступ ограничен."
        )

        self.open_app()

        self.wait_for_state_text("Доступ ограничен")

    def test_profile_is_rendered_as_text(self):
        self.first_name = "<b>Тестовый игрок</b>"

        self.open_connected()

        self.assertEqual(
            self.page.locator("#header-name b").count(),
            0
        )

        self.assertEqual(
            self.page.locator("#header-name").inner_text(),
            self.first_name
        )

    def test_no_telegram_data_in_storage(self):
        self.open_connected()

        storage = self.page.evaluate(
            """() => JSON.stringify({
                local: {...localStorage},
                session: {...sessionStorage}
            })"""
        )

        self.assertNotIn(FAKE_INIT_DATA, storage)

    def test_retry_temporary_get_error(self):
        self.open_connected()

        path = "/api/test/retry"
        attempts = {"count": 0}

        def response():
            attempts["count"] += 1

            if attempts["count"] == 1:
                return (
                    503,
                    {
                        "code": "TEMPORARY_ERROR",
                        "message": "Временная ошибка.",
                    }
                )

            return (200, {"ready": True})

        self.custom_responses[path] = response

        result = self.call_api(
            "GET",
            path,
            attempts=2
        )

        self.assertTrue(result["success"])
        self.assertEqual(attempts["count"], 2)

    def test_no_retry_bad_request(self):
        self.open_connected()

        path = "/api/test/bad-request"

        self.custom_responses[path] = (
            400,
            {
                "code": "INVALID_FIELD",
                "message": "Некорректное значение.",
            }
        )

        result = self.call_api("GET", path, attempts=3)

        self.assertFalse(result["success"])
        self.assertEqual(result["status"], 400)
        self.assertEqual(self.count_requests(path), 1)

    def test_no_retry_rate_limit(self):
        self.open_connected()

        path = "/api/test/limited"

        self.custom_responses[path] = (
            429,
            {
                "code": "RATE_LIMITED",
                "message": "Лимит запросов.",
            }
        )

        result = self.call_api("GET", path, attempts=3)

        self.assertEqual(result["status"], 429)
        self.assertEqual(self.count_requests(path), 1)

    def test_post_not_repeated(self):
        self.open_connected()

        path = "/api/test/post"

        self.custom_responses[path] = (
            503,
            {
                "code": "TEMPORARY_ERROR",
                "message": "Временная ошибка.",
            }
        )

        result = self.call_api(
            "POST",
            path,
            {"action": "Проверка"},
            attempts=3
        )

        self.assertFalse(result["success"])
        self.assertEqual(self.count_requests(path), 1)

    def test_private_server_error_hidden(self):
        self.open_connected()

        path = "/api/test/internal"

        self.custom_responses[path] = (
            500,
            {
                "code": "INTERNAL_ERROR",
                "message": "PRIVATE_DATABASE_INFORMATION",
            }
        )

        result = self.call_api("GET", path)

        self.assertFalse(result["success"])

        self.assertNotIn(
            "PRIVATE_DATABASE_INFORMATION",
            result["message"]
        )

    def test_invalid_json_response(self):
        self.open_connected()

        path = "/api/test/invalid-json"
        self.custom_responses[path] = "invalid_json"

        result = self.call_api("GET", path)

        self.assertEqual(
            result["code"],
            "INVALID_RESPONSE"
        )

    def test_html_response_rejected(self):
        self.open_connected()

        path = "/api/test/html"
        self.custom_responses[path] = "html"

        result = self.call_api("GET", path)

        self.assertEqual(
            result["code"],
            "INVALID_RESPONSE"
        )

    def test_network_error(self):
        self.open_connected()

        path = "/api/test/network"
        self.custom_responses[path] = "network_error"

        result = self.call_api("GET", path)

        self.assertEqual(
            result["code"],
            "NETWORK_ERROR"
        )

    def test_exclusive_operation(self):
        self.open_connected()

        result = self.page.evaluate(
            """async () => {
                const {runExclusive} = await import("./js/api.js");

                let calls = 0;

                const operation = async () => {
                    calls += 1;

                    await new Promise(resolve => {
                        setTimeout(resolve, 100);
                    });

                    return true;
                };

                const results = await Promise.allSettled([
                    runExclusive("test-operation", operation),
                    runExclusive("test-operation", operation)
                ]);

                return {
                    calls,
                    fulfilled: results.filter(
                        item => item.status === "fulfilled"
                    ).length,

                    rejected: results.filter(
                        item => item.status === "rejected"
                    ).length,

                    code: results.find(
                        item => item.status === "rejected"
                    )?.reason?.code
                };
            }"""
        )

        self.assertEqual(result["calls"], 1)
        self.assertEqual(result["fulfilled"], 1)
        self.assertEqual(result["rejected"], 1)

        self.assertEqual(
            result["code"],
            "REQUEST_IN_PROGRESS"
        )

    def test_patch_request(self):
        self.open_connected()

        path = "/api/test/settings"

        self.custom_responses[path] = (
            200,
            {"updated": True}
        )

        result = self.call_api(
            "PATCH",
            path,
            {"theme": "forest"}
        )

        self.assertTrue(result["success"])

        request = next(
            item for item in self.requests
            if item["path"] == path
        )

        self.assertEqual(request["method"], "PATCH")
        self.assertEqual(request["body"], {"theme": "forest"})

    def test_delete_confirmation(self):
        self.open_connected()

        path = "/api/test/delete"

        self.custom_responses[path] = (
            200,
            {"deleted": True}
        )

        result = self.call_api(
            "DELETE",
            path,
            {"confirmed": True}
        )

        self.assertTrue(result["success"])

        request = next(
            item for item in self.requests
            if item["path"] == path
        )

        self.assertEqual(request["method"], "DELETE")
        self.assertEqual(request["body"], {"confirmed": True})

    def test_telegram_back_button(self):
        self.open_connected()

        self.page.locator(
            '.sidebar [data-nav="stories"]'
        ).click()

        self.page.wait_for_selector(
            "#page-stories",
            state="visible"
        )

        self.page.evaluate(
            "() => window.__backHandler()"
        )

        self.page.wait_for_selector(
            "#page-home",
            state="visible"
        )

    def test_invite_screenshot(self):
        self.granted = False

        self.open_app()

        self.page.wait_for_selector("#invite-code")

        self.page.screenshot(
            path=str(ARTIFACTS / "08-invite-screen.png"),
            full_page=True,
            animations="disabled"
        )

    def test_connected_profile_screenshot(self):
        self.open_connected()

        self.page.locator(
            '.sidebar [data-nav="profile"]'
        ).click()

        self.page.wait_for_selector(
            "#page-profile",
            state="visible"
        )

        self.page.screenshot(
            path=str(ARTIFACTS / "09-connected-profile.png"),
            full_page=True,
            animations="disabled"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
