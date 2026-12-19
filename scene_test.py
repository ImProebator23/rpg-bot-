import copy
import json
import unittest

from prompts import (
    DIFFICULTY_RULES,
    GENRE_RULES,
    build_game_prompt,
    build_system_prompt,
    get_prompt_settings,
)
from scene import (
    GameScene,
    SceneError,
    format_duration,
    get_scene_schema,
    parse_scene,
)


def sample_scene() -> dict:
    return {
        "paragraphs": [
            (
                "Над городом медленно занимался рассвет. "
                "Первый солнечный свет коснулся крыш домов."
            ),
            (
                "На улице послышались шаги. Из соседнего двора "
                "вышел мужчина в тёмном пальто."
            ),
            (
                "Он остановился возле деревянного забора, "
                "оглянулся по сторонам и достал из кармана письмо."
            ),
            (
                "Вдалеке протяжно прогудел поезд. Мужчина поднял "
                "голову и неожиданно посмотрел в твою сторону."
            ),
        ],
        "choices": [
            "Подойти к незнакомцу.",
            "Продолжить наблюдение.",
            "Вернуться домой.",
            "Направиться к железнодорожной станции.",
        ],
        "location": "Москва, тихий переулок",
        "game_time": "22 июня 1941 года, 04:00",
        "elapsed_minutes": 15,
        "next_event": "Прибытие поезда",
        "minutes_to_event": 45,
        "important_facts": [
            "В переулке замечен мужчина в тёмном пальто.",
            "У незнакомца имеется письмо.",
        ],
        "scene_summary": (
            "Главный герой заметил незнакомца с письмом "
            "в московском переулке ранним утром."
        ),
    }


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.data = sample_scene()

    def assert_invalid(self, data):
        with self.assertRaises(SceneError):
            parse_scene(data)

    def test_valid_scene(self):
        scene = parse_scene(self.data)
        self.assertIsInstance(scene, GameScene)
        self.assertEqual(len(scene.choices), 4)
        self.assertEqual(len(scene.paragraphs), 4)

    def test_json_response(self):
        raw = json.dumps(self.data, ensure_ascii=False)
        scene = parse_scene(raw)
        self.assertEqual(scene.elapsed_minutes, 15)

    def test_three_paragraphs(self):
        self.data["paragraphs"] = self.data["paragraphs"][:3]
        self.assertEqual(len(parse_scene(self.data).paragraphs), 3)

    def test_five_paragraphs(self):
        self.data["paragraphs"].append(
            "За ближайшим окном внезапно зажёгся тусклый свет."
        )
        self.assertEqual(len(parse_scene(self.data).paragraphs), 5)

    def test_too_few_paragraphs(self):
        self.data["paragraphs"] = self.data["paragraphs"][:2]
        self.assert_invalid(self.data)

    def test_too_many_paragraphs(self):
        self.data["paragraphs"] *= 2
        self.assert_invalid(self.data)

    def test_duplicate_paragraphs(self):
        self.data["paragraphs"][1] = self.data["paragraphs"][0]
        self.assert_invalid(self.data)

    def test_short_paragraph(self):
        self.data["paragraphs"][0] = "Рассвет."
        self.assert_invalid(self.data)

    def test_missing_choice(self):
        self.data["choices"].pop()
        self.assert_invalid(self.data)

    def test_extra_choice(self):
        self.data["choices"].append("Осмотреться.")
        self.assert_invalid(self.data)

    def test_duplicate_choices(self):
        self.data["choices"][1] = self.data["choices"][0]
        self.assert_invalid(self.data)

    def test_duplicate_choices_case(self):
        self.data["choices"][1] = self.data["choices"][0].upper()
        self.assert_invalid(self.data)

    def test_choice_numbering(self):
        self.data["choices"][0] = "1. А. Подойти к незнакомцу."
        scene = parse_scene(self.data)
        self.assertEqual(scene.choices[0], "Подойти к незнакомцу.")

    def test_empty_choice(self):
        self.data["choices"][0] = ""
        self.assert_invalid(self.data)

    def test_long_choice(self):
        self.data["choices"][0] = "Я" * 301
        self.assert_invalid(self.data)

    def test_markdown(self):
        self.data["paragraphs"][0] = (
            "**Над городом медленно занимался утренний рассвет.**"
        )
        self.assert_invalid(self.data)

    def test_code_block(self):
        self.data["paragraphs"][0] = (
            "```python print('Недопустимый формат ответа')```"
        )
        self.assert_invalid(self.data)

    def test_empty_response(self):
        self.assert_invalid("")

    def test_invalid_json(self):
        self.assert_invalid('{"paragraphs":')

    def test_non_object(self):
        self.assert_invalid("[]")

    def test_duplicate_json_keys(self):
        self.assert_invalid('{"location":"Москва","location":"Киев"}')

    def test_provider_error(self):
        self.assert_invalid({
            "error": {
                "message": "Invalid model or alias",
                "code": 400,
            }
        })

    def test_old_provider_error(self):
        self.data["paragraphs"][0] = (
            "Invalid model or alias: unavailable_model"
        )
        self.assert_invalid(self.data)

    def test_extra_field(self):
        self.data["admin"] = True
        self.assert_invalid(self.data)

    def test_missing_field(self):
        del self.data["location"]
        self.assert_invalid(self.data)

    def test_negative_time(self):
        self.data["elapsed_minutes"] = -5
        self.assert_invalid(self.data)

    def test_boolean_time(self):
        self.data["elapsed_minutes"] = True
        self.assert_invalid(self.data)

    def test_time_as_string(self):
        self.data["elapsed_minutes"] = "15"
        self.assert_invalid(self.data)

    def test_no_event(self):
        self.data["next_event"] = ""
        self.data["minutes_to_event"] = -1
        scene = parse_scene(self.data)
        self.assertIsNone(scene.countdown_text)

    def test_missing_event_name(self):
        self.data["next_event"] = ""
        self.assert_invalid(self.data)

    def test_missing_event_time(self):
        self.data["minutes_to_event"] = -1
        self.assert_invalid(self.data)

    def test_event_arrived(self):
        self.data["minutes_to_event"] = 0
        scene = parse_scene(self.data)
        self.assertEqual(scene.countdown_text, "Событие наступило")

    def test_duration(self):
        self.assertEqual(format_duration(0), "Менее минуты")
        self.assertEqual(format_duration(15), "15 мин.")
        self.assertEqual(format_duration(60), "1 ч.")
        self.assertEqual(format_duration(90), "1 ч. 30 мин.")
        self.assertEqual(format_duration(1440), "1 дн.")
        self.assertEqual(format_duration(1505), "1 дн. 1 ч. 5 мин.")

    def test_negative_duration(self):
        with self.assertRaises(ValueError):
            format_duration(-1)

    def test_memory_facts(self):
        scene = parse_scene(self.data)
        self.assertEqual(len(scene.important_facts), 2)
        self.assertTrue(scene.scene_summary)

    def test_duplicate_facts(self):
        self.data["important_facts"] *= 2
        self.assert_invalid(self.data)

    def test_empty_facts(self):
        self.data["important_facts"] = []
        self.assertEqual(parse_scene(self.data).important_facts, [])

    def test_large_response(self):
        self.assert_invalid("Я" * 60001)

    def test_public_data(self):
        scene = parse_scene(self.data)
        public = scene.public_data()
        self.assertIn("content", public)
        self.assertIn("choices", public)
        self.assertNotIn("important_facts", public)
        self.assertNotIn("scene_summary", public)

    def test_storage_roundtrip(self):
        scene = parse_scene(self.data)
        restored = parse_scene(scene.storage_data())
        self.assertEqual(scene, restored)

    def test_original_data_unchanged(self):
        original = copy.deepcopy(self.data)
        parse_scene(self.data)
        self.assertEqual(self.data, original)

    def test_scene_schema(self):
        schema = get_scene_schema()
        self.assertEqual(schema["type"], "object")
        self.assertEqual(
            set(schema["required"]),
            set(GameScene.model_fields),
        )
        self.assertEqual(
            schema["properties"]["choices"]["minItems"], 4
        )
        self.assertEqual(
            schema["properties"]["choices"]["maxItems"], 4
        )


