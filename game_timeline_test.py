import json
import os
import unittest

from copy import deepcopy
from unittest.mock import patch
from urllib.parse import urlsplit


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
        raise RuntimeError("Isolated test database required.")


check_test_environment()

import auth
import events
import game_timeline as timeline
import quests
import snapshots
import stories
import world_changes
import world_scene

from database import (
    close_database,
    db,
    initialize_database,
    open_database,
)
from scene_test import sample_scene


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
            "Изменение игрового мира произошло во время сцены."
        ),
    }


def make_scene(elapsed=15, changes=None):
    data = sample_scene()

    data["elapsed_minutes"] = elapsed
    data["world_changes"] = changes or []

    return world_scene.parse_world_scene(data)


class GameTimelineTests(unittest.TestCase):

    counter = 1_100_000_000

    def setUp(self):
        type(self).counter += 1
        self.user_id = type(self).counter

        auth.register_user({
            "id": self.user_id,
            "first_name": "Игрок",
            "username": f"gameclock_{self.user_id}",
            "language_code": "ru",
        })

        with db() as conn:
            conn.execute(
                "UPDATE rpg_users "
                "SET access_granted = TRUE, "
                "is_blocked = FALSE, blocked_until = NULL "
                "WHERE telegram_id = %s",
                (self.user_id,),
            )

        self.story = stories.create_story(
            self.user_id,
            title="Испытание игрового времени",
            genre="historical",
        )

        self.story_id = self.story["id"]

        self.story["world_settings"] = {
            **self.story["world_settings"],
            "calendar_start": "1941-06-22T03:45",
        }

    def lock_story(self, conn):
        return stories.require_story(
            conn,
            self.user_id,
            self.story_id,
            lock=True,
        )

    def make_snapshot(self, story=None):
        if story is None:
            story = self.story

        snapshot = snapshots.create_turn_snapshot(
            story,
            {"story": {"title": story["title"]}},
        )

        prepared = {
            "enabled": True,
            "settings": deepcopy(story["world_settings"]),
            "context": {},
        }

        return timeline.prepare_timeline_snapshot(
            story,
            snapshot,
            prepared,
        )

    def create_event(self, delay=60, title="Отправление поезда"):
        with db() as conn:
            story = self.lock_story(conn)

            return events.schedule_event(
                conn,
                story,
                title,
                delay,
                description="Поезд отправляется со станции.",
                event_type="departure",
                turn_number=1,
            )

    def create_quest(self, deadline=60):
        with db() as conn:
            story = self.lock_story(conn)

            return quests.create_quest(
                conn,
                story,
                "Успеть на поезд",
                description="Необходимо прибыть вовремя.",
                deadline_game_minutes=deadline,
                active=True,
                turn_number=1,
            )

    def process(
        self,
        scene,
        snapshot,
        story=None,
        regenerated=False,
    ):
        if story is None:
            story = self.story

        with db() as conn:
            self.lock_story(conn)

            return timeline.process_game_timeline(
                conn,
                story,
                scene,
                snapshot,
                regenerated=regenerated,
            )

    def after_turn(self, result):
        story = deepcopy(self.story)

        story["total_turns"] = 1
        story["revision"] = 1
        story["game_minutes"] = result["clock"]["game_minutes"]
        story["game_time"] = result["clock"]["game_time"]
        story["world_state"] = deepcopy(result["world_state"])
        story["world_settings"] = deepcopy(
            result["world_settings"]
        )

        return story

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

    def test_01_historical_start(self):
        story = deepcopy(self.story)

        story["world_settings"].pop("calendar_start")

        settings = timeline.resolve_settings(
            story,
            "Начинай 1941 год, 22 июня, 03:45.",
            True,
        )

        self.assertEqual(
            settings["calendar_start"],
            "1941-06-22T03:45",
        )

    def test_02_calendar_progression(self):
        snapshot = self.make_snapshot()

        result = self.process(
            make_scene(15),
            snapshot,
        )

        self.assertEqual(
            result["clock"]["game_minutes"],
            15,
        )

        self.assertEqual(
            result["clock"]["calendar"]["current"]["time"],
            "04:00",
        )

    def test_03_server_time_overrides_ai(self):
        snapshot = self.make_snapshot()

        scene = make_scene(30)

        scene = scene.model_copy(
            update={"game_time": "1 января 2099 года"}
        )

        result = self.process(scene, snapshot)

        self.assertIn(
            "04:15",
            result["scene"].game_time,
        )

        self.assertNotIn(
            "2099",
            result["scene"].game_time,
        )

    def test_04_fantasy_time_compatibility(self):
        story = deepcopy(self.story)

        story["world_settings"].pop("calendar_start")

        snapshot = self.make_snapshot(story)

        scene = make_scene(15).model_copy(
            update={"game_time": "Ночь серебряной луны"}
        )

        result = self.process(scene, snapshot, story)

        self.assertFalse(result["clock"]["calendar_enabled"])

        self.assertEqual(
            result["scene"].game_time,
            "Ночь серебряной луны",
        )

    def test_05_snapshot_contains_calendar(self):
        snapshot = self.make_snapshot()

        self.assertEqual(
            snapshot["timeline_settings"]["calendar_start"],
            "1941-06-22T03:45",
        )

        self.assertEqual(snapshot["timeline_undo"], [])

    def test_06_pending_event_countdown(self):
        self.create_event(60)

        result = self.process(
            make_scene(15),
            self.make_snapshot(),
        )

        self.assertEqual(
            result["nearest_event"]["remaining_minutes"],
            45,
        )

        self.assertEqual(
            result["scene"].next_event,
            "Отправление поезда",
        )

    def test_07_event_occurs(self):
        self.create_event(60)

        result = self.process(
            make_scene(90),
            self.make_snapshot(),
        )

        self.assertEqual(
            result["effects"]["summary"]["occurred_events"],
            1,
        )

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

    def test_08_quest_expires(self):
        self.create_quest(60)

        result = self.process(
            make_scene(90),
            self.make_snapshot(),
        )

        self.assertEqual(
            result["effects"]["summary"]["expired_quests"],
            1,
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "failed",
        )

    def test_09_multiple_consequences(self):
        self.create_event(30)
        self.create_quest(60)

        result = self.process(
            make_scene(90),
            self.make_snapshot(),
        )

        self.assertEqual(
            result["effects"]["summary"]["total"],
            2,
        )

        self.assertEqual(
            len(result["world_state"]["timeline_consequences"]),
            2,
        )

    def test_10_create_event_from_scene(self):
        change = operation(
            "schedule_event",
            "Прибытие подкрепления",
            90,
        )

        result = self.process(
            make_scene(15, [change]),
            self.make_snapshot(),
        )

        self.assertEqual(
            result["nearest_event"]["remaining_minutes"],
            90,
        )

        self.assertEqual(
            self.get_events()[0]["scheduled_game_minutes"],
            105,
        )

    def test_11_create_quest_from_scene(self):
        change = operation(
            "add_quest",
            "Доставить письмо",
            120,
        )

        self.process(
            make_scene(15, [change]),
            self.make_snapshot(),
        )

        self.assertEqual(
            self.get_quests()[0]["deadline_game_minutes"],
            135,
        )

    def test_12_regeneration_restores_time(self):
        snapshot = self.make_snapshot()

        first = self.process(
            make_scene(90),
            snapshot,
        )

        story = self.after_turn(first)

        replacement = self.process(
            make_scene(10),
            snapshot,
            story,
            regenerated=True,
        )

        self.assertEqual(
            replacement["clock"]["game_minutes"],
            10,
        )

        self.assertEqual(
            replacement["clock"]["calendar"]["current"]["time"],
            "03:55",
        )

    def test_13_regeneration_restores_event(self):
        self.create_event(60)

        snapshot = self.make_snapshot()

        first = self.process(
            make_scene(90),
            snapshot,
        )

        replacement = self.process(
            make_scene(15),
            snapshot,
            self.after_turn(first),
            regenerated=True,
        )

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            replacement["nearest_event"]["remaining_minutes"],
            45,
        )

    def test_14_regeneration_restores_quest(self):
        self.create_quest(60)

        snapshot = self.make_snapshot()

        first = self.process(
            make_scene(90),
            snapshot,
        )

        self.process(
            make_scene(15),
            snapshot,
            self.after_turn(first),
            regenerated=True,
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_15_combined_regeneration(self):
        self.create_event(60)
        self.create_quest(60)

        snapshot = self.make_snapshot()

        changes = [
            operation(
                "schedule_event",
                "Вторая встреча",
                120,
            ),
            operation(
                "add_quest",
                "Найти гостиницу",
                180,
            ),
        ]

        first = self.process(
            make_scene(90, changes),
            snapshot,
        )

        self.assertEqual(len(self.get_events()), 2)
        self.assertEqual(len(self.get_quests()), 2)

        self.process(
            make_scene(10),
            snapshot,
            self.after_turn(first),
            regenerated=True,
        )

        self.assertEqual(len(self.get_events()), 1)
        self.assertEqual(len(self.get_quests()), 1)

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_16_repeated_regeneration(self):
        self.create_event(60)

        snapshot = self.make_snapshot()

        first = self.process(
            make_scene(90),
            snapshot,
        )

        second = self.process(
            make_scene(15),
            snapshot,
            self.after_turn(first),
            regenerated=True,
        )

        third = self.process(
            make_scene(120),
            snapshot,
            self.after_turn(second),
            regenerated=True,
        )

        self.assertEqual(
            third["clock"]["game_minutes"],
            120,
        )

        self.assertEqual(len(self.get_events()), 1)

        self.assertEqual(
            self.get_events()[0]["status"],
            "completed",
        )

    def test_17_transaction_rollback(self):
        self.create_event(60)
        self.create_quest(60)

        original_events = self.get_events()
        original_quests = self.get_quests()

        with patch.object(
            world_changes,
            "apply_world_changes",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.process(
                    make_scene(90),
                    self.make_snapshot(),
                )

        self.assertEqual(self.get_events(), original_events)
        self.assertEqual(self.get_quests(), original_quests)

    def test_18_failed_regeneration_preserves_state(self):
        self.create_event(60)
        self.create_quest(60)

        snapshot = self.make_snapshot()

        first = self.process(
            make_scene(90),
            snapshot,
        )

        original_events = self.get_events()
        original_quests = self.get_quests()

        with patch.object(
            world_changes,
            "apply_world_changes",
            side_effect=RuntimeError("Intentional failure"),
        ):
            with self.assertRaises(RuntimeError):
                self.process(
                    make_scene(15),
                    snapshot,
                    self.after_turn(first),
                    regenerated=True,
                )

        self.assertEqual(self.get_events(), original_events)
        self.assertEqual(self.get_quests(), original_quests)

    def test_19_ai_context(self):
        self.create_event(60)
        self.create_quest(90)

        with db() as conn:
            self.lock_story(conn)

            prepared = timeline.build_generation_timeline(
                conn,
                self.story,
                "Начинай историю.",
                True,
            )

        context = prepared["context"]

        self.assertTrue(context["calendar_enabled"])

        self.assertEqual(
            context["current"]["iso"],
            "1941-06-22T03:45",
        )

        self.assertEqual(len(context["pending_events"]), 1)
        self.assertEqual(len(context["quest_deadlines"]), 1)

    def test_20_context_preserves_original(self):
        context = {"story": {"title": "Моя история"}}

        original = deepcopy(context)

        prepared = {
            "enabled": True,
            "context": {
                "current": {
                    "formatted": "22 июня 1941 года, 03:45",
                },
            },
        }

        result = timeline.attach_timeline_context(
            context,
            prepared,
        )

        self.assertEqual(context, original)
        self.assertIn("timeline", result)

    def test_21_consequences_in_next_context(self):
        self.create_event(60)

        first = self.process(
            make_scene(90),
            self.make_snapshot(),
        )

        story = self.after_turn(first)

        with db() as conn:
            self.lock_story(conn)

            prepared = timeline.build_generation_timeline(
                conn,
                story,
                "Продолжаю путь.",
                False,
            )

        recent = prepared["context"]["recent_consequences"]

        self.assertEqual(len(recent), 1)
        self.assertEqual(recent[0]["type"], "event_occurred")

    def test_22_public_data_hides_internal_state(self):
        self.create_event(30)

        result = self.process(
            make_scene(60),
            self.make_snapshot(),
        )

        public = timeline.public_game_timeline(result)

        serialized = json.dumps(
            public,
            ensure_ascii=False,
            allow_nan=False,
        )

        self.assertNotIn("timeline_undo", serialized)
        self.assertNotIn("world_undo", serialized)
        self.assertNotIn("restore_timed_event", serialized)
        self.assertNotIn("world_settings", public)

    def test_23_midnight_transition(self):
        story = deepcopy(self.story)

        story["world_settings"]["calendar_start"] = (
            "2026-12-31T23:50"
        )

        result = self.process(
            make_scene(20),
            self.make_snapshot(story),
            story,
        )

        self.assertTrue(result["transition"]["day_changed"])
        self.assertTrue(result["transition"]["year_changed"])

        self.assertEqual(
            result["clock"]["calendar"]["current"]["iso"],
            "2027-01-01T00:10",
        )

    def test_24_invalid_snapshot_rejected(self):
        snapshot = self.make_snapshot()

        snapshot["story_id"] = "incorrect-story"

        with self.assertRaises(timeline.GameTimelineError):
            self.process(
                make_scene(15),
                snapshot,
            )

    def test_25_snapshot_json_roundtrip(self):
        self.create_event(30)
        self.create_quest(60)

        snapshot = self.make_snapshot()

        first = self.process(
            make_scene(90),
            snapshot,
        )

        restored = json.loads(
            json.dumps(
                snapshot,
                ensure_ascii=False,
                allow_nan=False,
            )
        )

        self.process(
            make_scene(15),
            restored,
            self.after_turn(first),
            regenerated=True,
        )

        self.assertEqual(
            self.get_events()[0]["status"],
            "pending",
        )

        self.assertEqual(
            self.get_quests()[0]["status"],
            "active",
        )

    def test_26_zero_elapsed_minutes(self):
        self.create_event(60)

        result = self.process(
            make_scene(0),
            self.make_snapshot(),
        )

        self.assertEqual(
            result["clock"]["game_minutes"],
            0,
        )

        self.assertEqual(
            result["nearest_event"]["remaining_minutes"],
            60,
        )

    def test_27_engine_information(self):
        info = timeline.get_game_timeline_info()

        self.assertEqual(info["version"], 1)
        self.assertTrue(info["calendar_integration"])
        self.assertTrue(info["regeneration_rollback"])
        self.assertFalse(info["offline_time_progression"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
