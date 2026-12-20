import hashlib
import hmac
import json
import os
import time
import unittest

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from uuid import uuid4


database_url = urlsplit(
    os.environ.get("DATABASE_URL", "")
)

if not (
    os.environ.get("GITHUB_ACTIONS") == "true"
    and os.environ.get("RPG_TEST_MODE") == "true"
    and database_url.scheme == "postgresql"
    and database_url.hostname == "127.0.0.1"
    and database_url.port == 5432
    and database_url.username == "rpg_test"
    and database_url.password == "local_test_password"
    and database_url.path == "/rpg_test_db"
    and not database_url.query
    and not database_url.fragment
):
    raise RuntimeError(
        "API tests require an isolated GitHub Actions database."
    )


import api_account
import api_app
import api_core
import auth
import bot
import config
import stories

from achievement_catalog import ACHIEVEMENTS

from database import (
    db,
    open_database,
    initialize_database,
    close_database,
)


def setUpModule():
    open_database()
    initialize_database()

    bot.DATABASE_READY.set()
    bot.TELEGRAM_READY.set()
    bot.SERVER_READY.set()


def tearDownModule():
    bot.SERVER_READY.clear()
    bot.TELEGRAM_READY.clear()
    bot.DATABASE_READY.clear()

    close_database()


def signed_telegram_data(
    user_id,
    auth_date=None,
    token=None,
):
    if auth_date is None:
        auth_date = int(time.time())

    user = {
        "id": user_id,
        "first_name": "Тестовый игрок",
        "last_name": "Проверка",
        "username": f"player{user_id}",
        "language_code": "ru",
        "is_bot": False,
    }

    values = {
        "auth_date": str(auth_date),
        "query_id": str(uuid4()),
        "user": json.dumps(
            user,
            ensure_ascii=False,
            separators=(",", ":"),
        ),
    }

    check_string = "\n".join(
        f"{key}={values[key]}"
        for key in sorted(values)
    )

    secret = hmac.new(
        b"WebAppData",
        (token or config.BOT_TOKEN).encode("utf-8"),
        hashlib.sha256,
    ).digest()

    signature = hmac.new(
        secret,
        check_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()

    values["hash"] = signature

    return urlencode(values)


class APICoreTests(unittest.TestCase):
    def test_core_info(self):
        info = api_core.get_api_core_info()

        self.assertTrue(info["telegram_authentication"])
        self.assertTrue(info["strict_json"])
        self.assertTrue(info["server_identity_only"])
        self.assertFalse(info["client_admin_flags"])

    def test_uuid_serialization(self):
        value = uuid4()

        self.assertEqual(
            api_core.serialize_value(value),
            str(value),
        )

    def test_datetime_serialization(self):
        value = datetime.now(timezone.utc)

        self.assertEqual(
            api_core.serialize_value(value),
            value.isoformat(),
        )

    def test_decimal_serialization(self):
        value = Decimal("123456789.123")

        self.assertEqual(
            api_core.serialize_value(value),
            "123456789.123",
        )

    def test_invalid_decimal(self):
        with self.assertRaises(ValueError):
            api_core.serialize_value(Decimal("NaN"))

    def test_nested_serialization(self):
        identifier = uuid4()

        data = {
            "items": [
                {
                    "id": identifier,
                    "price": Decimal("10.20"),
                },
            ],
        }

        result = api_core.serialize_value(data)

        self.assertEqual(
            result["items"][0]["id"],
            str(identifier),
        )

        self.assertEqual(
            result["items"][0]["price"],
            "10.20",
        )

    def test_boolean_validation(self):
        self.assertTrue(api_core.require_boolean(True))
        self.assertFalse(api_core.require_boolean(False))

        for value in (1, 0, "true", None):
            with self.assertRaises(api_core.APIError):
                api_core.require_boolean(value)

    def test_integer_validation(self):
        self.assertEqual(
            api_core.require_integer(10, 1, 10),
            10,
        )

        for value in (-1, 11, True, 1.5, "5"):
            with self.assertRaises(api_core.APIError):
                api_core.require_integer(value, 0, 10)

    def test_text_validation(self):
        self.assertEqual(
            api_core.require_string("  Привет  "),
            "Привет",
        )

        for value in ("", "   ", None, 123, "a\x00b"):
            with self.assertRaises(api_core.APIError):
                api_core.require_string(value)

    def test_uuid_validation(self):
        identifier = uuid4()

        self.assertEqual(
            api_core.require_uuid(str(identifier)),
            identifier,
        )

        with self.assertRaises(api_core.APIError):
            api_core.require_uuid("invalid")

    def test_application_info(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["game_routes"], 9)

        self.assertEqual(
            info["modules"]["account"]["route_count"],
            9,
        )

        self.assertTrue(info["protected_routes"])

    def test_routes_registered(self):
        app = api_app.create_api_app()

        routes = api_app.get_registered_api_routes(app)

        paths = {
            item["path"]
            for item in routes
        }

        for path in api_account.ACCOUNT_ROUTES:
            self.assertIn(path, paths)

        self.assertIn("/api/health", paths)
        self.assertIn("/api/version", paths)

    def test_idempotent_registration(self):
        app = api_app.create_api_app()

        before = api_app.get_registered_api_routes(app)

        api_app.register_game_api(app)

        after = api_app.get_registered_api_routes(app)

        self.assertEqual(before, after)


class AccountAPITests(unittest.TestCase):
    counter = 1_900_000_000

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def setUp(self):
        type(self).counter += 1

        self.user_id = type(self).counter
        self.client = self.app.test_client()

        self.init_data = signed_telegram_data(
            self.user_id
        )

        self.headers = {
            "X-Telegram-Init-Data": self.init_data,
        }

    def grant_access(self, user_id=None):
        target = (
            self.user_id
            if user_id is None
            else user_id
        )

        auth.register_user({
            "id": target,
            "first_name": "Тестовый игрок",
            "username": f"player{target}",
            "language_code": "ru",
        })

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET
                    access_granted = TRUE,
                    is_blocked = FALSE,
                    blocked_until = NULL
                WHERE telegram_id = %s
                """,
                (target,),
            )

    def get(self, path):
        return self.client.get(
            path,
            headers=self.headers,
        )

    def post(self, path, data):
        return self.client.post(
            path,
            headers=self.headers,
            json=data,
        )

    def patch_notifications(self, data):
        return self.client.patch(
            "/api/account/notifications",
            headers=self.headers,
            json=data,
        )

    def success(self, response):
        payload = response.get_json()

        self.assertEqual(
            response.status_code,
            200,
            payload,
        )

        self.assertTrue(payload["success"])
        self.assertIn("request_id", payload)

        return payload["data"]

    def failure(self, response, status=None):
        payload = response.get_json()

        if status is not None:
            self.assertEqual(
                response.status_code,
                status,
                payload,
            )
        else:
            self.assertGreaterEqual(
                response.status_code,
                400,
            )

        self.assertFalse(payload["success"])
        self.assertIn("error", payload)
        self.assertIn("code", payload["error"])
        self.assertIn("message", payload["error"])

        return payload["error"]

    def test_missing_authorization(self):
        response = self.client.get("/api/session")

        error = self.failure(response, 401)

        self.assertEqual(
            error["code"],
            "TELEGRAM_AUTH_REQUIRED",
        )

    def test_invalid_authorization(self):
        response = self.client.get(
            "/api/session",
            headers={
                "X-Telegram-Init-Data": "invalid",
            },
        )

        self.failure(response)

    def test_invalid_signature(self):
        data = signed_telegram_data(
            self.user_id,
            token="123456789:WRONG_TEST_TOKEN",
        )

        response = self.client.get(
            "/api/session",
            headers={
                "X-Telegram-Init-Data": data,
            },
        )

        self.failure(response)

    def test_expired_authorization(self):
        data = signed_telegram_data(
            self.user_id,
            auth_date=int(time.time()) - 90000,
        )

        response = self.client.get(
            "/api/session",
            headers={
                "X-Telegram-Init-Data": data,
            },
        )

        self.failure(response)

    def test_future_authorization(self):
        data = signed_telegram_data(
            self.user_id,
            auth_date=int(time.time()) + 3600,
        )

        response = self.client.get(
            "/api/session",
            headers={
                "X-Telegram-Init-Data": data,
            },
        )

        self.failure(response)

    def test_duplicate_authorization_parameter(self):
        data = self.init_data + "&auth_date=123"

        response = self.client.get(
            "/api/session",
            headers={
                "X-Telegram-Init-Data": data,
            },
        )

        self.failure(response)

    def test_new_player_session(self):
        result = self.success(
            self.get("/api/session")
        )

        self.assertTrue(result["authenticated"])

        self.assertEqual(
            result["profile"]["telegram_id"],
            str(self.user_id),
        )

        self.assertFalse(
            result["profile"]["is_admin"]
        )

        self.assertFalse(
            result["access"]["granted"]
        )

        self.assertTrue(
            result["access"]["invite_required"]
        )

        self.assertFalse(
            result["access"]["can_play"]
        )

    def test_authorized_session(self):
        self.grant_access()

        result = self.success(
            self.get("/api/session")
        )

        self.assertTrue(result["access"]["granted"])
        self.assertTrue(result["access"]["can_play"])
        self.assertIsNotNone(result["limits"])

    def test_profile_requires_access(self):
        self.failure(
            self.get("/api/profile"),
            403,
        )

    def test_player_profile(self):
        self.grant_access()

        result = self.success(
            self.get("/api/profile")
        )

        self.assertEqual(
            result["profile"]["telegram_id"],
            str(self.user_id),
        )

        self.assertIn("limits", result)
        self.assertIn("usage", result)

    def test_admin_identity(self):
        response = self.client.get(
            "/api/session",
            headers={
                "X-Telegram-Init-Data": signed_telegram_data(
                    config.ADMIN_ID
                ),
            },
        )

        result = self.success(response)

        self.assertTrue(result["profile"]["is_admin"])
        self.assertTrue(result["access"]["granted"])

    def test_client_cannot_set_admin(self):
        self.grant_access()

        response = self.get(
            "/api/profile?is_admin=true"
        )

        self.failure(response, 400)

    def test_client_cannot_set_user_id(self):
        self.grant_access()

        response = self.get(
            "/api/profile?user_id=123456789"
        )

        self.failure(response, 400)

    def test_identity_in_body_rejected(self):
        self.grant_access()

        response = self.patch_notifications({
            "enabled": True,
            "user_id": config.ADMIN_ID,
        })

        error = self.failure(response, 400)

        self.assertEqual(
            error["code"],
            "UNKNOWN_FIELDS",
        )

    def test_blocked_account(self):
        self.grant_access()

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET is_blocked = TRUE
                WHERE telegram_id = %s
                """,
                (self.user_id,),
            )

        self.failure(
            self.get("/api/session"),
            403,
        )

        self.failure(
            self.get("/api/profile"),
            403,
        )

    def test_activation(self):
        invitation = auth.create_invite(
            config.ADMIN_ID,
            max_uses=1,
            expiration_days=1,
        )

        result = self.success(
            self.post(
                "/api/access/activate",
                {"code": invitation["code"]},
            )
        )

        self.assertTrue(result["activated"])
        self.assertTrue(result["access_granted"])

        profile = self.success(
            self.get("/api/profile")
        )

        self.assertTrue(
            profile["profile"]["access_granted"]
        )

    def test_invalid_invitation(self):
        response = self.post(
            "/api/access/activate",
            {"code": "INVALID-CODE"},
        )

        self.failure(response)

    def test_missing_invitation_code(self):
        response = self.post(
            "/api/access/activate",
            {},
        )

        self.failure(response, 400)

    def test_invitation_wrong_type(self):
        response = self.post(
            "/api/access/activate",
            {"code": 1234},
        )

        self.failure(response, 400)

    def test_invitation_extra_fields(self):
        response = self.post(
            "/api/access/activate",
            {
                "code": "FAKE",
                "access_granted": True,
            },
        )

        self.failure(response, 400)

    def test_enable_notifications(self):
        self.grant_access()

        result = self.success(
            self.patch_notifications({
                "enabled": True,
            })
        )

        self.assertTrue(
            result["notifications_enabled"]
        )

        user = auth.get_user(self.user_id)

        self.assertTrue(user["notifications_enabled"])

    def test_disable_notifications(self):
        self.grant_access()

        self.success(
            self.patch_notifications({
                "enabled": True,
            })
        )

        result = self.success(
            self.patch_notifications({
                "enabled": False,
            })
        )

        self.assertFalse(
            result["notifications_enabled"]
        )

    def test_invalid_notification_value(self):
        self.grant_access()

        for value in ("true", 1, 0, None, []):
            with self.subTest(value=value):
                response = self.patch_notifications({
                    "enabled": value,
                })

                self.failure(response, 400)

    def test_notification_missing_field(self):
        self.grant_access()

        self.failure(
            self.patch_notifications({}),
            400,
        )

    def test_invalid_json(self):
        self.grant_access()

        response = self.client.patch(
            "/api/account/notifications",
            headers=self.headers,
            data='{"enabled":',
            content_type="application/json",
        )

        error = self.failure(response, 400)

        self.assertEqual(error["code"], "INVALID_JSON")

    def test_duplicate_json_field(self):
        self.grant_access()

        response = self.client.patch(
            "/api/account/notifications",
            headers=self.headers,
            data='{"enabled":true,"enabled":false}',
            content_type="application/json",
        )

        self.failure(response, 400)

    def test_json_array_rejected(self):
        self.grant_access()

        response = self.client.patch(
            "/api/account/notifications",
            headers=self.headers,
            json=[True],
        )

        self.failure(response, 400)

    def test_non_json_request(self):
        self.grant_access()

        response = self.client.patch(
            "/api/account/notifications",
            headers=self.headers,
            data="enabled=true",
            content_type="text/plain",
        )

        self.failure(response, 415)

    def test_oversized_request(self):
        self.grant_access()

        response = self.patch_notifications({
            "enabled": True,
            "text": "A" * 2000,
        })

        self.failure(response, 413)

    def test_limits(self):
        self.grant_access()

        result = self.success(
            self.get("/api/account/limits")
        )

        limits = result["limits"]

        self.assertGreater(limits["max_stories"], 0)
        self.assertGreater(limits["daily_ai_limit"], 0)

        self.assertGreater(
            limits["max_action_length"],
            0,
        )

    def test_usage(self):
        self.grant_access()

        result = self.success(
            self.get("/api/account/usage")
        )

        usage_data = result["usage"]

        self.assertEqual(usage_data["used_today"], 0)

        self.assertGreater(
            usage_data["daily_limit"],
            0,
        )

    def test_statistics(self):
        self.grant_access()

        result = self.success(
            self.get("/api/account/statistics")
        )

        self.assertIn("statistics", result)
        self.assertIn("achievements", result)

        self.assertEqual(
            result["statistics"]["total_turns"],
            0,
        )

        self.assertEqual(
            result["achievements"]["total"],
            len(ACHIEVEMENTS),
        )

    def test_achievement_list(self):
        self.grant_access()

        result = self.success(
            self.get("/api/achievements")
        )

        expected_total = len(ACHIEVEMENTS)

        self.assertGreaterEqual(expected_total, 40)

        self.assertEqual(
            len(result["items"]),
            expected_total,
        )

        self.assertEqual(
            result["summary"]["total"],
            expected_total,
        )

        self.assertEqual(
            result["total"],
            expected_total,
        )

        self.assertEqual(
            result["filtered_total"],
            expected_total,
        )

        expected_codes = {
            item.code
            for item in ACHIEVEMENTS
            if not item.secret
        }

        actual_codes = {
            item["code"]
            for item in result["items"]
            if not item["secret"]
        }

        self.assertEqual(
            actual_codes,
            expected_codes,
        )

    def test_achievement_category(self):
        self.grant_access()

        result = self.success(
            self.get(
                "/api/achievements?category=journey"
            )
        )

        expected = [
            item
            for item in ACHIEVEMENTS
            if item.category == "journey"
        ]

        self.assertGreaterEqual(len(expected), 7)

        self.assertEqual(
            result["filtered_total"],
            len(expected),
        )

        self.assertEqual(
            len(result["items"]),
            len(expected),
        )

        self.assertTrue(all(
            item["category"] == "journey"
            for item in result["items"]
        ))

        self.assertEqual(
            result["summary"]["total"],
            len(ACHIEVEMENTS),
        )

    def test_achievement_bad_filter(self):
        self.grant_access()

        self.failure(
            self.get(
                "/api/achievements?rarity=invalid"
            ),
            400,
        )

    def test_duplicate_query_parameter(self):
        self.grant_access()

        response = self.get(
            "/api/achievements?status=all&status=locked"
        )

        self.failure(response, 400)

    def test_achievement_server_awards(self):
        self.grant_access()

        stories.create_story(
            self.user_id,
            title="Новая история",
        )

        result = self.success(
            self.post("/api/achievements/check", {})
        )

        codes = {
            item["code"]
            for item in result["newly_unlocked"]
        }

        self.assertIn("first_story", codes)

    def test_achievement_award_not_duplicated(self):
        self.grant_access()

        stories.create_story(
            self.user_id,
            title="Проверка награды",
        )

        first = self.success(
            self.post("/api/achievements/check", {})
        )

        second = self.success(
            self.post("/api/achievements/check", {})
        )

        self.assertGreater(first["new_count"], 0)
        self.assertEqual(second["new_count"], 0)
        self.assertEqual(second["new_points"], 0)
        self.assertEqual(second["newly_unlocked"], [])

        self.assertEqual(
            first["summary"]["unlocked"],
            second["summary"]["unlocked"],
        )

    def test_achievement_locked_filter(self):
        self.grant_access()

        result = self.success(
            self.get(
                "/api/achievements?status=locked"
            )
        )

        self.assertGreater(
            result["filtered_total"],
            0,
        )

        self.assertTrue(all(
            not item["unlocked"]
            for item in result["items"]
        ))

        self.assertEqual(
            result["filtered_total"],
            len(result["items"]),
        )

    def test_achievement_unlocked_filter(self):
        self.grant_access()

        stories.create_story(
            self.user_id,
            title="Проверка фильтра",
        )

        result = self.success(
            self.get(
                "/api/achievements?status=unlocked"
            )
        )

        self.assertGreater(
            result["filtered_total"],
            0,
        )

        self.assertTrue(all(
            item["unlocked"]
            for item in result["items"]
        ))

        self.assertEqual(
            result["filtered_total"],
            result["summary"]["unlocked"],
        )

    def test_secret_achievement_protection(self):
        self.grant_access()

        result = self.success(
            self.get("/api/achievements")
        )

        expected_secret = sum(
            item.secret
            for item in ACHIEVEMENTS
        )

        secret_items = [
            item for item in result["items"]
            if item["secret"]
        ]

        self.assertEqual(
            len(secret_items),
            expected_secret,
        )

        self.assertGreater(expected_secret, 0)

        for item in secret_items:
            if not item["unlocked"]:
                self.assertTrue(item["hidden"])
                self.assertIsNone(item["code"])
                self.assertIsNone(item["progress"])
                self.assertIsNone(item["unlocked_at"])

    def test_achievement_points(self):
        self.grant_access()

        result = self.success(
            self.get("/api/achievements")
        )

        maximum_points = sum(
            item.points
            for item in ACHIEVEMENTS
        )

        self.assertEqual(
            result["summary"]["maximum_points"],
            maximum_points,
        )

        current_points = sum(
            item["points"]
            for item in result["items"]
            if item["unlocked"]
        )

        self.assertEqual(
            result["summary"]["points"],
            current_points,
        )

    def test_client_award_rejected(self):
        self.grant_access()

        response = self.post(
            "/api/achievements/check",
            {
                "achievement_code": "legend",
                "total_turns": 1000,
            },
        )

        self.failure(response, 400)

    def test_rate_limit_called(self):
        self.grant_access()

        with patch.object(
            auth,
            "require_api_rate_limit",
        ) as limiter:
            self.success(
                self.get("/api/profile")
            )

            limiter.assert_called_once_with(
                self.user_id
            )

    def test_cache_disabled(self):
        self.grant_access()

        response = self.get("/api/profile")

        self.success(response)

        self.assertIn(
            "no-store",
            response.headers.get("Cache-Control", ""),
        )

    def test_request_identifier(self):
        self.grant_access()

        first = self.get("/api/profile")
        second = self.get("/api/profile")

        first_data = first.get_json()
        second_data = second.get_json()

        self.assertTrue(first_data["request_id"])

        self.assertNotEqual(
            first_data["request_id"],
            second_data["request_id"],
        )

    def test_secret_values_not_exposed(self):
        self.grant_access()

        paths = (
            "/api/session",
            "/api/profile",
            "/api/account/limits",
            "/api/account/usage",
            "/api/account/statistics",
            "/api/achievements",
        )

        for path in paths:
            with self.subTest(path=path):
                response = self.get(path)

                self.success(response)

                text = response.get_data(as_text=True)

                self.assertNotIn(config.BOT_TOKEN, text)
                self.assertNotIn(config.GEMINI_API_KEY, text)
                self.assertNotIn(config.DATABASE_URL, text)
                self.assertNotIn(config.WEBHOOK_SECRET, text)
                self.assertNotIn(self.init_data, text)
                self.assertNotIn("code_hash", text)
                self.assertNotIn("block_reason", text)

    def test_internal_error_hidden(self):
        self.grant_access()

        secret_text = "PRIVATE_DATABASE_ERROR_TEST"

        with patch.object(
            api_account,
            "public_limits",
            side_effect=RuntimeError(secret_text),
        ):
            response = self.get("/api/profile")

        error = self.failure(response, 500)

        self.assertEqual(
            error["code"],
            "INTERNAL_ERROR",
        )

        self.assertNotIn(
            secret_text,
            response.get_data(as_text=True),
        )

    def test_health_route_preserved(self):
        response = self.client.get("/api/health")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
