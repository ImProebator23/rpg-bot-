import unittest

from unittest.mock import patch

import api_account_test as fixtures
import api_admin_test as admin_fixtures

import api_app
import api_admin_management
import admin_management
import auth
import config
import stories

from database import db


def setUpModule():
    fixtures.setUpModule()


def tearDownModule():
    fixtures.tearDownModule()


class AdminManagementTests(unittest.TestCase):
    counter = 2_600_000_000

    grant_access = fixtures.AccountAPITests.grant_access
    failure = fixtures.AccountAPITests.failure

    admin_get = admin_fixtures.AdminDashboardTests.admin_get
    player_get = admin_fixtures.AdminDashboardTests.player_get
    player_path = admin_fixtures.AdminDashboardTests.player_path
    set_player_state = admin_fixtures.AdminDashboardTests.set_player_state

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def setUp(self):
        admin_fixtures.AdminDashboardTests.setUp(self)

        self.invites = "/api/admin/invites"
        self.options = "/api/admin/management/options"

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

    def action(self, name, body=None):
        if body is None:
            body = {"confirmed": True}

        return self.success(
            self.admin_post(
                f"{self.player_path()}/{name}",
                body,
            )
        )

    def create_invite(self, uses=1, days=7):
        return self.success(
            self.admin_post(
                self.invites,
                {
                    "max_uses": uses,
                    "expiration_days": days,
                    "confirmed": True,
                },
            ),
            201,
        )

    def get_invite(self, invite_id):
        return self.success(
            self.admin_get(
                f"{self.invites}/{invite_id}"
            )
        )["invite"]

    def revoke_invite(self, invite_id):
        return self.success(
            self.admin_post(
                f"{self.invites}/{invite_id}/revoke",
                {"confirmed": True},
            )
        )

    def activate(self, code):
        return self.player_post(
            "/api/access/activate",
            {"code": code},
        )

    def register_waiting_user(self, user_id):
        auth.register_user({
            "id": user_id,
            "first_name": "Ожидающий игрок",
            "username": f"waiting{user_id}",
            "language_code": "ru",
        })

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_users
                SET access_granted = FALSE,
                    is_blocked = FALSE,
                    blocked_until = NULL
                WHERE telegram_id = %s
                """,
                (user_id,),
            )

        return {
            "X-Telegram-Init-Data": fixtures.signed_telegram_data(
                user_id
            ),
        }

    def test_management_api_information(self):
        info = api_admin_management.get_admin_management_api_info()

        self.assertEqual(info["route_count"], 10)
        self.assertTrue(info["admin_only"])
        self.assertTrue(info["confirmation_required"])
        self.assertTrue(info["player_management"])
        self.assertTrue(info["invite_management"])
        self.assertTrue(info["admin_self_protection"])
        self.assertFalse(info["invite_hashes_exposed"])

    def test_management_information(self):
        info = admin_management.get_management_info()

        self.assertTrue(info["temporary_blocks"])
        self.assertTrue(info["permanent_blocks"])
        self.assertTrue(info["invite_creation"])
        self.assertTrue(info["invite_revocation"])
        self.assertTrue(info["stories_preserved"])

        self.assertEqual(
            info["maximum_block_hours"],
            8760,
        )

    def test_application_api_information(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["version"], 8)
        self.assertGreaterEqual(info["game_routes"], 54)
        self.assertGreaterEqual(info["admin_routes"], 16)
        self.assertGreaterEqual(info["total_routes"], 70)

        self.assertIn(
            "admin_management",
            info["admin_modules"],
        )

    def test_all_management_routes_registered(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        for method, path in api_admin_management.MANAGEMENT_ROUTES:
            with self.subTest(method=method, path=path):
                self.assertTrue(
                    any(
                        route["path"] == path
                        and method in route["methods"]
                        for route in routes
                    )
                )

    def test_registration_idempotent(self):
        app = api_app.create_api_app()

        before = api_app.get_registered_api_routes(app)

        api_app.register_game_api(app)
        api_admin_management.register_admin_management_routes(app)

        after = api_app.get_registered_api_routes(app)

        self.assertEqual(before, after)

    def test_management_options(self):
        result = self.success(
            self.admin_get(self.options)
        )

        self.assertEqual(
            result["maximum_invite_uses"],
            config.INVITE_MAX_USES,
        )

        self.assertTrue(result["full_invite_visible_once"])
        self.assertIn(24, result["block_presets_hours"])

    def test_grant_access(self):
        self.set_player_state(access=False)

        result = self.action("grant")

        self.assertTrue(result["updated"])
        self.assertEqual(result["action"], "grant_access")

        self.assertTrue(
            result["player"]["access_granted"]
        )

        player = auth.get_user(self.user_id)

        self.assertTrue(player["access_granted"])

    def test_revoke_access(self):
        result = self.action("revoke")

        self.assertTrue(result["updated"])
        self.assertTrue(result["stories_preserved"])
        self.assertFalse(result["player"]["access_granted"])

        player = auth.get_user(self.user_id)

        self.assertFalse(player["access_granted"])

    def test_revoked_player_loses_game_access(self):
        self.action("revoke")

        self.failure(
            self.player_get("/api/profile"),
            403,
        )

    def test_granted_player_regains_game_access(self):
        self.action("revoke")
        self.action("grant")

        self.success(
            self.player_get("/api/profile")
        )

    def test_access_revocation_preserves_stories(self):
        story = stories.create_story(
            self.user_id,
            title="История не должна исчезнуть",
        )

        self.action("revoke")
        self.action("grant")

        restored = stories.get_story(
            self.user_id,
            story["id"],
        )

        self.assertEqual(
            restored["title"],
            "История не должна исчезнуть",
        )

    def test_permanent_block(self):
        result = self.action(
            "block",
            {
                "reason": "Нарушение правил",
                "confirmed": True,
            },
        )

        self.assertTrue(result["updated"])
        self.assertTrue(result["permanent"])
        self.assertTrue(result["player"]["is_blocked"])

        self.assertEqual(
            result["player"]["block_reason"],
            "Нарушение правил",
        )

    def test_temporary_block(self):
        result = self.action(
            "block",
            {
                "reason": "Временное ограничение",
                "duration_hours": 24,
                "confirmed": True,
            },
        )

        self.assertFalse(result["permanent"])
        self.assertEqual(result["duration_hours"], 24)

        self.assertTrue(
            result["player"]["is_blocked"]
        )

        self.assertIsNotNone(
            result["player"]["blocked_until"]
        )

    def test_blocked_player_cannot_play(self):
        self.action(
            "block",
            {
                "reason": "Тестовая блокировка",
                "confirmed": True,
            },
        )

        self.failure(
            self.player_get("/api/profile"),
            403,
        )

        self.failure(
            self.player_get("/api/stories"),
            403,
        )

    def test_unblock_player(self):
        self.action(
            "block",
            {
                "reason": "Проверка разблокировки",
                "confirmed": True,
            },
        )

        result = self.action("unblock")

        self.assertTrue(result["updated"])
        self.assertFalse(result["player"]["is_blocked"])

        self.success(
            self.player_get("/api/profile")
        )

    def test_block_preserves_stories(self):
        story = stories.create_story(
            self.user_id,
            title="Сохранённая история",
        )

        self.action(
            "block",
            {
                "reason": "Проверка сохранности",
                "confirmed": True,
            },
        )

        self.action("unblock")

        restored = stories.get_story(
            self.user_id,
            story["id"],
        )

        self.assertEqual(
            restored["title"],
            "Сохранённая история",
        )

    def test_invalid_block_reason(self):
        for reason in ("", "   ", "А" * 501, None, 123):
            with self.subTest(reason=reason):
                response = self.admin_post(
                    f"{self.player_path()}/block",
                    {
                        "reason": reason,
                        "confirmed": True,
                    },
                )

                self.failure(response, 400)

        self.assertFalse(
            auth.user_is_blocked(
                auth.get_user(self.user_id)
            )
        )

    def test_invalid_block_duration(self):
        for value in (0, -1, 8761, True, "24", 1.5, None):
            with self.subTest(value=value):
                response = self.admin_post(
                    f"{self.player_path()}/block",
                    {
                        "reason": "Проверка",
                        "duration_hours": value,
                        "confirmed": True,
                    },
                )

                self.failure(response, 400)

    def test_actions_require_confirmation(self):
        for action in ("grant", "revoke", "unblock"):
            with self.subTest(action=action):
                response = self.admin_post(
                    f"{self.player_path()}/{action}",
                    {"confirmed": False},
                )

                self.failure(response, 400)

    def test_invalid_confirmation_types(self):
        for value in (1, 0, "true", None, []):
            with self.subTest(value=value):
                response = self.admin_post(
                    f"{self.player_path()}/revoke",
                    {"confirmed": value},
                )

                self.failure(response, 400)

    def test_admin_self_protection(self):
        for action in (
            "grant",
            "revoke",
            "block",
            "unblock",
        ):
            with self.subTest(action=action):
                body = {"confirmed": True}

                if action == "block":
                    body["reason"] = "Проверка"

                response = self.admin_post(
                    f"/api/admin/players/{self.admin_id}/{action}",
                    body,
                )

                self.failure(response, 403)

        admin = auth.get_user(self.admin_id)

        self.assertTrue(admin["access_granted"])
        self.assertFalse(auth.user_is_blocked(admin))

    def test_unknown_player(self):
        response = self.admin_post(
            "/api/admin/players/8999999999999999999/grant",
            {"confirmed": True},
        )

        self.failure(response, 404)

    def test_invalid_player_id(self):
        for value in ("0", "-1", "abc", "1.5"):
            with self.subTest(value=value):
                response = self.admin_post(
                    f"/api/admin/players/{value}/grant",
                    {"confirmed": True},
                )

                self.failure(response, 400)

    def test_player_cannot_manage_players(self):
        for action in (
            "grant",
            "revoke",
            "block",
            "unblock",
        ):
            with self.subTest(action=action):
                response = self.player_post(
                    f"{self.player_path()}/{action}",
                    {
                        "confirmed": True,
                        "reason": "Попытка",
                    },
                )

                self.failure(response, 403)

    def test_no_authentication(self):
        response = self.client.post(
            f"{self.player_path()}/grant",
            json={"confirmed": True},
        )

        self.failure(response, 401)

    def test_direct_module_admin_guard(self):
        with self.assertRaises(auth.AuthError):
            admin_management.grant_player_access(
                self.user_id,
                self.admin_id,
                confirmed=True,
            )

        with self.assertRaises(auth.AuthError):
            admin_management.create_admin_invite(
                self.user_id,
                confirmed=True,
            )

    def test_create_invite(self):
        result = self.create_invite()

        self.assertTrue(result["created"])
        self.assertTrue(result["show_once"])
        self.assertTrue(result["code"].startswith("PATH-"))

        invite = result["invite"]

        self.assertEqual(invite["max_uses"], 1)
        self.assertEqual(invite["used_count"], 0)
        self.assertEqual(invite["remaining_uses"], 1)
        self.assertEqual(invite["status"], "active")
        self.assertTrue(invite["available"])

    def test_create_multi_use_invite(self):
        result = self.create_invite(
            uses=10,
            days=30,
        )

        invite = result["invite"]

        self.assertEqual(invite["max_uses"], 10)
        self.assertEqual(invite["remaining_uses"], 10)
        self.assertIsNotNone(invite["expires_at"])

    def test_create_default_invite(self):
        result = self.success(
            self.admin_post(
                self.invites,
                {"confirmed": True},
            ),
            201,
        )

        self.assertEqual(
            result["invite"]["max_uses"],
            config.INVITE_DEFAULT_USES,
        )

    def test_invite_codes_unique(self):
        codes = {
            self.create_invite()["code"]
            for _ in range(5)
        }

        self.assertEqual(len(codes), 5)

    def test_invite_hash_stored(self):
        result = self.create_invite()

        invite_id = int(result["invite"]["id"])
        code = result["code"]

        with db() as conn:
            row = conn.execute(
                """
                SELECT code_hash, code_hint
                FROM rpg_invites
                WHERE id = %s
                """,
                (invite_id,),
            ).fetchone()

        self.assertNotEqual(row["code_hash"], code)

        self.assertEqual(
            row["code_hash"],
            auth.hash_invite_code(code),
        )

        self.assertEqual(
            row["code_hint"],
            code[-5:],
        )

    def test_invite_details(self):
        created = self.create_invite(uses=3)

        invite = self.get_invite(
            created["invite"]["id"]
        )

        self.assertEqual(invite["max_uses"], 3)
        self.assertEqual(invite["used_count"], 0)
        self.assertEqual(invite["status"], "active")

        self.assertNotIn("code", invite)
        self.assertNotIn("code_hash", invite)

    def test_invite_full_code_hidden_after_creation(self):
        result = self.create_invite()

        code = result["code"]
        invite_id = result["invite"]["id"]

        for path in (
            self.invites,
            f"{self.invites}/{invite_id}",
            f"{self.invites}/{invite_id}/activations",
            "/api/admin/logs",
        ):
            with self.subTest(path=path):
                response = self.admin_get(path)

                self.success(response)

                text = response.get_data(as_text=True)

                self.assertNotIn(code, text)
                self.assertNotIn(
                    auth.hash_invite_code(code),
                    text,
                )

    def test_invite_activation(self):
        self.set_player_state(access=False)

        result = self.create_invite()

        activation = self.success(
            self.activate(result["code"])
        )

        self.assertTrue(
            activation["access_granted"]
        )

        player = auth.get_user(self.user_id)

        self.assertTrue(player["access_granted"])

        invite = self.get_invite(
            result["invite"]["id"]
        )

        self.assertEqual(invite["used_count"], 1)
        self.assertEqual(invite["remaining_uses"], 0)
        self.assertEqual(invite["status"], "exhausted")

    def test_multi_use_invite_activation(self):
        self.set_player_state(access=False)

        result = self.create_invite(uses=2)
        code = result["code"]

        self.success(self.activate(code))

        second_id = self.user_id + 10_000_000

        headers = self.register_waiting_user(
            second_id
        )

        response = self.client.post(
            "/api/access/activate",
            headers=headers,
            json={"code": code},
        )

        self.success(response)

        invite = self.get_invite(
            result["invite"]["id"]
        )

        self.assertEqual(invite["used_count"], 2)
        self.assertEqual(invite["remaining_uses"], 0)
        self.assertFalse(invite["available"])

    def test_exhausted_invite_rejected(self):
        self.set_player_state(access=False)

        result = self.create_invite(uses=1)

        self.success(
            self.activate(result["code"])
        )

        other_id = self.user_id + 10_000_000

        headers = self.register_waiting_user(
            other_id
        )

        response = self.client.post(
            "/api/access/activate",
            headers=headers,
            json={"code": result["code"]},
        )

        self.failure(response)

        self.assertFalse(
            auth.get_user(other_id)["access_granted"]
        )

    def test_duplicate_activation_does_not_consume_use(self):
        self.set_player_state(access=False)

        result = self.create_invite(uses=3)

        self.success(self.activate(result["code"]))

        before = self.get_invite(
            result["invite"]["id"]
        )

        self.activate(result["code"])

        after = self.get_invite(
            result["invite"]["id"]
        )

        self.assertEqual(before["used_count"], 1)
        self.assertEqual(after["used_count"], 1)

    def test_invite_activation_history(self):
        self.set_player_state(access=False)

        result = self.create_invite()

        self.success(
            self.activate(result["code"])
        )

        invite_id = result["invite"]["id"]

        data = self.success(
            self.admin_get(
                f"{self.invites}/{invite_id}/activations"
            )
        )

        self.assertEqual(data["total"], 1)

        self.assertEqual(
            data["items"][0]["telegram_id"],
            str(self.user_id),
        )

        self.assertIn("used_at", data["items"][0])

    def test_revoke_invite(self):
        created = self.create_invite()

        result = self.revoke_invite(
            created["invite"]["id"]
        )

        self.assertTrue(result["revoked"])
        self.assertFalse(result["already_revoked"])

        self.assertEqual(
            result["invite"]["status"],
            "revoked",
        )

        self.assertFalse(
            result["invite"]["available"]
        )

    def test_repeated_revocation(self):
        created = self.create_invite()
        invite_id = created["invite"]["id"]

        self.revoke_invite(invite_id)

        second = self.revoke_invite(invite_id)

        self.assertTrue(second["revoked"])
        self.assertTrue(second["already_revoked"])

    def test_revoked_invite_cannot_activate(self):
        self.set_player_state(access=False)

        created = self.create_invite()

        self.revoke_invite(
            created["invite"]["id"]
        )

        response = self.activate(
            created["code"]
        )

        self.failure(response)

        self.assertFalse(
            auth.get_user(self.user_id)["access_granted"]
        )

    def test_revoke_invite_preserves_existing_access(self):
        self.set_player_state(access=False)

        created = self.create_invite(uses=3)

        self.success(
            self.activate(created["code"])
        )

        self.revoke_invite(
            created["invite"]["id"]
        )

        player = auth.get_user(self.user_id)

        self.assertTrue(player["access_granted"])

    def test_expired_invite(self):
        self.set_player_state(access=False)

        result = self.create_invite()
        invite_id = int(result["invite"]["id"])

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_invites
                SET expires_at = NOW() - INTERVAL '1 hour'
                WHERE id = %s
                """,
                (invite_id,),
            )

        invite = self.get_invite(invite_id)

        self.assertEqual(invite["status"], "expired")
        self.assertFalse(invite["available"])

        self.failure(
            self.activate(result["code"])
        )

    def test_invite_listing(self):
        self.create_invite()

        data = self.success(
            self.admin_get(self.invites)
        )

        self.assertGreaterEqual(data["total"], 1)
        self.assertIn("items", data)
        self.assertIn("has_more", data)

    def test_invite_pagination(self):
        self.create_invite()
        self.create_invite()

        first = self.success(
            self.admin_get(
                f"{self.invites}?limit=1&offset=0"
            )
        )

        second = self.success(
            self.admin_get(
                f"{self.invites}?limit=1&offset=1"
            )
        )

        self.assertEqual(len(first["items"]), 1)
        self.assertEqual(len(second["items"]), 1)

        self.assertNotEqual(
            first["items"][0]["id"],
            second["items"][0]["id"],
        )

    def test_active_invite_filter(self):
        self.create_invite()

        result = self.success(
            self.admin_get(
                f"{self.invites}?status=active"
            )
        )

        self.assertGreaterEqual(result["total"], 1)

        for invite in result["items"]:
            self.assertEqual(invite["status"], "active")

    def test_revoked_invite_filter(self):
        created = self.create_invite()

        self.revoke_invite(
            created["invite"]["id"]
        )

        result = self.success(
            self.admin_get(
                f"{self.invites}?status=revoked"
            )
        )

        self.assertGreaterEqual(result["total"], 1)

        for invite in result["items"]:
            self.assertEqual(invite["status"], "revoked")

    def test_invite_invalid_uses(self):
        for value in (
            0,
            -1,
            config.INVITE_MAX_USES + 1,
            True,
            "5",
            None,
        ):
            with self.subTest(value=value):
                response = self.admin_post(
                    self.invites,
                    {
                        "max_uses": value,
                        "confirmed": True,
                    },
                )

                self.failure(response, 400)

    def test_invite_invalid_expiration(self):
        for value in (0, -1, 366, True, "7", None):
            with self.subTest(value=value):
                response = self.admin_post(
                    self.invites,
                    {
                        "expiration_days": value,
                        "confirmed": True,
                    },
                )

                self.failure(response, 400)

    def test_invite_requires_confirmation(self):
        self.failure(
            self.admin_post(
                self.invites,
                {"confirmed": False},
            ),
            400,
        )

        self.failure(
            self.admin_post(
                self.invites,
                {},
            ),
            400,
        )

    def test_revoke_requires_confirmation(self):
        created = self.create_invite()
        invite_id = created["invite"]["id"]

        self.failure(
            self.admin_post(
                f"{self.invites}/{invite_id}/revoke",
                {"confirmed": False},
            ),
            400,
        )

        invite = self.get_invite(invite_id)

        self.assertTrue(invite["available"])

    def test_invite_unknown_id(self):
        self.failure(
            self.admin_get(
                f"{self.invites}/8999999999999999999"
            ),
            404,
        )

    def test_invite_invalid_ids(self):
        for value in (
            "0",
            "-1",
            "abc",
            "1.5",
            "9223372036854775808",
        ):
            with self.subTest(value=value):
                self.failure(
                    self.admin_get(
                        f"{self.invites}/{value}"
                    ),
                    400,
                )

    def test_invalid_invite_filter(self):
        self.failure(
            self.admin_get(
                f"{self.invites}?status=unknown"
            ),
            400,
        )

    def test_player_cannot_manage_invites(self):
        result = self.create_invite()
        invite_id = result["invite"]["id"]

        self.failure(
            self.player_get(self.invites),
            403,
        )

        self.failure(
            self.player_get(
                f"{self.invites}/{invite_id}"
            ),
            403,
        )

        self.failure(
            self.player_get(
                f"{self.invites}/{invite_id}/activations"
            ),
            403,
        )

        self.failure(
            self.player_post(
                self.invites,
                {"confirmed": True},
            ),
            403,
        )

        self.failure(
            self.player_post(
                f"{self.invites}/{invite_id}/revoke",
                {"confirmed": True},
            ),
            403,
        )

    def test_forbidden_invite_fields_rejected(self):
        for field in (
            "code",
            "code_hash",
            "created_by",
            "used_count",
            "is_active",
            "admin_id",
        ):
            with self.subTest(field=field):
                response = self.admin_post(
                    self.invites,
                    {
                        "confirmed": True,
                        field: "forbidden",
                    },
                )

                self.failure(response, 400)

    def test_invite_creation_logged(self):
        result = self.create_invite()
        invite_id = int(result["invite"]["id"])

        with db() as conn:
            row = conn.execute(
                """
                SELECT details
                FROM rpg_admin_logs
                WHERE admin_id = %s
                  AND action = 'admin_invite_created'
                  AND details->>'invite_id' = %s
                ORDER BY id DESC
                LIMIT 1
                """,
                (
                    self.admin_id,
                    str(invite_id),
                ),
            ).fetchone()

        self.assertIsNotNone(row)
        self.assertNotIn("code", row["details"])
        self.assertNotIn("code_hash", row["details"])

    def test_invite_revocation_logged(self):
        result = self.create_invite()
        invite_id = result["invite"]["id"]

        self.revoke_invite(invite_id)

        with db() as conn:
            row = conn.execute(
                """
                SELECT id
                FROM rpg_admin_logs
                WHERE admin_id = %s
                  AND action = 'admin_invite_revoked'
                  AND details->>'invite_id' = %s
                """,
                (
                    self.admin_id,
                    str(invite_id),
                ),
            ).fetchone()

        self.assertIsNotNone(row)

    def test_invite_creation_rollback(self):
        with db() as conn:
            before = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_invites
                """
            ).fetchone()["total"]

        with patch.object(
            admin_management,
            "log_action",
            side_effect=RuntimeError("Expected test failure"),
        ):
            response = self.admin_post(
                self.invites,
                {"confirmed": True},
            )

            self.failure(response, 500)

        with db() as conn:
            after = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_invites
                """
            ).fetchone()["total"]

        self.assertEqual(before, after)

    def test_no_store_headers(self):
        response = self.admin_get(self.invites)

        self.success(response)

        self.assertIn(
            "no-store",
            response.headers.get("Cache-Control", ""),
        )

    def test_no_credentials_in_responses(self):
        response = self.admin_get(self.options)

        self.success(response)

        text = response.get_data(as_text=True)

        for secret in (
            config.BOT_TOKEN,
            config.GEMINI_API_KEY,
            config.DATABASE_URL,
            config.WEBHOOK_SECRET,
        ):
            self.assertNotIn(secret, text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
