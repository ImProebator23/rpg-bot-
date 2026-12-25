import os
import unittest

from urllib.parse import urlsplit


def verify_environment():
    url = urlsplit(os.environ.get("DATABASE_URL", ""))

    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RPG_TEST_MODE") != "true"
        or url.hostname != "127.0.0.1"
        or url.path != "/rpg_test_db"
    ):
        raise RuntimeError("Требуется временная тестовая база.")


verify_environment()

import bot
import weblogin

from api_app import create_api_app
from database import close_database, db, initialize_database, open_database

USER = 960000001


def setUpModule():
    open_database()
    initialize_database()
    bot.DATABASE_READY.set()
    bot.SERVER_READY.set()

    with db() as conn:
        conn.execute(
            "INSERT INTO rpg_users (telegram_id, first_name, access_granted) "
            "VALUES (%s, 'Игрок', TRUE) ON CONFLICT DO NOTHING",
            (USER,),
        )


def tearDownModule():
    bot.SERVER_READY.clear()
    bot.DATABASE_READY.clear()
    close_database()


class LoginTests(unittest.TestCase):
    def test_code_works_once(self):
        code = weblogin.issue_code(USER)
        token = weblogin.redeem(code.lower(), "test-1")

        self.assertEqual(weblogin.authenticate(token)["telegram_id"], USER)

        with self.assertRaises(weblogin.LoginError):
            weblogin.redeem(code, "test-1")

    def test_logout_ends_every_session(self):
        token = weblogin.redeem(weblogin.issue_code(USER), "test-2")
        weblogin.logout_all(USER)

        with self.assertRaises(weblogin.LoginError):
            weblogin.authenticate(token)

    def test_attempts_are_limited(self):
        errors = []

        for _ in range(12):
            try:
                weblogin.redeem("WRONG-CODE2", "test-3")
            except weblogin.LoginError as error:
                errors.append(error.code)

        self.assertIn("TOO_MANY_ATTEMPTS", errors)

    def test_api_login_and_no_admin_rights(self):
        client = create_api_app().test_client()
        response = client.post(
            "/api/login", json={"code": weblogin.issue_code(USER)}
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        headers = {
            "Authorization": "Bearer " + response.get_json()["data"]["token"]
        }

        session = client.get("/api/session", headers=headers)
        self.assertEqual(session.status_code, 200)
        self.assertFalse(session.get_json()["data"]["profile"]["is_admin"])
        self.assertEqual(
            client.get("/api/admin/dashboard", headers=headers).status_code,
            403,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
