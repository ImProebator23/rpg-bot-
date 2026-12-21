import json
import unittest

from unittest.mock import patch
from uuid import uuid4

import api_account_test as fixtures
import api_world_test as world_fixtures

import api_app
import api_export
import api_settings
import config
import stories

from database import db


def setUpModule():
    fixtures.setUpModule()


def tearDownModule():
    fixtures.tearDownModule()


class SettingsExportAPITests(unittest.TestCase):
    counter = 2_400_000_000

    grant_access = fixtures.AccountAPITests.grant_access
    get = fixtures.AccountAPITests.get
    post = fixtures.AccountAPITests.post
    success = fixtures.AccountAPITests.success
    failure = fixtures.AccountAPITests.failure

    start = world_fixtures.WorldAPITests.start
    read = world_fixtures.WorldAPITests.read
    continue_turn = world_fixtures.WorldAPITests.continue_turn
    prepare_world = world_fixtures.WorldAPITests.prepare_world
    foreign_story = world_fixtures.WorldAPITests.foreign_story

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def setUp(self):
        world_fixtures.WorldAPITests.setUp(self)

        self.settings = "/api/settings"
        self.root = f"/api/stories/{self.story_id}"
        self.export = f"{self.root}/export"

    def current_settings(self):
        return self.success(
            self.get(self.settings)
        )["settings"]

    def patch_settings(self, body):
        return self.client.patch(
            self.settings,
            headers=self.headers,
            json=body,
        )

    def update_settings(self, body):
        return self.success(
            self.patch_settings(body)
        )

    def download_json(self, options=""):
        url = f"{self.export}?format=json"

        if options:
            url += "&" + options

        response = self.get(url)

        self.assertEqual(
            response.status_code,
            200,
            response.get_data(as_text=True),
        )

        return json.loads(
            response.get_data(as_text=True)
        )

    def download_text(self, options=""):
        url = f"{self.export}?format=txt"

        if options:
            url += "&" + options

        response = self.get(url)

        self.assertEqual(
            response.status_code,
            200,
            response.get_data(as_text=True),
        )

        return response.get_data(as_text=True)

    def bookmark_first_message(self):
        with db() as conn:
            row = conn.execute(
                """
                SELECT id
                FROM rpg_messages
                WHERE story_id = %s
                ORDER BY id ASC
                LIMIT 1
                """,
                (self.story_id,),
            ).fetchone()

        self.assertIsNotNone(row)

        message_id = row["id"]

        response = self.client.patch(
            f"{self.root}/messages/{message_id}/bookmark",
            headers=self.headers,
            json={"enabled": True},
        )

        self.success(response)

        return message_id

    def test_application_api_information(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["version"], 6)
        self.assertGreaterEqual(info["game_routes"], 54)
        self.assertGreaterEqual(info["module_count"], 8)

        self.assertTrue(info["telegram_authentication"])
        self.assertTrue(info["protected_routes"])
        self.assertTrue(info["server_side_permissions"])

    def test_all_modules_registered(self):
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

        info = api_app.get_application_api_info()

        self.assertTrue(
            expected.issubset(info["modules"])
        )

        registered = self.app.extensions["rpg_game_api"]

        self.assertTrue(
            expected.issubset(registered["modules"])
        )

    def test_actual_route_count(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        system_routes = {
            "/api/health",
            "/api/version",
        }

        endpoints = {
            (method, route["path"])
            for route in routes
            for method in route["methods"]
            if route["path"] not in system_routes
        }

        self.assertGreaterEqual(len(endpoints), 54)

    def test_new_routes_registered(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        expected = (
            api_settings.SETTINGS_ROUTES
            + api_export.EXPORT_ROUTES
        )

        for method, path in expected:
            with self.subTest(method=method, path=path):
                self.assertTrue(
                    any(
                        route["path"] == path
                        and method in route["methods"]
                        for route in routes
                    )
                )

    def test_idempotent_registration(self):
        app = api_app.create_api_app()

        before = api_app.get_registered_api_routes(app)

        api_app.register_game_api(app)
        api_settings.register_settings_routes(app)
        api_export.register_export_routes(app)

        after = api_app.get_registered_api_routes(app)

        self.assertEqual(before, after)

    def test_settings_information(self):
        info = api_settings.get_settings_api_info()

        self.assertEqual(info["route_count"], 4)
        self.assertEqual(info["themes"], 8)
        self.assertEqual(info["response_lengths"], 3)
        self.assertTrue(info["persistent_settings"])
        self.assertTrue(info["partial_updates"])
        self.assertTrue(info["reset_enabled"])

    def test_export_information(self):
        info = api_export.get_export_api_info()

        self.assertEqual(info["route_count"], 2)
        self.assertEqual(info["formats"], ["json", "txt"])
        self.assertTrue(info["owner_validation"])
        self.assertFalse(info["uses_ai_generation"])
        self.assertFalse(info["private_snapshots_exposed"])

    def test_default_settings(self):
        data = self.current_settings()

        for key, value in api_settings.DEFAULT_SETTINGS.items():
            self.assertEqual(data[key], value)

        self.assertIn("updated_at", data)

    def test_settings_options(self):
        data = self.success(
            self.get("/api/settings/options")
        )

        self.assertEqual(len(data["themes"]), 8)
        self.assertEqual(len(data["response_lengths"]), 3)

        self.assertEqual(
            data["font_size"]["minimum"],
            12,
        )

        self.assertEqual(
            data["font_size"]["maximum"],
            32,
        )

        self.assertEqual(
            data["defaults"],
            api_settings.DEFAULT_SETTINGS,
        )

    def test_all_themes(self):
        for theme in api_settings.THEMES:
            with self.subTest(theme=theme):
                data = self.update_settings({
                    "theme": theme,
                })

                self.assertTrue(data["updated"])

                self.assertEqual(
                    data["settings"]["theme"],
                    theme,
                )

                self.assertEqual(
                    self.current_settings()["theme"],
                    theme,
                )

    def test_font_size_range(self):
        for size in (12, 14, 16, 20, 24, 28, 32):
            with self.subTest(size=size):
                result = self.update_settings({
                    "font_size": size,
                })

                self.assertEqual(
                    result["settings"]["font_size"],
                    size,
                )

    def test_invalid_font_sizes(self):
        for size in (11, 33, -1, True, 16.5, "16", None):
            with self.subTest(size=size):
                self.failure(
                    self.patch_settings({
                        "font_size": size,
                    }),
                    400,
                )

        self.assertEqual(
            self.current_settings()["font_size"],
            16,
        )

    def test_boolean_settings(self):
        for field in api_settings.BOOLEAN_SETTINGS:
            with self.subTest(field=field):
                original = self.current_settings()[field]

                data = self.update_settings({
                    field: not original,
                })

                self.assertEqual(
                    data["settings"][field],
                    not original,
                )

    def test_invalid_booleans(self):
        for value in (1, 0, "true", "false", None, []):
            with self.subTest(value=value):
                self.failure(
                    self.patch_settings({
                        "animations": value,
                    }),
                    400,
                )

    def test_response_lengths(self):
        for value in ("short", "medium", "long"):
            with self.subTest(value=value):
                data = self.update_settings({
                    "response_length": value,
                })

                self.assertEqual(
                    data["settings"]["response_length"],
                    value,
                )

    def test_invalid_theme(self):
        self.failure(
            self.patch_settings({
                "theme": "unknown-theme",
            }),
            400,
        )

    def test_invalid_response_length(self):
        self.failure(
            self.patch_settings({
                "response_length": "unlimited",
            }),
            400,
        )

    def test_partial_update_preserves_other_settings(self):
        initial = self.current_settings()

        self.update_settings({
            "font_size": 22,
        })

        current = self.current_settings()

        for field in api_settings.DEFAULT_SETTINGS:
            if field == "font_size":
                self.assertEqual(current[field], 22)
            else:
                self.assertEqual(
                    current[field],
                    initial[field],
                )

    def test_multiple_settings_update(self):
        body = {
            "theme": "ocean",
            "font_size": 20,
            "animations": False,
            "haptic_feedback": False,
            "sound_enabled": True,
            "auto_scroll": False,
            "show_timestamps": False,
            "response_length": "long",
        }

        data = self.update_settings(body)

        self.assertTrue(data["updated"])

        for key, value in body.items():
            self.assertEqual(
                data["settings"][key],
                value,
            )

    def test_settings_persist_in_database(self):
        self.update_settings({
            "theme": "forest",
            "font_size": 23,
            "auto_scroll": False,
        })

        with db() as conn:
            row = conn.execute(
                """
                SELECT theme, font_size, auto_scroll
                FROM rpg_user_settings
                WHERE user_id = %s
                """,
                (self.user_id,),
            ).fetchone()

        self.assertEqual(row["theme"], "forest")
        self.assertEqual(row["font_size"], 23)
        self.assertFalse(row["auto_scroll"])

    def test_settings_visible_in_new_client(self):
        self.update_settings({
            "font_size": 26,
        })

        client = self.app.test_client()

        response = client.get(
            self.settings,
            headers=self.headers,
        )

        data = self.success(response)

        self.assertEqual(
            data["settings"]["font_size"],
            26,
        )

    def test_invalid_update_is_atomic(self):
        original = self.current_settings()

        response = self.patch_settings({
            "font_size": 24,
            "theme": "invalid",
        })

        self.failure(response, 400)

        current = self.current_settings()

        self.assertEqual(
            current["font_size"],
            original["font_size"],
        )

        self.assertEqual(
            current["theme"],
            original["theme"],
        )

    def test_empty_settings_update(self):
        self.failure(
            self.patch_settings({}),
            400,
        )

    def test_unknown_settings_rejected(self):
        for field in (
            "user_id",
            "telegram_id",
            "admin",
            "is_admin",
            "access_granted",
            "additional_settings",
            "daily_ai_limit",
        ):
            with self.subTest(field=field):
                self.failure(
                    self.patch_settings({
                        field: True,
                    }),
                    400,
                )

    def test_private_settings_hidden(self):
        settings = self.current_settings()

        self.assertNotIn("user_id", settings)
        self.assertNotIn("telegram_id", settings)
        self.assertNotIn("additional_settings", settings)
        self.assertNotIn("access_granted", settings)

    def test_settings_isolated_between_users(self):
        other_id = self.user_id + 10_000_000

        self.grant_access(other_id)

        self.update_settings({
            "font_size": 27,
        })

        headers = {
            "X-Telegram-Init-Data": fixtures.signed_telegram_data(
                other_id
            ),
        }

        response = self.client.get(
            self.settings,
            headers=headers,
        )

        data = self.success(response)

        self.assertEqual(
            data["settings"]["font_size"],
            16,
        )

        self.assertEqual(
            self.current_settings()["font_size"],
            27,
        )

    def test_settings_reset(self):
        self.update_settings({
            "theme": "royal",
            "font_size": 29,
            "animations": False,
            "response_length": "long",
        })

        result = self.success(
            self.post(
                "/api/settings/reset",
                {"confirmed": True},
            )
        )

        self.assertTrue(result["reset"])

        current = self.current_settings()

        for key, value in api_settings.DEFAULT_SETTINGS.items():
            self.assertEqual(current[key], value)

    def test_reset_requires_confirmation(self):
        self.update_settings({
            "font_size": 28,
        })

        for value in (False, 1, "true", None):
            with self.subTest(value=value):
                self.failure(
                    self.post(
                        "/api/settings/reset",
                        {"confirmed": value},
                    ),
                    400,
                )

        self.assertEqual(
            self.current_settings()["font_size"],
            28,
        )

    def test_missing_authentication(self):
        for path in (
            "/api/settings",
            "/api/settings/options",
            self.export,
            f"{self.export}/info",
        ):
            with self.subTest(path=path):
                self.failure(
                    self.client.get(path),
                    401,
                )

    def test_settings_unknown_query_rejected(self):
        self.failure(
            self.get("/api/settings?user_id=123"),
            400,
        )

    def test_empty_story_export(self):
        data = self.download_json()

        self.assertEqual(data["message_count"], 0)
        self.assertEqual(data["messages"], [])
        self.assertEqual(data["story"]["total_turns"], 0)

    def test_export_info(self):
        self.prepare_world()

        data = self.success(
            self.get(f"{self.export}/info")
        )

        self.assertEqual(data["message_count"], 2)
        self.assertEqual(data["bookmark_count"], 0)
        self.assertEqual(data["formats"], ["json", "txt"])
        self.assertEqual(data["revision"], 1)

        self.assertGreater(data["content_bytes"], 0)
        self.assertFalse(data["full_backup"])
        self.assertFalse(data["uses_ai_generation"])

    def test_json_export(self):
        self.prepare_world()

        data = self.download_json()

        self.assertEqual(data["format"], "path-rpg-chat")
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["message_count"], 2)
        self.assertEqual(len(data["messages"]), 2)

        self.assertEqual(
            data["story"]["title"],
            self.story["title"],
        )

        self.assertEqual(
            data["story"]["game_minutes"],
            15,
        )

    def test_json_message_order(self):
        self.prepare_world()
        self.continue_turn()

        data = self.download_json()

        messages = data["messages"]

        self.assertEqual(len(messages), 4)

        self.assertEqual(
            [message["role"] for message in messages],
            ["user", "assistant", "user", "assistant"],
        )

        self.assertEqual(
            [message["turn_number"] for message in messages],
            [1, 1, 2, 2],
        )

    def test_json_export_choices(self):
        self.prepare_world()

        data = self.download_json()

        assistant = data["messages"][1]

        self.assertEqual(len(assistant["choices"]), 4)

        for choice in assistant["choices"]:
            self.assertIsInstance(choice, str)
            self.assertTrue(choice.strip())

    def test_json_export_without_choices(self):
        self.prepare_world()

        data = self.download_json(
            "include_choices=false"
        )

        for message in data["messages"]:
            self.assertNotIn("choices", message)

    def test_json_export_without_timestamps(self):
        self.prepare_world()

        data = self.download_json(
            "include_timestamps=false"
        )

        for message in data["messages"]:
            self.assertNotIn("created_at", message)

    def test_json_export_with_timestamps(self):
        self.prepare_world()

        data = self.download_json()

        for message in data["messages"]:
            self.assertIn("created_at", message)
            self.assertTrue(message["created_at"])

    def test_text_export(self):
        self.prepare_world()

        text = self.download_text()

        self.assertIn("ПУТЬ: БЕСКОНЕЧНАЯ RPG", text)
        self.assertIn(self.story["title"], text)
        self.assertIn("Игрок", text)
        self.assertIn("Повествование", text)
        self.assertIn("Варианты действий:", text)
        self.assertIn("Конец экспортированной истории.", text)

    def test_text_export_without_choices(self):
        self.prepare_world()

        text = self.download_text(
            "include_choices=false"
        )

        self.assertNotIn("Варианты действий:", text)

    def test_export_unicode(self):
        self.prepare_world()

        title = "Путь героя — Москва 🌙"

        stories.rename_story(
            self.user_id,
            self.story_id,
            title,
        )

        data = self.download_json()
        text = self.download_text()

        self.assertEqual(data["story"]["title"], title)
        self.assertIn(title, text)

    def test_bookmark_export(self):
        self.prepare_world()
        self.continue_turn()

        self.bookmark_first_message()

        data = self.download_json(
            "bookmarks_only=true"
        )

        self.assertEqual(data["message_count"], 1)
        self.assertEqual(len(data["messages"]), 1)

        self.assertTrue(
            data["messages"][0]["is_bookmarked"]
        )

    def test_empty_bookmark_export(self):
        self.prepare_world()

        data = self.download_json(
            "bookmarks_only=true"
        )

        self.assertEqual(data["message_count"], 0)
        self.assertEqual(data["messages"], [])

    def test_text_bookmark_export(self):
        self.prepare_world()

        self.bookmark_first_message()

        text = self.download_text(
            "bookmarks_only=true"
        )

        self.assertIn("[Закладка]", text)
        self.assertIn("только закладки", text)

    def test_export_info_bookmarks(self):
        self.prepare_world()

        self.bookmark_first_message()

        data = self.success(
            self.get(f"{self.export}/info")
        )

        self.assertEqual(data["bookmark_count"], 1)

    def test_export_download_headers(self):
        self.prepare_world()

        for file_format in ("json", "txt"):
            with self.subTest(file_format=file_format):
                response = self.get(
                    f"{self.export}?format={file_format}"
                )

                self.assertEqual(response.status_code, 200)

                disposition = response.headers.get(
                    "Content-Disposition",
                    "",
                )

                self.assertIn("attachment", disposition)
                self.assertIn(f".{file_format}", disposition)

                self.assertIn(
                    "no-store",
                    response.headers.get("Cache-Control", ""),
                )

                self.assertEqual(
                    response.headers["X-Content-Type-Options"],
                    "nosniff",
                )

    def test_export_invalid_format(self):
        for value in ("html", "pdf", "exe", "xml", ""):
            with self.subTest(value=value):
                self.failure(
                    self.get(f"{self.export}?format={value}"),
                    400,
                )

    def test_export_invalid_options(self):
        invalid = (
            "include_choices=yes",
            "include_timestamps=1",
            "bookmarks_only=invalid",
            "format=json&format=txt",
            "owner_id=123",
            "include_snapshot=true",
            "include_metadata=true",
        )

        for options in invalid:
            with self.subTest(options=options):
                self.failure(
                    self.get(f"{self.export}?{options}"),
                    400,
                )

    def test_export_private_data_hidden(self):
        self.prepare_world()

        data = self.download_json()

        story = data["story"]

        for field in (
            "owner_id",
            "world_state",
            "world_settings",
            "player_state",
            "memory_summary",
            "telegram_id",
            "revision",
        ):
            self.assertNotIn(field, story)

        for message in data["messages"]:
            for field in (
                "metadata",
                "scene_data",
                "before_turn",
                "world_undo",
                "timeline_undo",
                "important_facts",
                "scene_summary",
                "request_hash",
                "snapshot",
            ):
                self.assertNotIn(field, message)

    def test_private_metadata_not_exported(self):
        self.prepare_world()

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_messages
                SET metadata = metadata ||
                    '{"private_test":"SECRET_EXPORT_MARKER"}'::jsonb
                WHERE story_id = %s
                """,
                (self.story_id,),
            )

        for file_format in ("json", "txt"):
            response = self.get(
                f"{self.export}?format={file_format}"
            )

            self.assertEqual(response.status_code, 200)

            self.assertNotIn(
                "SECRET_EXPORT_MARKER",
                response.get_data(as_text=True),
            )

    def test_export_does_not_modify_story(self):
        self.prepare_world()

        before = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.download_json()
        self.download_text()

        after = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.assertEqual(before["revision"], after["revision"])
        self.assertEqual(before["total_turns"], after["total_turns"])
        self.assertEqual(before["game_minutes"], after["game_minutes"])
        self.assertEqual(before["updated_at"], after["updated_at"])

    def test_export_does_not_call_ai(self):
        self.prepare_world()

        calls = self.generator.call_count

        self.download_json()
        self.download_text()
        self.success(self.get(f"{self.export}/info"))

        self.assertEqual(self.generator.call_count, calls)

    def test_export_foreign_story_denied(self):
        foreign = self.foreign_story()

        path = f"/api/stories/{foreign['id']}/export"

        self.failure(self.get(path), 404)
        self.failure(self.get(f"{path}/info"), 404)

    def test_export_deleted_story_denied(self):
        self.prepare_world()

        stories.delete_story(
            self.user_id,
            self.story_id,
        )

        self.failure(self.get(self.export), 404)

    def test_export_archived_story(self):
        self.prepare_world()

        stories.set_archived(
            self.user_id,
            self.story_id,
            True,
        )

        data = self.download_json()

        self.assertEqual(data["message_count"], 2)

    def test_export_unknown_story(self):
        response = self.get(
            f"/api/stories/{uuid4()}/export"
        )

        self.failure(response, 404)

    def test_export_invalid_story_id(self):
        self.failure(
            self.get("/api/stories/not-a-uuid/export"),
            400,
        )

    def test_export_disabled(self):
        with patch.object(config, "FEATURE_EXPORT", False):
            self.failure(self.get(self.export), 403)
            self.failure(self.get(f"{self.export}/info"), 403)

    def test_cloud_saves_disabled(self):
        with patch.object(config, "FEATURE_CLOUD_SAVES", False):
            self.failure(self.get(self.export), 403)

    def test_export_message_limit(self):
        self.prepare_world()

        with patch.object(
            api_export,
            "MAX_EXPORT_MESSAGES",
            1,
        ):
            self.failure(self.get(self.export), 413)

    def test_export_size_limit(self):
        self.prepare_world()

        with patch.object(api_export, "MAX_EXPORT_BYTES", 32):
            self.failure(self.get(self.export), 413)

    def test_export_buffer_final_size_limit(self):
        with patch.object(api_export, "MAX_EXPORT_BYTES", 10):
            buffer = api_export.ExportBuffer()

            buffer.write("12345")
            buffer.write("67890")

            with self.assertRaises(api_export.APIError):
                buffer.write("1")

    def test_export_multiple_database_batches(self):
        self.prepare_world()
        self.continue_turn()
        self.continue_turn()

        with patch.object(api_export, "EXPORT_BATCH_SIZE", 2):
            data = self.download_json()

        self.assertEqual(data["message_count"], 6)
        self.assertEqual(len(data["messages"]), 6)

        self.assertEqual(
            [row["turn_number"] for row in data["messages"]],
            [1, 1, 2, 2, 3, 3],
        )

    def test_export_after_new_turn(self):
        self.prepare_world()

        first = self.download_json()

        self.continue_turn()

        second = self.download_json()

        self.assertEqual(first["message_count"], 2)
        self.assertEqual(second["message_count"], 4)

    def test_settings_do_not_modify_game_progress(self):
        self.prepare_world()

        before = self.read("calendar")

        self.update_settings({
            "theme": "crimson",
            "font_size": 20,
            "response_length": "long",
        })

        after = self.read("calendar")

        self.assertEqual(before["revision"], after["revision"])
        self.assertEqual(before["game_minutes"], after["game_minutes"])
        self.assertEqual(before["turn_number"], after["turn_number"])

    def test_settings_no_store_headers(self):
        response = self.get(self.settings)

        self.success(response)

        self.assertIn(
            "no-store",
            response.headers.get("Cache-Control", ""),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
