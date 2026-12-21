import unittest

from unittest.mock import patch

import api_account_test as fixtures

import api_app
import api_admin
import admin_dashboard
import auth
import config
import stories

from database import db
from psycopg.types.json import Jsonb


def setUpModule():
    fixtures.setUpModule()


def tearDownModule():
    fixtures.tearDownModule()


class AdminDashboardTests(unittest.TestCase):
    counter = 2_500_000_000

    grant_access = fixtures.AccountAPITests.grant_access
    success = fixtures.AccountAPITests.success
    failure = fixtures.AccountAPITests.failure

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def setUp(self):
        fixtures.AccountAPITests.setUp(self)

        self.grant_access()

        self.player_headers = dict(self.headers)
        self.admin_id = config.ADMIN_ID

        self.admin_headers = {
            "X-Telegram-Init-Data": fixtures.signed_telegram_data(
                self.admin_id
            ),
        }

        self.base = "/api/admin"

    def admin_get(self, path):
        return self.client.get(
            path,
            headers=self.admin_headers,
        )

    def player_get(self, path):
        return self.client.get(
            path,
            headers=self.player_headers,
        )

    def read_admin(self, section):
        return self.success(
            self.admin_get(f"{self.base}/{section}")
        )

    def player_path(self):
        return f"{self.base}/players/{self.user_id}"

    def set_player_state(
        self,
        access=True,
        blocked=False,
        notifications=False,
    ):
        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET access_granted = %s,
                    is_blocked = %s,
                    blocked_until = NULL,
                    notifications_enabled = %s,
                    updated_at = NOW()
                WHERE telegram_id = %s
                """,
                (
                    access,
                    blocked,
                    notifications,
                    self.user_id,
                ),
            )

    def insert_ai_usage(
        self,
        success=True,
        error_code=None,
        request_type="text",
    ):
        with db() as conn:
            conn.execute(
                """
                INSERT INTO rpg_ai_usage (
                    user_id,
                    provider,
                    model,
                    request_type,
                    input_tokens,
                    output_tokens,
                    success,
                    duration_ms,
                    error_code
                )
                VALUES (
                    %s,
                    'google',
                    'test-model',
                    %s,
                    1200,
                    600,
                    %s,
                    1500,
                    %s
                )
                """,
                (
                    self.user_id,
                    request_type,
                    success,
                    error_code,
                ),
            )

    def insert_admin_log(self):
        with db() as conn:
            conn.execute(
                """
                INSERT INTO rpg_admin_logs (
                    admin_id,
                    action,
                    target_user_id,
                    details
                )
                VALUES (%s, %s, %s, %s)
                """,
                (
                    self.admin_id,
                    "dashboard_test_action",
                    self.user_id,
                    Jsonb({
                        "private_marker": "PRIVATE_LOG_DETAILS",
                    }),
                ),
            )

    def test_api_information(self):
        info = api_admin.get_admin_api_info()

        self.assertEqual(info["route_count"], 6)
        self.assertTrue(info["admin_only"])
        self.assertTrue(info["read_only"])
        self.assertTrue(info["server_side_authorization"])
        self.assertFalse(info["credentials_exposed"])
        self.assertFalse(info["private_messages_exposed"])

    def test_dashboard_information(self):
        info = admin_dashboard.get_admin_dashboard_info()

        self.assertTrue(info["player_statistics"])
        self.assertTrue(info["story_statistics"])
        self.assertTrue(info["world_statistics"])
        self.assertTrue(info["ai_statistics"])
        self.assertTrue(info["player_search"])
        self.assertTrue(info["admin_logs"])

        self.assertEqual(info["maximum_activity_days"], 30)
        self.assertEqual(info["maximum_page_size"], 100)

    def test_application_api_information(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["version"], 7)
        self.assertGreaterEqual(info["game_routes"], 54)
        self.assertGreaterEqual(info["admin_routes"], 6)
        self.assertGreaterEqual(info["total_routes"], 60)

        self.assertIn(
            "admin_dashboard",
            info["admin_modules"],
        )

    def test_old_modules_preserved(self):
        info = api_app.get_application_api_info()

        expected = {
            "account",
            "stories",
            "game",
            "world",
            "savepoints",
            "branches",
            "settings",
            "export",
        }

        self.assertTrue(
            expected.issubset(info["modules"])
        )

    def test_admin_routes_registered(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        for method, path in api_admin.ADMIN_ROUTES:
            with self.subTest(path=path):
                self.assertTrue(
                    any(
                        route["path"] == path
                        and method in route["methods"]
                        for route in routes
                    )
                )

    def test_registration_is_idempotent(self):
        app = api_app.create_api_app()

        before = api_app.get_registered_api_routes(app)

        api_app.register_game_api(app)
        api_admin.register_admin_routes(app)

        after = api_app.get_registered_api_routes(app)

        self.assertEqual(before, after)

    def test_dashboard_access(self):
        data = self.read_admin("dashboard")

        for field in (
            "players",
            "stories",
            "world",
            "invites",
            "ai",
            "generations",
            "maintenance",
            "registration_open",
            "generated_at",
        ):
            self.assertIn(field, data)

    def test_dashboard_player_statistics(self):
        data = self.read_admin("dashboard")
        players = data["players"]

        self.assertGreaterEqual(players["total"], 2)
        self.assertGreaterEqual(players["with_access"], 1)
        self.assertGreaterEqual(players["active_15_minutes"], 1)

        self.assertGreaterEqual(
            players["active_7_days"],
            players["active_24_hours"],
        )

        self.assertGreaterEqual(
            players["active_24_hours"],
            players["active_15_minutes"],
        )

    def test_dashboard_story_statistics(self):
        stories.create_story(
            self.user_id,
            title="Проверка статистики",
        )

        data = self.read_admin("dashboard")

        self.assertGreaterEqual(
            data["stories"]["total"],
            1,
        )

        self.assertGreaterEqual(
            data["stories"]["active"],
            1,
        )

    def test_dashboard_archived_statistics(self):
        story = stories.create_story(
            self.user_id,
            title="Архивная история",
        )

        stories.set_archived(
            self.user_id,
            story["id"],
            True,
        )

        data = self.read_admin("dashboard")

        self.assertGreaterEqual(
            data["stories"]["archived"],
            1,
        )

    def test_dashboard_deleted_statistics(self):
        story = stories.create_story(
            self.user_id,
            title="Удалённая история",
        )

        stories.delete_story(
            self.user_id,
            story["id"],
        )

        data = self.read_admin("dashboard")

        self.assertGreaterEqual(
            data["stories"]["deleted"],
            1,
        )

    def test_dashboard_world_statistics(self):
        data = self.read_admin("dashboard")

        expected = {
            "messages",
            "characters",
            "relationships",
            "inventory_items",
            "quests",
            "events",
            "memories",
            "manual_savepoints",
            "recovery_copies",
            "unlocked_achievements",
            "media_files",
        }

        self.assertTrue(
            expected.issubset(data["world"])
        )

        for value in data["world"].values():
            self.assertGreaterEqual(value, 0)

    def test_dashboard_invite_statistics(self):
        data = self.read_admin("dashboard")

        expected = {
            "total",
            "available",
            "exhausted",
            "expired",
            "revoked",
            "total_activations",
        }

        self.assertTrue(
            expected.issubset(data["invites"])
        )

    def test_dashboard_ai_usage(self):
        self.insert_ai_usage()

        data = self.read_admin("dashboard")
        ai = data["ai"]

        self.assertGreaterEqual(ai["used_today"], 1)
        self.assertGreaterEqual(ai["successful"], 1)
        self.assertGreaterEqual(ai["unique_users"], 1)

        self.assertGreaterEqual(ai["input_tokens"], 1200)
        self.assertGreaterEqual(ai["output_tokens"], 600)

        self.assertEqual(
            ai["total_tokens"],
            ai["input_tokens"] + ai["output_tokens"],
        )

    def test_dashboard_ai_failed_requests(self):
        self.insert_ai_usage(
            success=False,
            error_code="TEST_PROVIDER_FAILURE",
        )

        data = self.read_admin("dashboard")

        self.assertGreaterEqual(
            data["ai"]["failed"],
            1,
        )

    def test_dashboard_processing_requests(self):
        self.insert_ai_usage(
            success=False,
            error_code="PROCESSING",
        )

        data = self.read_admin("dashboard")

        self.assertGreaterEqual(
            data["ai"]["processing"],
            1,
        )

    def test_dashboard_regenerations(self):
        self.insert_ai_usage(
            request_type="regenerate"
        )

        data = self.read_admin("dashboard")

        self.assertGreaterEqual(
            data["ai"]["regenerations"],
            1,
        )

    def test_dashboard_ai_limit(self):
        data = self.read_admin("dashboard")
        ai = data["ai"]

        self.assertEqual(
            ai["daily_limit"],
            config.GLOBAL_DAILY_AI_LIMIT,
        )

        self.assertEqual(
            ai["remaining_today"],
            max(
                0,
                ai["daily_limit"] - ai["used_today"],
            ),
        )

        self.assertFalse(ai["external_quota_verified"])

    def test_dashboard_generation_statistics(self):
        data = self.read_admin("dashboard")

        for field in (
            "active",
            "expired_processing",
            "completed_24_hours",
            "failed_24_hours",
            "cancelled_24_hours",
        ):
            self.assertIn(
                field,
                data["generations"],
            )

    def test_regular_player_denied_all_routes(self):
        paths = (
            "/api/admin/dashboard",
            "/api/admin/players",
            self.player_path(),
            "/api/admin/activity",
            "/api/admin/logs",
            "/api/admin/server",
        )

        for path in paths:
            with self.subTest(path=path):
                self.failure(
                    self.player_get(path),
                    403,
                )

    def test_missing_authentication_denied(self):
        paths = (
            "/api/admin/dashboard",
            "/api/admin/players",
            self.player_path(),
            "/api/admin/activity",
            "/api/admin/logs",
            "/api/admin/server",
        )

        for path in paths:
            with self.subTest(path=path):
                self.failure(
                    self.client.get(path),
                    401,
                )

    def test_fake_admin_header_denied(self):
        headers = dict(self.player_headers)

        headers.update({
            "X-Admin-ID": str(self.admin_id),
            "X-Is-Admin": "true",
            "X-User-Role": "admin",
        })

        response = self.client.get(
            "/api/admin/dashboard",
            headers=headers,
        )

        self.failure(response, 403)

    def test_invalid_telegram_signature(self):
        data = fixtures.signed_telegram_data(
            self.admin_id,
            token="123456789:WRONG_TEST_TOKEN",
        )

        response = self.client.get(
            "/api/admin/dashboard",
            headers={
                "X-Telegram-Init-Data": data,
            },
        )

        self.failure(response, 401)

    def test_dashboard_direct_access_guard(self):
        with self.assertRaises(auth.AuthError):
            admin_dashboard.get_dashboard(
                self.user_id
            )

    def test_player_listing_direct_access_guard(self):
        with self.assertRaises(auth.AuthError):
            admin_dashboard.list_admin_players(
                self.user_id
            )

    def test_server_direct_access_guard(self):
        with self.assertRaises(auth.AuthError):
            admin_dashboard.get_server_overview(
                self.user_id
            )

    def test_player_listing(self):
        data = self.read_admin("players")

        self.assertIn("items", data)
        self.assertIn("total", data)
        self.assertIn("has_more", data)

        self.assertGreaterEqual(data["total"], 2)

    def test_player_search_by_id(self):
        data = self.read_admin(
            f"players?search={self.user_id}"
        )

        self.assertGreaterEqual(data["total"], 1)

        found = any(
            player["telegram_id"] == str(self.user_id)
            for player in data["items"]
        )

        self.assertTrue(found)

    def test_player_search_by_username(self):
        username = f"dashboard{self.user_id}"

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET username = %s
                WHERE telegram_id = %s
                """,
                (username, self.user_id),
            )

        data = self.read_admin(
            f"players?search=@{username}"
        )

        self.assertEqual(data["total"], 1)

        self.assertEqual(
            data["items"][0]["telegram_id"],
            str(self.user_id),
        )

    def test_empty_player_search_results(self):
        data = self.read_admin(
            "players?search=NoSuchDashboardPlayer987654"
        )

        self.assertEqual(data["total"], 0)
        self.assertEqual(data["items"], [])

    def test_waiting_player_filter(self):
        self.set_player_state(access=False)

        data = self.read_admin(
            f"players?status=waiting&search={self.user_id}"
        )

        self.assertEqual(data["total"], 1)
        self.assertFalse(data["items"][0]["access_granted"])

    def test_blocked_player_filter(self):
        self.set_player_state(blocked=True)

        data = self.read_admin(
            f"players?status=blocked&search={self.user_id}"
        )

        self.assertEqual(data["total"], 1)
        self.assertTrue(data["items"][0]["is_blocked"])

    def test_active_player_filter(self):
        self.set_player_state(access=True)

        data = self.read_admin(
            f"players?status=active&search={self.user_id}"
        )

        self.assertEqual(data["total"], 1)

    def test_notifications_filter(self):
        self.set_player_state(notifications=True)

        data = self.read_admin(
            f"players?status=notifications&search={self.user_id}"
        )

        self.assertEqual(data["total"], 1)

        self.assertTrue(
            data["items"][0]["notifications_enabled"]
        )

    def test_recent_player_filter(self):
        data = self.read_admin(
            f"players?status=recent&search={self.user_id}"
        )

        self.assertEqual(data["total"], 1)

    def test_player_pagination(self):
        first = self.read_admin(
            "players?limit=1&offset=0"
        )

        second = self.read_admin(
            "players?limit=1&offset=1"
        )

        self.assertEqual(len(first["items"]), 1)
        self.assertEqual(len(second["items"]), 1)
        self.assertTrue(first["has_more"])

        self.assertNotEqual(
            first["items"][0]["telegram_id"],
            second["items"][0]["telegram_id"],
        )

    def test_invalid_player_filters(self):
        for value in ("invalid", "admin", "unknown"):
            with self.subTest(value=value):
                self.failure(
                    self.admin_get(
                        f"{self.base}/players?status={value}"
                    ),
                    400,
                )

    def test_invalid_pagination(self):
        for query in (
            "limit=0",
            "limit=101",
            "offset=-1",
            "offset=1000001",
            "limit=abc",
            "limit=1&limit=2",
        ):
            with self.subTest(query=query):
                self.failure(
                    self.admin_get(
                        f"{self.base}/players?{query}"
                    ),
                    400,
                )

    def test_player_details(self):
        stories.create_story(
            self.user_id,
            title="Личная история",
        )

        data = self.success(
            self.admin_get(self.player_path())
        )

        self.assertEqual(
            data["player"]["telegram_id"],
            str(self.user_id),
        )

        self.assertEqual(data["stories"]["total"], 1)
        self.assertIn("limits", data)
        self.assertIn("ai", data)
        self.assertIn("achievements", data)

    def test_player_ai_statistics(self):
        self.insert_ai_usage()
        self.insert_ai_usage(
            success=False,
            error_code="TEST_FAILURE",
        )

        data = self.success(
            self.admin_get(self.player_path())
        )

        self.assertEqual(data["ai"]["total"], 2)
        self.assertEqual(data["ai"]["successful"], 1)
        self.assertEqual(data["ai"]["failed"], 1)

    def test_player_unknown(self):
        self.failure(
            self.admin_get(
                "/api/admin/players/8999999999999999999"
            ),
            404,
        )

    def test_invalid_player_identifiers(self):
        for value in (
            "0",
            "-1",
            "abc",
            "123.4",
            "9223372036854775808",
        ):
            with self.subTest(value=value):
                self.failure(
                    self.admin_get(
                        f"{self.base}/players/{value}"
                    ),
                    400,
                )

    def test_activity_default_period(self):
        data = self.read_admin("activity")

        self.assertEqual(data["days"], 7)
        self.assertEqual(data["total"], 7)
        self.assertEqual(len(data["items"]), 7)
        self.assertEqual(data["timezone"], "UTC")

    def test_activity_periods(self):
        for days in (1, 3, 7, 14, 30):
            with self.subTest(days=days):
                data = self.read_admin(
                    f"activity?days={days}"
                )

                self.assertEqual(data["total"], days)
                self.assertEqual(len(data["items"]), days)

    def test_activity_usage(self):
        self.insert_ai_usage()

        data = self.read_admin("activity?days=1")

        today = data["items"][0]

        self.assertGreaterEqual(today["requests"], 1)
        self.assertGreaterEqual(today["unique_players"], 1)
        self.assertGreaterEqual(today["successful"], 1)
        self.assertGreaterEqual(today["input_tokens"], 1200)

    def test_activity_invalid_period(self):
        for value in ("0", "31", "-1", "abc", "1.5"):
            with self.subTest(value=value):
                self.failure(
                    self.admin_get(
                        f"{self.base}/activity?days={value}"
                    ),
                    400,
                )

    def test_admin_logs(self):
        self.insert_admin_log()

        data = self.read_admin("logs")

        self.assertGreaterEqual(data["total"], 1)
        self.assertIn("items", data)

    def test_admin_logs_filter(self):
        self.insert_admin_log()

        data = self.read_admin(
            f"logs?target_user_id={self.user_id}"
        )

        self.assertEqual(data["total"], 1)

        self.assertEqual(
            data["items"][0]["target_user_id"],
            str(self.user_id),
        )

        self.assertEqual(
            data["items"][0]["action"],
            "dashboard_test_action",
        )

    def test_admin_log_details_not_exposed(self):
        self.insert_admin_log()

        response = self.admin_get(
            f"{self.base}/logs?target_user_id={self.user_id}"
        )

        data = self.success(response)

        self.assertNotIn(
            "details",
            data["items"][0],
        )

        self.assertNotIn(
            "PRIVATE_LOG_DETAILS",
            response.get_data(as_text=True),
        )

    def test_server_overview(self):
        data = self.read_admin("server")

        self.assertEqual(
            data["application"]["version"],
            config.APP_VERSION,
        )

        self.assertTrue(data["database"]["available"])

        self.assertEqual(
            data["database"]["engine"],
            "PostgreSQL",
        )

        self.assertIn("features", data)
        self.assertIn("limits", data)
        self.assertIn("registration", data)
        self.assertIn("ai", data)

    def test_server_feature_flags(self):
        data = self.read_admin("server")

        self.assertEqual(
            data["features"]["inventory"],
            config.FEATURE_INVENTORY,
        )

        self.assertEqual(
            data["features"]["savepoints"],
            config.FEATURE_SAVEPOINTS,
        )

        self.assertEqual(
            data["features"]["branches"],
            config.FEATURE_STORY_BRANCHES,
        )

    def test_server_feature_disabled(self):
        with patch.object(config, "FEATURE_INVENTORY", False):
            data = self.read_admin("server")

            self.assertFalse(
                data["features"]["inventory"]
            )

    def test_private_story_content_hidden(self):
        marker = "PRIVATE_PLAYER_STORY_CONTENT_987654"

        stories.create_story(
            self.user_id,
            title=marker,
            description=marker,
        )

        response = self.admin_get(self.player_path())

        data = self.success(response)

        self.assertFalse(data["private_messages_exposed"])

        self.assertNotIn(
            marker,
            response.get_data(as_text=True),
        )

    def test_credentials_never_exposed(self):
        paths = (
            "/api/admin/dashboard",
            "/api/admin/players",
            self.player_path(),
            "/api/admin/activity",
            "/api/admin/logs",
            "/api/admin/server",
        )

        secrets = (
            config.BOT_TOKEN,
            config.GEMINI_API_KEY,
            config.DATABASE_URL,
            config.WEBHOOK_SECRET,
        )

        for path in paths:
            with self.subTest(path=path):
                response = self.admin_get(path)

                self.success(response)

                text = response.get_data(as_text=True)

                for secret in secrets:
                    self.assertNotIn(secret, text)

    def test_unknown_parameters_rejected(self):
        paths = (
            "/api/admin/dashboard?admin=true",
            "/api/admin/server?show_secrets=true",
            "/api/admin/players?password=ROOT",
            "/api/admin/activity?owner_id=123",
            "/api/admin/logs?include_details=true",
        )

        for path in paths:
            with self.subTest(path=path):
                self.failure(
                    self.admin_get(path),
                    400,
                )

    def test_read_only_dashboard(self):
        for method in ("POST", "PATCH", "DELETE"):
            with self.subTest(method=method):
                response = self.client.open(
                    "/api/admin/dashboard",
                    method=method,
                    headers=self.admin_headers,
                    json={"enabled": True},
                )

                self.assertEqual(
                    response.status_code,
                    405,
                )

    def test_no_store_responses(self):
        for path in (
            "/api/admin/dashboard",
            "/api/admin/players",
            "/api/admin/activity",
            "/api/admin/logs",
            "/api/admin/server",
        ):
            with self.subTest(path=path):
                response = self.admin_get(path)

                self.success(response)

                self.assertIn(
                    "no-store",
                    response.headers.get("Cache-Control", ""),
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
