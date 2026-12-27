import os
import unittest

from unittest.mock import patch
from urllib.parse import urlsplit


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

import realm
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


class RealmDatabaseTests(unittest.TestCase):
    def test_state_is_saved_and_private(self):
        owner, stranger = 986000001, 986000002
        realm.ensure_schema()

        with db() as conn:
            for user_id in (owner, stranger):
                conn.execute(
                    "INSERT INTO rpg_users "
                    "(telegram_id, first_name, access_granted) "
                    "VALUES (%s, 'Игрок', TRUE)",
                    (user_id,),
                )

        story = str(stories.create_story(
            owner, title="Москва, 1941", genre="historical"
        )["id"])
        empty = realm.view(owner, story)
        self.assertFalse(empty["configured"])
        self.assertEqual(empty["options"]["year"], 1941)
        self.assertEqual(realm.summary(story), "")

        realm.setup(owner, story, "world", 1941, 0, "ru", "")
        realm.change(
            owner, story,
            lambda data, die: realm.bill(
                data, die, "decree", "Об обороне", "Всё для фронта"
            ),
        )
        view = realm.view(owner, story)
        self.assertEqual(view["government"]["title"], "СССР")
        self.assertEqual(view["bills"][0]["title"], "Об обороне")
        self.assertIn("Об обороне", realm.summary(story))

        with self.assertRaises(stories.StoryError):
            realm.view(stranger, story)

        with self.assertRaises(stories.StoryError):
            realm.setup(stranger, story, "world", 1941, 0, "de", "")

        # Герой назван в первом действии — держава появляется сама.
        hero = str(stories.create_story(
            owner, title="Лень", genre="historical"
        )["id"])

        with db() as conn:
            conn.execute(
                "UPDATE rpg_stories SET game_time = %s WHERE id = %s",
                ("15 июня 1941 года, 22:00", hero),
            )
            conn.execute(
                "INSERT INTO rpg_messages (story_id, turn_number, role, content) "
                "VALUES (%s, 1, 'user', %s)",
                (hero, "Адольф Гитлер. Начинай с недели до ВОВ."),
            )

        self.assertIn("Германи", realm.summary(hero).splitlines()[0])
        view = realm.view(owner, hero)
        self.assertEqual((view["country"], view["year"]), ("de", 1941))
        self.assertEqual(realm.view(owner, hero)["country"], "de")


if __name__ == "__main__":
    unittest.main(verbosity=2)
