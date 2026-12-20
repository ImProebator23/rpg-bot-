import json
import os
import unittest

from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def check_test_environment():
    parsed = urlsplit(os.environ.get("DATABASE_URL", ""))

    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RPG_TEST_MODE") != "true"
        or parsed.scheme != "postgresql"
        or parsed.hostname != "127.0.0.1"
        or parsed.port != 5432
        or parsed.username != "rpg_test"
        or parsed.password != "local_test_password"
        or parsed.path != "/rpg_test_db"
        or parsed.query
        or parsed.fragment
    ):
        raise RuntimeError("Isolated PostgreSQL required.")


check_test_environment()

import auth
import game
import game_timeline
import gemini
import stories
import usage
import world_scene

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)
from scene_test import sample_scene


START_ACTION = "Начинай 1941 год, 22 июня, 03:45."


def setUpModule():
    open_database()
    initialize_database()


def tearDownModule():
    close_database()


def operation(kind, name, amount):
    return {
        "type": kind,
        "name": name,
        "amount": amount,
        "description": (
            "Изменение произошло в результате текущей сцены."
        ),
    }


def event(delay=60):
    return operation(
        "schedule_event",
        "Отправление поезда",
        delay,
    )


def quest(delay=60):
    return operation(
        "add_quest",
        "Успеть на поезд",
        delay,
    )


def make_result(elapsed=15, changes=None, game_time=None):
    data = sample_scene()

    data["elapsed_minutes"] = elapsed
    data["world_changes"] = changes or []

    if game_time is not None:
        data["game_time"] = game_time

    scene = world_scene.parse_world_scene(data)

    return gemini.GenerationResult(
        scene=scene,
        provider="google",
        model="test-model",
        input_tokens=1200,
        output_tokens=600,
        duration_ms=1500,
        attempts=1,
    )


