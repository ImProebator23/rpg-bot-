import unittest

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import api_account_test as fixtures
import api_admin_test as admin_fixtures

import admin_operations
import api_admin_operations
import api_app
import auth
import config
import telegram_bot

from database import db
from psycopg.types.json import Jsonb


def setUpModule():
    fixtures.setUpModule()


def tearDownModule():
    fixtures.tearDownModule()


class AdminOperationsTests(unittest.TestCase):
    counter = 2_700_000_000

    grant_access = fixtures.AccountAPITests.grant_access
    failure = fixtures.AccountAPITests.failure

    admin_get = admin_fixtures.AdminDashboardTests.admin_get
    player_get = admin_fixtures.AdminDashboardTests.player_get
    set_player_state = admin_fixtures.AdminDashboardTests.set_player_state

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def setUp(self):
        admin_fixtures.AdminDashboardTests.setUp(self)

        self.controls = "/api/admin/controls"
        self.broadcast = "/api/admin/broadcast"

        self.reset_environment()
        self.addCleanup(self.reset_environment)

        telegram = patch.object(
            telegram_bot,
            "telegram_api",
            return_value={"message_id": 123},
        )

        self.telegram = telegram.start()
        self.addCleanup(telegram.stop)

        interval = patch.object(
            admin_operations,
            "BROADCAST_INTERVAL_SECONDS",
            0,
        )

        interval.start()
        self.addCleanup(interval.stop)

    def reset_environment(self):
        with db() as conn:
            conn.execute(
                """
                DELETE FROM rpg_server_settings
                WHERE key = %s
                """,
                (admin_operations.BROADCAST_KEY,),
            )

            conn.execute(
                """
                UPDATE rpg_server_settings
                SET value = 'false'::jsonb
                WHERE key IN (
                    'maintenance_mode',
                    'registration_open'
                )
                """
            )

            conn.execute(
                """
                UPDATE rpg_users
                SET notifications_enabled = FALSE
                WHERE notifications_enabled = TRUE
                """
            )

    def success(self, response, status=200):
        self.assertEqual(
            response.status_code,
            status,
            response.get_data(as_text=True),
        )

        payload = response.get_json()

        self.assertTrue(payload["success"])
        self.assertIn("request_id", payload)
        self.assertIn("data", payload)

        return payload["data"]

    def admin_post(self, path, body):
        return self.client.post(
            path,
            headers=self.admin_headers,
            json=body,
        )

    def player_post(self, path, body):
        return self.client.post(
            path,
            headers=self.player_headers,
            json=body,
        )

    def change_control(self, name, enabled):
        return self.success(
            self.admin_post(
                f"{self.controls}/{name}",
                {
                    "enabled": enabled,
                    "confirmed": True,
                },
            )
        )

    def subscribe(self):
        self.set_player_state(
            access=True,
            blocked=False,
            notifications=True,
        )

    def add_recipient(self):
        user_id = self.user_id + 10_000_000

        self.grant_access(user_id)

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET notifications_enabled = TRUE
                WHERE telegram_id = %s
                """,
                (user_id,),
            )

        return user_id

    def preview(self, text="Новая версия игры уже доступна!"):
        return self.success(
            self.admin_post(
                f"{self.broadcast}/preview",
                {"text": text},
            ),
            201,
        )

    def confirm(self, broadcast_id):
        return self.success(
            self.admin_post(
                f"{self.broadcast}/{broadcast_id}/confirm",
                {"confirmed": True},
            )
        )

    def cancel(self, broadcast_id):
        return self.success(
            self.admin_post(
                f"{self.broadcast}/{broadcast_id}/cancel",
                {"confirmed": True},
            )
        )

    def step(self, broadcast_id):
        return self.success(
            self.admin_post(
                f"{self.broadcast}/{broadcast_id}/step",
                {},
            )
        )

    def status(self):
        return self.success(
            self.admin_get(
                f"{self.broadcast}/status"
            )
        )

    def start_campaign(self):
        self.subscribe()

        preview = self.preview()
        identifier = preview["broadcast"]["id"]

        self.confirm(identifier)

        return identifier

    def change_campaign(self, **values):
        with db() as conn:
            row = conn.execute(
                """
                SELECT value
                FROM rpg_server_settings
                WHERE key = %s
                """,
                (admin_operations.BROADCAST_KEY,),
            ).fetchone()

            state = row["value"]
            state.update(values)

            conn.execute(
                """
                UPDATE rpg_server_settings
                SET value = %s
                WHERE key = %s
                """,
                (
                    Jsonb(state),
                    admin_operations.BROADCAST_KEY,
                ),
            )

    def test_api_information(self):
        info = api_admin_operations.get_admin_operations_api_info()

        self.assertEqual(info["route_count"], 9)
        self.assertTrue(info["admin_only"])
        self.assertTrue(info["maintenance_control"])
        self.assertTrue(info["registration_control"])
        self.assertTrue(info["broadcast_confirmation"])
        self.assertTrue(info["opt_in_only"])
        self.assertFalse(info["credentials_exposed"])

    def test_operations_information(self):
        info = admin_operations.get_operations_info()

        self.assertTrue(info["persistent_controls"])
        self.assertTrue(info["broadcast_preview"])
        self.assertTrue(info["broadcast_cancellation"])
        self.assertTrue(info["recipient_recheck"])
        self.assertTrue(info["delivery_reservation"])

        self.assertFalse(
            info["automatic_retry_uncertain_delivery"]
        )

    def test_application_registration(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["version"], 9)
        self.assertGreaterEqual(info["game_routes"], 54)
        self.assertGreaterEqual(info["admin_routes"], 25)
        self.assertGreaterEqual(info["total_routes"], 79)

        self.assertIn(
            "admin_operations",
            info["admin_modules"],
        )

    def test_all_routes_registered(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        for method, path in api_admin_operations.OPERATIONS_ROUTES:
            with self.subTest(path=path):
                self.assertTrue(
                    any(
                        route["path"] == path
                        and method in route["methods"]
                        for route in routes
                    )
                )

    def test_repeated_registration(self):
        app = api_app.create_api_app()

        before = api_app.get_registered_api_routes(app)

        api_app.register_game_api(app)
        api_admin_operations.register_admin_operations_routes(app)

        after = api_app.get_registered_api_routes(app)

        self.assertEqual(before, after)

    def test_controls_initial_state(self):
        data = self.success(
            self.admin_get(self.controls)
        )

        self.assertFalse(data["maintenance"])
        self.assertFalse(data["registration_open"])
        self.assertTrue(data["persistent_settings"])

    def test_enable_maintenance(self):
        data = self.change_control(
            "maintenance",
            True,
        )

        self.assertTrue(data["enabled"])
        self.assertTrue(auth.maintenance_enabled())

    def test_disable_maintenance(self):
        self.change_control("maintenance", True)

        result = self.change_control(
            "maintenance",
            False,
        )

        self.assertFalse(result["enabled"])
        self.assertFalse(auth.maintenance_enabled())

    def test_admin_access_during_maintenance(self):
        self.change_control("maintenance", True)

        self.success(
            self.admin_get(self.controls)
        )

        self.success(
            self.admin_get("/api/admin/dashboard")
        )

    def test_maintenance_blocks_regular_game_requests(self):
        self.change_control("maintenance", True)

        response = self.player_get("/api/stories")

        self.assertIn(
            response.status_code,
            (403, 503),
        )

        self.failure(response)

    def test_disable_maintenance_restores_access(self):
        self.change_control("maintenance", True)
        self.change_control("maintenance", False)

        self.success(
            self.player_get("/api/profile")
        )

    def test_open_registration(self):
        result = self.change_control(
            "registration",
            True,
        )

        self.assertTrue(result["enabled"])
        self.assertTrue(auth.registration_is_open())

    def test_close_registration(self):
        self.change_control("registration", True)

        result = self.change_control(
            "registration",
            False,
        )

        self.assertFalse(result["enabled"])
        self.assertFalse(auth.registration_is_open())

    def test_open_registration_grants_new_player(self):
        self.change_control("registration", True)

        new_id = self.user_id + 20_000_000

        headers = {
            "X-Telegram-Init-Data": fixtures.signed_telegram_data(
                new_id
            ),
        }

        response = self.client.get(
            "/api/session",
            headers=headers,
        )

        self.success(response)

        player = auth.get_user(new_id)

        self.assertTrue(player["access_granted"])

    def test_closed_registration_requires_invite(self):
        new_id = self.user_id + 20_000_000

        headers = {
            "X-Telegram-Init-Data": fixtures.signed_telegram_data(
                new_id
            ),
        }

        response = self.client.get(
            "/api/session",
            headers=headers,
        )

        self.success(response)

        player = auth.get_user(new_id)

        self.assertFalse(player["access_granted"])

    def test_registration_close_preserves_existing_access(self):
        self.change_control("registration", True)
        self.change_control("registration", False)

        self.success(
            self.player_get("/api/profile")
        )

    def test_controls_require_confirmation(self):
        for setting in ("registration", "maintenance"):
            with self.subTest(setting=setting):
                response = self.admin_post(
                    f"{self.controls}/{setting}",
                    {
                        "enabled": True,
                        "confirmed": False,
                    },
                )

                self.failure(response, 400)

        self.assertFalse(auth.registration_is_open())
        self.assertFalse(auth.maintenance_enabled())

    def test_controls_reject_invalid_values(self):
        for value in (1, 0, "true", "false", None, []):
            with self.subTest(value=value):
                response = self.admin_post(
                    f"{self.controls}/maintenance",
                    {
                        "enabled": value,
                        "confirmed": True,
                    },
                )

                self.failure(response, 400)

    def test_player_cannot_change_controls(self):
        for name in ("registration", "maintenance"):
            with self.subTest(name=name):
                response = self.player_post(
                    f"{self.controls}/{name}",
                    {
                        "enabled": True,
                        "confirmed": True,
                    },
                )

                self.failure(response, 403)

    def test_unknown_control_fields_rejected(self):
        response = self.admin_post(
            f"{self.controls}/registration",
            {
                "enabled": True,
                "confirmed": True,
                "admin_id": self.admin_id,
            },
        )

        self.failure(response, 400)

    def test_empty_broadcast_status(self):
        data = self.status()

        self.assertFalse(data["available"])
        self.assertIsNone(data["broadcast"])

    def test_empty_audience(self):
        result = self.success(
            self.admin_get(
                f"{self.broadcast}/audience"
            )
        )

        self.assertEqual(result["eligible"], 0)
        self.assertTrue(result["opt_in_required"])

    def test_audience_subscription(self):
        self.subscribe()

        data = self.success(
            self.admin_get(
                f"{self.broadcast}/audience"
            )
        )

        self.assertEqual(data["eligible"], 1)
        self.assertEqual(data["subscribed"], 1)

    def test_blocked_player_excluded(self):
        self.set_player_state(
            access=True,
            blocked=True,
            notifications=True,
        )

        data = self.success(
            self.admin_get(
                f"{self.broadcast}/audience"
            )
        )

        self.assertEqual(data["eligible"], 0)

    def test_no_access_player_excluded(self):
        self.set_player_state(
            access=False,
            blocked=False,
            notifications=True,
        )

        data = self.success(
            self.admin_get(
                f"{self.broadcast}/audience"
            )
        )

        self.assertEqual(data["eligible"], 0)

    def test_preview_without_recipients(self):
        response = self.admin_post(
            f"{self.broadcast}/preview",
            {"text": "Объявление"},
        )

        self.failure(response, 409)
        self.telegram.assert_not_called()

    def test_broadcast_preview(self):
        self.subscribe()

        data = self.preview()

        self.assertTrue(data["preview"])
        self.assertTrue(data["confirmation_required"])
        self.assertEqual(data["broadcast"]["total"], 1)
        self.assertEqual(
            data["broadcast"]["status"],
            "draft",
        )

        self.telegram.assert_not_called()

    def test_preview_invalid_text(self):
        self.subscribe()

        for value in ("", "   ", "А" * 3001, 123, None):
            with self.subTest(value_type=type(value)):
                response = self.admin_post(
                    f"{self.broadcast}/preview",
                    {"text": value},
                )

                self.assertIn(
                    response.status_code,
                    (400, 413),
                )

                self.failure(response)

        self.telegram.assert_not_called()

    def test_preview_unknown_fields(self):
        self.subscribe()

        response = self.admin_post(
            f"{self.broadcast}/preview",
            {
                "text": "Объявление",
                "recipients": [123456789],
            },
        )

        self.failure(response, 400)

    def test_preview_preserves_unicode(self):
        self.subscribe()

        text = "🌙 Путь: новая глава!\nДобро пожаловать."

        result = self.preview(text)

        self.assertEqual(result["text"], text)

    def test_second_active_preview_rejected(self):
        self.subscribe()
        self.preview()

        response = self.admin_post(
            f"{self.broadcast}/preview",
            {"text": "Вторая рассылка"},
        )

        self.failure(response, 409)

    def test_confirmation(self):
        self.subscribe()

        preview = self.preview()
        identifier = preview["broadcast"]["id"]

        data = self.confirm(identifier)

        self.assertTrue(data["started"])

        self.assertEqual(
            data["broadcast"]["status"],
            "running",
        )

        self.telegram.assert_not_called()

    def test_confirmation_required(self):
        self.subscribe()

        identifier = self.preview()["broadcast"]["id"]

        response = self.admin_post(
            f"{self.broadcast}/{identifier}/confirm",
            {"confirmed": False},
        )

        self.failure(response, 400)
        self.telegram.assert_not_called()

    def test_double_confirmation_rejected(self):
        identifier = self.start_campaign()

        response = self.admin_post(
            f"{self.broadcast}/{identifier}/confirm",
            {"confirmed": True},
        )

        self.failure(response, 409)

    def test_expired_preview(self):
        self.subscribe()

        identifier = self.preview()["broadcast"]["id"]

        self.change_campaign(
            expires_at=(
                admin_operations.utc_now()
                - timedelta(minutes=1)
            ).isoformat()
        )

        result = self.confirm(identifier)

        self.assertFalse(result["started"])
        self.assertTrue(result["expired"])

        self.telegram.assert_not_called()

    def test_draft_cannot_send(self):
        self.subscribe()

        identifier = self.preview()["broadcast"]["id"]

        result = self.step(identifier)

        self.assertFalse(result["processed"])
        self.telegram.assert_not_called()

    def test_successful_delivery(self):
        identifier = self.start_campaign()

        result = self.step(identifier)

        self.assertTrue(result["processed"])
        self.assertEqual(result["outcome"], "sent")

        broadcast = result["broadcast"]

        self.assertEqual(broadcast["sent"], 1)
        self.assertEqual(broadcast["remaining"], 0)
        self.assertEqual(broadcast["status"], "completed")

        self.telegram.assert_called_once()

    def test_correct_delivery_payload(self):
        self.subscribe()

        text = "Проверка Telegram-уведомлений."

        preview = self.preview(text)
        identifier = preview["broadcast"]["id"]

        self.confirm(identifier)
        self.step(identifier)

        method, payload = self.telegram.call_args.args

        self.assertEqual(method, "sendMessage")
        self.assertEqual(payload["chat_id"], self.user_id)
        self.assertEqual(payload["text"], text)

        self.assertNotIn("parse_mode", payload)

    def test_no_duplicate_completed_delivery(self):
        identifier = self.start_campaign()

        self.step(identifier)
        second = self.step(identifier)

        self.assertFalse(second["processed"])

        self.telegram.assert_called_once()

    def test_multiple_recipients(self):
        self.subscribe()

        second_id = self.add_recipient()

        identifier = self.preview()["broadcast"]["id"]

        self.confirm(identifier)

        first = self.step(identifier)
        second = self.step(identifier)

        self.assertEqual(first["broadcast"]["sent"], 1)
        self.assertEqual(second["broadcast"]["sent"], 2)

        self.assertEqual(
            second["broadcast"]["status"],
            "completed",
        )

        recipients = {
            call.args[1]["chat_id"]
            for call in self.telegram.call_args_list
        }

        self.assertEqual(
            recipients,
            {self.user_id, second_id},
        )

    def test_unsubscribed_before_delivery(self):
        identifier = self.start_campaign()

        self.set_player_state(
            notifications=False
        )

        result = self.step(identifier)

        self.assertEqual(result["outcome"], "skipped")
        self.assertEqual(result["broadcast"]["skipped"], 1)

        self.telegram.assert_not_called()

    def test_blocked_before_delivery(self):
        identifier = self.start_campaign()

        self.set_player_state(
            blocked=True,
            notifications=True,
        )

        result = self.step(identifier)

        self.assertEqual(result["outcome"], "skipped")

        self.telegram.assert_not_called()

    def test_access_revoked_before_delivery(self):
        identifier = self.start_campaign()

        self.set_player_state(
            access=False,
            notifications=True,
        )

        result = self.step(identifier)

        self.assertEqual(result["outcome"], "skipped")

        self.telegram.assert_not_called()

    def test_new_subscriber_not_added_to_confirmed_campaign(self):
        identifier = self.start_campaign()

        self.add_recipient()

        result = self.step(identifier)

        self.assertEqual(result["broadcast"]["total"], 1)
        self.telegram.assert_called_once()

    def test_cancel_draft(self):
        self.subscribe()

        identifier = self.preview()["broadcast"]["id"]

        result = self.cancel(identifier)

        self.assertTrue(result["cancelled"])

        self.assertEqual(
            result["broadcast"]["status"],
            "cancelled",
        )

        self.telegram.assert_not_called()

    def test_cancel_running_campaign(self):
        identifier = self.start_campaign()

        self.cancel(identifier)
        result = self.step(identifier)

        self.assertFalse(result["processed"])

        self.telegram.assert_not_called()

    def test_cancel_after_first_delivery(self):
        self.subscribe()
        self.add_recipient()

        identifier = self.preview()["broadcast"]["id"]

        self.confirm(identifier)
        self.step(identifier)
        self.cancel(identifier)

        self.step(identifier)

        self.telegram.assert_called_once()

    def test_double_cancellation(self):
        identifier = self.start_campaign()

        self.cancel(identifier)
        result = self.cancel(identifier)

        self.assertTrue(result["already_cancelled"])

    def test_cancel_requires_confirmation(self):
        identifier = self.start_campaign()

        response = self.admin_post(
            f"{self.broadcast}/{identifier}/cancel",
            {"confirmed": False},
        )

        self.failure(response, 400)

        self.assertEqual(
            self.status()["broadcast"]["status"],
            "running",
        )

    def test_unknown_broadcast(self):
        response = self.admin_post(
            f"{self.broadcast}/{uuid4()}/confirm",
            {"confirmed": True},
        )

        self.failure(response, 404)

    def test_invalid_broadcast_id(self):
        response = self.admin_post(
            f"{self.broadcast}/invalid/confirm",
            {"confirmed": True},
        )

        self.failure(response, 400)

    def test_delivery_failure_not_retried(self):
        identifier = self.start_campaign()

        self.telegram.side_effect = RuntimeError(
            "TEST_TELEGRAM_FAILURE"
        )

        result = self.step(identifier)

        self.assertEqual(result["outcome"], "uncertain")

        self.assertEqual(
            result["broadcast"]["uncertain"],
            1,
        )

        self.step(identifier)

        self.telegram.assert_called_once()

    def test_delivery_error_not_exposed(self):
        identifier = self.start_campaign()

        self.telegram.side_effect = RuntimeError(
            "PRIVATE_PROVIDER_ERROR_123"
        )

        response = self.admin_post(
            f"{self.broadcast}/{identifier}/step",
            {},
        )

        self.success(response)

        self.assertNotIn(
            "PRIVATE_PROVIDER_ERROR_123",
            response.get_data(as_text=True),
        )

    def test_in_flight_delivery_protection(self):
        identifier = self.start_campaign()

        reservation = admin_operations.reserve_delivery(
            self.admin_id,
            identifier,
        )

        self.assertIsNotNone(
            reservation["delivery"]
        )

        result = self.step(identifier)

        self.assertFalse(result["processed"])
        self.assertTrue(result["busy"])

        self.telegram.assert_not_called()

    def test_expired_delivery_not_repeated(self):
        identifier = self.start_campaign()

        reservation = admin_operations.reserve_delivery(
            self.admin_id,
            identifier,
        )

        delivery = reservation["delivery"]

        delivery["lease_until"] = (
            admin_operations.utc_now()
            - timedelta(minutes=1)
        ).isoformat()

        self.change_campaign(in_flight=delivery)

        result = self.step(identifier)

        self.assertFalse(result["processed"])

        self.assertEqual(
            result["broadcast"]["uncertain"],
            1,
        )

        self.telegram.assert_not_called()

    def test_interval_protection(self):
        self.subscribe()
        self.add_recipient()

        identifier = self.preview()["broadcast"]["id"]
        self.confirm(identifier)

        with patch.object(
            admin_operations,
            "BROADCAST_INTERVAL_SECONDS",
            60,
        ):
            self.step(identifier)
            result = self.step(identifier)

        self.assertFalse(result["processed"])
        self.assertTrue(result["waiting"])

        self.telegram.assert_called_once()

    def test_broadcast_status_no_recipient_ids(self):
        identifier = self.start_campaign()

        data = self.status()

        self.assertTrue(data["available"])
        self.assertEqual(
            data["broadcast"]["id"],
            identifier,
        )

        self.assertNotIn(
            "recipients",
            data["broadcast"],
        )

        self.assertNotIn(
            "in_flight",
            data["broadcast"],
        )

        self.assertNotIn(
            "user_id",
            data["broadcast"],
        )

    def test_completed_campaign_clears_recipient_data(self):
        identifier = self.start_campaign()
        self.step(identifier)

        with db() as conn:
            state = conn.execute(
                """
                SELECT value
                FROM rpg_server_settings
                WHERE key = %s
                """,
                (admin_operations.BROADCAST_KEY,),
            ).fetchone()["value"]

        self.assertEqual(state["recipients"], [])
        self.assertEqual(state["text"], "")

    def test_new_campaign_after_completion(self):
        identifier = self.start_campaign()

        self.step(identifier)

        second = self.preview(
            "Следующее объявление"
        )

        self.assertNotEqual(
            second["broadcast"]["id"],
            identifier,
        )

    def test_broadcast_logged(self):
        identifier = self.start_campaign()
        self.step(identifier)

        with db() as conn:
            rows = conn.execute(
                """
                SELECT action, details
                FROM rpg_admin_logs
                WHERE details->>'broadcast_id' = %s
                ORDER BY id ASC
                """,
                (identifier,),
            ).fetchall()

        actions = {
            row["action"] for row in rows
        }

        self.assertIn("broadcast_preview_created", actions)
        self.assertIn("broadcast_confirmed", actions)
        self.assertIn("broadcast_completed", actions)

        for row in rows:
            self.assertNotIn("text", row["details"])
            self.assertNotIn("recipients", {
                key: value
                for key, value in row["details"].items()
                if isinstance(value, list)
            })

    def test_player_cannot_read_broadcasts(self):
        for path in (
            self.controls,
            f"{self.broadcast}/status",
            f"{self.broadcast}/audience",
        ):
            with self.subTest(path=path):
                self.failure(
                    self.player_get(path),
                    403,
                )

    def test_player_cannot_create_broadcast(self):
        response = self.player_post(
            f"{self.broadcast}/preview",
            {"text": "Попытка рассылки"},
        )

        self.failure(response, 403)
        self.telegram.assert_not_called()

    def test_player_cannot_manage_broadcast(self):
        identifier = self.start_campaign()

        for action in ("confirm", "step", "cancel"):
            with self.subTest(action=action):
                response = self.player_post(
                    f"{self.broadcast}/{identifier}/{action}",
                    {"confirmed": True},
                )

                self.failure(response, 403)

        self.telegram.assert_not_called()

    def test_missing_authentication(self):
        for path in (
            self.controls,
            f"{self.broadcast}/status",
            f"{self.broadcast}/audience",
        ):
            with self.subTest(path=path):
                self.failure(
                    self.client.get(path),
                    401,
                )

    def test_direct_module_admin_guard(self):
        with self.assertRaises(auth.AuthError):
            admin_operations.get_server_controls(
                self.user_id
            )

        with self.assertRaises(auth.AuthError):
            admin_operations.preview_broadcast(
                self.user_id,
                "Объявление",
            )

        with self.assertRaises(auth.AuthError):
            admin_operations.process_broadcast_step(
                self.user_id,
                uuid4(),
            )

    def test_broadcast_preview_rollback(self):
        self.subscribe()

        with patch.object(
            admin_operations,
            "log_action",
            side_effect=RuntimeError("Expected failure"),
        ):
            response = self.admin_post(
                f"{self.broadcast}/preview",
                {"text": "Проверка отката"},
            )

            self.failure(response, 500)

        self.assertFalse(
            self.status()["available"]
        )

    def test_no_credentials_exposed(self):
        response = self.admin_get(self.controls)

        self.success(response)

        text = response.get_data(as_text=True)

        for secret in (
            config.BOT_TOKEN,
            config.GEMINI_API_KEY,
            config.DATABASE_URL,
            config.WEBHOOK_SECRET,
        ):
            self.assertNotIn(secret, text)

    def test_no_store_headers(self):
        for path in (
            self.controls,
            f"{self.broadcast}/status",
            f"{self.broadcast}/audience",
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
