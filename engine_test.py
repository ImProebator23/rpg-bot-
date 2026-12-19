import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def check_test_environment():
    url = urlsplit(os.environ.get("DATABASE_URL", ""))

    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RPG_TEST_MODE") != "true"
        or url.scheme != "postgresql"
        or url.hostname != "127.0.0.1"
        or url.port != 5432
        or url.username != "rpg_test"
        or url.path != "/rpg_test_db"
        or url.query
        or url.fragment
    ):
        raise RuntimeError(
            "Тестирование разрешено только на временной базе GitHub."
        )


check_test_environment()

import config
import stories
import turns
import usage

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


class EngineTests(unittest.TestCase):
    counter = 200000000

    def setUp(self):
        EngineTests.counter += 2
        self.user = EngineTests.counter
        self.other = self.user + 1

        with db() as conn:
            for user_id in (self.user, self.other):
                conn.execute(
                    """
                    INSERT INTO rpg_users
                        (telegram_id, first_name, access_granted)
                    VALUES (%s, %s, TRUE)
                    """,
                    (user_id, "Тестовый игрок"),
                )

    def create(self):
        return stories.create_story(
            self.user,
            title="Историческое приключение",
            description="Москва, июнь 1941 года.",
            genre="historical",
        )

    def test_create_story(self):
        story = self.create()
        self.assertEqual(story["owner_id"], self.user)
        self.assertEqual(story["revision"], 0)
        self.assertEqual(story["total_turns"], 0)

    def test_get_story(self):
        story = self.create()
        result = stories.get_story(self.user, story["id"])
        self.assertEqual(result["title"], story["title"])

    def test_owner_protection(self):
        story = self.create()

        with self.assertRaises(stories.StoryError):
            stories.get_story(self.other, story["id"])

    def test_invalid_title(self):
        with self.assertRaises(stories.StoryError):
            stories.create_story(self.user, title=" ")

    def test_invalid_genre(self):
        with self.assertRaises(stories.StoryError):
            stories.create_story(self.user, genre="unknown")

    def test_invalid_uuid(self):
        with self.assertRaises(stories.StoryError):
            stories.get_story(self.user, "not-a-uuid")

    def test_rename(self):
        story = self.create()

        result = stories.rename_story(
            self.user,
            story["id"],
            "Новый путь",
        )

        self.assertEqual(result["title"], "Новый путь")

    def test_search(self):
        self.create()

        result = stories.list_stories(
            self.user,
            search="приключение",
        )

        self.assertEqual(result["total"], 1)

    def test_favorites(self):
        story = self.create()
        stories.set_favorite(self.user, story["id"], True)

        result = stories.list_stories(
            self.user,
            folder="favorites",
        )

        self.assertEqual(result["total"], 1)

    def test_archive(self):
        story = self.create()
        stories.set_archived(self.user, story["id"], True)

        active = stories.list_stories(self.user)
        archived = stories.list_stories(self.user, "archive")

        self.assertEqual(active["total"], 0)
        self.assertEqual(archived["total"], 1)

    def test_delete_and_restore(self):
        story = self.create()

        stories.delete_story(self.user, story["id"])

        with self.assertRaises(stories.StoryError):
            stories.get_story(self.user, story["id"])

        trash = stories.list_stories(self.user, "trash")
        self.assertEqual(trash["total"], 1)

        restored = stories.restore_story(self.user, story["id"])
        self.assertIsNone(restored["deleted_at"])

    def test_permanent_delete_requires_confirmation(self):
        story = self.create()
        stories.delete_story(self.user, story["id"])

        with self.assertRaises(stories.StoryError):
            stories.permanently_delete_story(
                self.user,
                story["id"],
            )

    def test_permanent_delete(self):
        story = self.create()
        stories.delete_story(self.user, story["id"])

        result = stories.permanently_delete_story(
            self.user,
            story["id"],
            confirmed=True,
        )

        self.assertTrue(result)
        self.assertEqual(
            stories.list_stories(self.user, "trash")["total"],
            0,
        )

    def test_story_limit(self):
        with patch.object(
            stories,
            "get_user_limits",
            return_value={"max_stories": 1},
        ):
            self.create()

            with self.assertRaises(stories.StoryError):
                self.create()

    def test_history_and_bookmarks(self):
        story = self.create()

        with db() as conn:
            for number in range(1, 6):
                conn.execute(
                    """
                    INSERT INTO rpg_messages
                        (story_id, turn_number, role, content)
                    VALUES (%s, %s, 'user', %s)
                    """,
                    (
                        story["id"],
                        number,
                        f"Действие {number}",
                    ),
                )

        page = stories.get_history(
            self.user,
            story["id"],
            limit=2,
        )

        self.assertEqual(len(page["items"]), 2)
        self.assertTrue(page["has_more"])
        self.assertEqual(page["items"][0]["turn_number"], 4)

        next_page = stories.get_history(
            self.user,
            story["id"],
            limit=2,
            before_id=page["next_before_id"],
        )

        self.assertEqual(
            next_page["items"][0]["turn_number"], 2
        )

        message_id = page["items"][0]["id"]

        stories.set_bookmark(
            self.user,
            story["id"],
            message_id,
            True,
        )

        bookmarks = stories.list_bookmarks(
            self.user,
            story["id"],
        )

        self.assertEqual(len(bookmarks), 1)

    def test_turn_reservation(self):
        story = self.create()

        result = turns.reserve_turn(
            self.user,
            story["id"],
            uuid4(),
            "Начать приключение",
            0,
            "start",
        )

        self.assertTrue(result["created"])
        self.assertEqual(result["status"], "processing")

    def test_duplicate_request(self):
        story = self.create()
        request_id = uuid4()

        arguments = (
            self.user,
            story["id"],
            request_id,
            "Начать приключение",
            0,
            "start",
        )

        first = turns.reserve_turn(*arguments)
        second = turns.reserve_turn(*arguments)

        self.assertTrue(first["created"])
        self.assertFalse(second["created"])

    def test_request_id_conflict(self):
        story = self.create()
        request_id = uuid4()

        turns.reserve_turn(
            self.user,
            story["id"],
            request_id,
            "Первое действие",
            0,
            "start",
        )

        with self.assertRaises(turns.TurnError):
            turns.reserve_turn(
                self.user,
                story["id"],
                request_id,
                "Другое действие",
                0,
                "start",
            )

    def test_double_turn_protection(self):
        story = self.create()

        for index in range(2):
            if index == 0:
                turns.reserve_turn(
                    self.user,
                    story["id"],
                    uuid4(),
                    "Начать",
                    0,
                    "start",
                )
            else:
                with self.assertRaises(turns.TurnError):
                    turns.reserve_turn(
                        self.user,
                        story["id"],
                        uuid4(),
                        "Начать",
                        0,
                        "start",
                    )

    def test_concurrent_turns(self):
        story = self.create()

        def reserve():
            try:
                result = turns.reserve_turn(
                    self.user,
                    story["id"],
                    uuid4(),
                    "Начать историю",
                    0,
                    "start",
                )
                return result["created"]
            except turns.TurnError:
                return False

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(reserve) for _ in range(2)]
            results = [future.result() for future in futures]

        self.assertEqual(sum(results), 1)

    def test_revision_conflict(self):
        story = self.create()

        with self.assertRaises(turns.TurnError) as caught:
            turns.reserve_turn(
                self.user,
                story["id"],
                uuid4(),
                "Начать",
                5,
                "start",
            )

        self.assertEqual(
            caught.exception.code,
            "REVISION_CONFLICT",
        )

    def test_failed_turn(self):
        story = self.create()
        request_id = uuid4()

        turns.reserve_turn(
            self.user,
            story["id"],
            request_id,
            "Начать",
            0,
            "start",
        )

        result = turns.fail_turn(
            self.user,
            story["id"],
            request_id,
            "AI_TIMEOUT",
        )

        self.assertTrue(result)

        status = turns.get_turn_status(
            self.user,
            story["id"],
            request_id,
        )

        self.assertEqual(status["status"], "failed")
        self.assertEqual(status["error_code"], "AI_TIMEOUT")

        history = stories.get_history(self.user, story["id"])
        self.assertEqual(history["items"], [])

    def test_complete_turn(self):
        story = self.create()
        request_id = uuid4()

        turns.reserve_turn(
            self.user,
            story["id"],
            request_id,
            "Начать",
            0,
            "start",
        )

        with db() as conn:
            turns.require_active_turn(
                conn,
                self.user,
                story["id"],
                request_id,
            )

            conn.execute(
                """
                UPDATE rpg_stories
                SET revision = 1, total_turns = 1
                WHERE id = %s
                """,
                (story["id"],),
            )

            turns.complete_turn(
                conn,
                self.user,
                story["id"],
                request_id,
                1,
            )

        status = turns.get_turn_status(
            self.user,
            story["id"],
            request_id,
        )

        self.assertEqual(status["status"], "completed")
        self.assertEqual(status["result_revision"], 1)

    def test_expired_turn(self):
        story = self.create()
        request_id = uuid4()

        turns.reserve_turn(
            self.user,
            story["id"],
            request_id,
            "Начать",
            0,
            "start",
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

        status = turns.get_turn_status(
            self.user,
            story["id"],
            request_id,
        )

        self.assertEqual(status["status"], "failed")

    def test_busy_story_delete(self):
        story = self.create()

        turns.reserve_turn(
            self.user,
            story["id"],
            uuid4(),
            "Начать",
            0,
            "start",
        )

        with self.assertRaises(stories.StoryError):
            stories.delete_story(self.user, story["id"])

    def test_usage_reservation(self):
        usage_id = usage.reserve_generation(
            self.user,
            "test-model",
        )

        self.assertGreater(usage_id, 0)

        status = usage.get_usage_status(self.user)
        self.assertEqual(status["used_today"], 1)
        self.assertEqual(status["processing"], 1)

    def test_usage_success(self):
        usage_id = usage.reserve_generation(
            self.user,
            "test-model",
        )

        usage.finish_generation(
            usage_id,
            True,
            input_tokens=1200,
            output_tokens=500,
            duration_ms=1500,
        )

        status = usage.get_usage_status(self.user)

        self.assertEqual(status["successful"], 1)
        self.assertEqual(status["input_tokens"], 1200)
        self.assertEqual(status["output_tokens"], 500)

    def test_usage_failure(self):
        usage_id = usage.reserve_generation(
            self.user,
            "test-model",
        )

        usage.finish_generation(
            usage_id,
            False,
            error_code="AI_TIMEOUT",
        )

        status = usage.get_usage_status(self.user)

        self.assertEqual(status["failed"], 1)
        self.assertEqual(status["processing"], 0)

    def test_usage_finish_once(self):
        usage_id = usage.reserve_generation(
            self.user,
            "test-model",
        )

        first = usage.finish_generation(usage_id, True)
        second = usage.finish_generation(usage_id, False)

        self.assertTrue(first)
        self.assertFalse(second)

    def test_usage_cooldown(self):
        usage.reserve_generation(self.user, "test-model")

        with self.assertRaises(usage.UsageError) as caught:
            usage.reserve_generation(self.user, "test-model")

        self.assertEqual(
            caught.exception.code,
            "ACTION_COOLDOWN",
        )

    def test_daily_limit(self):
        limits = {
            "daily_ai_limit": 1,
            "ai_requests_per_minute": 10,
            "action_cooldown_seconds": 0,
        }

        with patch.object(
            usage,
            "get_user_limits",
            return_value=limits,
        ):
            usage.reserve_generation(self.user, "test-model")

            with self.assertRaises(usage.UsageError) as caught:
                usage.reserve_generation(self.user, "test-model")

        self.assertEqual(
            caught.exception.code,
            "USER_DAILY_LIMIT",
        )

    def test_global_limit(self):
        with patch.object(config, "GLOBAL_DAILY_AI_LIMIT", 0):
            with self.assertRaises(usage.UsageError) as caught:
                usage.reserve_generation(self.user, "test-model")

        self.assertEqual(
            caught.exception.code,
            "GLOBAL_DAILY_LIMIT",
        )

    def test_global_statistics(self):
        usage_id = usage.reserve_generation(
            self.user,
            "test-model",
        )

        usage.finish_generation(
            usage_id,
            True,
            input_tokens=100,
            output_tokens=50,
        )

        result = usage.get_global_usage_statistics()

        self.assertGreaterEqual(result["successful"], 1)
        self.assertGreaterEqual(result["input_tokens"], 100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
