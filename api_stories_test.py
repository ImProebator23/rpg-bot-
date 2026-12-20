import unittest

from unittest.mock import patch
from uuid import uuid4

import api_account_test as fixtures

import api_app
import api_stories
import api_story_data
import config
import stories

from database import db
from psycopg.types.json import Jsonb


def setUpModule():
    fixtures.setUpModule()


def tearDownModule():
    fixtures.tearDownModule()


class StoryAPITests(unittest.TestCase):
    counter = 2_000_000_000

    setUp = fixtures.AccountAPITests.setUp
    grant_access = fixtures.AccountAPITests.grant_access
    get = fixtures.AccountAPITests.get
    post = fixtures.AccountAPITests.post
    failure = fixtures.AccountAPITests.failure

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def success(self, response, status=200):
        payload = response.get_json()

        self.assertEqual(
            response.status_code,
            status,
            payload,
        )

        self.assertTrue(payload["success"])
        self.assertIn("request_id", payload)

        return payload["data"]

    def create(self, title="Моя история", **settings):
        self.grant_access()

        data = {
            "title": title,
            **settings,
        }

        result = self.success(
            self.post("/api/stories", data),
            status=201,
        )

        return result["story"]

    def patch_request(self, path, data):
        return self.client.patch(
            path,
            headers=self.headers,
            json=data,
        )

    def delete_request(self, path, data=None):
        if data is None:
            return self.client.delete(
                path,
                headers=self.headers,
            )

        return self.client.delete(
            path,
            headers=self.headers,
            json=data,
        )

    def story_path(self, story):
        return f"/api/stories/{story['id']}"

    def foreign_story(self):
        other_id = self.user_id + 10_000_000

        self.grant_access(other_id)

        return stories.create_story(
            other_id,
            title="Чужая секретная история",
        )

    def insert_messages(self, story_id, turns=3):
        identifiers = []

        with db() as conn:
            for turn in range(1, turns + 1):
                for role in ("user", "assistant"):
                    choices = (
                        [
                            "Продолжить путь",
                            "Осмотреться",
                            "Остановиться",
                            "Вернуться назад",
                        ]
                        if role == "assistant"
                        else []
                    )

                    row = conn.execute(
                        """
                        INSERT INTO rpg_messages (
                            story_id,
                            turn_number,
                            role,
                            content,
                            choices,
                            scene_data,
                            metadata
                        )
                        VALUES (
                            %s, %s, %s, %s,
                            %s, %s, %s
                        )
                        RETURNING id
                        """,
                        (
                            story_id,
                            turn,
                            role,
                            f"Сообщение {turn}: {role}",
                            Jsonb(choices),
                            Jsonb({
                                "private_scene": "HIDDEN_SCENE",
                            }),
                            Jsonb({
                                "before_turn": {
                                    "private": "HIDDEN_METADATA",
                                },
                            }),
                        ),
                    ).fetchone()

                    identifiers.append(row["id"])

            conn.execute(
                """
                UPDATE rpg_stories
                SET
                    total_turns = %s,
                    revision = %s
                WHERE id = %s
                """,
                (turns, turns, story_id),
            )

        return identifiers

    def test_module_info(self):
        info = api_stories.get_stories_api_info()

        self.assertEqual(info["route_count"], 12)
        self.assertTrue(info["creation"])
        self.assertTrue(info["search"])
        self.assertTrue(info["owner_validation"])
        self.assertTrue(info["delete_confirmation"])
        self.assertFalse(info["client_owner_allowed"])

    def test_data_info(self):
        info = api_story_data.get_story_data_info()

        self.assertTrue(info["private_metadata_excluded"])
        self.assertTrue(info["history_pagination"])
        self.assertTrue(info["bookmark_pagination"])

    def test_application_routes(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["game_routes"], 21)
        self.assertIn("account", info["modules"])
        self.assertIn("stories", info["modules"])

    def test_registered_story_routes(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        registered = {
            (method, route["path"])
            for route in routes
            for method in route["methods"]
        }

        for route in api_stories.STORY_ROUTES:
            self.assertIn(route, registered)

    def test_missing_authorization(self):
        response = self.client.get("/api/stories")

        self.failure(response, 401)

    def test_access_required(self):
        self.failure(
            self.get("/api/stories"),
            403,
        )

    def test_creation_requires_access(self):
        self.failure(
            self.post(
                "/api/stories",
                {"title": "Без доступа"},
            ),
            403,
        )

    def test_empty_story_list(self):
        self.grant_access()

        result = self.success(
            self.get("/api/stories")
        )

        self.assertEqual(result["items"], [])
        self.assertEqual(result["total"], 0)
        self.assertFalse(result["has_more"])

    def test_create_story(self):
        story = self.create()

        self.assertEqual(story["title"], "Моя история")
        self.assertEqual(story["total_turns"], 0)
        self.assertEqual(story["revision"], 0)
        self.assertFalse(story["has_started"])
        self.assertFalse(story["is_deleted"])
        self.assertFalse(story["is_archived"])

    def test_create_default_story(self):
        self.grant_access()

        result = self.success(
            self.post("/api/stories", {}),
            status=201,
        )

        self.assertTrue(result["created"])

        self.assertEqual(
            result["story"]["title"],
            "Новая история",
        )

    def test_create_detailed_story(self):
        story = self.create(
            title="Лето 1941 года",
            description="История обычного человека.",
            genre="historical",
            difficulty="realistic",
            style="cinematic",
            perspective="second",
            response_length="long",
        )

        self.assertEqual(story["genre"], "historical")
        self.assertEqual(story["difficulty"], "realistic")

        self.assertEqual(
            story["settings"]["style"],
            "cinematic",
        )

        self.assertEqual(
            story["settings"]["response_length"],
            "long",
        )

    def test_create_first_story_award(self):
        self.grant_access()

        result = self.success(
            self.post(
                "/api/stories",
                {"title": "Первый мир"},
            ),
            status=201,
        )

        awards = result["achievements"]

        self.assertFalse(awards["pending"])

        codes = {
            item["code"]
            for item in awards["newly_unlocked"]
        }

        self.assertIn("first_story", codes)

    def test_no_duplicate_first_story_award(self):
        self.create("Первый мир")

        result = self.success(
            self.post(
                "/api/stories",
                {"title": "Второй мир"},
            ),
            status=201,
        )

        codes = {
            item["code"]
            for item in result[
                "achievements"
            ]["newly_unlocked"]
        }

        self.assertNotIn("first_story", codes)

    def test_invalid_title(self):
        self.grant_access()

        for title in ("", "   ", 123, None, []):
            with self.subTest(title=title):
                response = self.post(
                    "/api/stories",
                    {"title": title},
                )

                self.failure(response, 400)

    def test_title_too_long(self):
        self.grant_access()

        response = self.post(
            "/api/stories",
            {
                "title": "Я" * (
                    config.MAX_STORY_TITLE_LENGTH + 1
                ),
            },
        )

        self.failure(response, 400)

    def test_description_too_long(self):
        self.grant_access()

        response = self.post(
            "/api/stories",
            {
                "description": "А" * (
                    config.MAX_STORY_DESCRIPTION_LENGTH + 1
                ),
            },
        )

        self.failure(response, 400)

    def test_invalid_genre(self):
        self.grant_access()

        self.failure(
            self.post(
                "/api/stories",
                {"genre": "unknown_genre_123"},
            ),
            400,
        )

    def test_invalid_difficulty(self):
        self.grant_access()

        self.failure(
            self.post(
                "/api/stories",
                {"difficulty": "impossible_value"},
            ),
            400,
        )

    def test_owner_injection_rejected(self):
        self.grant_access()

        for field in (
            "owner_id",
            "user_id",
            "telegram_id",
            "revision",
            "total_turns",
            "world_state",
            "world_settings",
            "player_state",
            "memory_summary",
            "parent_story_id",
        ):
            with self.subTest(field=field):
                response = self.post(
                    "/api/stories",
                    {
                        "title": "Проверка",
                        field: 123,
                    },
                )

                self.failure(response, 400)

    def test_get_story(self):
        story = self.create()

        result = self.success(
            self.get(self.story_path(story))
        )

        self.assertEqual(
            result["story"]["id"],
            story["id"],
        )

        self.assertEqual(
            result["story"]["title"],
            story["title"],
        )

    def test_unknown_story(self):
        self.grant_access()

        response = self.get(
            f"/api/stories/{uuid4()}"
        )

        self.failure(response, 404)

    def test_invalid_story_id(self):
        self.grant_access()

        self.failure(
            self.get("/api/stories/not-a-uuid"),
            400,
        )

    def test_rename_story(self):
        story = self.create()

        result = self.success(
            self.patch_request(
                self.story_path(story) + "/title",
                {"title": "Новое название"},
            )
        )

        self.assertTrue(result["renamed"])

        self.assertEqual(
            result["story"]["title"],
            "Новое название",
        )

    def test_rename_empty_title(self):
        story = self.create()

        self.failure(
            self.patch_request(
                self.story_path(story) + "/title",
                {"title": "   "},
            ),
            400,
        )

    def test_rename_missing_title(self):
        story = self.create()

        self.failure(
            self.patch_request(
                self.story_path(story) + "/title",
                {},
            ),
            400,
        )

    def test_favorite_story(self):
        story = self.create()

        result = self.success(
            self.patch_request(
                self.story_path(story) + "/favorite",
                {"enabled": True},
            )
        )

        self.assertTrue(
            result["story"]["is_favorite"]
        )

        listing = self.success(
            self.get(
                "/api/stories?folder=favorites"
            )
        )

        self.assertEqual(listing["total"], 1)

    def test_remove_favorite(self):
        story = self.create()
        path = self.story_path(story) + "/favorite"

        self.success(
            self.patch_request(
                path,
                {"enabled": True},
            )
        )

        result = self.success(
            self.patch_request(
                path,
                {"enabled": False},
            )
        )

        self.assertFalse(
            result["story"]["is_favorite"]
        )

    def test_invalid_favorite_value(self):
        story = self.create()

        self.failure(
            self.patch_request(
                self.story_path(story) + "/favorite",
                {"enabled": "true"},
            ),
            400,
        )

    def test_archive_story(self):
        story = self.create()

        result = self.success(
            self.patch_request(
                self.story_path(story) + "/archive",
                {"enabled": True},
            )
        )

        self.assertTrue(
            result["story"]["is_archived"]
        )

        archive = self.success(
            self.get(
                "/api/stories?folder=archive"
            )
        )

        active = self.success(
            self.get("/api/stories")
        )

        self.assertEqual(archive["total"], 1)
        self.assertEqual(active["total"], 0)

    def test_unarchive_story(self):
        story = self.create()
        path = self.story_path(story) + "/archive"

        self.success(
            self.patch_request(
                path,
                {"enabled": True},
            )
        )

        result = self.success(
            self.patch_request(
                path,
                {"enabled": False},
            )
        )

        self.assertFalse(
            result["story"]["is_archived"]
        )

        listing = self.success(
            self.get("/api/stories")
        )

        self.assertEqual(listing["total"], 1)

    def test_story_search(self):
        self.create("История Москвы")
        self.create("Далёкий космос")
        self.create("Лесная дорога")

        response = self.client.get(
            "/api/stories",
            headers=self.headers,
            query_string={"search": "Москвы"},
        )

        result = self.success(response)

        self.assertEqual(result["total"], 1)

        self.assertEqual(
            result["items"][0]["title"],
            "История Москвы",
        )

    def test_empty_search_result(self):
        self.create("Москва")

        response = self.client.get(
            "/api/stories",
            headers=self.headers,
            query_string={"search": "Париж"},
        )

        result = self.success(response)

        self.assertEqual(result["total"], 0)
        self.assertEqual(result["items"], [])

    def test_listing_pagination(self):
        self.create("Первая")
        self.create("Вторая")
        self.create("Третья")

        first = self.success(
            self.get(
                "/api/stories?limit=2&offset=0"
            )
        )

        second = self.success(
            self.get(
                "/api/stories?limit=2&offset=2"
            )
        )

        self.assertEqual(first["total"], 3)
        self.assertEqual(len(first["items"]), 2)
        self.assertTrue(first["has_more"])

        self.assertEqual(len(second["items"]), 1)
        self.assertFalse(second["has_more"])

        first_ids = {
            item["id"]
            for item in first["items"]
        }

        second_ids = {
            item["id"]
            for item in second["items"]
        }

        self.assertFalse(
            first_ids.intersection(second_ids)
        )

    def test_invalid_folder(self):
        self.grant_access()

        self.failure(
            self.get("/api/stories?folder=unknown"),
            400,
        )

    def test_invalid_pagination(self):
        self.grant_access()

        parameters = (
            "limit=0",
            "limit=-1",
            "limit=abc",
            "limit=999999",
            "offset=-1",
            "offset=abc",
            "limit=1&limit=2",
        )

        for parameter in parameters:
            with self.subTest(parameter=parameter):
                self.failure(
                    self.get(
                        "/api/stories?" + parameter
                    ),
                    400,
                )

    def test_unknown_query_field(self):
        self.grant_access()

        self.failure(
            self.get(
                "/api/stories?owner_id=123456789"
            ),
            400,
        )

    def test_delete_story(self):
        story = self.create()

        result = self.success(
            self.delete_request(
                self.story_path(story)
            )
        )

        self.assertTrue(result["deleted"])
        self.assertFalse(result["permanent"])

        active = self.success(
            self.get("/api/stories")
        )

        trash = self.success(
            self.get("/api/stories?folder=trash")
        )

        self.assertEqual(active["total"], 0)
        self.assertEqual(trash["total"], 1)

    def test_restore_story(self):
        story = self.create()
        path = self.story_path(story)

        self.success(self.delete_request(path))

        result = self.success(
            self.post(path + "/restore", {})
        )

        self.assertTrue(result["restored"])

        self.assertFalse(
            result["story"]["is_deleted"]
        )

        listing = self.success(
            self.get("/api/stories")
        )

        self.assertEqual(listing["total"], 1)

    def test_deleted_story_not_available(self):
        story = self.create()
        path = self.story_path(story)

        self.success(self.delete_request(path))

        response = self.get(path)

        self.failure(response, 404)

    def test_permanent_delete_requires_confirmation(self):
        story = self.create()
        path = self.story_path(story)

        self.success(self.delete_request(path))

        self.failure(
            self.delete_request(
                path + "/permanent",
                {"confirmed": False},
            ),
            400,
        )

        trash = self.success(
            self.get("/api/stories?folder=trash")
        )

        self.assertEqual(trash["total"], 1)

    def test_permanent_delete_rejects_string(self):
        story = self.create()
        path = self.story_path(story)

        self.success(self.delete_request(path))

        self.failure(
            self.delete_request(
                path + "/permanent",
                {"confirmed": "true"},
            ),
            400,
        )

    def test_permanent_delete_active_story_rejected(self):
        story = self.create()
        path = self.story_path(story)

        response = self.delete_request(
            path + "/permanent",
            {"confirmed": True},
        )

        self.assertIn(
            response.status_code,
            (400, 404, 409),
        )

        self.success(self.get(path))

    def test_permanent_delete(self):
        story = self.create()
        path = self.story_path(story)

        self.success(self.delete_request(path))

        result = self.success(
            self.delete_request(
                path + "/permanent",
                {"confirmed": True},
            )
        )

        self.assertTrue(result["deleted"])
        self.assertTrue(result["permanent"])

        trash = self.success(
            self.get("/api/stories?folder=trash")
        )

        self.assertEqual(trash["total"], 0)

        self.failure(
            self.post(path + "/restore", {}),
            404,
        )

    def test_foreign_story_hidden(self):
        self.grant_access()

        other = self.foreign_story()

        response = self.get(
            f"/api/stories/{other['id']}"
        )

        self.failure(response, 404)

    def test_foreign_story_not_in_listing(self):
        self.grant_access()

        self.foreign_story()

        result = self.success(
            self.get("/api/stories")
        )

        self.assertEqual(result["total"], 0)

    def test_foreign_story_cannot_rename(self):
        self.grant_access()

        other = self.foreign_story()

        response = self.patch_request(
            f"/api/stories/{other['id']}/title",
            {"title": "Взломанная история"},
        )

        self.failure(response, 404)

    def test_foreign_story_cannot_delete(self):
        self.grant_access()

        other = self.foreign_story()

        response = self.delete_request(
            f"/api/stories/{other['id']}"
        )

        self.failure(response, 404)

    def test_foreign_story_cannot_archive(self):
        self.grant_access()

        other = self.foreign_story()

        response = self.patch_request(
            f"/api/stories/{other['id']}/archive",
            {"enabled": True},
        )

        self.failure(response, 404)

    def test_foreign_story_cannot_favorite(self):
        self.grant_access()

        other = self.foreign_story()

        response = self.patch_request(
            f"/api/stories/{other['id']}/favorite",
            {"enabled": True},
        )

        self.failure(response, 404)

    def test_empty_history(self):
        story = self.create()

        result = self.success(
            self.get(
                self.story_path(story) + "/messages"
            )
        )

        self.assertEqual(result["items"], [])
        self.assertFalse(result["has_more"])

    def test_message_history(self):
        story = self.create()

        identifiers = self.insert_messages(
            story["id"],
            turns=3,
        )

        result = self.success(
            self.get(
                self.story_path(story) + "/messages"
            )
        )

        self.assertEqual(len(result["items"]), 6)

        self.assertEqual(
            [
                item["id"]
                for item in result["items"]
            ],
            [
                str(value)
                for value in identifiers
            ],
        )

        self.assertEqual(
            result["items"][0]["role"],
            "user",
        )

        self.assertEqual(
            result["items"][1]["role"],
            "assistant",
        )

        self.assertEqual(
            len(result["items"][1]["choices"]),
            4,
        )

    def test_history_pagination(self):
        story = self.create()

        self.insert_messages(
            story["id"],
            turns=4,
        )

        path = self.story_path(story) + "/messages"

        first = self.success(
            self.get(path + "?limit=3")
        )

        self.assertEqual(len(first["items"]), 3)
        self.assertTrue(first["has_more"])

        cursor = first["next_before_id"]

        self.assertIsNotNone(cursor)

        second = self.success(
            self.get(
                path + f"?limit=3&before_id={cursor}"
            )
        )

        first_ids = {
            item["id"]
            for item in first["items"]
        }

        second_ids = {
            item["id"]
            for item in second["items"]
        }

        self.assertEqual(len(second_ids), 3)

        self.assertFalse(
            first_ids.intersection(second_ids)
        )

        self.assertLess(
            max(int(value) for value in second_ids),
            min(int(value) for value in first_ids),
        )

    def test_private_message_data_hidden(self):
        story = self.create()

        self.insert_messages(story["id"])

        response = self.get(
            self.story_path(story) + "/messages"
        )

        self.success(response)

        text = response.get_data(as_text=True)

        forbidden = (
            "HIDDEN_METADATA",
            "HIDDEN_SCENE",
            "scene_data",
            "before_turn",
            "world_undo",
            "timeline_undo",
            "metadata",
        )

        for value in forbidden:
            self.assertNotIn(value, text)

    def test_foreign_history_rejected(self):
        self.grant_access()

        other = self.foreign_story()

        self.insert_messages(other["id"])

        response = self.get(
            f"/api/stories/{other['id']}/messages"
        )

        self.failure(response, 404)

    def test_history_invalid_cursor(self):
        story = self.create()

        path = self.story_path(story) + "/messages"

        for value in ("-1", "0", "abc", "1.2"):
            with self.subTest(value=value):
                self.failure(
                    self.get(
                        path + "?before_id=" + value
                    ),
                    400,
                )

    def test_add_bookmark(self):
        story = self.create()
        identifiers = self.insert_messages(story["id"])

        target = identifiers[1]
        path = self.story_path(story)

        result = self.success(
            self.patch_request(
                path + f"/messages/{target}/bookmark",
                {"enabled": True},
            )
        )

        self.assertTrue(result["is_bookmarked"])

        bookmarks = self.success(
            self.get(path + "/bookmarks")
        )

        self.assertEqual(len(bookmarks["items"]), 1)

        self.assertEqual(
            bookmarks["items"][0]["id"],
            str(target),
        )

    def test_remove_bookmark(self):
        story = self.create()

        identifiers = self.insert_messages(story["id"])
        target = identifiers[0]

        path = self.story_path(story)

        bookmark_path = (
            path + f"/messages/{target}/bookmark"
        )

        self.success(
            self.patch_request(
                bookmark_path,
                {"enabled": True},
            )
        )

        result = self.success(
            self.patch_request(
                bookmark_path,
                {"enabled": False},
            )
        )

        self.assertFalse(result["is_bookmarked"])

        bookmarks = self.success(
            self.get(path + "/bookmarks")
        )

        self.assertEqual(bookmarks["items"], [])

    def test_bookmark_pagination(self):
        story = self.create()

        identifiers = self.insert_messages(story["id"])
        path = self.story_path(story)

        for identifier in identifiers[:4]:
            self.success(
                self.patch_request(
                    path + f"/messages/{identifier}/bookmark",
                    {"enabled": True},
                )
            )

        first = self.success(
            self.get(path + "/bookmarks?limit=2")
        )

        self.assertTrue(first["has_more"])
        self.assertEqual(len(first["items"]), 2)

        cursor = first["next_before_id"]

        second = self.success(
            self.get(
                path
                + "/bookmarks?limit=2"
                + f"&before_id={cursor}"
            )
        )

        self.assertEqual(len(second["items"]), 2)
        self.assertFalse(second["has_more"])

        ids = [
            item["id"]
            for item in first["items"] + second["items"]
        ]

        self.assertEqual(len(set(ids)), 4)

    def test_invalid_bookmark_id(self):
        story = self.create()

        response = self.patch_request(
            self.story_path(story)
            + "/messages/invalid/bookmark",
            {"enabled": True},
        )

        self.failure(response, 400)

    def test_invalid_bookmark_value(self):
        story = self.create()

        identifiers = self.insert_messages(story["id"])

        response = self.patch_request(
            self.story_path(story)
            + f"/messages/{identifiers[0]}/bookmark",
            {"enabled": 1},
        )

        self.failure(response, 400)

    def test_foreign_bookmarks_rejected(self):
        self.grant_access()

        other = self.foreign_story()

        response = self.get(
            f"/api/stories/{other['id']}/bookmarks"
        )

        self.failure(response, 404)

    def test_cross_story_bookmark_rejected(self):
        first = self.create("История 1")
        second = self.create("История 2")

        identifiers = self.insert_messages(second["id"])

        response = self.patch_request(
            self.story_path(first)
            + f"/messages/{identifiers[0]}/bookmark",
            {"enabled": True},
        )

        self.failure(response, 404)

        result = self.success(
            self.get(
                self.story_path(second) + "/bookmarks"
            )
        )

        self.assertEqual(result["items"], [])

    def test_private_story_data_hidden(self):
        story = self.create()
        path = self.story_path(story)

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_stories
                SET
                    memory_summary = %s,
                    world_state = %s,
                    player_state = %s
                WHERE id = %s
                """,
                (
                    "PRIVATE_MEMORY",
                    Jsonb({"secret": "PRIVATE_WORLD"}),
                    Jsonb({"secret": "PRIVATE_PLAYER"}),
                    story["id"],
                ),
            )

        for endpoint in (path, "/api/stories"):
            with self.subTest(endpoint=endpoint):
                response = self.get(endpoint)

                self.success(response)

                text = response.get_data(as_text=True)

                forbidden = (
                    "PRIVATE_MEMORY",
                    "PRIVATE_WORLD",
                    "PRIVATE_PLAYER",
                    "owner_id",
                    "world_state",
                    "player_state",
                    "memory_summary",
                    "world_settings",
                )

                for value in forbidden:
                    self.assertNotIn(value, text)

    def test_cloud_saves_disabled(self):
        self.grant_access()

        with patch.object(
            config,
            "FEATURE_CLOUD_SAVES",
            False,
        ):
            self.failure(
                self.get("/api/stories"),
                403,
            )

            self.failure(
                self.post("/api/stories", {}),
                403,
            )

    def test_achievements_disabled(self):
        self.grant_access()

        with patch.object(
            config,
            "FEATURE_ACHIEVEMENTS",
            False,
        ):
            result = self.success(
                self.post("/api/stories", {}),
                status=201,
            )

        self.assertTrue(result["created"])

        self.assertEqual(
            result["achievements"]["new_count"],
            0,
        )

    def test_achievement_error_does_not_lose_story(self):
        self.grant_access()

        with patch.object(
            api_story_data.achievements,
            "check_achievements",
            side_effect=RuntimeError(
                "Simulated achievement error"
            ),
        ):
            result = self.success(
                self.post(
                    "/api/stories",
                    {"title": "Сохранённая история"},
                ),
                status=201,
            )

        self.assertTrue(
            result["achievements"]["pending"]
        )

        listing = self.success(
            self.get("/api/stories")
        )

        self.assertEqual(listing["total"], 1)

    def test_account_routes_still_work(self):
        self.grant_access()

        session = self.success(
            self.get("/api/session")
        )

        self.assertTrue(
            session["access"]["can_play"]
        )

        profile = self.success(
            self.get("/api/profile")
        )

        self.assertEqual(
            profile["profile"]["telegram_id"],
            str(self.user_id),
        )

    def test_cache_disabled(self):
        self.grant_access()

        response = self.get("/api/stories")

        self.success(response)

        self.assertIn(
            "no-store",
            response.headers.get("Cache-Control", ""),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
