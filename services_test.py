"""Проверки резервного ИИ и резервной копии без сети и базы."""

import json
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("BOT_TOKEN", "123456789:LOCAL_TEST_TOKEN_NOT_REAL")

import backup
import openrouter


class FakeResponse:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {
            "choices": [{"message": {"content": self.content}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4},
        }


class OpenRouterTests(unittest.TestCase):
    def test_disabled_without_key(self):
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
            self.assertFalse(openrouter.configured())

    def test_fenced_json_is_extracted(self):
        fence = "`" * 3
        answer = f'{fence}json\n{{"a": 1}}\n{fence}'

        with patch.object(
            openrouter.httpx, "post", return_value=FakeResponse(answer)
        ):
            text, sent, received = openrouter.request_scene("s", "g", {})

        self.assertEqual(json.loads(text), {"a": 1})
        self.assertEqual((sent, received), (3, 4))

    def test_network_error_returns_none(self):
        with patch.object(
            openrouter.httpx,
            "post",
            side_effect=openrouter.httpx.ConnectError("x"),
        ):
            self.assertIsNone(openrouter.request_scene("s", "g", {}))


class BackupTests(unittest.TestCase):
    def test_second_run_same_day_is_skipped(self):
        with patch.object(backup, "claim_day", return_value=False), \
                patch.object(backup, "send_document") as send:
            self.assertFalse(backup.run_once())
            send.assert_not_called()

    def test_failed_send_is_retried_later(self):
        with patch.object(backup, "claim_day", return_value=True), \
                patch.object(backup, "build_backup", return_value=b"x"), \
                patch.object(backup, "send_document", return_value=False), \
                patch.object(backup, "release_day") as release:
            self.assertFalse(backup.run_once())
            release.assert_called_once()


if __name__ == "__main__":
    unittest.main(verbosity=2)
