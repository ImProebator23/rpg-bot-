import json
import random
import unittest

import bunker
import bunker_data
from stories import StoryError


def table(size=8, humans=1, mode="basic", seed=1):
    rng = random.Random(seed)
    game = bunker.new_game(1, "Хозяин", "nuclear", mode, size)

    for uid in range(2, humans + 1):
        bunker.join(game, uid, f"Друг {uid}")

    bunker.apply(game, 1, "start", None, rng)

    return game, rng


def finish(game, rng):
    for _ in range(300):
        if game["phase"] == "done":
            return
        bunker.apply(game, game["host"], "force", None, rng)

    raise AssertionError(game["phase"])


class RulesTests(unittest.TestCase):
    def test_table_of_exiles_fills_the_bunker(self):
        for count, plan in bunker.SCHEDULE.items():
            self.assertEqual(len(plan), bunker.ROUNDS)
            self.assertEqual(count - sum(plan), count // 2, count)
            self.assertEqual(plan[0], 0)

    def test_every_size_and_mode_ends_with_the_right_seats(self):
        for size in range(4, 17):
            for mode in bunker.MODES:
                game, rng = table(size=size, mode=mode, seed=size)
                finish(game, rng)
                self.assertEqual(len(bunker.alive(game)), game["seats"], (size, mode))
                self.assertIn(game["result"]["won"], (True, False))

    def test_cards_are_dealt_without_repeats(self):
        game, _ = table(size=16)

        for key in ("job", "health", "hobby", "bag", "fact"):
            titles = [p["cards"][key]["title"] for p in game["players"]]
            self.assertEqual(len(titles), len(set(titles)), key)

    def test_others_closed_cards_and_specials_stay_hidden(self):
        game, _ = table(size=6, humans=2)
        view = bunker.view(game, 2)
        other = view["players"][0]

        self.assertTrue(all(c["title"] is None for c in other["cards"]
                            if c["code"] not in game["players"][0]["open"]))
        self.assertNotIn("special", other)
        self.assertEqual(len(view["mine"]), 6)
        hidden = game["players"][0]["cards"]["bag"]["title"]
        self.assertNotIn(hidden, json.dumps(view["players"], ensure_ascii=False))

        with self.assertRaises(StoryError):
            bunker.view(game, 99)

    def test_turn_order_and_first_round_profession(self):
        game, rng = table(size=4, humans=2)
        self.assertEqual(game["turn"], 0)

        with self.assertRaises(StoryError):
            bunker.apply(game, 2, "reveal", "job", rng)

        bunker.apply(game, 1, "reveal", "bag", rng)
        self.assertEqual(game["players"][0]["open"], ["job"])
        self.assertEqual(game["turn"], 1)

    def test_tie_leads_to_a_revote_between_leaders(self):
        game, rng = table(size=4, humans=4)
        game.update(phase="vote", left=1, votes={}, round=4)

        for uid, target in ((1, 1), (2, 0), (3, 1), (4, 0)):
            bunker.apply(game, uid, "vote", target, rng)

        self.assertEqual(game["phase"], "revote")
        self.assertEqual(game["candidates"], [0, 1])

        with self.assertRaises(StoryError):
            bunker.apply(game, 3, "vote", 2, rng)

    def test_exiled_keep_voting_and_show_all_cards(self):
        game, rng = table(size=4, humans=4)
        game.update(phase="vote", left=1, votes={}, round=4)

        for uid, target in ((1, 3), (2, 3), (3, 3), (4, 0)):
            bunker.apply(game, uid, "vote", target, rng)

        self.assertTrue(game["players"][3]["out"])
        self.assertEqual(len(game["players"][3]["open"]), 6)
        game.update(phase="vote", left=1, votes={})
        self.assertIn(3, bunker._voters(game))

    def test_each_special_condition_can_be_played(self):
        for code in bunker_data.SPECIALS:
            game, rng = table(size=8, humans=8)
            game.update(round=2, left=1, votes={"1": 2})
            game["phase"] = "vote"
            game["players"][0]["special"] = code
            bunker.apply(game, 1, "special", 3 if code in bunker_data.TARGETED else None, rng)
            self.assertTrue(game["players"][0]["used"], code)

            with self.assertRaises(StoryError):
                bunker.apply(game, 1, "special", 3, rng)

            finish(game, rng)

    def test_leaving_hands_the_seat_to_a_bot(self):
        game, rng = table(size=6, humans=3)
        bunker.leave(game, 1, rng)

        self.assertEqual(game["host"], 2)
        self.assertTrue(game["players"][0]["bot"])
        finish(game, rng)

    def test_join_is_closed_after_start_and_limited(self):
        game, _ = table()

        with self.assertRaises(StoryError):
            bunker.join(game, 50, "Поздний")

        lobby = bunker.new_game(1, "Хозяин", size=16)

        for uid in range(2, 17):
            bunker.join(lobby, uid, "Друг")

        with self.assertRaises(StoryError):
            bunker.join(lobby, 17, "Лишний")

    def test_only_the_host_starts_and_skips(self):
        game = bunker.new_game(1, "Хозяин")
        bunker.join(game, 2, "Друг")

        for action in ("start", "force", "size", "again"):
            with self.assertRaises(StoryError):
                bunker.apply(game, 2, action, 8, random.Random(1))

    def test_invite_code(self):
        self.assertEqual(bunker.parse_code("bunker_abcd2345"), "ABCD2345")

        for bad in ("coop_abcd2345", "bunker_", "bunker_abc'; --", None):
            self.assertIsNone(bunker.parse_code(bad))


if __name__ == "__main__":
    unittest.main()
