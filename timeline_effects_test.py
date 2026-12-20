import json
import os
import unittest

from copy import deepcopy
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
        raise RuntimeError(
            "Timeline effects tests require isolated PostgreSQL."
        )


check_test_environment()

import auth
import calendar_engine
import config
import events
import quests
import stories
import timeline_effects as effects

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


class TimelineEffectsTests(unittest.TestCase):

    counter = 1_000_000_000

    def setUp(self):
        type(self).counter += 1

        self.user_id = type(self).counter

        auth.register_user({
            "id": self.user_id,
            "first_name": "Испытатель",
            "username": f"effects_{self.user_id}",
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
            title="Проверка игровых последствий",
            genre="historical",
        )

        self.story_id = self.story["id"]

    def locked_story(self, conn):
        return stories.require_story(
            conn,
            self.user_id,
            self.story_id,
            lock=True,
        )

    def create_event(self, delay=60, title="Прибытие поезда"):
        with db() as conn:
            story = self.locked_story(conn)

            return events.schedule_event(
                conn,
                story,
                title,
                delay,
                description="Поезд прибывает на станцию.",
                event_type="arrival",
                turn_number=1,
            )

    def create_quest(
        self,
        deadline=60,
        title="Успеть на поезд",
        active=True,
    ):
        with db() as conn:
            story = self.locked_story(conn)

            return quests.create_quest(
                conn,
                story,
                title,
                description="Необходимо добраться до вокзала.",
                quest_type="side",
                deadline_game_minutes=deadline,
                active=active,
                turn_number=1,
            )

    def process(self, minutes, previous=0, turn=2):
        with db() as conn:
            story = self.locked_story(conn)

            return effects.process_timeline_effects(
                conn,
                story,
                previous,
                minutes,
                turn,
            )

    def undo(self, journal, turn=2):
        with db() as conn:
            self.locked_story(conn)

            return effects.undo_timeline_effects(
                conn,
                self.story_id,
                journal,
                turn,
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
                "ORDER BY deadline_game_minutes, id",
                (self.story_id,),
            ).fetchall()

    def test_01_empty_world(self):
        result = self.process(30)

        self.assertEqual(result["effects"], [])
        self.assertEqual(result["undo"], [])
        self.assertEqual(result["summary"]["total"], 0)
        self.assertIsNone(result["nearest_event"])

    def test_02_future_event(self):
        self.create_event(60)

        result = self.process(30)

        self.assertEqual(len(result["effects"]), 0)
        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            result["nearest_event"]["remaining_minutes"],
            30,
        )

    def test_03_event_at_exact_time(self):
        self.create_event(60)

        result = self.process(60)

        self.assertEqual(len(result["effects"]), 1)
        self.assertEqual(
            result["effects"][0]["type"],
            "event_occurred",
        )

        self.assertEqual(
            result["effects"][0]["overdue_minutes"],
            0,
        )

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

    def test_04_overdue_event(self):
        self.create_event(60)

        result = self.process(90)

        self.assertEqual(
            result["effects"][0]["overdue_minutes"],
            30,
        )

        self.assertEqual(
            result["summary"]["occurred_events"],
            1,
        )

    def test_05_event_only_once(self):
        self.create_event(60)

        first = self.process(90)
        second = self.process(120, previous=90, turn=3)

        self.assertEqual(len(first["effects"]), 1)
        self.assertEqual(len(second["effects"]), 0)
        self.assertEqual(len(second["undo"]), 0)

    def test_06_multiple_events(self):
        self.create_event(30, "Прибытие автобуса")
        self.create_event(60, "Прибытие поезда")
        self.create_event(90, "Прибытие корабля")

        result = self.process(75)

        self.assertEqual(len(result["effects"]), 2)

        self.assertEqual(
            result["nearest_event"]["title"],
            "Прибытие корабля",
        )

        self.assertEqual(
            result["nearest_event"]["remaining_minutes"],
            15,
        )

    def test_07_chronological_events(self):
        self.create_event(90, "Третье событие")
        self.create_event(15, "Первое событие")
        self.create_event(45, "Второе событие")

        result = self.process(100)

        titles = [
            item["title"]
            for item in result["effects"]
        ]

        self.assertEqual(
            titles,
            [
                "Первое событие",
                "Второе событие",
                "Третье событие",
            ],
        )

    def test_08_cancelled_event_not_processed(self):
        event = self.create_event(30)

        with db() as conn:
            self.locked_story(conn)

            events.cancel_event(
                conn,
                self.story_id,
                event["id"],
                reason="Изменились обстоятельства.",
            )

        result = self.process(60)

        self.assertEqual(result["effects"], [])

        self.assertEqual(
            self.get_events()[0]["status"],
            "cancelled",
        )

    def test_09_future_quest(self):
        self.create_quest(60)

        result = self.process(30)

        self.assertEqual(result["effects"], [])

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_10_quest_exact_deadline(self):
        self.create_quest(60)

        result = self.process(60)

        self.assertEqual(len(result["effects"]), 1)

        self.assertEqual(
            result["effects"][0]["type"],
            "quest_expired",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

    def test_11_overdue_quest(self):
        self.create_quest(60)

        result = self.process(100)

        self.assertEqual(
            result["effects"][0]["overdue_minutes"],
            40,
        )

        self.assertEqual(
            result["summary"]["expired_quests"],
            1,
        )

    def test_12_quest_without_deadline(self):
        self.create_quest(None)

        result = self.process(10000)

        self.assertEqual(result["effects"], [])

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_13_available_quest_expires(self):
        self.create_quest(30, active=False)

        result = self.process(60)

        self.assertEqual(
            result["summary"]["expired_quests"],
            1,
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

    def test_14_completed_quest_preserved(self):
        quest = self.create_quest(30)

        with db() as conn:
            self.locked_story(conn)

            quests.change_quest_status(
                conn,
                self.story_id,
                quest["id"],
                "completed",
                1,
            )

        result = self.process(120)

        self.assertEqual(result["effects"], [])

        self.assertEqual(
            self.get_quests()[0]["status"],
            "completed",
        )

    def test_15_failed_quest_not_processed_twice(self):
        self.create_quest(30)

        first = self.process(60)
        second = self.process(120, previous=60, turn=3)

        self.assertEqual(len(first["effects"]), 1)
        self.assertEqual(len(second["effects"]), 0)

    def test_16_combined_consequences(self):
        self.create_event(60)
        self.create_quest(60)

        result = self.process(90)

        self.assertEqual(result["summary"]["total"], 2)
        self.assertEqual(result["summary"]["occurred_events"], 1)
        self.assertEqual(result["summary"]["expired_quests"], 1)
        self.assertTrue(result["summary"]["has_consequences"])

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

    def test_17_mixed_chronological_order(self):
        self.create_event(60, "Второе событие")
        self.create_quest(30, "Первое задание")
        self.create_event(90, "Третье событие")

        result = self.process(120)

        times = [
            effects.get_effect_time(item)
            for item in result["effects"]
        ]

        self.assertEqual(times, [30, 60, 90])

    def test_18_event_rollback(self):
        self.create_event(60)

        original = self.get_events()[0]

        result = self.process(90)

        count = self.undo(result["undo"])

        self.assertEqual(count, 1)

        restored = self.get_events()[0]

        self.assertEqual(restored, original)

    def test_19_quest_rollback(self):
        self.create_quest(60)

        original = self.get_quests()[0]

        result = self.process(90)

        count = self.undo(result["undo"])

        self.assertEqual(count, 1)

        self.assertEqual(
            self.get_quests()[0],
            original,
        )

    def test_20_restore_quest_progress(self):
        quest = self.create_quest(60)

        with db() as conn:
            self.locked_story(conn)

            quests.update_progress(
                conn,
                self.story_id,
                quest["id"],
                75,
                1,
            )

        original = self.get_quests()[0]

        result = self.process(90)

        self.assertEqual(
            result["effects"][0]["previous_progress"],
            75,
        )

        self.undo(result["undo"])

        restored = self.get_quests()[0]

        self.assertEqual(restored["progress"], 75)
        self.assertEqual(restored["status"], "active")
        self.assertEqual(restored, original)

    def test_21_combined_rollback(self):
        self.create_event(60)
        self.create_quest(60)

        original_events = self.get_events()
        original_quests = self.get_quests()

        result = self.process(90)

        self.assertEqual(len(result["undo"]), 2)

        self.undo(result["undo"])

        self.assertEqual(self.get_events(), original_events)
        self.assertEqual(self.get_quests(), original_quests)

    def test_22_regeneration_shorter_action(self):
        self.create_event(60)
        self.create_quest(60)

        rejected = self.process(90)

        self.undo(rejected["undo"])

        replacement = self.process(15)

        self.assertEqual(replacement["effects"], [])

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

        self.assertEqual(
            replacement["nearest_event"]["remaining_minutes"],
            45,
        )

    def test_23_repeated_regeneration(self):
        self.create_event(60)
        self.create_quest(60)

        for minutes in (90, 120, 180):
            result = self.process(minutes)

            self.assertEqual(len(result["effects"]), 2)

            self.undo(result["undo"])

            self.assertEqual(
                self.get_events()[0]["status"],
                "pending",
            )

            self.assertEqual(
                self.get_quests()[0]["status"],
                "active",
            )

    def test_24_json_journal_roundtrip(self):
        self.create_event(60)
        self.create_quest(60)

        result = self.process(90)

        serialized = json.dumps(
            result["undo"],
            ensure_ascii=False,
            allow_nan=False,
        )

        restored = json.loads(serialized)

        self.undo(restored)

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_25_wrong_story_rejected(self):
        self.create_event(30)

        result = self.process(60)

        journal = deepcopy(result["undo"])
        journal[0]["story_id"] = str(uuid4())

        with self.assertRaises(effects.TimelineEffectsError):
            self.undo(journal)

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

    def test_26_wrong_turn_rejected(self):
        self.create_event(30)

        result = self.process(60)

        with self.assertRaises(effects.TimelineEffectsError):
            self.undo(result["undo"], turn=3)

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

    def test_27_repeated_undo_rejected(self):
        self.create_event(30)

        result = self.process(60)

        self.undo(result["undo"])

        with self.assertRaises(effects.TimelineEffectsError):
            self.undo(result["undo"])

    def test_28_invalid_journal(self):
        with self.assertRaises(effects.TimelineEffectsError):
            self.undo([{"type": "unknown_operation"}])

    def test_29_backward_time_rejected(self):
        with self.assertRaises(effects.TimelineEffectsError):
            self.process(30, previous=60)

    def test_30_negative_time_rejected(self):
        with self.assertRaises(calendar_engine.CalendarEngineError):
            self.process(-1)

    def test_31_transaction_rollback(self):
        self.create_event(30)
        self.create_quest(60)

        original_events = self.get_events()
        original_quests = self.get_quests()

        with self.assertRaises(RuntimeError):
            with db() as conn:
                story = self.locked_story(conn)

                effects.process_timeline_effects(
                    conn,
                    story,
                    0,
                    120,
                    2,
                )

                raise RuntimeError(
                    "Intentional transaction rollback"
                )

        self.assertEqual(self.get_events(), original_events)
        self.assertEqual(self.get_quests(), original_quests)

    def test_32_failure_during_processing(self):
        self.create_event(30)
        self.create_quest(60)

        original_events = self.get_events()
        original_quests = self.get_quests()

        with patch.object(
            quests,
            "change_quest_status",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.process(120)

        self.assertEqual(self.get_events(), original_events)
        self.assertEqual(self.get_quests(), original_quests)

    def test_33_public_data_hides_undo(self):
        self.create_event(30)
        self.create_quest(30)

        result = self.process(60)

        public = effects.public_timeline_effects(result)

        self.assertNotIn("undo", public)
        self.assertEqual(len(public["effects"]), 2)

        serialized = json.dumps(
            public,
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn("restore_timed_event", serialized)
        self.assertNotIn("restore_expired_quest", serialized)

    def test_34_ai_context(self):
        self.create_event(30)
        self.create_quest(60)

        result = self.process(90)

        context = effects.build_effect_context(
            result["effects"]
        )

        self.assertEqual(context["total"], 2)
        self.assertEqual(context["included"], 2)
        self.assertEqual(context["omitted"], 0)

        self.assertEqual(
            context["effects"][0]["type"],
            "event_occurred",
        )

        self.assertEqual(
            context["effects"][1]["type"],
            "quest_expired",
        )

    def test_35_limited_ai_context(self):
        for number in range(15):
            self.create_event(
                number + 1,
                f"Событие номер {number + 1}",
            )

        result = self.process(60)

        context = effects.build_effect_context(
            result["effects"]
        )

        self.assertEqual(context["total"], 15)
        self.assertEqual(context["included"], 12)
        self.assertEqual(context["omitted"], 3)

    def test_36_disabled_game_time(self):
        self.create_event(30)
        self.create_quest(30)

        with patch.object(config, "FEATURE_GAME_TIME", False):
            result = self.process(60)

        self.assertEqual(result["effects"], [])

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_37_disabled_quests(self):
        self.create_event(30)
        self.create_quest(30)

        with patch.object(config, "FEATURE_QUESTS", False):
            result = self.process(60)

        self.assertEqual(len(result["effects"]), 1)

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_38_story_isolation(self):
        self.create_event(30)
        self.create_quest(30)

        original_story_id = self.story_id

        another = stories.create_story(
            self.user_id,
            title="Независимый игровой мир",
            genre="fantasy",
        )

        self.story_id = another["id"]

        self.create_event(30)
        self.create_quest(30)

        self.process(60)

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

        self.story_id = original_story_id

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_39_tampered_journal_rolls_back(self):
        self.create_event(30)
        self.create_quest(60)

        result = self.process(90)

        journal = deepcopy(result["undo"])

        journal[0]["event_id"] = str(uuid4())

        with self.assertRaises(effects.TimelineEffectsError):
            self.undo(journal)

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

    def test_40_effects_information(self):
        info = effects.get_timeline_effects_info()

        self.assertEqual(info["version"], 1)
        self.assertTrue(info["automatic_events"])
        self.assertTrue(info["automatic_quest_expiration"])
        self.assertTrue(info["chronological_processing"])
        self.assertTrue(info["regeneration_rollback"])
        self.assertFalse(info["real_time_processing"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
