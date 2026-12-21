import unittest
from unittest.mock import patch
from uuid import uuid4

import api_account_test as fixtures
import api_world_test as world_fixtures

import api_app
import api_savepoints
import api_branches
import config
import stories

from database import db
from game_calendar_test import operation


def setUpModule():
    fixtures.setUpModule()


def tearDownModule():
    fixtures.tearDownModule()


class SavepointAPITests(unittest.TestCase):
    counter = 2_300_000_000

    grant_access = fixtures.AccountAPITests.grant_access
    get = fixtures.AccountAPITests.get
    post = fixtures.AccountAPITests.post
    failure = fixtures.AccountAPITests.failure

    start = world_fixtures.WorldAPITests.start
    read = world_fixtures.WorldAPITests.read
    continue_turn = world_fixtures.WorldAPITests.continue_turn
    prepare_world = world_fixtures.WorldAPITests.prepare_world
    foreign_story = world_fixtures.WorldAPITests.foreign_story

    @classmethod
    def setUpClass(cls):
        cls.app = api_app.create_api_app()
        cls.app.config["TESTING"] = True

    def setUp(self):
        world_fixtures.WorldAPITests.setUp(self)

        self.root = f"/api/stories/{self.story_id}"
        self.saves = f"{self.root}/savepoints"
        self.recovery = f"{self.root}/recovery"
        self.branches = f"{self.root}/branches"

    def success(self, response, status=200):
        self.assertEqual(
            response.status_code,
            status,
            response.get_data(as_text=True),
        )

        payload = response.get_json()

        self.assertTrue(payload["success"])
        self.assertIn("request_id", payload)
        self.assertIn("data", payload)

        return payload["data"]

    def revision(self):
        story = stories.get_story(
            self.user_id,
            self.story_id,
        )

        return story["revision"]

    def patch_request(self, path, body):
        return self.client.patch(
            path,
            headers=self.headers,
            json=body,
        )

    def delete_request(self, path, body):
        return self.client.delete(
            path,
            headers=self.headers,
            json=body,
        )

    def create_save(
        self,
        title="Перед важным решением",
        description="Ручное сохранение.",
    ):
        response = self.post(
            self.saves,
            {
                "title": title,
                "description": description,
                "expected_revision": self.revision(),
            },
        )

        data = self.success(response, 201)

        self.assertTrue(data["created"])
        self.assertIn("achievements", data)

        return data["savepoint"]

    def listing(self):
        return self.success(self.get(self.saves))

    def save_id(self):
        listing = self.listing()
        self.assertGreater(listing["total"], 0)

        return listing["items"][0]["id"]

    def restore(self, savepoint_id):
        return self.success(
            self.post(
                f"{self.saves}/{savepoint_id}/restore",
                {
                    "expected_revision": self.revision(),
                    "confirmed": True,
                },
            )
        )

    def recovery_status(self):
        return self.success(self.get(self.recovery))

    def undo(self, recovery_id):
        return self.success(
            self.post(
                f"{self.recovery}/undo",
                {
                    "recovery_id": recovery_id,
                    "expected_revision": self.revision(),
                    "confirmed": True,
                },
            )
        )

    def create_branch(
        self,
        title="Другой путь",
        savepoint_id=None,
    ):
        body = {
            "title": title,
            "expected_revision": self.revision(),
        }

        if savepoint_id is not None:
            body["savepoint_id"] = savepoint_id

        return self.success(
            self.post(self.branches, body),
            201,
        )

    def prepare_restore(self):
        self.prepare_world()
        self.create_save()

        savepoint_id = self.save_id()

        self.continue_turn(
            changes=[
                operation("consume_item", "Вода", 2),
                operation("change_trust", "Алиса", 4),
            ],
            elapsed=90,
        )

        return savepoint_id

    def story_world(self, story_id, section):
        return self.success(
            self.get(
                f"/api/stories/{story_id}/world/{section}"
            )
        )

    def test_api_information(self):
        saves = api_savepoints.get_savepoints_api_info()
        branches = api_branches.get_branches_api_info()

        self.assertEqual(saves["route_count"], 9)
        self.assertEqual(branches["route_count"], 4)

        self.assertTrue(saves["restore_enabled"])
        self.assertTrue(saves["undo_last_restore"])
        self.assertTrue(saves["automatic_backup"])
        self.assertFalse(saves["client_snapshots_allowed"])

        self.assertTrue(branches["independent_progress"])
        self.assertTrue(branches["nested_branches"])
        self.assertFalse(branches["uses_ai_generation"])

    def test_application_information(self):
        info = api_app.get_application_api_info()

        self.assertGreaterEqual(info["version"], 5)
        self.assertGreaterEqual(info["game_routes"], 48)

        for module in (
            "account",
            "stories",
            "game",
            "world",
            "savepoints",
            "branches",
        ):
            self.assertIn(module, info["modules"])

    def test_routes_registered(self):
        routes = api_app.get_registered_api_routes(
            self.app
        )

        expected = (
            api_savepoints.SAVEPOINT_ROUTES
            + api_branches.BRANCH_ROUTES
        )

        for method, path in expected:
            with self.subTest(method=method, path=path):
                self.assertTrue(
                    any(
                        route["path"] == path
                        and method in route["methods"]
                        for route in routes
                    )
                )

    def test_repeated_registration(self):
        app = api_app.create_api_app()
        before = api_app.get_registered_api_routes(app)

        api_app.register_game_api(app)
        api_savepoints.register_savepoint_routes(app)
        api_branches.register_branch_routes(app)

        after = api_app.get_registered_api_routes(app)

        self.assertEqual(before, after)

    def test_empty_savepoint_list(self):
        data = self.listing()

        self.assertEqual(data["total"], 0)
        self.assertEqual(data["items"], [])
        self.assertEqual(data["slots_used"], 0)
        self.assertGreater(data["slots_available"], 0)

    def test_save_before_game_start_denied(self):
        response = self.post(
            self.saves,
            {
                "title": "Пустая история",
                "expected_revision": 0,
            },
        )

        self.failure(response)
        self.assertEqual(self.listing()["total"], 0)

    def test_create_savepoint(self):
        self.prepare_world()
        self.create_save()

        data = self.listing()

        self.assertEqual(data["total"], 1)
        self.assertEqual(data["slots_used"], 1)

        item = data["items"][0]

        self.assertEqual(item["title"], "Перед важным решением")
        self.assertEqual(item["turn_number"], 1)
        self.assertEqual(item["game_minutes"], 15)
        self.assertFalse(item["is_automatic"])

    def test_save_without_description(self):
        self.start()

        data = self.success(
            self.post(
                self.saves,
                {
                    "title": "Без описания",
                    "expected_revision": 1,
                },
            ),
            201,
        )

        self.assertTrue(data["created"])
        self.assertEqual(self.listing()["total"], 1)

    def test_savepoint_details(self):
        self.prepare_world()
        self.create_save()

        savepoint_id = self.save_id()

        details = self.success(
            self.get(f"{self.saves}/{savepoint_id}")
        )

        self.assertEqual(details["id"], savepoint_id)
        self.assertTrue(details["compatible"])
        self.assertGreater(details["size_bytes"], 0)
        self.assertIn("statistics", details)
        self.assertNotIn("snapshot", details)

    def test_multiple_savepoints(self):
        self.prepare_world()

        self.create_save(title="Первая точка")
        self.continue_turn()
        self.create_save(title="Вторая точка")

        data = self.listing()

        self.assertEqual(data["total"], 2)
        self.assertEqual(data["slots_used"], 2)

        titles = {
            item["title"] for item in data["items"]
        }

        self.assertEqual(
            titles,
            {"Первая точка", "Вторая точка"},
        )

    def test_savepoint_does_not_change_revision(self):
        self.prepare_world()

        before = self.revision()
        self.create_save()
        after = self.revision()

        self.assertEqual(before, after)

    def test_rename_savepoint(self):
        self.start()
        self.create_save()
        savepoint_id = self.save_id()

        data = self.success(
            self.patch_request(
                f"{self.saves}/{savepoint_id}",
                {
                    "title": "Новая контрольная точка",
                    "description": "Новое описание",
                },
            )
        )

        self.assertTrue(data["updated"])

        item = self.listing()["items"][0]

        self.assertEqual(
            item["title"],
            "Новая контрольная точка",
        )

        self.assertEqual(
            item["description"],
            "Новое описание",
        )

    def test_rename_preserves_description(self):
        self.start()
        self.create_save(description="Старое описание")
        savepoint_id = self.save_id()

        self.success(
            self.patch_request(
                f"{self.saves}/{savepoint_id}",
                {"title": "Другое название"},
            )
        )

        item = self.listing()["items"][0]

        self.assertEqual(
            item["description"],
            "Старое описание",
        )

    def test_delete_savepoint(self):
        self.start()
        self.create_save()
        savepoint_id = self.save_id()

        data = self.success(
            self.delete_request(
                f"{self.saves}/{savepoint_id}",
                {"confirmed": True},
            )
        )

        self.assertTrue(data["deleted"])
        self.assertEqual(self.listing()["total"], 0)

    def test_delete_requires_confirmation(self):
        self.start()
        self.create_save()
        savepoint_id = self.save_id()

        for value in (False, 1, "true", None):
            with self.subTest(value=value):
                response = self.delete_request(
                    f"{self.saves}/{savepoint_id}",
                    {"confirmed": value},
                )

                self.failure(response, 400)

        self.assertEqual(self.listing()["total"], 1)

    def test_invalid_savepoint_title(self):
        self.start()

        for title in ("", "   ", "А" * 101, 123, None):
            with self.subTest(title=title):
                response = self.post(
                    self.saves,
                    {
                        "title": title,
                        "expected_revision": 1,
                    },
                )

                self.failure(response, 400)

        self.assertEqual(self.listing()["total"], 0)

    def test_invalid_description(self):
        self.start()

        response = self.post(
            self.saves,
            {
                "title": "Сохранение",
                "description": "А" * 1001,
                "expected_revision": 1,
            },
        )

        self.failure(response, 400)

    def test_stale_save_revision(self):
        self.start()

        response = self.post(
            self.saves,
            {
                "title": "Устаревшее сохранение",
                "expected_revision": 0,
            },
        )

        self.failure(response, 409)
        self.assertEqual(self.listing()["total"], 0)

    def test_missing_revision(self):
        self.start()

        response = self.post(
            self.saves,
            {"title": "Нет версии"},
        )

        self.failure(response, 400)

    def test_invalid_revision_types(self):
        self.start()

        for revision in (True, -1, "1", None, 1.5):
            with self.subTest(revision=revision):
                response = self.post(
                    self.saves,
                    {
                        "title": "Ошибочная версия",
                        "expected_revision": revision,
                    },
                )

                self.failure(response, 400)

    def test_client_snapshot_rejected(self):
        self.start()

        response = self.post(
            self.saves,
            {
                "title": "Подмена состояния",
                "expected_revision": 1,
                "snapshot": {
                    "inventory": [],
                    "game_minutes": 999999,
                },
            },
        )

        self.failure(response, 400)
        self.assertEqual(self.listing()["total"], 0)

    def test_preview_restore(self):
        savepoint_id = self.prepare_restore()

        data = self.success(
            self.get(
                f"{self.saves}/{savepoint_id}/preview"
            )
        )

        self.assertEqual(
            data["current"]["turn_number"],
            2,
        )

        self.assertEqual(
            data["target"]["turn_number"],
            1,
        )

        self.assertTrue(data["automatic_backup"])
        self.assertTrue(data["confirmation_required"])
        self.assertTrue(data["will_replace_current_world"])
        self.assertEqual(self.revision(), 2)

    def test_restore_inventory_and_relationships(self):
        savepoint_id = self.prepare_restore()

        before = self.read("inventory")
        self.assertEqual(before["items"][0]["quantity"], 3)

        result = self.restore(savepoint_id)

        self.assertTrue(result["restored"])
        self.assertTrue(result["reload_required"])
        self.assertTrue(result["recovery_available"])

        inventory = self.read("inventory")
        relations = self.read("relationships")

        self.assertEqual(inventory["items"][0]["quantity"], 5)
        self.assertEqual(relations["items"][0]["trust"], 5)

    def test_restore_calendar(self):
        savepoint_id = self.prepare_restore()

        before = self.read("calendar")
        self.assertEqual(before["game_minutes"], 105)

        self.restore(savepoint_id)

        after = self.read("calendar")

        self.assertEqual(after["game_minutes"], 15)
        self.assertEqual(after["turn_number"], 1)
        self.assertEqual(after["revision"], 3)

    def test_restore_events_and_quests(self):
        savepoint_id = self.prepare_restore()

        self.assertEqual(self.read("events")["total"], 0)

        self.restore(savepoint_id)

        events = self.read("events")
        quests = self.read("quests")

        self.assertEqual(events["total"], 1)
        self.assertEqual(quests["total"], 1)

        self.assertEqual(
            events["items"][0]["countdown"]["remaining_minutes"],
            60,
        )

        self.assertEqual(
            quests["items"][0]["countdown"]["remaining_minutes"],
            120,
        )

    def test_restore_history(self):
        savepoint_id = self.prepare_restore()

        before = self.success(
            self.get(f"{self.root}/messages")
        )

        self.assertEqual(len(before["items"]), 4)

        self.restore(savepoint_id)

        after = self.success(
            self.get(f"{self.root}/messages")
        )

        self.assertEqual(len(after["items"]), 2)

    def test_restore_preserves_manual_savepoints(self):
        savepoint_id = self.prepare_restore()

        self.create_save(title="Вторая точка")
        self.restore(savepoint_id)

        self.assertEqual(self.listing()["total"], 2)

    def test_restore_requires_confirmation(self):
        savepoint_id = self.prepare_restore()

        response = self.post(
            f"{self.saves}/{savepoint_id}/restore",
            {
                "confirmed": False,
                "expected_revision": 2,
            },
        )

        self.failure(response, 400)
        self.assertEqual(self.revision(), 2)

    def test_restore_rejects_stale_revision(self):
        savepoint_id = self.prepare_restore()

        response = self.post(
            f"{self.saves}/{savepoint_id}/restore",
            {
                "confirmed": True,
                "expected_revision": 1,
            },
        )

        self.failure(response, 409)
        self.assertEqual(self.revision(), 2)

    def test_double_restore_request_rejected(self):
        savepoint_id = self.prepare_restore()

        body = {
            "confirmed": True,
            "expected_revision": 2,
        }

        path = f"{self.saves}/{savepoint_id}/restore"

        self.success(self.post(path, body))
        self.failure(self.post(path, body), 409)

        self.assertEqual(self.revision(), 3)

    def test_recovery_initially_unavailable(self):
        self.start()

        data = self.recovery_status()

        self.assertFalse(data["available"])
        self.assertIsNone(data["recovery"])

    def test_recovery_created(self):
        savepoint_id = self.prepare_restore()
        result = self.restore(savepoint_id)

        recovery = self.recovery_status()

        self.assertTrue(recovery["available"])

        self.assertEqual(
            recovery["recovery"]["id"],
            result["recovery_id"],
        )

        self.assertEqual(
            recovery["recovery"]["turn_number"],
            2,
        )

    def test_undo_restore(self):
        savepoint_id = self.prepare_restore()
        restored = self.restore(savepoint_id)

        result = self.undo(restored["recovery_id"])

        self.assertTrue(result["restored"])
        self.assertTrue(result["recovery"])
        self.assertTrue(result["reload_required"])

        inventory = self.read("inventory")
        relationships = self.read("relationships")
        calendar = self.read("calendar")

        self.assertEqual(inventory["items"][0]["quantity"], 3)
        self.assertEqual(relationships["items"][0]["trust"], 9)
        self.assertEqual(calendar["game_minutes"], 105)
        self.assertEqual(calendar["revision"], 4)

        self.assertFalse(self.recovery_status()["available"])

    def test_recovery_expires_after_new_turn(self):
        savepoint_id = self.prepare_restore()
        restored = self.restore(savepoint_id)

        self.continue_turn(elapsed=5)

        self.assertFalse(
            self.recovery_status()["available"]
        )

        response = self.post(
            f"{self.recovery}/undo",
            {
                "recovery_id": restored["recovery_id"],
                "expected_revision": self.revision(),
                "confirmed": True,
            },
        )

        self.failure(response, 409)

    def test_recovery_requires_confirmation(self):
        savepoint_id = self.prepare_restore()
        restored = self.restore(savepoint_id)

        response = self.post(
            f"{self.recovery}/undo",
            {
                "recovery_id": restored["recovery_id"],
                "expected_revision": self.revision(),
                "confirmed": False,
            },
        )

        self.failure(response, 400)
        self.assertTrue(self.recovery_status()["available"])

    def test_recovery_cannot_be_used_twice(self):
        savepoint_id = self.prepare_restore()
        restored = self.restore(savepoint_id)

        recovery_id = restored["recovery_id"]

        self.undo(recovery_id)

        response = self.post(
            f"{self.recovery}/undo",
            {
                "recovery_id": recovery_id,
                "expected_revision": self.revision(),
                "confirmed": True,
            },
        )

        self.failure(response)

    def test_branch_preview(self):
        self.prepare_world()

        data = self.success(
            self.get(f"{self.branches}/preview")
        )

        self.assertEqual(data["source_kind"], "current")
        self.assertTrue(data["can_create"])
        self.assertTrue(data["preserve_original"])
        self.assertTrue(data["independent_progress"])
        self.assertFalse(data["uses_ai_generation"])

    def test_branch_from_current_story(self):
        self.prepare_world()

        result = self.create_branch()
        branch = result["branch"]

        self.assertTrue(result["created"])
        self.assertTrue(result["original_preserved"])
        self.assertEqual(result["source_kind"], "current")

        self.assertEqual(
            branch["parent_story_id"],
            str(self.story_id),
        )

        self.assertNotEqual(branch["id"], str(self.story_id))
        self.assertEqual(branch["title"], "Другой путь")
        self.assertEqual(branch["total_turns"], 1)
        self.assertEqual(branch["revision"], 1)

    def test_branch_from_savepoint(self):
        savepoint_id = self.prepare_restore()

        result = self.create_branch(
            savepoint_id=savepoint_id
        )

        self.assertEqual(result["source_kind"], "savepoint")

        branch_id = result["branch"]["id"]

        inventory = self.story_world(
            branch_id,
            "inventory",
        )

        calendar = self.story_world(
            branch_id,
            "calendar",
        )

        self.assertEqual(inventory["items"][0]["quantity"], 5)
        self.assertEqual(calendar["game_minutes"], 15)

        original = self.read("inventory")

        self.assertEqual(original["items"][0]["quantity"], 3)

    def test_branch_preview_from_savepoint(self):
        savepoint_id = self.prepare_restore()

        data = self.success(
            self.get(
                f"{self.branches}/preview"
                f"?savepoint_id={savepoint_id}"
            )
        )

        self.assertEqual(data["source_kind"], "savepoint")
        self.assertEqual(data["turn_number"], 1)
        self.assertEqual(data["game_minutes"], 15)

    def test_branch_world_has_independent_ids(self):
        self.prepare_world()

        branch_id = self.create_branch()["branch"]["id"]

        for section in (
            "characters",
            "inventory",
            "quests",
            "events",
            "memories",
        ):
            with self.subTest(section=section):
                original = self.read(section)
                copied = self.story_world(branch_id, section)

                self.assertGreater(original["total"], 0)

                self.assertEqual(
                    original["total"],
                    copied["total"],
                )

                original_ids = {
                    item["id"] for item in original["items"]
                }

                copied_ids = {
                    item["id"] for item in copied["items"]
                }

                self.assertFalse(
                    original_ids.intersection(copied_ids)
                )

    def test_original_progress_does_not_change_branch(self):
        self.prepare_world()

        branch_id = self.create_branch()["branch"]["id"]

        self.continue_turn([
            operation("consume_item", "Вода", 2),
        ])

        original = self.read("inventory")
        branch = self.story_world(branch_id, "inventory")

        self.assertEqual(original["items"][0]["quantity"], 3)
        self.assertEqual(branch["items"][0]["quantity"], 5)

    def test_branch_has_no_manual_savepoints(self):
        self.prepare_world()
        self.create_save()

        branch_id = self.create_branch()["branch"]["id"]

        data = self.success(
            self.get(
                f"/api/stories/{branch_id}/savepoints"
            )
        )

        self.assertEqual(data["total"], 0)

    def test_branch_inherited_turn_not_regeneratable(self):
        self.prepare_world()

        branch_id = self.create_branch()["branch"]["id"]

        state = self.success(
            self.get(f"/api/stories/{branch_id}/game")
        )

        self.assertFalse(state["can_regenerate"])
        self.assertTrue(state["can_continue"])

    def test_branch_list(self):
        self.prepare_world()

        self.create_branch(title="Первая развилка")
        self.create_branch(title="Вторая развилка")

        data = self.success(self.get(self.branches))

        self.assertEqual(data["total"], 2)

        titles = {
            item["title"] for item in data["items"]
        }

        self.assertEqual(
            titles,
            {"Первая развилка", "Вторая развилка"},
        )

    def test_branch_family(self):
        self.prepare_world()

        branch_id = self.create_branch()["branch"]["id"]

        data = self.success(
            self.get(
                f"/api/stories/{branch_id}/branches/family"
            )
        )

        self.assertEqual(data["depth"], 1)
        self.assertEqual(len(data["ancestors"]), 1)

        self.assertEqual(
            data["ancestors"][0]["id"],
            str(self.story_id),
        )

    def test_nested_branches(self):
        self.prepare_world()

        first = self.create_branch()["branch"]

        nested = self.success(
            self.post(
                f"/api/stories/{first['id']}/branches",
                {
                    "title": "Вложенная ветка",
                    "expected_revision": first["revision"],
                },
            ),
            201,
        )

        second = nested["branch"]

        family = self.success(
            self.get(
                f"/api/stories/{second['id']}/branches/family"
            )
        )

        self.assertEqual(family["depth"], 2)
        self.assertEqual(len(family["ancestors"]), 2)

    def test_branch_rejects_stale_revision(self):
        self.start()

        response = self.post(
            self.branches,
            {
                "title": "Старая версия",
                "expected_revision": 0,
            },
        )

        self.failure(response, 409)

        branches = self.success(self.get(self.branches))

        self.assertEqual(branches["total"], 0)

    def test_branch_rejects_invalid_title(self):
        self.start()

        for title in ("", "   ", "Б" * 101, None):
            with self.subTest(title=title):
                response = self.post(
                    self.branches,
                    {
                        "title": title,
                        "expected_revision": 1,
                    },
                )

                self.failure(response, 400)

    def test_branch_rejects_client_snapshot(self):
        self.start()

        response = self.post(
            self.branches,
            {
                "title": "Поддельная история",
                "expected_revision": 1,
                "snapshot": {"title": "Подмена"},
            },
        )

        self.failure(response, 400)

    def test_branch_creation_does_not_call_ai(self):
        self.prepare_world()

        calls = self.generator.call_count

        self.create_save()
        self.create_branch()

        self.assertEqual(self.generator.call_count, calls)

    def test_foreign_story_denied(self):
        foreign = self.foreign_story()
        root = f"/api/stories/{foreign['id']}"

        for suffix in (
            "savepoints",
            "recovery",
            "branches",
            "branches/family",
            "branches/preview",
        ):
            with self.subTest(suffix=suffix):
                self.failure(
                    self.get(f"{root}/{suffix}"),
                    404,
                )

    def test_cross_story_savepoint_denied(self):
        self.start()
        self.create_save()
        savepoint_id = self.save_id()

        other = stories.create_story(
            self.user_id,
            title="Другая история",
        )

        response = self.get(
            f"/api/stories/{other['id']}/savepoints/"
            f"{savepoint_id}"
        )

        self.failure(response, 404)

    def test_missing_authentication(self):
        for path in (
            self.saves,
            self.recovery,
            self.branches,
        ):
            with self.subTest(path=path):
                self.failure(
                    self.client.get(path),
                    401,
                )

    def test_invalid_identifiers(self):
        for path in (
            f"{self.saves}/bad-uuid",
            f"{self.saves}/bad-uuid/preview",
            f"{self.branches}/preview?savepoint_id=bad",
            "/api/stories/invalid/branches",
        ):
            with self.subTest(path=path):
                self.failure(self.get(path), 400)

    def test_unknown_savepoint(self):
        self.start()

        self.failure(
            self.get(f"{self.saves}/{uuid4()}"),
            404,
        )

    def test_unknown_query_parameters(self):
        for path in (
            f"{self.saves}?owner_id=1",
            f"{self.recovery}?snapshot=true",
            f"{self.branches}?include_archived=yes",
            f"{self.branches}/family?admin=true",
        ):
            with self.subTest(path=path):
                self.failure(self.get(path), 400)

    def test_disabled_savepoints(self):
        with patch.object(config, "FEATURE_SAVEPOINTS", False):
            self.failure(self.get(self.saves), 403)
            self.failure(self.get(self.recovery), 403)

    def test_disabled_branches(self):
        with patch.object(
            config,
            "FEATURE_STORY_BRANCHES",
            False,
        ):
            self.failure(self.get(self.branches), 403)

    def test_disabled_cloud_saves(self):
        with patch.object(config, "FEATURE_CLOUD_SAVES", False):
            self.failure(self.get(self.saves), 403)
            self.failure(self.get(self.branches), 403)

    def test_private_snapshot_not_exposed(self):
        savepoint_id = self.prepare_restore()
        self.restore(savepoint_id)

        paths = (
            self.saves,
            f"{self.saves}/{savepoint_id}",
            f"{self.saves}/{savepoint_id}/preview",
            self.recovery,
            f"{self.branches}/preview",
            f"{self.branches}/family",
        )

        forbidden = (
            "snapshot",
            "world_state",
            "player_state",
            "world_settings",
            "memory_summary",
            "before_turn",
            "world_undo",
            "timeline_undo",
            "owner_id",
            "knowledge",
        )

        for path in paths:
            with self.subTest(path=path):
                response = self.get(path)

                self.success(response)
                text = response.get_data(as_text=True)

                for field in forbidden:
                    self.assertNotIn(f'"{field}":', text)

    def test_automatic_backup_not_in_manual_list(self):
        savepoint_id = self.prepare_restore()
        self.restore(savepoint_id)

        listing = self.listing()

        self.assertEqual(listing["total"], 1)

        with db() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM rpg_savepoints
                WHERE story_id = %s
                  AND is_automatic = TRUE
                """,
                (self.story_id,),
            ).fetchone()

        self.assertEqual(row["total"], 1)

    def test_no_store_headers(self):
        for path in (
            self.saves,
            self.recovery,
            self.branches,
        ):
            with self.subTest(path=path):
                response = self.get(path)

                self.success(response)

                self.assertIn(
                    "no-store",
                    response.headers.get("Cache-Control", ""),
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
