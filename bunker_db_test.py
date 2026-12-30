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

import bunker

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


class BunkerDatabaseTests(unittest.TestCase):
    def test_friends_play_one_saved_game(self):
        host, friend = 987000001, 987000002
        bunker.ensure_schema()

        with db() as conn:
            for user_id in (host, friend):
                conn.execute(
                    "INSERT INTO rpg_users "
                    "(telegram_id, first_name, access_granted) "
                    "VALUES (%s, 'Игрок', TRUE)",
                    (user_id,),
                )

        self.assertIsNone(bunker.current(host))
        room = bunker.create(host, "virus", "story", 6, False, "2d")
        self.assertEqual(room["phase"], "lobby")

        joined = bunker.enter(friend, room["code"])
        self.assertEqual(len(joined["players"]), 2)

        started = bunker.act(host, "start", None)
        self.assertEqual(started["round"], 1)
        self.assertEqual(len(started["players"]), 6)
        self.assertEqual(bunker.current(friend)["code"], room["code"])

        self.assertEqual((started["view"], started["friends"]), ("2d", True))
        self.assertTrue(bunker.live_ticket(friend))

        bunker.quit_game(friend)
        self.assertIsNone(bunker.current(friend))
        bunker.quit_game(host)
        self.assertIsNone(bunker.current(host))

        with db() as conn:
            row = conn.execute(
                "SELECT 1 FROM rpg_bunker_games WHERE code = %s", (room["code"],)
            ).fetchone()

        self.assertIsNone(row)


if __name__ == "__main__":
    unittest.main()