class GameCalendarTests(unittest.TestCase):

    counter = 1_200_000_000

    def setUp(self):
        type(self).counter += 1

        self.user_id = type(self).counter

        auth.register_user({
            "id": self.user_id,
            "first_name": "Игрок",
            "username": f"calendar_{self.user_id}",
            "language_code": "ru",
        })

        with db() as conn:
            conn.execute(
                "UPDATE rpg_users "
                "SET access_granted = TRUE, "
                "is_blocked = FALSE, "
                "blocked_until = NULL "
                "WHERE telegram_id = %s",
                (self.user_id,),
            )

        self.story = stories.create_story(
            self.user_id,
            title="Проверка полного календарного цикла",
            genre="historical",
        )

        self.story_id = self.story["id"]
        self.last_context = None

        limits = patch.object(
            usage,
            "get_user_limits",
            return_value={
                "daily_ai_limit": 100,
                "ai_requests_per_minute": 100,
                "action_cooldown_seconds": 0,
            },
        )

        limits.start()
        self.addCleanup(limits.stop)

    def get_story(self):
        return stories.get_story(
            self.user_id,
            self.story_id,
        )

    def get_events(self):
        with db() as conn:
            return conn.execute(
                "SELECT * FROM rpg_events "
                "WHERE story_id = %s "
                "ORDER BY scheduled_game_minutes, id",
                (self.story_id,),
            ).fetchall()

    def get_quests(self):
        with db() as conn:
            return conn.execute(
                "SELECT * FROM rpg_quests "
                "WHERE story_id = %s "
                "ORDER BY created_at, id",
                (self.story_id,),
            ).fetchall()

    def get_assistant_messages(self):
        with db() as conn:
            return conn.execute(
                "SELECT * FROM rpg_messages "
                "WHERE story_id = %s "
                "AND role = 'assistant' "
                "ORDER BY turn_number",
                (self.story_id,),
            ).fetchall()

    def start(
        self,
        elapsed=15,
        changes=None,
        action=START_ACTION,
        game_time=None,
        request_id=None,
    ):
        result = make_result(
            elapsed,
            changes,
            game_time,
        )

        with patch.object(
            gemini,
            "generate_scene",
            return_value=result,
        ) as generated:
            response = game.start_game(
                self.user_id,
                self.story_id,
                request_id or uuid4(),
                action,
            )

            if generated.called:
                self.last_context = (
                    generated.call_args.kwargs["context"]
                )

            return response

    def continue_turn(self, elapsed=15, changes=None):
        result = make_result(elapsed, changes)

        revision = self.get_story()["revision"]

        with patch.object(
            gemini,
            "generate_scene",
            return_value=result,
        ) as generated:
            response = game.continue_game(
                self.user_id,
                self.story_id,
                uuid4(),
                "Продолжаю свой путь.",
                revision,
            )

            self.last_context = (
                generated.call_args.kwargs["context"]
            )

            return response

    def regenerate(self, elapsed=15, changes=None):
        result = make_result(elapsed, changes)

        revision = self.get_story()["revision"]

        with patch.object(
            gemini,
            "generate_scene",
            return_value=result,
        ) as generated:
            response = game.regenerate_game(
                self.user_id,
                self.story_id,
                uuid4(),
                revision,
            )

            self.last_context = (
                generated.call_args.kwargs["context"]
            )

            return response

    def test_01_engine_version(self):
        info = game.get_game_engine_info()

        self.assertEqual(info["version"], 2)
        self.assertTrue(info["timeline_integration"])
        self.assertEqual(info["world_operations"], 20)

    def test_02_start_calendar(self):
        result = self.start()

        self.assertEqual(result["status"], "completed")
        self.assertIn("timeline", result)

        self.assertTrue(
            result["timeline"]["calendar_enabled"]
        )

        self.assertEqual(
            result["timeline"]["calendar"]["current"]["iso"],
            "1941-06-22T04:00",
        )

    def test_03_calendar_saved_to_database(self):
        self.start()

        story = self.get_story()

        self.assertEqual(
            story["world_settings"]["calendar_start"],
            "1941-06-22T03:45",
        )

        self.assertEqual(story["game_minutes"], 15)
        self.assertIn("04:00", story["game_time"])

    def test_04_wrong_ai_date_overridden(self):
        result = self.start(
            elapsed=30,
            game_time="31 декабря 2099 года, 23:59",
        )

        self.assertIn(
            "04:15",
            result["scene"]["game_time"],
        )

        self.assertNotIn(
            "2099",
            result["scene"]["game_time"],
        )

    def test_05_calendar_in_ai_context(self):
        self.start()

        context = self.last_context

        self.assertIn("timeline", context)

        self.assertEqual(
            context["timeline"]["current"]["iso"],
            "1941-06-22T03:45",
        )

    def test_06_second_turn(self):
        self.start(15)

        result = self.continue_turn(30)

        self.assertEqual(result["game_minutes"], 45)

        self.assertEqual(
            result["timeline"]["calendar"]["current"]["iso"],
            "1941-06-22T04:30",
        )

        self.assertEqual(
            self.get_story()["total_turns"],
            2,
        )

    def test_07_second_turn_context(self):
        self.start(15)

        self.continue_turn(30)

        self.assertEqual(
            self.last_context["timeline"]["current"]["iso"],
            "1941-06-22T04:00",
        )

    def test_08_midnight(self):
        result = self.start(
            elapsed=20,
            action="Начинай 31 декабря 2026 года в 23:50.",
        )

        current = result["timeline"]["calendar"]["current"]

        self.assertEqual(current["iso"], "2027-01-01T00:10")

        self.assertTrue(
            result["timeline"]["transition"]["year_changed"]
        )

    def test_09_leap_day(self):
        result = self.start(
            elapsed=1,
            action="Начинай 28 февраля 2024 года в 23:59.",
        )

        self.assertEqual(
            result["timeline"]["calendar"]["current"]["iso"],
            "2024-02-29T00:00",
        )

    def test_10_fantasy_compatibility(self):
        result = self.start(
            elapsed=15,
            action="Начинай. Я маг в королевстве драконов.",
            game_time="Первая ночь серебряной луны",
        )

        self.assertFalse(
            result["timeline"]["calendar_enabled"]
        )

        self.assertEqual(
            result["scene"]["game_time"],
            "Первая ночь серебряной луны",
        )

    def test_11_event_creation(self):
        result = self.start(
            elapsed=15,
            changes=[event(60)],
        )

        self.assertEqual(
            result["timeline"]["nearest_event"][
                "remaining_minutes"
            ],
            60,
        )

        self.assertEqual(
            self.get_events()[0]["scheduled_game_minutes"],
            75,
        )

    def test_12_event_countdown(self):
        self.start(15, [event(60)])

        result = self.continue_turn(20)

        self.assertEqual(
            result["scene"]["minutes_to_event"],
            40,
        )

        self.assertEqual(
            result["scene"]["next_event"],
            "Отправление поезда",
        )

    def test_13_event_occurs(self):
        self.start(15, [event(60)])

        result = self.continue_turn(60)

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

        self.assertEqual(
            result["timeline"]["effects"]["summary"][
                "occurred_events"
            ],
            1,
        )

    def test_14_quest_expiration(self):
        self.start(15, [quest(60)])

        result = self.continue_turn(90)

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

        self.assertEqual(
            result["timeline"]["effects"]["summary"][
                "expired_quests"
            ],
            1,
        )

    def test_15_combined_consequences(self):
        self.start(15, [quest(60), event(60)])

        result = self.continue_turn(90)

        summary = result["timeline"]["effects"]["summary"]

        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["occurred_events"], 1)
        self.assertEqual(summary["expired_quests"], 1)

    def test_16_consequences_passed_to_ai(self):
        self.start(15, [quest(60), event(60)])

        self.continue_turn(90)
        self.continue_turn(10)

        consequences = self.last_context[
            "timeline"
        ]["recent_consequences"]

        self.assertEqual(len(consequences), 2)

        types = {
            item["type"]
            for item in consequences
        }

        self.assertIn("event_occurred", types)
        self.assertIn("quest_expired", types)

    def test_17_regeneration_recalculates_time(self):
        self.start(15)

        self.continue_turn(90)

        result = self.regenerate(10)

        self.assertEqual(result["game_minutes"], 25)

        self.assertEqual(
            result["timeline"]["calendar"]["current"]["iso"],
            "1941-06-22T04:10",
        )

        self.assertEqual(
            self.get_story()["total_turns"],
            2,
        )

    def test_18_regeneration_restores_event(self):
        self.start(15, [event(60)])

        self.continue_turn(90)

        result = self.regenerate(10)

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            result["scene"]["minutes_to_event"],
            50,
        )

    def test_19_regeneration_restores_quest(self):
        self.start(15, [quest(60)])

        self.continue_turn(90)

        self.regenerate(10)

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_20_repeated_regeneration(self):
        self.start(15, [event(60), quest(60)])

        self.continue_turn(90)

        self.regenerate(10)
        self.regenerate(120)
        self.regenerate(5)

        story = self.get_story()

        self.assertEqual(story["game_minutes"], 20)
        self.assertEqual(story["total_turns"], 2)
        self.assertEqual(story["revision"], 5)

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_21_first_turn_regeneration(self):
        self.start(60, [quest(60), event(60)])

        result = self.regenerate(5)

        self.assertEqual(result["game_minutes"], 5)

        self.assertEqual(
            result["timeline"]["calendar"]["current"]["iso"],
            "1941-06-22T03:50",
        )

        self.assertEqual(len(self.get_events()), 0)
        self.assertEqual(len(self.get_quests()), 0)

    def test_22_regeneration_keeps_original_context(self):
        self.start(15, [event(60)])

        self.continue_turn(90)

        original = self.last_context

        self.regenerate(10)

        self.assertEqual(
            self.last_context,
            original,
        )

    def test_23_database_scene_time(self):
        result = self.start(
            elapsed=30,
            game_time="1 января 2099 года, 12:00",
        )

        messages = self.get_assistant_messages()

        self.assertEqual(len(messages), 1)

        self.assertEqual(
            messages[0]["scene_data"]["game_time"],
            result["scene"]["game_time"],
        )

    def test_24_regeneration_does_not_duplicate_messages(self):
        self.start(15)

        self.continue_turn(30)

        before = self.get_assistant_messages()

        self.regenerate(20)
        self.regenerate(10)

        after = self.get_assistant_messages()

        self.assertEqual(len(after), 2)

        self.assertEqual(
            before[-1]["id"],
            after[-1]["id"],
        )

    def test_25_duplicate_request(self):
        request_id = uuid4()

        first = self.start(
            elapsed=15,
            request_id=request_id,
        )

        second = self.start(
            elapsed=15,
            request_id=request_id,
        )

        self.assertEqual(first["status"], "completed")
        self.assertTrue(second["duplicate"])

        story = self.get_story()

        self.assertEqual(story["game_minutes"], 15)
        self.assertEqual(story["total_turns"], 1)

    def test_26_save_failure_rolls_back_everything(self):
        self.start(15, [quest(60), event(60)])

        original_story = self.get_story()
        original_events = self.get_events()
        original_quests = self.get_quests()
        original_messages = self.get_assistant_messages()

        with patch.object(
            game,
            "update_story_state",
            side_effect=RuntimeError("Intentional rollback"),
        ):
            with self.assertRaises(game.GameError):
                self.continue_turn(90)

        current = self.get_story()

        self.assertEqual(
            current["revision"],
            original_story["revision"],
        )

        self.assertEqual(
            current["game_minutes"],
            original_story["game_minutes"],
        )

        self.assertEqual(self.get_events(), original_events)
        self.assertEqual(self.get_quests(), original_quests)

        self.assertEqual(
            self.get_assistant_messages(),
            original_messages,
        )

    def test_27_failed_regeneration_preserves_answer(self):
        self.start(15, [quest(60), event(60)])

        self.continue_turn(90)

        original_story = self.get_story()
        original_events = self.get_events()
        original_quests = self.get_quests()
        original_messages = self.get_assistant_messages()

        with patch.object(
            game,
            "update_story_state",
            side_effect=RuntimeError("Intentional rollback"),
        ):
            with self.assertRaises(game.GameError):
                self.regenerate(5)

        current = self.get_story()

        self.assertEqual(
            current["revision"],
            original_story["revision"],
        )

        self.assertEqual(self.get_events(), original_events)
        self.assertEqual(self.get_quests(), original_quests)

        self.assertEqual(
            self.get_assistant_messages(),
            original_messages,
        )

    def test_28_public_response_hides_undo(self):
        self.start(15, [quest(60), event(60)])

        result = self.continue_turn(90)

        serialized = json.dumps(
            result,
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn("timeline_undo", serialized)
        self.assertNotIn("world_undo", serialized)
        self.assertNotIn("before_turn", serialized)
        self.assertNotIn("restore_timed_event", serialized)
        self.assertNotIn("restore_expired_quest", serialized)

    def test_29_zero_time(self):
        result = self.start(0)

        self.assertEqual(result["game_minutes"], 0)

        self.assertEqual(
            result["timeline"]["calendar"]["current"]["iso"],
            "1941-06-22T03:45",
        )

    def test_30_invalid_date_does_not_generate(self):
        with patch.object(
            gemini,
            "generate_scene",
        ) as generated:
            with self.assertRaises(stories.StoryError):
                game.start_game(
                    self.user_id,
                    self.story_id,
                    uuid4(),
                    "Начинай 31 февраля 2026 года.",
                )

            generated.assert_not_called()

        story = self.get_story()

        self.assertEqual(story["total_turns"], 0)
        self.assertEqual(story["revision"], 0)

    def test_31_long_travel(self):
        result = self.start(
            elapsed=3 * 1440 + 120,
        )

        self.assertEqual(
            result["timeline"]["calendar"]["current"]["iso"],
            "1941-06-25T05:45",
        )

        self.assertEqual(
            result["timeline"]["transition"]["days_crossed"],
            3,
        )

    def test_32_world_settings_preserved(self):
        before = self.get_story()["world_settings"]

        self.start(15)
        self.continue_turn(15)
        self.regenerate(5)

        after = self.get_story()["world_settings"]

        for key, value in before.items():
            self.assertEqual(after[key], value)

        self.assertEqual(
            after["calendar_start"],
            "1941-06-22T03:45",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
