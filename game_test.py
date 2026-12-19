import os
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def check_environment():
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
            "Тесты разрешены только на временной базе GitHub."
        )


check_environment()

import config
import game
import gemini
import memory
import snapshots
import stories
import turns
import usage

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)
from scene import parse_scene
from scene_test import sample_scene


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


def fake_generation(number=1, elapsed=15):
    data = sample_scene()

    data["paragraphs"][0] = (
        f"Сцена номер {number}. Над московскими улицами "
        "медленно поднималось утреннее солнце."
    )

    data["location"] = f"Москва, район {number}"
    data["elapsed_minutes"] = elapsed

    data["important_facts"] = [
        f"Важное событие номер {number}."
    ]

    data["scene_summary"] = (
        f"Произошло важное сюжетное событие номер {number}."
    )

    return gemini.GenerationResult(
        scene=parse_scene(data),
        provider="google",
        model="test-model",
        input_tokens=1200,
        output_tokens=500,
        duration_ms=1500,
        attempts=1,
    )


class GameTests(unittest.TestCase):
    counter = 300000000

    def setUp(self):
        GameTests.counter += 2

        self.user = GameTests.counter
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

        limits = {
            "daily_ai_limit": 100,
            "ai_requests_per_minute": 100,
            "action_cooldown_seconds": 0,
        }

        limiter = patch.object(
            usage,
            "get_user_limits",
            return_value=limits,
        )

        limiter.start()
        self.addCleanup(limiter.stop)

        generator = patch.object(
            gemini,
            "generate_scene",
            return_value=fake_generation(),
        )

        self.generator = generator.start()
        self.addCleanup(generator.stop)

        self.story = stories.create_story(
            self.user,
            title="Москва, 1941 год",
            genre="historical",
        )

        self.story_id = self.story["id"]

    def start(self, request_id=None):
        return game.start_game(
            self.user,
            self.story_id,
            request_id or uuid4(),
            "Начинай 1941 год 22 июня",
        )

    def continue_story(self):
        self.generator.return_value = fake_generation(2, 30)

        return game.continue_game(
            self.user,
            self.story_id,
            uuid4(),
            "Подойти к незнакомцу.",
            1,
        )

    def test_start_game(self):
        result = self.start()

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["revision"], 1)
        self.assertEqual(result["turn_number"], 1)
        self.assertEqual(len(result["scene"]["choices"]), 4)

    def test_saved_messages(self):
        self.start()

        history = stories.get_history(
            self.user,
            self.story_id,
        )

        self.assertEqual(len(history["items"]), 2)
        self.assertEqual(history["items"][0]["role"], "user")
        self.assertEqual(
            history["items"][1]["role"],
            "assistant",
        )

    def test_continue_game(self):
        self.start()
        result = self.continue_story()

        self.assertEqual(result["revision"], 2)
        self.assertEqual(result["turn_number"], 2)
        self.assertEqual(result["game_minutes"], 45)

        history = stories.get_history(
            self.user,
            self.story_id,
        )

        self.assertEqual(len(history["items"]), 4)

    def test_game_location(self):
        self.start()
        self.continue_story()

        story = stories.get_story(self.user, self.story_id)

        self.assertEqual(
            story["current_location"],
            "Москва, район 2",
        )

    def test_world_event(self):
        self.start()

        story = stories.get_story(self.user, self.story_id)

        self.assertEqual(
            story["world_state"]["next_event"],
            "Прибытие поезда",
        )

        self.assertEqual(
            story["world_state"]["minutes_to_event"],
            45,
        )

    def test_memory_saved(self):
        self.start()

        facts = memory.list_story_memories(
            self.user,
            self.story_id,
        )

        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["source_turn"], 1)

    def test_memory_summary(self):
        self.start()
        self.continue_story()

        story = stories.get_story(self.user, self.story_id)

        self.assertIn("Ход 1", story["memory_summary"])
        self.assertIn("Ход 2", story["memory_summary"])

    def test_next_generation_receives_context(self):
        self.start()
        self.continue_story()

        context = self.generator.call_args.kwargs["context"]

        self.assertEqual(len(context["messages"]), 2)
        self.assertEqual(len(context["facts"]), 1)

    def test_duplicate_request(self):
        request_id = uuid4()

        self.start(request_id)
        result = self.start(request_id)

        self.assertTrue(result["duplicate"])
        self.assertEqual(result["status"], "completed")
        self.assertEqual(self.generator.call_count, 1)

    def test_wrong_owner(self):
        with self.assertRaises(stories.StoryError):
            game.start_game(
                self.other,
                self.story_id,
                uuid4(),
                "Начать чужую историю",
            )

        self.generator.assert_not_called()

    def test_wrong_revision(self):
        self.start()

        with self.assertRaises(turns.TurnError):
            game.continue_game(
                self.user,
                self.story_id,
                uuid4(),
                "Продолжить",
                99,
            )

        self.assertEqual(self.generator.call_count, 1)

    def test_empty_action(self):
        with self.assertRaises(stories.StoryError):
            game.start_game(
                self.user,
                self.story_id,
                uuid4(),
                "  ",
            )

        self.generator.assert_not_called()

    def test_long_action(self):
        with self.assertRaises(stories.StoryError):
            game.start_game(
                self.user,
                self.story_id,
                uuid4(),
                "Я" * (config.MAX_ACTION_LENGTH + 1),
            )

        self.generator.assert_not_called()

    def test_failed_generation(self):
        self.generator.side_effect = gemini.AIError(
            "AI_TIMEOUT",
            "Сервис не ответил.",
            504,
        )

        with self.assertRaises(gemini.AIError):
            self.start()

        history = stories.get_history(
            self.user,
            self.story_id,
        )

        story = stories.get_story(
            self.user,
            self.story_id,
        )

        self.assertEqual(history["items"], [])
        self.assertEqual(story["revision"], 0)
        self.assertEqual(story["total_turns"], 0)

    def test_failed_request_status(self):
        request_id = uuid4()

        self.generator.side_effect = gemini.AIError(
            "AI_TIMEOUT",
            "Ошибка генерации.",
            504,
        )

        with self.assertRaises(gemini.AIError):
            self.start(request_id)

        result = turns.get_turn_status(
            self.user,
            self.story_id,
            request_id,
        )

        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_code"], "AI_TIMEOUT")

    def test_regeneration(self):
        original = self.start()

        self.generator.return_value = fake_generation(3, 20)

        regenerated = game.regenerate_game(
            self.user,
            self.story_id,
            uuid4(),
            1,
        )

        self.assertTrue(regenerated["regenerated"])
        self.assertEqual(regenerated["revision"], 2)
        self.assertEqual(regenerated["turn_number"], 1)
        self.assertEqual(regenerated["game_minutes"], 20)

        self.assertEqual(
            original["message_id"],
            regenerated["message_id"],
        )

        history = stories.get_history(
            self.user,
            self.story_id,
        )

        self.assertEqual(len(history["items"]), 2)

        self.assertIn(
            "Сцена номер 3",
            history["items"][1]["content"],
        )

    def test_regeneration_memory(self):
        self.start()

        self.generator.return_value = fake_generation(4)

        game.regenerate_game(
            self.user,
            self.story_id,
            uuid4(),
            1,
        )

        facts = memory.list_story_memories(
            self.user,
            self.story_id,
        )

        self.assertEqual(len(facts), 1)
        self.assertIn("номер 4", facts[0]["content"])

        story = stories.get_story(self.user, self.story_id)

        self.assertNotIn(
            "событие номер 1",
            story["memory_summary"],
        )

    def test_failed_regeneration_preserves_old_scene(self):
        self.start()

        before = stories.get_history(
            self.user,
            self.story_id,
        )

        self.generator.side_effect = gemini.AIError(
            "AI_TIMEOUT",
            "Ошибка генерации.",
            504,
        )

        with self.assertRaises(gemini.AIError):
            game.regenerate_game(
                self.user,
                self.story_id,
                uuid4(),
                1,
            )

        after = stories.get_history(
            self.user,
            self.story_id,
        )

        self.assertEqual(before, after)

    def test_repeated_regeneration(self):
        self.start()

        for revision in range(1, 4):
            self.generator.return_value = fake_generation(
                revision + 1,
                elapsed=10,
            )

            result = game.regenerate_game(
                self.user,
                self.story_id,
                uuid4(),
                revision,
            )

            self.assertEqual(result["turn_number"], 1)
            self.assertEqual(result["game_minutes"], 10)

        story = stories.get_story(self.user, self.story_id)

        self.assertEqual(story["revision"], 4)
        self.assertEqual(story["total_turns"], 1)

    def test_regeneration_uses_previous_context(self):
        self.start()
        self.continue_story()

        self.generator.return_value = fake_generation(3)

        game.regenerate_game(
            self.user,
            self.story_id,
            uuid4(),
            2,
        )

        arguments = self.generator.call_args.kwargs

        self.assertEqual(arguments["mode"], "regenerate")
        self.assertEqual(len(arguments["context"]["messages"]), 2)

        self.assertIn(
            "Сцена номер 2",
            arguments["previous_scene"],
        )

    def test_automatic_snapshot(self):
        self.start()

        story = stories.get_story(self.user, self.story_id)

        with db() as conn:
            snapshot = snapshots.load_last_snapshot(
                conn,
                story,
            )

        self.assertEqual(snapshot["total_turns"], 0)
        self.assertEqual(snapshot["game_minutes"], 0)

    def test_only_last_snapshot_kept(self):
        self.start()
        self.continue_story()

        with db() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_messages
                WHERE story_id = %s
                  AND metadata ? 'before_turn'
                """,
                (self.story_id,),
            ).fetchone()

        self.assertEqual(row["total"], 1)

    def test_bookmark_preserved(self):
        first = self.start()

        stories.set_bookmark(
            self.user,
            self.story_id,
            first["message_id"],
            True,
        )

        self.generator.return_value = fake_generation(5)

        game.regenerate_game(
            self.user,
            self.story_id,
            uuid4(),
            1,
        )

        bookmarks = stories.list_bookmarks(
            self.user,
            self.story_id,
        )

        self.assertEqual(len(bookmarks), 1)

    def test_usage_recorded(self):
        self.start()

        status = usage.get_usage_status(self.user)

        self.assertEqual(status["used_today"], 1)
        self.assertEqual(status["successful"], 1)
        self.assertEqual(status["input_tokens"], 1200)
        self.assertEqual(status["output_tokens"], 500)

    def test_usage_limit_prevents_generation(self):
        with patch.object(
            config,
            "GLOBAL_DAILY_AI_LIMIT",
            0,
        ):
            with self.assertRaises(usage.UsageError):
                self.start()

        self.generator.assert_not_called()

    def test_transaction_rollback(self):
        self.start()

        before = stories.get_history(
            self.user,
            self.story_id,
        )

        with patch.object(
            memory,
            "save_scene_memories",
            side_effect=RuntimeError("Simulated storage error"),
        ):
            with self.assertRaises(game.GameError):
                self.continue_story()

        after = stories.get_history(
            self.user,
            self.story_id,
        )

        self.assertEqual(before, after)

        story = stories.get_story(self.user, self.story_id)
        self.assertEqual(story["revision"], 1)

    def test_regeneration_transaction_rollback(self):
        self.start()

        before = stories.get_history(
            self.user,
            self.story_id,
        )

        self.generator.return_value = fake_generation(8)

        with patch.object(
            memory,
            "save_scene_memories",
            side_effect=RuntimeError("Simulated storage error"),
        ):
            with self.assertRaises(game.GameError):
                game.regenerate_game(
                    self.user,
                    self.story_id,
                    uuid4(),
                    1,
                )

        after = stories.get_history(
            self.user,
            self.story_id,
        )

        self.assertEqual(before, after)

    def test_archived_story(self):
        stories.set_archived(
            self.user,
            self.story_id,
            True,
        )

        with self.assertRaises(turns.TurnError):
            self.start()

        self.generator.assert_not_called()

    def test_deleted_story(self):
        stories.delete_story(self.user, self.story_id)

        with self.assertRaises(stories.StoryError):
            self.start()

        self.generator.assert_not_called()

    def test_player_statistics(self):
        self.start()
        self.continue_story()

        self.generator.return_value = fake_generation(3)

        game.regenerate_game(
            self.user,
            self.story_id,
            uuid4(),
            2,
        )

        with db() as conn:
            row = conn.execute(
                """
                SELECT total_turns
                FROM rpg_users
                WHERE telegram_id = %s
                """,
                (self.user,),
            ).fetchone()

        self.assertEqual(row["total_turns"], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