class PromptTests(unittest.TestCase):
    def test_all_genres(self):
        for genre, text in GENRE_RULES.items():
            with self.subTest(genre=genre):
                prompt = build_system_prompt(genre=genre)
                self.assertIn(text, prompt)

    def test_all_difficulties(self):
        for difficulty, text in DIFFICULTY_RULES.items():
            with self.subTest(difficulty=difficulty):
                prompt = build_system_prompt(difficulty=difficulty)
                self.assertIn(text, prompt)

    def test_unknown_genre(self):
        prompt = build_system_prompt(genre="unknown")
        self.assertIn(GENRE_RULES["custom"], prompt)

    def test_historical_start(self):
        prompt = build_game_prompt(
            action="Начинай 1941 год 22 июня",
            context={"genre": "historical"},
            mode="start",
        )
        self.assertIn("1941", prompt)
        self.assertIn("historical", prompt)

    def test_continue_story(self):
        prompt = build_game_prompt(
            action="Подойти к незнакомцу",
            context={"location": "Москва"},
        )
        self.assertIn("Москва", prompt)
        self.assertIn("Подойти к незнакомцу", prompt)

    def test_regeneration(self):
        prompt = build_game_prompt(
            action="Открыть дверь",
            context={"location": "Дом"},
            mode="regenerate",
            previous_scene="За дверью оказался сад.",
        )
        self.assertIn("rejected_scene", prompt)
        self.assertIn("За дверью оказался сад.", prompt)

    def test_empty_action(self):
        with self.assertRaises(ValueError):
            build_game_prompt("", {})

    def test_invalid_mode(self):
        with self.assertRaises(ValueError):
            build_game_prompt("Осмотреться", {}, mode="invalid")

    def test_invalid_context(self):
        with self.assertRaises(ValueError):
            build_game_prompt("Осмотреться", [])

    def test_settings(self):
        settings = get_prompt_settings()
        self.assertIn("genres", settings)
        self.assertIn("difficulties", settings)
        self.assertIn("styles", settings)
        self.assertIn("perspectives", settings)
        self.assertIn("historical", settings["genres"])
        self.assertIn("real_life", settings["genres"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
