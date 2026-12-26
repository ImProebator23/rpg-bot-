"""Защита от потока запросов и сокращение запроса для Groq."""

import unittest

import groq
import security


class SecurityTests(unittest.TestCase):
    def test_flood_from_one_address_is_stopped(self):
        for _ in range(security.MAX_REQUESTS):
            self.assertTrue(security.allow("a", now=100))

        self.assertFalse(security.allow("a", now=101))
        self.assertTrue(security.allow("b", now=101))
        self.assertTrue(security.allow("a", now=200))

    def test_prompt_keeps_start_and_end(self):
        text = "начало " + "x" * 9000 + " конец"
        short = groq.shorten(text, 3000)

        self.assertLessEqual(len(short), 3000)
        self.assertTrue(short.startswith("начало"))
        self.assertTrue(short.endswith("конец"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
