import os
import unittest

from decimal import Decimal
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
        raise RuntimeError("Требуется временная тестовая база.")


verify_environment()

import characters
import config
import inventory
import memory
import relationships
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


class WorldTests(unittest.TestCase):
    counter = 400000000

    def setUp(self):
        WorldTests.counter += 2
        self.user = WorldTests.counter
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

        story = stories.create_story(
            self.user,
            title="Москва, июнь 1941 года",
            genre="historical",
        )

        self.story_id = story["id"]

    def player(self):
        return characters.create_initial_character(
            self.user,
            self.story_id,
            "Александр",
            age=25,
            occupation="Инженер",
            appearance={
                "hair": "Тёмные волосы",
                "eyes": "Карие глаза",
            },
            attributes={"health": 100},
        )

    def npc(self):
        return characters.create_initial_character(
            self.user,
            self.story_id,
            "Алиса",
            character_type="npc",
            age=24,
            occupation="Врач",
            mood="Спокойная",
            personality={"character": "Добрая"},
        )

    def item(self):
        return inventory.add_initial_item(
            self.user,
            self.story_id,
            "Карманные часы",
            quantity=2,
            category="personal",
            rarity="rare",
            weight="0.125",
            price="50.00",
            durability=90,
        )

    def test_create_player(self):
        player = self.player()

        self.assertEqual(player["name"], "Александр")
        self.assertEqual(player["character_type"], "player")
        self.assertEqual(player["age"], 25)
        self.assertEqual(player["attributes"]["health"], 100)

    def test_character_appearance(self):
        player = self.player()

        self.assertEqual(
            player["appearance"]["hair"],
            "Тёмные волосы",
        )

    def test_get_player(self):
        player = self.player()

        result = characters.get_player(
            self.user, self.story_id
        )

        self.assertEqual(player["id"], result["id"])

    def test_only_one_player(self):
        self.player()

        with self.assertRaises(characters.CharacterError):
            self.player()

    def test_create_npc(self):
        npc = self.npc()
        self.assertEqual(npc["character_type"], "npc")

    def test_companion(self):
        companion = characters.create_initial_character(
            self.user,
            self.story_id,
            "Виктор",
            character_type="companion",
        )

        self.assertEqual(
            companion["character_type"], "companion"
        )

    def test_invalid_age(self):
        with self.assertRaises(characters.CharacterError):
            characters.create_initial_character(
                self.user,
                self.story_id,
                "Персонаж",
                age=-1,
            )

    def test_invalid_character_type(self):
        with self.assertRaises(characters.CharacterError):
            characters.create_initial_character(
                self.user,
                self.story_id,
                "Персонаж",
                character_type="unknown",
            )

    def test_character_limit(self):
        with patch.object(config, "MAX_CHARACTERS_PER_STORY", 1):
            self.player()

            with self.assertRaises(characters.CharacterError):
                self.npc()

    def test_character_list(self):
        self.npc()
        self.player()

        result = characters.list_characters(
            self.user,
            self.story_id,
        )

        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["character_type"], "player")

    def test_character_owner(self):
        npc = self.npc()

        with self.assertRaises(stories.StoryError):
            characters.get_character(
                self.other,
                self.story_id,
                npc["id"],
            )

    def test_character_state(self):
        npc = self.npc()

        with db() as conn:
            updated = characters.update_character_state(
                conn,
                self.story_id,
                npc["id"],
                5,
                location="Больница",
                mood="Обеспокоенная",
            )

        self.assertEqual(updated["location"], "Больница")
        self.assertEqual(updated["last_seen_turn"], 5)

    def test_initial_setup_lock(self):
        with db() as conn:
            conn.execute(
                """
                UPDATE rpg_stories
                SET total_turns = 1, revision = 1
                WHERE id = %s
                """,
                (self.story_id,),
            )

        with self.assertRaises(characters.CharacterError):
            self.player()

        with self.assertRaises(characters.CharacterError):
            self.item()

    def test_default_relationship(self):
        npc = self.npc()

        result = relationships.get_relationship(
            self.user,
            self.story_id,
            npc["id"],
        )

        self.assertEqual(result["relationship_type"], "stranger")
        self.assertEqual(result["trust"], 0)

    def test_initial_relationship(self):
        npc = self.npc()

        result = relationships.set_initial_relationship(
            self.user,
            self.story_id,
            npc["id"],
            relationship_type="friend",
            metrics={
                "trust": 80,
                "respect": 70,
                "sympathy": 65,
            },
            notes="Знакомы несколько лет.",
        )

        self.assertEqual(result["trust"], 80)
        self.assertEqual(result["relationship_type"], "friend")

    def test_relationship_changes(self):
        npc = self.npc()

        with db() as conn:
            result = relationships.apply_relationship_change(
                conn,
                self.story_id,
                npc["id"],
                changes={
                    "trust": 15,
                    "respect": 10,
                    "sympathy": 20,
                },
                turn_number=1,
                event="Герой помог Алисе.",
            )

        self.assertEqual(result["trust"], 15)
        self.assertEqual(result["respect"], 10)
        self.assertEqual(len(result["important_events"]), 1)

    def test_relationship_bounds(self):
        npc = self.npc()

        with db() as conn:
            for number in range(3):
                result = relationships.apply_relationship_change(
                    conn,
                    self.story_id,
                    npc["id"],
                    changes={"trust": 80, "hostility": -50},
                    turn_number=number,
                )

        self.assertEqual(result["trust"], 100)
        self.assertEqual(result["hostility"], 0)

    def test_relationship_invalid_metric(self):
        with self.assertRaises(relationships.RelationshipError):
            relationships.validate_metrics(
                {"unknown": 50}
            )

    def test_relationship_history_limit(self):
        npc = self.npc()

        with db() as conn:
            for number in range(35):
                result = relationships.apply_relationship_change(
                    conn,
                    self.story_id,
                    npc["id"],
                    {"respect": 1},
                    number,
                    event=f"Событие {number}",
                )

        self.assertEqual(len(result["important_events"]), 30)

    def test_no_self_relationship(self):
        player = self.player()

        with self.assertRaises(relationships.RelationshipError):
            relationships.get_relationship(
                self.user,
                self.story_id,
                player["id"],
            )

    def test_inventory_creation(self):
        item = self.item()

        self.assertEqual(item["name"], "Карманные часы")
        self.assertEqual(item["quantity"], 2)
        self.assertEqual(item["durability"], 90)

    def test_inventory_statistics(self):
        self.item()

        result = inventory.list_inventory(
            self.user,
            self.story_id,
        )

        self.assertEqual(result["slots_used"], 1)
        self.assertEqual(result["total_quantity"], 2)

        self.assertEqual(
            Decimal(result["known_weight"]),
            Decimal("0.250"),
        )

        self.assertEqual(
            Decimal(result["known_value"]),
            Decimal("100.00"),
        )

    def test_inventory_quantity(self):
        item = self.item()

        with db() as conn:
            result = inventory.change_quantity(
                conn,
                self.story_id,
                item["id"],
                3,
            )

        self.assertEqual(result["quantity"], 5)

    def test_inventory_consume(self):
        item = self.item()

        with db() as conn:
            result = inventory.change_quantity(
                conn,
                self.story_id,
                item["id"],
                -2,
            )

        self.assertIsNone(result)

        result = inventory.list_inventory(
            self.user,
            self.story_id,
        )

        self.assertEqual(result["slots_used"], 0)

    def test_inventory_negative_quantity(self):
        item = self.item()

        with self.assertRaises(inventory.InventoryError):
            with db() as conn:
                inventory.change_quantity(
                    conn,
                    self.story_id,
                    item["id"],
                    -3,
                )

    def test_inventory_equipment(self):
        item = self.item()

        with db() as conn:
            result = inventory.set_equipped(
                conn,
                self.story_id,
                item["id"],
                True,
            )

        self.assertTrue(result["is_equipped"])

    def test_broken_item(self):
        item = self.item()

        with db() as conn:
            inventory.set_equipped(
                conn,
                self.story_id,
                item["id"],
                True,
            )

            result = inventory.change_durability(
                conn,
                self.story_id,
                item["id"],
                -100,
            )

        self.assertEqual(result["durability"], 0)
        self.assertFalse(result["is_equipped"])

        with self.assertRaises(inventory.InventoryError):
            with db() as conn:
                inventory.set_equipped(
                    conn,
                    self.story_id,
                    item["id"],
                    True,
                )

    def test_item_repair(self):
        item = self.item()

        with db() as conn:
            result = inventory.change_durability(
                conn,
                self.story_id,
                item["id"],
                50,
            )

        self.assertEqual(result["durability"], 100)

    def test_inventory_limit(self):
        with patch.object(config, "MAX_INVENTORY_ITEMS", 1):
            self.item()

            with self.assertRaises(inventory.InventoryError):
                self.item()

    def test_inventory_owner(self):
        item = self.item()

        with self.assertRaises(stories.StoryError):
            inventory.get_item(
                self.other,
                self.story_id,
                item["id"],
            )

    def test_invalid_weight(self):
        with self.assertRaises(inventory.InventoryError):
            inventory.add_initial_item(
                self.user,
                self.story_id,
                "Книга",
                weight="-1",
            )

    def test_invalid_price(self):
        with self.assertRaises(inventory.InventoryError):
            inventory.add_initial_item(
                self.user,
                self.story_id,
                "Книга",
                price="NaN",
            )

    def test_memory_integration(self):
        self.player()
        self.npc()
        self.item()

        context = memory.get_game_context(
            self.story_id,
            self.user,
        )

        self.assertEqual(len(context["characters"]), 2)
        self.assertEqual(len(context["inventory"]), 1)

        names = {
            character["name"]
            for character in context["characters"]
        }

        self.assertIn("Александр", names)
        self.assertIn("Алиса", names)

    def test_inventory_transaction_rollback(self):
        item = self.item()

        with self.assertRaises(RuntimeError):
            with db() as conn:
                inventory.change_quantity(
                    conn,
                    self.story_id,
                    item["id"],
                    -1,
                )

                raise RuntimeError("Test rollback")

        restored = inventory.get_item(
            self.user,
            self.story_id,
            item["id"],
        )

        self.assertEqual(restored["quantity"], 2)

    def test_cross_story_protection(self):
        npc = self.npc()

        other_story = stories.create_story(
            self.user,
            title="Другая история",
        )

        with self.assertRaises(characters.CharacterError):
            characters.get_character(
                self.user,
                other_story["id"],
                npc["id"],
            )

    def test_missing_item(self):
        with self.assertRaises(inventory.InventoryError):
            inventory.get_item(
                self.user,
                self.story_id,
                uuid4(),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
