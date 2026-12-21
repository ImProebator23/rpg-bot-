import unittest
from unittest.mock import patch
from uuid import uuid4

import api_account_test as fixtures

import api_app
import api_world
import api_world_data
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


class WorldAPITests(unittest.TestCase):
    counter = 2_200_000_000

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
            title="Мир для проверки API",
            genre="historical",
        )

        self.story_id = self.story["id"]
        self.base = f"/api/stories/{self.story_id}/world"
        self.game = f"/api/stories/{self.story_id}/game"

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

    def read(self, section):
        return self.success(
            self.get(f"{self.base}/{section}")
        )

    def start(self, changes=None, elapsed=15):
        self.generator.return_value = make_result(
            elapsed=elapsed,
            changes=changes,
        )

        return self.success(
            self.post(
                f"{self.game}/start",
                {
                    "request_id": str(uuid4()),
                    "action": START_ACTION,
                },
            )
        )

    def continue_turn(self, changes=None, elapsed=30):
        current = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.generator.return_value = make_result(
            elapsed=elapsed,
            changes=changes,
        )

        return self.success(
            self.post(
                f"{self.game}/action",
                {
                    "request_id": str(uuid4()),
                    "action": "Продолжаю путь.",
                    "expected_revision": current["revision"],
                },
            )
        )

    def regenerate(self, changes=None, elapsed=5):
        current = stories.get_story(
            self.user_id,
            self.story_id,
        )

        self.generator.return_value = make_result(
            elapsed=elapsed,
            changes=changes,
        )

        return self.success(
            self.post(
                f"{self.game}/regenerate",
                {
                    "request_id": str(uuid4()),
                    "expected_revision": current["revision"],
                },
            )
        )

    def prepare_world(self):
        return self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
            operation("add_item", "Вода", 5),
            operation("add_quest", "Найти письмо", 120),
            operation("schedule_event", "Встреча", 60),
        ])

    def foreign_story(self):
        foreign_id = self.user_id + 10_000_000
        self.grant_access(foreign_id)

        return stories.create_story(
            foreign_id,
            title="Чужая история",
        )

    def test_world_api_information(self):
        info = api_world.get_world_api_info()

        self.assertEqual(info["route_count"], 8)
        self.assertEqual(info["relationship_metrics"], 6)
        self.assertTrue(info["read_only"])
        self.assertTrue(info["ownership_required"])
        self.assertFalse(info["client_world_changes_allowed"])

    def test_world_data_information(self):
        info = api_world_data.get_world_data_info()

        self.assertTrue(info["owner_validation"])
        self.assertTrue(info["pagination"])
        self.assertTrue(info["calendar_support"])
        self.assertFalse(info["private_ai_context"])
        self.assertFalse(info["private_undo_journals"])

    def test_application_registration(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["game_routes"], 35)
        self.assertIn("world", info["modules"])
        self.assertIn("game", info["modules"])
        self.assertIn("stories", info["modules"])
        self.assertIn("account", info["modules"])

    def test_registration_is_idempotent(self):
        app = api_app.create_api_app()
        before = api_app.get_registered_api_routes(app)

        api_app.register_game_api(app)
        api_world.register_world_routes(app)

        after = api_app.get_registered_api_routes(app)

        self.assertEqual(before, after)

    def test_all_world_routes_registered(self):
        registered = api_app.get_registered_api_routes(
            self.app
        )

        for method, path in api_world.WORLD_ROUTES:
            with self.subTest(path=path):
                self.assertTrue(
                    any(
                        route["path"] == path
                        and method in route["methods"]
                        for route in registered
                    )
                )

    def test_empty_world(self):
        sections = (
            "characters",
            "relationships",
            "inventory",
            "quests",
            "events",
            "memories",
        )

        for section in sections:
            with self.subTest(section=section):
                data = self.read(section)

                self.assertEqual(data["items"], [])
                self.assertEqual(data["total"], 0)
                self.assertEqual(data["revision"], 0)
                self.assertFalse(data["has_more"])

    def test_empty_calendar(self):
        data = self.read("calendar")

        self.assertEqual(data["game_minutes"], 0)
        self.assertFalse(data["calendar_enabled"])
        self.assertIsNone(data["calendar"])
        self.assertIsNone(data["nearest_event"])
        self.assertFalse(data["automatic_time_passage"])

    def test_character_list(self):
        self.prepare_world()
        data = self.read("characters")

        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["name"], "Алиса")
        self.assertEqual(
            data["items"][0]["character_type"],
            "npc",
        )
        self.assertTrue(data["items"][0]["is_alive"])
        self.assertFalse(data["items"][0]["is_player"])

    def test_character_card(self):
        self.prepare_world()

        characters = self.read("characters")
        character_id = characters["items"][0]["id"]

        data = self.read(f"characters/{character_id}")

        self.assertEqual(data["character"]["name"], "Алиса")
        self.assertEqual(data["relationship"]["trust"], 5)
        self.assertEqual(
            data["relationship"]["character_id"],
            character_id,
        )

    def test_player_card(self):
        import characters

        characters.create_initial_character(
            self.user_id,
            self.story_id,
            "Александр",
            character_type="player",
            age=25,
            occupation="Врач",
        )

        listing = self.read("characters")
        player = listing["items"][0]

        self.assertTrue(player["is_player"])
        self.assertEqual(player["age"], 25)
        self.assertEqual(player["occupation"], "Врач")

        data = self.read(f"characters/{player['id']}")

        self.assertIsNone(data["relationship"])

    def test_character_not_found(self):
        self.failure(
            self.get(f"{self.base}/characters/{uuid4()}"),
            404,
        )

    def test_invalid_character_identifier(self):
        self.failure(
            self.get(f"{self.base}/characters/not-a-uuid"),
            400,
        )

    def test_character_private_fields_hidden(self):
        self.prepare_world()

        listing = self.read("characters")
        character_id = listing["items"][0]["id"]

        data = self.read(f"characters/{character_id}")
        character = data["character"]

        for field in (
            "knowledge",
            "attributes",
            "personality",
            "biography",
            "story_id",
            "owner_id",
        ):
            self.assertNotIn(field, character)

        self.assertNotIn(
            "important_events",
            data["relationship"],
        )

        self.assertNotIn(
            "relationship_notes",
            data["relationship"],
        )

    def test_active_character_filter(self):
        self.prepare_world()

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_characters
                SET is_active = FALSE
                WHERE story_id = %s
                """,
                (self.story_id,),
            )

        all_characters = self.read("characters")
        active = self.read("characters?active_only=true")

        self.assertEqual(all_characters["total"], 1)
        self.assertEqual(active["total"], 0)

    def test_relationship_metrics(self):
        self.start([
            operation("add_npc", "Алиса", 1),
            operation("change_trust", "Алиса", 5),
            operation("change_respect", "Алиса", 4),
            operation("change_sympathy", "Алиса", 3),
            operation("change_affection", "Алиса", 2),
            operation("change_hostility", "Алиса", 1),
            operation("change_jealousy", "Алиса", 6),
        ])

        data = self.read("relationships")
        relation = data["items"][0]

        self.assertEqual(data["total"], 1)
        self.assertEqual(relation["trust"], 5)
        self.assertEqual(relation["respect"], 4)
        self.assertEqual(relation["sympathy"], 3)
        self.assertEqual(relation["affection"], 2)
        self.assertEqual(relation["hostility"], 1)
        self.assertEqual(relation["jealousy"], 6)
        self.assertEqual(len(data["metrics"]), 6)

    def test_relationship_changes_after_turn(self):
        self.prepare_world()

        self.continue_turn([
            operation("change_trust", "Алиса", 4),
        ])

        relation = self.read("relationships")["items"][0]

        self.assertEqual(relation["trust"], 9)

    def test_inventory(self):
        self.prepare_world()

        data = self.read("inventory")
        item = data["items"][0]

        self.assertEqual(data["total"], 1)
        self.assertEqual(item["name"], "Вода")
        self.assertEqual(item["quantity"], 5)
        self.assertEqual(data["summary"]["total_quantity"], 5)
        self.assertEqual(data["summary"]["slots_used"], 1)
        self.assertNotIn("properties", item)

    def test_inventory_value_and_weight(self):
        import inventory

        inventory.add_initial_item(
            self.user_id,
            self.story_id,
            "Аптечка",
            quantity=2,
            weight=2,
            price=50,
            durability=80,
        )

        data = self.read("inventory")
        item = data["items"][0]

        self.assertEqual(float(item["total_weight"]), 4.0)
        self.assertEqual(float(item["total_value"]), 100.0)
        self.assertEqual(item["durability"], 80)
        self.assertFalse(item["is_broken"])

    def test_inventory_consumption(self):
        self.prepare_world()

        self.continue_turn([
            operation("consume_item", "Вода", 2),
        ])

        data = self.read("inventory")

        self.assertEqual(data["items"][0]["quantity"], 3)
        self.assertEqual(data["summary"]["total_quantity"], 3)

    def test_inventory_removed_at_zero(self):
        self.prepare_world()

        self.continue_turn([
            operation("consume_item", "Вода", 5),
        ])

        data = self.read("inventory")

        self.assertEqual(data["total"], 0)
        self.assertEqual(data["items"], [])

    def test_inventory_pagination(self):
        self.start([
            operation("add_item", "Вода", 5),
            operation("add_item", "Хлеб", 3),
            operation("add_item", "Карта", 1),
        ])

        first = self.read("inventory?limit=2&offset=0")
        last = self.read("inventory?limit=2&offset=2")

        self.assertEqual(first["total"], 3)
        self.assertEqual(len(first["items"]), 2)
        self.assertTrue(first["has_more"])
        self.assertEqual(len(last["items"]), 1)
        self.assertFalse(last["has_more"])

        first_ids = {
            item["id"] for item in first["items"]
        }

        self.assertNotIn(last["items"][0]["id"], first_ids)
        self.assertEqual(first["summary"]["total_quantity"], 9)

    def test_quest_list(self):
        self.prepare_world()

        data = self.read("quests")
        quest = data["items"][0]

        self.assertEqual(data["total"], 1)
        self.assertEqual(quest["title"], "Найти письмо")
        self.assertEqual(quest["status"], "active")
        self.assertEqual(quest["progress"], 0)
        self.assertEqual(quest["deadline_game_minutes"], 135)
        self.assertEqual(
            quest["countdown"]["remaining_minutes"],
            120,
        )
        self.assertNotIn("rewards", quest)

    def test_quest_progress(self):
        self.prepare_world()

        self.continue_turn([
            operation("quest_progress", "Найти письмо", 50),
        ])

        quest = self.read("quests")["items"][0]

        self.assertEqual(quest["progress"], 50)
        self.assertEqual(
            quest["countdown"]["remaining_minutes"],
            90,
        )

    def test_completed_quest(self):
        self.prepare_world()

        self.continue_turn([
            operation("complete_quest", "Найти письмо", 100),
        ])

        completed = self.read("quests?status=completed")
        active = self.read("quests?status=active")

        self.assertEqual(completed["total"], 1)
        self.assertEqual(active["total"], 0)
        self.assertEqual(completed["items"][0]["progress"], 100)
        self.assertIsNone(completed["items"][0]["countdown"])

    def test_expired_quest(self):
        self.prepare_world()
        self.continue_turn(elapsed=150)

        failed = self.read("quests?status=failed")

        self.assertEqual(failed["total"], 1)
        self.assertEqual(failed["items"][0]["status"], "failed")

    def test_pending_event(self):
        self.prepare_world()

        data = self.read("events")
        event = data["items"][0]

        self.assertEqual(data["total"], 1)
        self.assertEqual(event["title"], "Встреча")
        self.assertEqual(event["scheduled_game_minutes"], 75)
        self.assertEqual(
            event["countdown"]["remaining_minutes"],
            60,
        )
        self.assertNotIn("event_data", event)

    def test_completed_event(self):
        self.prepare_world()
        self.continue_turn(elapsed=60)

        pending = self.read("events")
        completed = self.read("events?status=completed")

        self.assertEqual(pending["total"], 0)
        self.assertEqual(completed["total"], 1)
        self.assertIsNone(completed["items"][0]["countdown"])

    def test_memories(self):
        self.prepare_world()

        data = self.read("memories")

        self.assertGreaterEqual(data["total"], 1)

        for memory in data["items"]:
            self.assertIn("content", memory)
            self.assertIn("importance", memory)
            self.assertNotIn("tags", memory)
            self.assertNotIn("last_used_at", memory)

    def test_pinned_memories(self):
        self.prepare_world()

        memories = self.read("memories")
        memory_id = memories["items"][0]["id"]

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_memories
                SET is_pinned = TRUE
                WHERE id = %s AND story_id = %s
                """,
                (memory_id, self.story_id),
            )

        data = self.read("memories?pinned_only=true")

        self.assertEqual(data["total"], 1)
        self.assertTrue(data["items"][0]["is_pinned"])

    def test_inactive_memories_hidden(self):
        self.prepare_world()

        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_memories
                SET is_active = FALSE
                WHERE story_id = %s
                """,
                (self.story_id,),
            )

        data = self.read("memories")

        self.assertEqual(data["total"], 0)

    def test_historical_calendar(self):
        self.prepare_world()

        data = self.read("calendar")

        self.assertTrue(data["calendar_enabled"])
        self.assertEqual(data["game_minutes"], 15)
        self.assertEqual(data["calendar"]["current"]["year"], 1941)
        self.assertEqual(data["calendar"]["current"]["month"], 6)
        self.assertEqual(data["calendar"]["current"]["day"], 22)
        self.assertEqual(data["calendar"]["current"]["hour"], 4)
        self.assertEqual(data["calendar"]["current"]["minute"], 0)

    def test_calendar_nearest_events(self):
        self.prepare_world()

        data = self.read("calendar")

        self.assertEqual(
            data["nearest_event"]["title"],
            "Встреча",
        )

        self.assertEqual(
            data["nearest_quest_deadline"]["title"],
            "Найти письмо",
        )

    def test_calendar_does_not_advance_on_read(self):
        self.prepare_world()

        first = self.read("calendar")
        second = self.read("calendar")

        self.assertEqual(first["game_minutes"], 15)
        self.assertEqual(first["game_minutes"], second["game_minutes"])
        self.assertEqual(first["revision"], second["revision"])
        self.assertEqual(first["calendar"], second["calendar"])

    def test_regeneration_updates_world(self):
        self.prepare_world()

        self.continue_turn([
            operation("consume_item", "Вода", 2),
            operation("change_trust", "Алиса", 3),
        ])

        self.regenerate([
            operation("consume_item", "Вода", 1),
            operation("change_trust", "Алиса", 1),
        ])

        inventory = self.read("inventory")
        relations = self.read("relationships")
        calendar = self.read("calendar")

        self.assertEqual(inventory["items"][0]["quantity"], 4)
        self.assertEqual(relations["items"][0]["trust"], 6)
        self.assertEqual(calendar["game_minutes"], 20)
        self.assertEqual(calendar["revision"], 3)

    def test_regeneration_restores_event(self):
        self.prepare_world()
        self.continue_turn(elapsed=90)

        self.assertEqual(self.read("events")["total"], 0)

        self.regenerate(elapsed=5)

        events = self.read("events")

        self.assertEqual(events["total"], 1)
        self.assertEqual(
            events["items"][0]["countdown"]["remaining_minutes"],
            55,
        )

    def test_no_authentication(self):
        response = self.client.get(f"{self.base}/inventory")
        self.failure(response, 401)

    def test_foreign_world_denied(self):
        foreign = self.foreign_story()

        sections = (
            "characters",
            "relationships",
            "inventory",
            "quests",
            "events",
            "memories",
            "calendar",
        )

        for section in sections:
            with self.subTest(section=section):
                response = self.get(
                    f"/api/stories/{foreign['id']}/world/{section}"
                )

                self.failure(response, 404)

    def test_foreign_character_card_denied(self):
        self.prepare_world()

        character = self.read("characters")["items"][0]
        foreign = self.foreign_story()

        response = self.get(
            f"/api/stories/{foreign['id']}/world/"
            f"characters/{character['id']}"
        )

        self.failure(response, 404)

    def test_character_from_another_own_story_denied(self):
        self.prepare_world()

        character = self.read("characters")["items"][0]

        other = stories.create_story(
            self.user_id,
            title="Другая история",
        )

        response = self.get(
            f"/api/stories/{other['id']}/world/"
            f"characters/{character['id']}"
        )

        self.failure(response, 404)

    def test_deleted_story_denied(self):
        stories.delete_story(
            self.user_id,
            self.story_id,
        )

        self.failure(
            self.get(f"{self.base}/inventory"),
            404,
        )

    def test_archived_story_readable(self):
        self.prepare_world()

        stories.set_archived(
            self.user_id,
            self.story_id,
            True,
        )

        data = self.read("inventory")

        self.assertTrue(data["archived"])
        self.assertEqual(data["total"], 1)

    def test_invalid_pagination(self):
        invalid = (
            "limit=0",
            "limit=101",
            "limit=-1",
            "offset=-1",
            "offset=1000001",
            "limit=abc",
            "limit=1&limit=2",
        )

        for parameters in invalid:
            with self.subTest(parameters=parameters):
                response = self.get(
                    f"{self.base}/inventory?{parameters}"
                )

                self.failure(response, 400)

    def test_unknown_parameters_rejected(self):
        self.failure(
            self.get(f"{self.base}/inventory?owner_id=123"),
            400,
        )

        self.failure(
            self.get(f"{self.base}/calendar?advance=500"),
            400,
        )

    def test_invalid_filters(self):
        invalid = (
            "characters?active_only=yes",
            "memories?pinned_only=1",
            "quests?status=unknown",
            "events?status=unknown",
        )

        for section in invalid:
            with self.subTest(section=section):
                self.failure(
                    self.get(f"{self.base}/{section}"),
                    400,
                )

    def test_disabled_features(self):
        features = {
            "FEATURE_CHARACTERS": "characters",
            "FEATURE_RELATIONSHIPS": "relationships",
            "FEATURE_INVENTORY": "inventory",
            "FEATURE_QUESTS": "quests",
            "FEATURE_GAME_TIME": "calendar",
            "MEMORY_ENABLED": "memories",
        }

        for flag, section in features.items():
            with self.subTest(flag=flag):
                with patch.object(config, flag, False):
                    self.failure(
                        self.get(f"{self.base}/{section}"),
                        403,
                    )

    def test_disabled_relationships_hidden_in_card(self):
        self.prepare_world()

        character = self.read("characters")["items"][0]

        with patch.object(
            config,
            "FEATURE_RELATIONSHIPS",
            False,
        ):
            data = self.read(
                f"characters/{character['id']}"
            )

            self.assertIsNone(data["relationship"])

    def test_disabled_cloud_saves(self):
        with patch.object(config, "FEATURE_CLOUD_SAVES", False):
            self.failure(
                self.get(f"{self.base}/inventory"),
                403,
            )

    def test_world_is_read_only(self):
        self.prepare_world()

        for method in ("POST", "PATCH", "DELETE"):
            with self.subTest(method=method):
                response = self.client.open(
                    f"{self.base}/inventory",
                    method=method,
                    headers=self.headers,
                    json={"quantity": 999999},
                )

                self.assertEqual(response.status_code, 405)

        inventory = self.read("inventory")

        self.assertEqual(inventory["items"][0]["quantity"], 5)

    def test_reading_world_does_not_call_ai(self):
        self.prepare_world()
        calls = self.generator.call_count

        for section in (
            "characters",
            "relationships",
            "inventory",
            "quests",
            "events",
            "memories",
            "calendar",
        ):
            self.read(section)

        self.assertEqual(self.generator.call_count, calls)

    def test_world_private_data_hidden(self):
        self.prepare_world()

        forbidden = (
            "world_settings",
            "world_state",
            "player_state",
            "memory_summary",
            "world_undo",
            "timeline_undo",
            "before_turn",
            "request_hash",
            "owner_id",
            "event_data",
        )

        for section in (
            "characters",
            "relationships",
            "inventory",
            "quests",
            "events",
            "memories",
            "calendar",
        ):
            response = self.get(f"{self.base}/{section}")

            self.success(response)
            text = response.get_data(as_text=True)

            for field in forbidden:
                self.assertNotIn(f'"{field}":', text)

    def test_no_store_response(self):
        response = self.get(f"{self.base}/calendar")

        self.success(response)

        self.assertIn(
            "no-store",
            response.headers.get("Cache-Control", ""),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
