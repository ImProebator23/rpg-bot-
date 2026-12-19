import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import config
import gemini
import memory
from gemini import AIError, generate_scene
from scene_test import sample_scene


def fake_response():
    return SimpleNamespace(
        text=json.dumps(sample_scene(), ensure_ascii=False),
        candidates=[
            SimpleNamespace(finish_reason="STOP")
        ],
        usage_metadata=SimpleNamespace(
            prompt_token_count=1200,
            candidates_token_count=450,
        ),
    )


def sample_story():
    return {
        "title": "Тестовая история",
        "description": "Историческое приключение.",
        "genre": "historical",
        "difficulty": "normal",
        "current_location": "Москва",
        "game_time": "22 июня 1941 года, 04:00",
        "game_minutes": 240,
        "total_turns": 15,
        "memory_summary": "Герой встретил незнакомца.",
        "world_settings": {"realistic": True},
        "player_state": {"health": 100},
        "world_state": {"weather": "rain"},
    }


class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.settings = patch.multiple(
            config,
            GEMINI_MODEL="test-model",
            AI_ENABLED=True,
            AI_MAX_RETRIES=2,
            AI_RETRY_DELAY_SECONDS=0,
        )
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def test_successful_generation(self):
        with patch.object(
            gemini,
            "request_generation",
            return_value=fake_response(),
        ) as request:
            result = generate_scene("Осмотреться", {})

        self.assertEqual(result.attempts, 1)
        self.assertEqual(result.input_tokens, 1200)
        self.assertEqual(result.output_tokens, 450)
        self.assertEqual(len(result.scene.choices), 4)
        self.assertEqual(request.call_count, 1)

    def test_missing_model(self):
        with patch.object(config, "GEMINI_MODEL", ""):
            with self.assertRaises(AIError) as caught:
                gemini.get_model_name()

        self.assertEqual(
            caught.exception.code,
            "AI_MODEL_NOT_CONFIGURED",
        )

    def test_disabled(self):
        with patch.object(config, "AI_ENABLED", False):
            with self.assertRaises(AIError) as caught:
                generate_scene("Осмотреться", {})

        self.assertEqual(caught.exception.code, "AI_DISABLED")

    def test_empty_action(self):
        with self.assertRaises(AIError):
            generate_scene(" ", {})

    def test_long_action(self):
        with self.assertRaises(AIError):
            generate_scene(
                "Я" * (config.MAX_ADMIN_ACTION_LENGTH + 1),
                {},
            )

    def test_large_context(self):
        with self.assertRaises(AIError) as caught:
            generate_scene(
                "Осмотреться",
                {"text": "Я" * 50000},
            )

        self.assertEqual(
            caught.exception.code,
            "AI_CONTEXT_TOO_LARGE",
        )

    def test_three_attempts(self):
        failure = AIError(
            "AI_TEMPORARY_ERROR",
            "Временная ошибка",
            503,
            True,
        )

        with patch.object(
            gemini,
            "request_generation",
            side_effect=[failure, failure, fake_response()],
        ) as request:
            result = generate_scene("Продолжить", {})

        self.assertEqual(request.call_count, 3)
        self.assertEqual(result.attempts, 3)

    def test_maximum_attempts(self):
        failure = AIError(
            "AI_TIMEOUT",
            "Тайм-аут",
            504,
            True,
        )

        with patch.object(
            gemini,
            "request_generation",
            side_effect=failure,
        ) as request:
            with self.assertRaises(AIError):
                generate_scene("Продолжить", {})

        self.assertEqual(request.call_count, 3)

    def test_no_retry_for_bad_request(self):
        with patch.object(
            gemini,
            "request_generation",
            side_effect=gemini.translate_api_error(400),
        ) as request:
            with self.assertRaises(AIError):
                generate_scene("Продолжить", {})

        self.assertEqual(request.call_count, 1)

    def test_no_retry_for_quota(self):
        with patch.object(
            gemini,
            "request_generation",
            side_effect=gemini.translate_api_error(429),
        ) as request:
            with self.assertRaises(AIError):
                generate_scene("Продолжить", {})

        self.assertEqual(request.call_count, 1)

    def test_invalid_model(self):
        error = gemini.translate_api_error(404)
        self.assertEqual(error.code, "AI_MODEL_UNAVAILABLE")
        self.assertFalse(error.retryable)

    def test_access_denied(self):
        error = gemini.translate_api_error(403)
        self.assertEqual(error.code, "AI_ACCESS_DENIED")
        self.assertFalse(error.retryable)

    def test_invalid_scene(self):
        response = fake_response()
        response.text = '{"error":"Invalid model"}'

        with self.assertRaises(AIError) as caught:
            gemini.extract_scene(response)

        self.assertEqual(
            caught.exception.code,
            "AI_INVALID_SCENE",
        )

    def test_empty_candidates(self):
        response = fake_response()
        response.candidates = []

        with self.assertRaises(AIError):
            gemini.extract_scene(response)

    def test_truncated_response(self):
        response = fake_response()
        response.candidates[0].finish_reason = "MAX_TOKENS"

        with self.assertRaises(AIError) as caught:
            gemini.extract_scene(response)

        self.assertEqual(caught.exception.code, "AI_TRUNCATED")

    def test_blocked_response(self):
        response = fake_response()
        response.candidates[0].finish_reason = "SAFETY"

        with self.assertRaises(AIError) as caught:
            gemini.extract_scene(response)

        self.assertEqual(
            caught.exception.code,
            "AI_CONTENT_BLOCKED",
        )

    def test_missing_usage(self):
        response = fake_response()
        response.usage_metadata = None

        self.assertEqual(gemini.extract_usage(response), (0, 0))

    def test_regeneration(self):
        with patch.object(
            gemini,
            "request_generation",
            return_value=fake_response(),
        ) as request:
            result = generate_scene(
                action="Пойти к станции",
                context={},
                mode="regenerate",
                previous_scene="Старая версия сцены.",
            )

        prompt = request.call_args.kwargs["game_prompt"]
        self.assertIn("rejected_scene", prompt)
        self.assertEqual(len(result.scene.choices), 4)

    def test_public_result(self):
        with patch.object(
            gemini,
            "request_generation",
            return_value=fake_response(),
        ):
            result = generate_scene("Продолжить", {})

        public = result.public_data()

        self.assertNotIn("important_facts", public)
        self.assertNotIn("input_tokens", public)
        self.assertNotIn("output_tokens", public)
        self.assertNotIn("model", public)

    def test_status_no_key(self):
        status = gemini.get_ai_status()
        self.assertNotIn("api_key", status)
        self.assertNotIn("token", status)

    def test_sdk_configuration(self):
        options = gemini.types.HttpOptions(
            timeout=60000,
            retry_options=gemini.types.HttpRetryOptions(
                attempts=1,
            ),
        )

        self.assertEqual(options.timeout, 60000)
        self.assertEqual(options.retry_options.attempts, 1)

    def test_sdk_request_structure(self):
        client = MagicMock()
        client.models.generate_content.return_value = fake_response()

        with patch.object(
            gemini,
            "get_client",
            return_value=client,
        ):
            response = gemini.request_generation(
                "test-model",
                "Системные инструкции",
                "Игровое действие",
            )

        self.assertTrue(response.text)
        client.models.generate_content.assert_called_once()

        params = client.models.generate_content.call_args.kwargs
        self.assertEqual(params["model"], "test-model")
        self.assertEqual(
            params["config"].response_mime_type,
            "application/json",
        )


