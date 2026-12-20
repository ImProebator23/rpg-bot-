import json
import unittest
from datetime import datetime

import calendar_engine as calendar


class StartDateTests(unittest.TestCase):

    def test_01_historical_year_first(self):
        result = calendar.extract_start_datetime(
            "Начинай 1941 год, 22 июня, 03:45."
        )

        self.assertEqual(
            result,
            datetime(1941, 6, 22, 3, 45),
        )

    def test_02_year_first_without_commas(self):
        result = calendar.extract_start_datetime(
            "Начинай 1941 год 22 июня"
        )

        self.assertEqual(
            result,
            datetime(1941, 6, 22, 0, 0),
        )

    def test_03_day_first(self):
        result = calendar.extract_start_datetime(
            "Начинай 22 июня 1941 года в 04:00."
        )

        self.assertEqual(
            result,
            datetime(1941, 6, 22, 4, 0),
        )

    def test_04_numeric_date(self):
        result = calendar.extract_start_datetime(
            "Начинай 15.08.2026 в 18:30."
        )

        self.assertEqual(
            result,
            datetime(2026, 8, 15, 18, 30),
        )

    def test_05_iso_date(self):
        result = calendar.extract_start_datetime(
            "Начинай 2099-12-31T23:50"
        )

        self.assertEqual(
            result,
            datetime(2099, 12, 31, 23, 50),
        )

    def test_06_start_with_story(self):
        result = calendar.extract_start_datetime(
            "Начинай историю 1 января 2000 года в 08:15."
        )

        self.assertEqual(
            result,
            datetime(2000, 1, 1, 8, 15),
        )

    def test_07_text_after_date(self):
        result = calendar.extract_start_datetime(
            "Начинай 1941 год, 22 июня, 03:45. "
            "Я нахожусь в Брестской крепости."
        )

        self.assertEqual(
            result,
            datetime(1941, 6, 22, 3, 45),
        )

    def test_08_uppercase(self):
        result = calendar.extract_start_datetime(
            "НАЧИНАЙ 22 ИЮНЯ 1941 ГОДА В 04:00"
        )

        self.assertEqual(
            result,
            datetime(1941, 6, 22, 4, 0),
        )

    def test_09_fantasy_without_date(self):
        result = calendar.extract_start_datetime(
            "Начинай. Я странствующий маг в мире драконов."
        )

        self.assertIsNone(result)

    def test_10_date_in_biography_is_not_start(self):
        result = calendar.extract_start_datetime(
            "Я родился 15 августа 1995 года."
        )

        self.assertIsNone(result)

    def test_11_invalid_february(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.extract_start_datetime(
                "Начинай 31 февраля 2026 года."
            )

    def test_12_invalid_hour(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.extract_start_datetime(
                "Начинай 22 июня 1941 года в 25:00."
            )

    def test_13_invalid_minute(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.extract_start_datetime(
                "Начинай 22 июня 1941 года в 04:80."
            )

    def test_14_invalid_time_format(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.extract_start_datetime(
                "Начинай 22 июня 1941 года в 04:5."
            )

    def test_15_all_months(self):
        for month_name, month_number in calendar.MONTH_NAMES.items():
            with self.subTest(month=month_name):
                result = calendar.extract_start_datetime(
                    f"Начинай 10 {month_name} 2026 года."
                )

                self.assertEqual(result.month, month_number)


class CalendarCalculationTests(unittest.TestCase):

    def test_01_historical_weekday(self):
        result = calendar.build_calendar_state(
            "1941-06-22T03:45",
            15,
        )

        current = result["current"]

        self.assertEqual(current["time"], "04:00")
        self.assertEqual(current["weekday_number"], 7)
        self.assertEqual(
            current["weekday"].casefold(),
            "воскресенье",
        )

    def test_02_new_day(self):
        result = calendar.advance_calendar(
            "2026-01-01T23:55",
            10,
        )

        self.assertEqual(
            result,
            datetime(2026, 1, 2, 0, 5),
        )

    def test_03_new_month(self):
        result = calendar.advance_calendar(
            "2026-04-30T23:50",
            20,
        )

        self.assertEqual(
            result,
            datetime(2026, 5, 1, 0, 10),
        )

    def test_04_new_year(self):
        result = calendar.advance_calendar(
            "2099-12-31T23:50",
            20,
        )

        self.assertEqual(
            result,
            datetime(2100, 1, 1, 0, 10),
        )

    def test_05_new_millennium(self):
        result = calendar.advance_calendar(
            "1999-12-31T23:59",
            1,
        )

        self.assertEqual(
            result,
            datetime(2000, 1, 1, 0, 0),
        )

    def test_06_leap_year(self):
        self.assertTrue(calendar.is_leap_year(2024))
        self.assertTrue(calendar.is_leap_year(2000))
        self.assertFalse(calendar.is_leap_year(1900))
        self.assertFalse(calendar.is_leap_year(2100))

    def test_07_leap_day(self):
        result = calendar.advance_calendar(
            "2024-02-28T23:59",
            1,
        )

        self.assertEqual(
            result,
            datetime(2024, 2, 29, 0, 0),
        )

    def test_08_ordinary_february(self):
        result = calendar.advance_calendar(
            "2025-02-28T23:59",
            1,
        )

        self.assertEqual(
            result,
            datetime(2025, 3, 1, 0, 0),
        )

    def test_09_century_february(self):
        result = calendar.advance_calendar(
            "2100-02-28T23:59",
            1,
        )

        self.assertEqual(
            result,
            datetime(2100, 3, 1, 0, 0),
        )

    def test_10_days_in_month(self):
        self.assertEqual(calendar.days_in_month(2024, 2), 29)
        self.assertEqual(calendar.days_in_month(2025, 2), 28)
        self.assertEqual(calendar.days_in_month(2026, 4), 30)
        self.assertEqual(calendar.days_in_month(2026, 7), 31)

    def test_11_multi_day_travel(self):
        result = calendar.advance_calendar(
            "2026-06-01T10:30",
            3 * 1440 + 120,
        )

        self.assertEqual(
            result,
            datetime(2026, 6, 4, 12, 30),
        )

    def test_12_zero_elapsed(self):
        result = calendar.advance_calendar(
            "1941-06-22T03:45",
            0,
        )

        self.assertEqual(
            result,
            datetime(1941, 6, 22, 3, 45),
        )

    def test_13_negative_minutes(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.advance_calendar(
                "2026-01-01T00:00",
                -1,
            )

    def test_14_boolean_minutes(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.calculate_game_minutes(0, True)

    def test_15_calendar_overflow(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.advance_calendar(
                "9999-12-31T23:59",
                1,
            )

    def test_16_northern_season(self):
        result = calendar.describe_calendar_date(
            "2026-06-01T12:00",
            False,
        )

        self.assertEqual(
            result["season"].casefold(),
            "лето",
        )

    def test_17_southern_season(self):
        result = calendar.describe_calendar_date(
            "2026-06-01T12:00",
            True,
        )

        self.assertEqual(
            result["season"].casefold(),
            "зима",
        )

    def test_18_historical_year(self):
        result = calendar.build_calendar_state(
            "1242-04-05T06:00",
            120,
        )

        self.assertEqual(
            result["current"]["time"],
            "08:00",
        )

        self.assertEqual(
            result["current"]["year"],
            1242,
        )

    def test_19_date_serialization(self):
        value = datetime(1941, 6, 22, 3, 45)

        serialized = calendar.serialize_date(value)
        restored = calendar.parse_calendar_date(serialized)

        self.assertEqual(serialized, "1941-06-22T03:45")
        self.assertEqual(restored, value)

    def test_20_large_elapsed_rejected(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.calculate_game_minutes(
                0,
                52_560_001,
            )


class SceneClockTests(unittest.TestCase):

    def setUp(self):
        self.settings = {
            "calendar_start": "1941-06-22T03:45",
            "southern_hemisphere": False,
            "style": "realistic",
        }

    def test_01_resolve_first_turn(self):
        settings = calendar.resolve_calendar_settings(
            {"style": "realistic"},
            "Начинай 1941 год 22 июня 03:45",
            True,
        )

        self.assertEqual(
            settings["calendar_start"],
            "1941-06-22T03:45",
        )

        self.assertEqual(settings["style"], "realistic")

    def test_02_existing_date_is_preserved(self):
        result = calendar.resolve_calendar_settings(
            self.settings,
            "Начинай 1 января 2099 года.",
            True,
        )

        self.assertEqual(
            result["calendar_start"],
            "1941-06-22T03:45",
        )

    def test_03_non_first_turn_does_not_change_date(self):
        result = calendar.resolve_calendar_settings(
            {},
            "Начинай 1 января 2099 года.",
            False,
        )

        self.assertNotIn("calendar_start", result)

    def test_04_settings_are_not_mutated(self):
        original = {"style": "realistic"}

        calendar.resolve_calendar_settings(
            original,
            "Начинай 22 июня 1941 года.",
            True,
        )

        self.assertEqual(original, {"style": "realistic"})

    def test_05_clock_overrides_ai_time(self):
        result = calendar.calculate_scene_clock(
            self.settings,
            0,
            15,
            fallback_time="1 января 2099 года, 12:00",
        )

        self.assertTrue(result["calendar_enabled"])
        self.assertEqual(result["game_minutes"], 15)

        self.assertEqual(
            result["calendar"]["current"]["time"],
            "04:00",
        )

        self.assertEqual(
            result["game_time"],
            result["calendar"]["current"]["formatted"],
        )

    def test_06_fantasy_text_time(self):
        result = calendar.calculate_scene_clock(
            {},
            45,
            15,
            fallback_time="Третья ночь эпохи драконов",
        )

        self.assertFalse(result["calendar_enabled"])
        self.assertIsNone(result["calendar"])
        self.assertEqual(result["game_minutes"], 60)

        self.assertEqual(
            result["game_time"],
            "Третья ночь эпохи драконов",
        )

    def test_07_multiple_turns(self):
        first = calendar.calculate_scene_clock(
            self.settings,
            0,
            15,
        )

        second = calendar.calculate_scene_clock(
            self.settings,
            first["game_minutes"],
            30,
        )

        self.assertEqual(second["game_minutes"], 45)

        self.assertEqual(
            second["calendar"]["current"]["time"],
            "04:30",
        )

    def test_08_regeneration_uses_original_minutes(self):
        original_minutes = 15

        rejected = calendar.calculate_scene_clock(
            self.settings,
            original_minutes,
            60,
        )

        replacement = calendar.calculate_scene_clock(
            self.settings,
            original_minutes,
            10,
        )

        self.assertEqual(rejected["game_minutes"], 75)
        self.assertEqual(replacement["game_minutes"], 25)

        self.assertEqual(
            replacement["calendar"]["current"]["time"],
            "04:10",
        )

    def test_09_new_year_transition(self):
        result = calendar.describe_time_transition(
            {"calendar_start": "2026-12-31T23:50"},
            0,
            20,
        )

        self.assertTrue(result["day_changed"])
        self.assertTrue(result["month_changed"])
        self.assertTrue(result["year_changed"])
        self.assertEqual(result["days_crossed"], 1)

    def test_10_season_transition(self):
        result = calendar.describe_time_transition(
            {"calendar_start": "2026-05-31T23:59"},
            0,
            1,
        )

        self.assertTrue(result["season_changed"])
        self.assertTrue(result["month_changed"])

    def test_11_multiple_days_crossed(self):
        result = calendar.describe_time_transition(
            self.settings,
            0,
            5 * 1440,
        )

        self.assertEqual(result["days_crossed"], 5)
        self.assertTrue(result["day_changed"])

    def test_12_no_real_time_dependency(self):
        first = calendar.calculate_scene_clock(
            self.settings,
            15,
            0,
        )

        second = calendar.calculate_scene_clock(
            self.settings,
            15,
            0,
        )

        self.assertEqual(first, second)


class EventCountdownTests(unittest.TestCase):

    def setUp(self):
        self.settings = {
            "calendar_start": "1941-06-22T03:45",
        }

    def test_01_future_event(self):
        result = calendar.build_event_countdown(
            15,
            60,
            "Прибытие поезда",
            self.settings,
        )

        self.assertEqual(result["remaining_minutes"], 45)
        self.assertEqual(result["status"], "upcoming")
        self.assertFalse(result["is_due"])

        self.assertEqual(
            result["scheduled_date"]["time"],
            "04:45",
        )

    def test_02_event_now(self):
        result = calendar.build_event_countdown(
            60,
            60,
            "Начало встречи",
        )

        self.assertEqual(result["remaining_minutes"], 0)
        self.assertEqual(result["status"], "now")
        self.assertTrue(result["is_due"])

    def test_03_overdue_event(self):
        result = calendar.build_event_countdown(
            90,
            60,
            "Начало встречи",
        )

        self.assertEqual(result["overdue_minutes"], 30)
        self.assertEqual(result["status"], "overdue")
        self.assertTrue(result["is_due"])

    def test_04_nearest_event(self):
        events = [
            {
                "title": "Прибытие корабля",
                "scheduled_game_minutes": 240,
                "status": "pending",
            },
            {
                "title": "Встреча с проводником",
                "scheduled_game_minutes": 60,
                "status": "pending",
            },
            {
                "title": "Отправление поезда",
                "scheduled_game_minutes": 120,
                "status": "pending",
            },
        ]

        result = calendar.find_nearest_event(
            events,
            15,
            self.settings,
        )

        self.assertEqual(
            result["title"],
            "Встреча с проводником",
        )

        self.assertEqual(result["remaining_minutes"], 45)

    def test_05_completed_event_ignored(self):
        events = [
            {
                "title": "Завершённая встреча",
                "scheduled_game_minutes": 10,
                "status": "completed",
            },
            {
                "title": "Будущая встреча",
                "scheduled_game_minutes": 90,
                "status": "pending",
            },
        ]

        result = calendar.find_nearest_event(
            events,
            15,
        )

        self.assertEqual(result["title"], "Будущая встреча")

    def test_06_cancelled_event_ignored(self):
        events = [
            {
                "title": "Отменённая встреча",
                "scheduled_game_minutes": 60,
                "status": "cancelled",
            },
        ]

        result = calendar.find_nearest_event(
            events,
            15,
        )

        self.assertIsNone(result)

    def test_07_empty_events(self):
        result = calendar.find_nearest_event([], 15)

        self.assertIsNone(result)

    def test_08_ai_context(self):
        events = [
            {
                "title": "Прибытие подкрепления",
                "scheduled_game_minutes": 90,
                "status": "pending",
            },
        ]

        context = calendar.build_calendar_context(
            self.settings,
            15,
            events,
        )

        self.assertTrue(context["calendar_enabled"])

        self.assertEqual(
            context["current"]["iso"],
            "1941-06-22T04:00",
        )

        self.assertEqual(
            context["nearest_event"]["remaining_minutes"],
            75,
        )

    def test_09_context_json_serialization(self):
        context = calendar.build_calendar_context(
            self.settings,
            15,
            [],
        )

        serialized = json.dumps(
            context,
            ensure_ascii=False,
            allow_nan=False,
        )

        restored = json.loads(serialized)

        self.assertEqual(restored, context)

    def test_10_invalid_event_time(self):
        with self.assertRaises(calendar.CalendarEngineError):
            calendar.build_event_countdown(
                15,
                -1,
                "Некорректное событие",
            )

    def test_11_engine_information(self):
        info = calendar.get_calendar_engine_info()

        self.assertEqual(info["version"], 1)
        self.assertTrue(info["supports_leap_years"])
        self.assertTrue(info["supports_event_countdown"])
        self.assertFalse(info["advances_while_offline"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
