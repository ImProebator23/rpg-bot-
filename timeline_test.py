import os
import unittest

from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4


def verify_environment():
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


verify_environment()

import config
import events
import game_clock
import memory
import quests
import stories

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


class ClockTests(unittest.TestCase):
    def test_historical_date(self):
        date = game_clock.create_datetime(
            1941, 6, 22, 4, 0
        )

        result = game_clock.describe_datetime(date)

        self.assertEqual(result["weekday"], "Воскресенье")
        self.assertEqual(result["season"], "Лето")
        self.assertEqual(result["hour"], 4)

    def test_date_format(self):
        date = game_clock.parse_datetime(
            "22.06.1941 04:00"
        )

        self.assertEqual(
            game_clock.format_game_date(date),
            "22 июня 1941 года, 04:00",
        )

    def test_iso_date(self):
        date = game_clock.parse_datetime(
            "1941-06-22T04:00"
        )

        self.assertEqual(date.year, 1941)
        self.assertEqual(date.month, 6)

    def test_new_day(self):
        date = game_clock.create_datetime(
            1941, 6, 22, 23, 55
        )

        result = game_clock.advance_datetime(date, 10)

        self.assertEqual(result.day, 23)
        self.assertEqual(result.hour, 0)
        self.assertEqual(result.minute, 5)

    def test_new_year(self):
        date = game_clock.create_datetime(
            1941, 12, 31, 23, 59
        )

        result = game_clock.advance_datetime(date, 1)

        self.assertEqual(result.year, 1942)
        self.assertEqual(result.month, 1)
        self.assertEqual(result.day, 1)

    def test_leap_year(self):
        date = game_clock.create_datetime(
            2024, 2, 28, 12, 0
        )

        result = game_clock.advance_datetime(date, 1440)

        self.assertEqual(result.day, 29)
        self.assertEqual(result.month, 2)

    def test_non_leap_year(self):
        date = game_clock.create_datetime(
            2023, 2, 28, 12, 0
        )

        result = game_clock.advance_datetime(date, 1440)

        self.assertEqual(result.day, 1)
        self.assertEqual(result.month, 3)

    def test_invalid_date(self):
        with self.assertRaises(game_clock.ClockError):
            game_clock.create_datetime(1941, 2, 31)

    def test_invalid_minutes(self):
        with self.assertRaises(game_clock.ClockError):
            game_clock.validate_minutes(-1)

    def test_boolean_minutes(self):
        with self.assertRaises(game_clock.ClockError):
            game_clock.validate_minutes(True)

    def test_southern_season(self):
        self.assertEqual(
            game_clock.get_season(6, True),
            "Зима",
        )

    def test_periods(self):
        self.assertEqual(
            game_clock.get_day_period(2), "Ночь"
        )
        self.assertEqual(
            game_clock.get_day_period(10), "Утро"
        )
        self.assertEqual(
            game_clock.get_day_period(14), "День"
        )
        self.assertEqual(
            game_clock.get_day_period(19), "Вечер"
        )

    def test_countdown(self):
        result = game_clock.get_countdown(100, 160)

        self.assertEqual(result["remaining_minutes"], 60)
        self.assertFalse(result["is_due"])

    def test_event_now(self):
        result = game_clock.get_countdown(100, 100)

        self.assertTrue(result["is_due"])
        self.assertEqual(result["status"], "now")

    def test_overdue(self):
        result = game_clock.get_countdown(150, 100)

        self.assertEqual(result["overdue_minutes"], 50)
        self.assertEqual(result["status"], "overdue")

    def test_elapsed(self):
        result = game_clock.get_elapsed_time(1505)

        self.assertEqual(result["days"], 1)
        self.assertEqual(result["hours"], 1)
        self.assertEqual(result["minutes"], 5)

    def test_calendar(self):
        result = game_clock.build_calendar(
            "22.06.1941 04:00",
            120,
        )

        self.assertEqual(
            result["current"]["hour"], 6
        )

    def test_deadline(self):
        self.assertEqual(
            game_clock.calculate_deadline(100, 60),
            160,
        )


