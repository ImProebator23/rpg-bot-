import unittest

from unittest.mock import patch
from uuid import uuid4

import api_account_test as fixtures

import api_app
import api_game
import api_game_data
import config
import gemini
import stories

from database import db

from game_calendar_test import (
    START_ACTION,
    make_result,
    operation,
)


def setUpModule():
    fixtures.setUpModule()


def tearDownModule():
    fixtures.tearDownModule()


class GameAPITests(unittest.TestCase):
    counter = 2_100_000_000

    grant_access = fixtures.AccountAPITests.grant_access
    get = fixtures.AccountAPITests.get
    post = fixtures.AccountAPITests.post
    success = fixtures.AccountAPITests.success
    failure = fixtures.AccountAPITests.failure

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def setUp(self):
        fixtures.AccountAPITests.setUp(self)

        self.grant_access()

        self.story = stories.create_story(
            self.user_id,
            title="Испытание игрового API",
            genre="historical",
        )

        self.story_id = self.story["id"]

        self.base = (
            f"/api/stories/{self.story_id}/game"
        )

        limiter = patch(
            "usage.get_user_limits",
            return_value={
                "daily_ai_limit": 100,
                "ai_requests_per_minute": 100,
                "action_cooldown_seconds": 0,
            },
        )

        limiter.start()
        self.addCleanup(limiter.stop)

        generator = patch.object(
            gemini,
            "generate_scene",
            return_value=make_result(),
        )

        self.generator = generator.start()
        self.addCleanup(generator.stop)

    def start(
        self,
        action=START_ACTION,
        request_id=None,
    ):
        return self.success(
            self.post(
                self.base + "/start",
                {
                    "request_id": str(
                        request_id or uuid4()
                    ),
                    "action": action,
                },
            )
        )

    def state(self):
        return self.success(
            self.get(self.base)
        )

    def history(self):
        return self.success(
            self.get(
                f"/api/stories/{self.story_id}/messages"
            )
        )

    def act(
        self,
        action="Осматриваюсь вокруг.",
        revision=None,
        request_id=None,
    ):
        if revision is None:
            revision = self.state()["revision"]

        return self.success(
            self.post(
                self.base + "/action",
                {
                    "request_id": str(
                        request_id or uuid4()
                    ),
                    "action": action,
                    "expected_revision": revision,
                },
            )
        )

    def choose(self, index, revision=None):
        if revision is None:
            revision = self.state()["revision"]

        return self.success(
            self.post(
                self.base + "/choice",
                {
                    "request_id": str(uuid4()),
                    "choice": index,
                    "expected_revision": revision,
                },
            )
        )

    def regenerate(self, revision=None):
        if revision is None:
            revision = self.state()["revision"]

        return self.success(
            self.post(
                self.base + "/regenerate",
                {
                    "request_id": str(uuid4()),
                    "expected_revision": revision,
                },
            )
        )

    def count_messages(self):
        with db() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_messages
                WHERE story_id = %s
                """,
                (self.story_id,),
            ).fetchone()

        return row["total"]

    def count_usage(self):
        with db() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_ai_usage
                WHERE user_id = %s
                """,
                (self.user_id,),
            ).fetchone()

        return row["total"]

    def test_game_api_info(self):
        info = api_game.get_game_api_info()

        self.assertEqual(info["route_count"], 6)
        self.assertTrue(info["start_game"])
        self.assertTrue(info["continue_game"])
        self.assertTrue(info["four_choices"])
        self.assertTrue(info["regeneration"])
        self.assertTrue(info["owner_validation"])
        self.assertFalse(info["client_scene_allowed"])

    def test_game_data_info(self):
        info = api_game_data.get_game_data_info()

        self.assertEqual(info["choice_count"], 4)
        self.assertEqual(info["minimum_paragraphs"], 3)
        self.assertEqual(info["maximum_paragraphs"], 5)
        self.assertTrue(info["request_status"])

    def test_registered_game_routes(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        registered = {
            (method, route["path"])
            for route in routes
            for method in route["methods"]
        }

        for route in api_game.GAME_ROUTES:
            self.assertIn(route, registered)

    def test_total_api_routes(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["game_routes"], 27)
        self.assertIn("account", info["modules"])
        self.assertIn("stories", info["modules"])
        self.assertIn("game", info["modules"])

    def test_initial_state(self):
        result = self.state()

        self.assertFalse(result["started"])
        self.assertFalse(result["processing"])
        self.assertTrue(result["can_start"])
        self.assertFalse(result["can_continue"])
        self.assertFalse(result["can_regenerate"])
        self.assertEqual(result["revision"], 0)
        self.assertEqual(result["choices"], [])

    def test_start_game(self):
        result = self.start()

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["turn_number"], 1)
        self.assertEqual(result["revision"], 1)
        self.assertFalse(result["duplicate"])
        self.assertFalse(result["regenerated"])

        self.assertEqual(
            result["story_id"],
            str(self.story_id),
        )

        self.assertEqual(self.count_messages(), 2)
        self.assertEqual(self.count_usage(), 1)

    def test_start_returns_scene(self):
        result = self.start()
        scene = result["scene"]

        self.assertIn("content", scene)
        self.assertIn("paragraphs", scene)
        self.assertIn("choices", scene)
        self.assertIn("location", scene)
        self.assertIn("game_time", scene)
        self.assertIn("elapsed_minutes", scene)

        self.assertGreaterEqual(
            len(scene["paragraphs"]),
            3,
        )

        self.assertLessEqual(
            len(scene["paragraphs"]),
            5,
        )

        self.assertEqual(len(scene["choices"]), 4)

    def test_start_returns_timeline(self):
        result = self.start()

        self.assertIsNotNone(result["timeline"])

        self.assertTrue(
            result["timeline"]["calendar_enabled"]
        )

        self.assertEqual(result["game_minutes"], 15)

    def test_calendar_start_date(self):
        result = self.start()

        self.assertIn(
            "1941",
            result["scene"]["game_time"],
        )

        self.assertIn(
            "04:00",
            result["scene"]["game_time"],
        )

    def test_state_after_start(self):
        result = self.start()
        state = self.state()

        self.assertTrue(state["started"])
        self.assertTrue(state["can_continue"])
        self.assertTrue(state["can_choose"])
        self.assertTrue(state["can_custom_action"])
        self.assertTrue(state["can_regenerate"])
        self.assertFalse(state["can_start"])
        self.assertFalse(state["processing"])

        self.assertEqual(
            state["choices"],
            result["scene"]["choices"],
        )

    def test_custom_action(self):
        self.start()

        self.generator.return_value = make_result(
            elapsed=30
        )

        result = self.act(
            "Я направляюсь к железнодорожной станции."
        )

        self.assertEqual(result["turn_number"], 2)
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["game_minutes"], 45)

        self.assertEqual(self.count_messages(), 4)
        self.assertEqual(self.count_usage(), 2)

    def test_custom_action_saved(self):
        self.start()

        action = "Я внимательно изучаю карту города."

        self.act(action)

        history = self.history()

        self.assertEqual(
            history["items"][-2]["content"],
            action,
        )

        self.assertEqual(
            history["items"][-2]["role"],
            "user",
        )

    def test_choice_uses_server_text(self):
        first = self.start()

        expected = first["scene"]["choices"][0]

        result = self.choose(1)

        self.assertEqual(result["turn_number"], 2)

        history = self.history()

        self.assertEqual(
            history["items"][-2]["content"],
            expected,
        )

    def test_all_four_choices(self):
        self.start()

        for index in (1, 2, 3, 4):
            with self.subTest(index=index):
                state = self.state()

                expected = state["choices"][index - 1]

                self.choose(index)

                history = self.history()

                self.assertEqual(
                    history["items"][-2]["content"],
                    expected,
                )

        self.assertEqual(
            self.state()["turn_number"],
            5,
        )

    def test_invalid_choices(self):
        self.start()

        for choice in (0, 5, -1, True, "1", None):
            with self.subTest(choice=choice):
                response = self.post(
                    self.base + "/choice",
                    {
                        "request_id": str(uuid4()),
                        "choice": choice,
                        "expected_revision": 1,
                    },
                )

                self.failure(response, 400)

        self.assertEqual(self.count_messages(), 2)

    def test_cannot_override_choice_text(self):
        self.start()

        response = self.post(
            self.base + "/choice",
            {
                "request_id": str(uuid4()),
                "choice": 1,
                "action": "Подменённый вариант",
                "expected_revision": 1,
            },
        )

        self.failure(response, 400)

        self.assertEqual(self.count_messages(), 2)

    def test_choice_before_start(self):
        response = self.post(
            self.base + "/choice",
            {
                "request_id": str(uuid4()),
                "choice": 1,
                "expected_revision": 0,
            },
        )

        self.failure(response, 409)

        self.assertEqual(self.count_usage(), 0)

    def test_choice_stale_revision(self):
        self.start()
        self.act()

        response = self.post(
            self.base + "/choice",
            {
                "request_id": str(uuid4()),
                "choice": 2,
                "expected_revision": 1,
            },
        )

        self.failure(response, 409)

        self.assertEqual(self.count_messages(), 4)

    def test_regeneration(self):
        self.start()

        self.generator.return_value = make_result(
            elapsed=5
        )

        result = self.regenerate()

        self.assertTrue(result["regenerated"])
        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["turn_number"], 1)
        self.assertEqual(result["game_minutes"], 5)

        self.assertEqual(self.count_messages(), 2)
        self.assertEqual(self.count_usage(), 2)

    def test_regeneration_preserves_message_id(self):
        first = self.start()

        regenerated = self.regenerate()

        self.assertEqual(
            first["message_id"],
            regenerated["message_id"],
        )

        self.assertIsNone(
            regenerated["user_message_id"]
        )

    def test_regeneration_preserves_user_action(self):
        self.start()
        self.act("Захожу в ближайший дом.")

        previous = self.history()

        self.regenerate()

        current = self.history()

        self.assertEqual(
            previous["items"][-2],
            current["items"][-2],
        )

    def test_repeated_regeneration(self):
        self.start()

        for elapsed in (5, 10, 20):
            self.generator.return_value = make_result(
                elapsed=elapsed
            )

            result = self.regenerate()

            self.assertEqual(
                result["game_minutes"],
                elapsed,
            )

            self.assertEqual(
                result["turn_number"],
                1,
            )

        self.assertEqual(self.count_messages(), 2)
        self.assertEqual(self.state()["revision"], 4)

    def test_failed_regeneration_preserves_scene(self):
        self.start()

        before = self.history()
        state_before = self.state()

        self.generator.side_effect = gemini.AIError(
            "AI_TEMPORARILY_UNAVAILABLE",
            "Сервис временно недоступен.",
            status=503,
        )

        response = self.post(
            self.base + "/regenerate",
            {
                "request_id": str(uuid4()),
                "expected_revision": 1,
            },
        )

        self.failure(response, 503)

        after = self.history()
        state_after = self.state()

        self.assertEqual(
            before["items"],
            after["items"],
        )

        self.assertEqual(
            state_before["revision"],
            state_after["revision"],
        )

        self.assertEqual(
            state_before["game_minutes"],
            state_after["game_minutes"],
        )

    def test_duplicate_start(self):
        request_id = uuid4()

        first = self.start(
            request_id=request_id
        )

        second = self.start(
            request_id=request_id
        )

        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])
        self.assertTrue(second["reload_required"])

        self.assertEqual(
            second["status"],
            "completed",
        )

        self.assertEqual(self.generator.call_count, 1)
        self.assertEqual(self.count_messages(), 2)
        self.assertEqual(self.count_usage(), 1)

    def test_duplicate_custom_action(self):
        self.start()

        request_id = uuid4()
        action = "Осматриваю помещение."

        first = self.act(
            action,
            revision=1,
            request_id=request_id,
        )

        second = self.act(
            action,
            revision=1,
            request_id=request_id,
        )

        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])

        self.assertEqual(self.count_messages(), 4)
        self.assertEqual(self.count_usage(), 2)

    def test_same_request_different_action(self):
        self.start()

        request_id = uuid4()

        self.act(
            "Первое действие.",
            revision=1,
            request_id=request_id,
        )

        response = self.post(
            self.base + "/action",
            {
                "request_id": str(request_id),
                "action": "Совершенно другое действие.",
                "expected_revision": 1,
            },
        )

        self.failure(response, 409)

        self.assertEqual(self.count_messages(), 4)

    def test_stale_revision(self):
        self.start()
        self.act()

        response = self.post(
            self.base + "/action",
            {
                "request_id": str(uuid4()),
                "action": "Продолжаю движение.",
                "expected_revision": 1,
            },
        )

        self.failure(response, 409)

        self.assertEqual(self.count_messages(), 4)
        self.assertEqual(self.count_usage(), 2)

    def test_request_status_completed(self):
        request_id = uuid4()

        self.start(request_id=request_id)

        result = self.success(
            self.get(
                self.base
                + f"/requests/{request_id}"
            )
        )

        self.assertTrue(result["completed"])
        self.assertFalse(result["processing"])
        self.assertTrue(result["reload_required"])

        self.assertEqual(result["result_revision"], 1)
        self.assertEqual(result["current_revision"], 1)

    def test_request_status_missing(self):
        response = self.get(
            self.base + f"/requests/{uuid4()}"
        )

        self.failure(response, 404)

    def test_request_status_failed(self):
        request_id = uuid4()

        self.generator.side_effect = gemini.AIError(
            "AI_TEMPORARILY_UNAVAILABLE",
            "Попробуйте позднее.",
            status=503,
        )

        response = self.post(
            self.base + "/start",
            {
                "request_id": str(request_id),
                "action": START_ACTION,
            },
        )

        self.failure(response, 503)

        result = self.success(
            self.get(
                self.base
                + f"/requests/{request_id}"
            )
        )

        self.assertTrue(result["failed"])
        self.assertFalse(result["completed"])
        self.assertEqual(self.count_messages(), 0)

    def test_request_processing(self):
        import turns

        request_id = uuid4()

        turns.reserve_turn(
            self.user_id,
            self.story_id,
            request_id,
            START_ACTION,
            0,
            mode="start",
        )

        state = self.state()

        self.assertTrue(state["processing"])
        self.assertFalse(state["can_start"])

        self.assertEqual(
            state["active_request"]["request_id"],
            str(request_id),
        )

        status = self.success(
            self.get(
                self.base
                + f"/requests/{request_id}"
            )
        )

        self.assertTrue(status["processing"])

    def test_expired_request(self):
        import turns

        request_id = uuid4()

        turns.reserve_turn(
            self.user_id,
            self.story_id,
            request_id,
            START_ACTION,
            0,
            mode="start",
        )

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_turn_requests
                SET lease_until = NOW() - INTERVAL '1 minute'
                WHERE id = %s
                """,
                (request_id,),
            )

        result = self.success(
            self.get(
                self.base
                + f"/requests/{request_id}"
            )
        )

        self.assertTrue(result["failed"])
        self.assertEqual(
            result["error_code"],
            "TURN_EXPIRED",
        )

        self.assertFalse(
            self.state()["processing"]
        )

    def test_busy_story_rejected(self):
        import turns

        turns.reserve_turn(
            self.user_id,
            self.story_id,
            uuid4(),
            START_ACTION,
            0,
            mode="start",
        )

        response = self.post(
            self.base + "/start",
            {
                "request_id": str(uuid4()),
                "action": START_ACTION,
            },
        )

        self.failure(response, 409)

        self.assertEqual(self.generator.call_count, 0)

    def test_missing_request_id(self):
        response = self.post(
            self.base + "/start",
            {"action": START_ACTION},
        )

        self.failure(response, 400)

    def test_invalid_request_id(self):
        response = self.post(
            self.base + "/start",
            {
                "request_id": "invalid",
                "action": START_ACTION,
            },
        )

        self.failure(response, 400)

    def test_empty_action(self):
        for action in ("", "  ", None, 123, []):
            with self.subTest(action=action):
                response = self.post(
                    self.base + "/start",
                    {
                        "request_id": str(uuid4()),
                        "action": action,
                    },
                )

                self.failure(response, 400)

        self.assertEqual(self.generator.call_count, 0)

    def test_too_long_action(self):
        response = self.post(
            self.base + "/start",
            {
                "request_id": str(uuid4()),
                "action": "Я" * (
                    config.MAX_ACTION_LENGTH + 1
                ),
            },
        )

        self.failure(response, 400)

        self.assertEqual(self.generator.call_count, 0)

    def test_invalid_revision(self):
        self.start()

        for revision in (-1, True, "1", 1.5, None):
            with self.subTest(revision=revision):
                response = self.post(
                    self.base + "/action",
                    {
                        "request_id": str(uuid4()),
                        "action": "Осматриваюсь.",
                        "expected_revision": revision,
                    },
                )

                self.failure(response, 400)

        self.assertEqual(self.count_messages(), 2)

    def test_forbidden_client_fields(self):
        fields = (
            "user_id",
            "owner_id",
            "telegram_id",
            "scene",
            "choices",
            "world_changes",
            "world_state",
            "memory_summary",
            "model",
            "api_key",
            "system_prompt",
            "is_admin",
            "game_minutes",
            "total_turns",
        )

        for field in fields:
            with self.subTest(field=field):
                response = self.post(
                    self.base + "/start",
                    {
                        "request_id": str(uuid4()),
                        "action": START_ACTION,
                        field: "forbidden",
                    },
                )

                self.failure(response, 400)

        self.assertEqual(self.generator.call_count, 0)

    def test_private_scene_data_hidden(self):
        self.generator.return_value = make_result(
            changes=[
                operation("add_npc", "Алиса", 1),
                operation("add_item", "Вода", 5),
            ]
        )

        result = self.start()

        scene = result["scene"]

        forbidden = (
            "important_facts",
            "scene_summary",
            "world_changes",
            "world_undo",
            "timeline_undo",
            "metadata",
            "before_turn",
            "snapshot",
        )

        for field in forbidden:
            self.assertNotIn(field, scene)

        timeline = result["timeline"]

        self.assertNotIn("undo", timeline)

    def test_world_changes_saved(self):
        self.generator.return_value = make_result(
            changes=[
                operation("add_npc", "Алиса", 1),
                operation("add_item", "Вода", 5),
                operation(
                    "add_quest",
                    "Найти письмо",
                    120,
                ),
            ],
        )

        self.start()

        with db() as conn:
            character = conn.execute(
                """
                SELECT name
                FROM rpg_characters
                WHERE story_id = %s
                  AND name = %s
                """,
                (self.story_id, "Алиса"),
            ).fetchone()

            item = conn.execute(
                """
                SELECT quantity
                FROM rpg_inventory
                WHERE story_id = %s
                  AND name = %s
                """,
                (self.story_id, "Вода"),
            ).fetchone()

            quest = conn.execute(
                """
                SELECT status
                FROM rpg_quests
                WHERE story_id = %s
                  AND title = %s
                """,
                (self.story_id, "Найти письмо"),
            ).fetchone()

        self.assertEqual(character["name"], "Алиса")
        self.assertEqual(item["quantity"], 5)
        self.assertEqual(quest["status"], "active")

    def test_first_turn_achievements(self):
        result = self.start()

        awards = result["achievements"]

        self.assertFalse(awards["pending"])
        self.assertGreater(awards["new_count"], 0)

        self.assertEqual(
            awards["new_count"],
            len(awards["newly_unlocked"]),
        )

    def test_ai_error_does_not_save_message(self):
        self.generator.side_effect = gemini.AIError(
            "AI_TEMPORARILY_UNAVAILABLE",
            "Тестовая ошибка.",
            status=503,
        )

        response = self.post(
            self.base + "/start",
            {
                "request_id": str(uuid4()),
                "action": START_ACTION,
            },
        )

        self.failure(response, 503)

        self.assertEqual(self.count_messages(), 0)
        self.assertEqual(self.state()["revision"], 0)
        self.assertEqual(self.state()["turn_number"], 0)

    def test_ai_error_details_hidden(self):
        secret = "PROVIDER_PRIVATE_ERROR_12345"

        self.generator.side_effect = gemini.AIError(
            "AI_TEMPORARILY_UNAVAILABLE",
            secret,
            status=503,
        )

        response = self.post(
            self.base + "/start",
            {
                "request_id": str(uuid4()),
                "action": START_ACTION,
            },
        )

        self.failure(response, 503)

        self.assertNotIn(
            secret,
            response.get_data(as_text=True),
        )

    def test_custom_actions_disabled(self):
        self.start()

        with patch.object(
            config,
            "FEATURE_CUSTOM_ACTIONS",
            False,
        ):
            response = self.post(
                self.base + "/action",
                {
                    "request_id": str(uuid4()),
                    "action": "Продолжаю путь.",
                    "expected_revision": 1,
                },
            )

            self.failure(response, 403)

            self.assertFalse(
                self.state()["can_custom_action"]
            )

    def test_regeneration_disabled(self):
        self.start()

        with patch.object(
            config,
            "FEATURE_REGENERATION",
            False,
        ):
            response = self.post(
                self.base + "/regenerate",
                {
                    "request_id": str(uuid4()),
                    "expected_revision": 1,
                },
            )

            self.failure(response, 403)

            self.assertFalse(
                self.state()["can_regenerate"]
            )

    def test_cloud_saves_disabled(self):
        with patch.object(
            config,
            "FEATURE_CLOUD_SAVES",
            False,
        ):
            self.failure(
                self.get(self.base),
                403,
            )

    def test_unauthorized_request(self):
        response = self.client.post(
            self.base + "/start",
            json={
                "request_id": str(uuid4()),
                "action": START_ACTION,
            },
        )

        self.failure(response, 401)

        self.assertEqual(self.generator.call_count, 0)

    def test_foreign_game_state(self):
        other_id = self.user_id + 10_000_000

        self.grant_access(other_id)

        other_story = stories.create_story(
            other_id,
            title="Чужая игра",
        )

        path = (
            f"/api/stories/{other_story['id']}/game"
        )

        self.failure(self.get(path), 404)

    def test_foreign_start_rejected(self):
        other_id = self.user_id + 10_000_000

        self.grant_access(other_id)

        other_story = stories.create_story(
            other_id,
            title="Чужая игра",
        )

        path = (
            f"/api/stories/{other_story['id']}/game/start"
        )

        response = self.post(
            path,
            {
                "request_id": str(uuid4()),
                "action": START_ACTION,
            },
        )

        self.failure(response, 404)

        self.assertEqual(self.generator.call_count, 0)

    def test_request_cannot_cross_stories(self):
        request_id = uuid4()

        self.start(request_id=request_id)

        second = stories.create_story(
            self.user_id,
            title="Второй мир",
        )

        path = (
            f"/api/stories/{second['id']}"
            f"/game/requests/{request_id}"
        )

        self.failure(self.get(path), 404)

    def test_archived_story_cannot_play(self):
        self.start()

        stories.set_archived(
            self.user_id,
            self.story_id,
            True,
        )

        state = self.state()

        self.assertTrue(state["archived"])
        self.assertFalse(state["can_continue"])
        self.assertFalse(state["can_choose"])
        self.assertFalse(state["can_regenerate"])

        response = self.post(
            self.base + "/action",
            {
                "request_id": str(uuid4()),
                "action": "Продолжаю.",
                "expected_revision": state["revision"],
            },
        )

        self.failure(response)

        self.assertLess(response.status_code, 500)

    def test_deleted_story_cannot_play(self):
        stories.delete_story(
            self.user_id,
            self.story_id,
        )

        self.failure(
            self.get(self.base),
            404,
        )

    def test_request_status_private_data_hidden(self):
        request_id = uuid4()

        self.start(request_id=request_id)

        response = self.get(
            self.base + f"/requests/{request_id}"
        )

        self.success(response)

        text = response.get_data(as_text=True)

        for field in (
            "request_hash",
            "lease_until",
            "telegram_id",
            "owner_id",
            "BOT_TOKEN",
            "GEMINI_API_KEY",
        ):
            self.assertNotIn(field, text)

    def test_cache_disabled(self):
        response = self.get(self.base)

        self.success(response)

        self.assertIn(
            "no-store",
            response.headers.get("Cache-Control", ""),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