class MemoryTests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(
            memory.normalize_fact("  Герой   нашёл письмо! "),
            "герой нашёл письмо",
        )

    def test_unique_facts(self):
        result = memory.unique_facts([
            "Герой нашёл письмо.",
            "ГЕРОЙ НАШЁЛ ПИСЬМО!",
            "Пошёл дождь.",
        ])

        self.assertEqual(len(result), 2)

    def test_empty_facts(self):
        self.assertEqual(memory.unique_facts([]), [])

    def test_invalid_facts(self):
        result = memory.unique_facts([
            None,
            "",
            "   ",
            123,
            "Событие произошло.",
        ])

        self.assertEqual(len(result), 1)

    def test_fact_limit(self):
        facts = [f"Событие {i}" for i in range(100)]
        result = memory.unique_facts(facts, limit=10)
        self.assertEqual(len(result), 10)

    def test_context(self):
        result = memory.build_memory_context(
            story=sample_story(),
            messages=[],
            facts=[],
            characters=[],
            inventory=[],
            quests=[],
            events=[],
        )

        self.assertEqual(result["story"]["location"], "Москва")
        self.assertEqual(result["player_state"]["health"], 100)
        self.assertEqual(result["world_state"]["weather"], "rain")

    def test_context_budget(self):
        messages = [
            {
                "turn": i,
                "role": "assistant",
                "content": "Тестовый текст. " * 100,
            }
            for i in range(100)
        ]

        result = memory.build_memory_context(
            story=sample_story(),
            messages=messages,
            facts=[],
            characters=[],
            inventory=[],
            quests=[],
            events=[],
            budget=12000,
        )

        self.assertLessEqual(memory.json_length(result), 12000)
        self.assertGreater(len(result["messages"]), 0)
        self.assertLess(len(result["messages"]), 100)
        self.assertEqual(result["messages"][-1]["turn"], 99)

    def test_context_facts(self):
        facts = [
            {
                "content": "Герой нашёл письмо.",
                "importance": 9,
                "pinned": True,
            }
        ]

        result = memory.build_memory_context(
            sample_story(), [], facts, [], [], [], [],
        )

        self.assertEqual(len(result["facts"]), 1)
        self.assertTrue(result["facts"][0]["pinned"])

    def test_context_inventory(self):
        inventory = [
            {"name": "Карманные часы", "quantity": 1}
        ]

        result = memory.build_memory_context(
            sample_story(), [], [], [], inventory, [], [],
        )

        self.assertEqual(
            result["inventory"][0]["name"],
            "Карманные часы",
        )

    def test_context_characters(self):
        characters = [
            {"name": "Алиса", "trust": 75}
        ]

        result = memory.build_memory_context(
            sample_story(), [], [], characters, [], [], [],
        )

        self.assertEqual(result["characters"][0]["trust"], 75)

    def test_context_events(self):
        events = [
            {"title": "Прибытие поезда"}
        ]

        result = memory.build_memory_context(
            sample_story(), [], [], [], [], [], events,
        )

        self.assertEqual(len(result["events"]), 1)

    def test_small_budget(self):
        with self.assertRaises(memory.MemoryErrorRPG):
            memory.build_memory_context(
                sample_story(), [], [], [], [], [], [],
                budget=100,
            )

    def test_summary_update(self):
        conn = MagicMock()

        result = memory.update_memory_summary(
            conn,
            "story-id",
            "Предыдущие события.",
            "Герой нашёл новое письмо.",
            15,
        )

        self.assertIn("Ход 15", result)
        self.assertIn("Предыдущие события", result)
        conn.execute.assert_called_once()

    def test_summary_limit(self):
        conn = MagicMock()

        previous = "\n".join(
            f"Ход {i}: " + "Текст события. " * 30
            for i in range(100)
        )

        result = memory.update_memory_summary(
            conn,
            "story-id",
            previous,
            "Последнее событие.",
            101,
        )

        self.assertLessEqual(
            len(result),
            config.MEMORY_MAX_CHARACTERS,
        )
        self.assertIn("Последнее событие", result)

    def test_duplicate_saved_memory(self):
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            {"content": "Герой нашёл письмо."}
        ]

        saved = memory.save_scene_memories(
            conn,
            "story-id",
            10,
            [
                "ГЕРОЙ НАШЁЛ ПИСЬМО!",
                "Начался дождь.",
            ],
        )

        self.assertEqual(saved, 1)

    def test_disabled_memory(self):
        conn = MagicMock()

        with patch.object(config, "MEMORY_ENABLED", False):
            saved = memory.save_scene_memories(
                conn,
                "story-id",
                10,
                ["Новое событие."],
            )

        self.assertEqual(saved, 0)
        conn.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