class TimelineTests(unittest.TestCase):
    counter = 600000000

    def setUp(self):
        TimelineTests.counter += 2

        self.user = TimelineTests.counter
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

        self.story = stories.create_story(
            self.user,
            title="Историческое приключение",
            genre="historical",
        )

        self.story_id = self.story["id"]

    def create_quest(self):
        with db() as conn:
            return quests.create_quest(
                conn,
                self.story,
                title="Найти пропавшее письмо",
                description="Выяснить судьбу письма.",
                quest_type="investigation",
                objectives=[
                    "Осмотреть комнату",
                    "Поговорить с соседом",
                ],
                deadline_game_minutes=120,
            )

    def create_event(self):
        with db() as conn:
            return events.schedule_event(
                conn,
                self.story,
                title="Прибытие поезда",
                delay_minutes=60,
                event_type="arrival",
            )

    def test_create_quest(self):
        quest = self.create_quest()

        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], 0)
        self.assertEqual(len(quest["objectives"]), 2)

    def test_quest_list(self):
        self.create_quest()

        result = quests.list_quests(
            self.user, self.story_id
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(
            result[0]["countdown"]["remaining_minutes"],
            120,
        )

    def test_quest_owner(self):
        self.create_quest()

        with self.assertRaises(stories.StoryError):
            quests.list_quests(
                self.other, self.story_id
            )

    def test_duplicate_quest(self):
        self.create_quest()

        with self.assertRaises(quests.QuestError):
            self.create_quest()

    def test_quest_progress(self):
        quest = self.create_quest()

        with db() as conn:
            result = quests.update_progress(
                conn,
                self.story_id,
                quest["id"],
                50,
                2,
            )

        self.assertEqual(result["progress"], 50)

    def test_quest_completion(self):
        quest = self.create_quest()

        with db() as conn:
            result = quests.update_progress(
                conn,
                self.story_id,
                quest["id"],
                100,
                3,
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["completed_turn"], 3)

    def test_objective_progress(self):
        quest = self.create_quest()

        with db() as conn:
            result = quests.complete_objective(
                conn,
                self.story_id,
                quest["id"],
                0,
                1,
            )

        self.assertEqual(result["progress"], 50)

    def test_all_objectives(self):
        quest = self.create_quest()

        with db() as conn:
            quests.complete_objective(
                conn,
                self.story_id,
                quest["id"],
                0,
                1,
            )

            result = quests.complete_objective(
                conn,
                self.story_id,
                quest["id"],
                1,
                2,
            )

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["progress"], 100)

    def test_quest_failure(self):
        quest = self.create_quest()

        with db() as conn:
            result = quests.change_quest_status(
                conn,
                self.story_id,
                quest["id"],
                "failed",
                5,
            )

        self.assertEqual(result["status"], "failed")

    def test_final_quest_protection(self):
        quest = self.create_quest()

        with db() as conn:
            quests.change_quest_status(
                conn,
                self.story_id,
                quest["id"],
                "completed",
                4,
            )

        with self.assertRaises(quests.QuestError):
            with db() as conn:
                quests.change_quest_status(
                    conn,
                    self.story_id,
                    quest["id"],
                    "active",
                    5,
                )

    def test_expired_quests(self):
        self.create_quest()

        with db() as conn:
            result = quests.get_expired_quests(
                conn,
                self.story_id,
                121,
            )

        self.assertEqual(len(result), 1)

    def test_invalid_progress(self):
        with self.assertRaises(quests.QuestError):
            quests.validate_progress(101)

    def test_quest_limit(self):
        with patch.object(
            config,
            "MEMORY_MAX_ACTIVE_QUESTS",
            1,
        ):
            self.create_quest()

            with self.assertRaises(quests.QuestError):
                with db() as conn:
                    quests.create_quest(
                        conn,
                        self.story,
                        "Ещё одно задание",
                    )

    def test_create_event(self):
        event = self.create_event()

        self.assertEqual(event["status"], "pending")
        self.assertEqual(
            event["scheduled_game_minutes"], 60
        )

    def test_event_owner(self):
        self.create_event()

        with self.assertRaises(stories.StoryError):
            events.list_events(
                self.other, self.story_id
            )

    def test_duplicate_event(self):
        self.create_event()

        with self.assertRaises(events.EventError):
            self.create_event()

    def test_event_countdown(self):
        self.create_event()

        result = events.list_events(
            self.user,
            self.story_id,
        )

        self.assertEqual(
            result[0]["countdown"]["remaining_minutes"],
            60,
        )

    def test_due_events(self):
        self.create_event()

        with db() as conn:
            before = events.get_due_events(
                conn,
                self.story_id,
                59,
            )

            after = events.get_due_events(
                conn,
                self.story_id,
                60,
            )

        self.assertEqual(len(before), 0)
        self.assertEqual(len(after), 1)

    def test_event_completion(self):
        event = self.create_event()

        with db() as conn:
            result = events.complete_event(
                conn,
                self.story_id,
                event["id"],
                60,
                5,
            )

        self.assertEqual(result["status"], "completed")

    def test_early_event(self):
        event = self.create_event()

        with self.assertRaises(events.EventError):
            with db() as conn:
                events.complete_event(
                    conn,
                    self.story_id,
                    event["id"],
                    10,
                    2,
                )

    def test_cancel_event(self):
        event = self.create_event()

        with db() as conn:
            result = events.cancel_event(
                conn,
                self.story_id,
                event["id"],
                "Поезд отменён.",
            )

        self.assertEqual(result["status"], "cancelled")

    def test_reschedule_event(self):
        event = self.create_event()

        with db() as conn:
            result = events.reschedule_event(
                conn,
                self.story,
                event["id"],
                180,
            )

        self.assertEqual(
            result["scheduled_game_minutes"],
            180,
        )

    def test_next_event(self):
        self.create_event()

        with db() as conn:
            events.schedule_event(
                conn,
                self.story,
                "Встреча",
                30,
            )

            nearest = events.get_next_event(
                conn,
                self.story_id,
            )

        self.assertEqual(nearest["title"], "Встреча")

    def test_memory_integration(self):
        self.create_quest()
        self.create_event()

        context = memory.get_game_context(
            self.story_id,
            self.user,
        )

        self.assertEqual(len(context["quests"]), 1)
        self.assertEqual(len(context["events"]), 1)

    def test_story_clock(self):
        result = game_clock.get_story_clock(
            self.user,
            self.story_id,
        )

        self.assertEqual(result["game_minutes"], 0)

    def test_missing_event(self):
        with self.assertRaises(events.EventError):
            with db() as conn:
                events.require_event(
                    conn,
                    self.story_id,
                    uuid4(),
                )

    def test_transaction_rollback(self):
        with self.assertRaises(RuntimeError):
            with db() as conn:
                events.schedule_event(
                    conn,
                    self.story,
                    "Тестовое событие",
                    30,
                )

                raise RuntimeError("Test rollback")

        result = events.list_events(
            self.user,
            self.story_id,
        )

        self.assertEqual(result, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
