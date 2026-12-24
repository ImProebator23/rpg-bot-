import os
import unittest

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

import coop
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


class CoopTests(unittest.TestCase):
    counter = 800000000

    def setUp(self):
        CoopTests.counter += 4
        self.owner, self.friend, self.third, self.fourth = range(
            CoopTests.counter, CoopTests.counter + 4
        )
        coop.ensure_schema()

        with db() as conn:
            for user_id in range(CoopTests.counter, CoopTests.counter + 4):
                conn.execute(
                    "INSERT INTO rpg_users "
                    "(telegram_id, first_name, access_granted) "
                    "VALUES (%s, %s, TRUE)",
                    (user_id, f"Игрок {user_id % 4}"),
                )

        self.story = str(stories.create_story(
            self.owner, title="Общий поход", genre="fantasy"
        )["id"])
        coop.open_room(self.owner, self.story)
        self.code = coop.room_view(self.owner, self.story)["code"]

    def start_story(self):
        with db() as conn:
            conn.execute(
                "UPDATE rpg_stories SET total_turns = 1, revision = 1 "
                "WHERE id = %s",
                (self.story,),
            )

    def test_room_limit_and_rejoin(self):
        coop.join_room(self.friend, self.code)
        coop.join_room(self.friend, self.code)
        coop.join_room(self.third, self.code)

        with self.assertRaises(stories.StoryError):
            coop.join_room(self.fourth, self.code)

        players = coop.room_view(self.owner, self.story)["players"]
        self.assertEqual(len(players), 3)

    def test_outsider_cannot_read_or_open(self):
        with self.assertRaises(stories.StoryError):
            coop.room_view(self.friend, self.story)

        with self.assertRaises(stories.StoryError):
            coop.open_room(self.friend, self.story)

    def test_turn_completes_when_everyone_acted(self):
        coop.join_room(self.friend, self.code)
        self.start_story()

        self.assertFalse(
            coop.submit_action(self.owner, self.story, "Иду вперёд", 1)
        )
        self.assertTrue(
            coop.submit_action(self.friend, self.story, "Прикрываю", 1)
        )

        owner, _, _, text = coop.combined_turn(self.friend, self.story, 1)
        self.assertEqual(owner, self.owner)
        self.assertIn("Иду вперёд", text)
        self.assertIn("Прикрываю", text)

    def test_stale_revision_and_forced_turn(self):
        coop.join_room(self.friend, self.code)
        self.start_story()

        with self.assertRaises(stories.StoryError):
            coop.submit_action(self.owner, self.story, "Поздно", 0)

        coop.submit_action(self.friend, self.story, "Жду", 1)

        with self.assertRaises(stories.StoryError):
            coop.combined_turn(self.friend, self.story, 1, forced=True)

    def test_owner_leaving_closes_room(self):
        coop.join_room(self.friend, self.code)
        coop.leave_room(self.owner, self.story)

        self.assertEqual(coop.list_rooms(self.friend), [])

    def test_invite_code_parsing(self):
        self.assertEqual(coop.parse_code(f"coop_{self.code}"), self.code)
        self.assertIsNone(coop.parse_code("coop_<script>"))
        self.assertIsNone(coop.parse_code("ref_1"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
