import json
import random
import unittest

import security

import bunker
import bunker_data
import bunker_live
import bunker_social
import bunker_world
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

    def test_the_game_lasts_ten_stages_with_a_card_for_each(self):
        self.assertEqual((bunker.ROUNDS, len(bunker.CATEGORIES)), (10, 10))
        game, rng = table(size=10)
        finish(game, rng)
        self.assertEqual(game["round"], 10)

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
        self.assertEqual(len(view["mine"]), 10)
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
        self.assertEqual(len(game["players"][3]["open"]), 10)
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


class WorldTests(unittest.TestCase):
    def thing(self, game, seat, key, rng=None, at=None):
        thing = bunker_world.BY_ID[key]
        x, y = at or (thing["x"], thing["y"])

        return bunker_world.use(game, seat, {"id": key, "x": x, "y": y},
                                rng or random.Random(3), bunker.note)

    def deny(self, code, game, seat, key, **more):
        with self.assertRaises(StoryError) as error:
            self.thing(game, seat, key, **more)

        self.assertEqual(error.exception.code, code)

    def game(self, view="3d"):
        rng = random.Random(5)
        game = bunker.new_game(1, "Хозяин", "nuclear", "basic", 6, view)
        bunker.apply(game, 1, "start", None, rng)
        game["world"]["systems"] = {key: 100 for key in bunker_world.SYSTEMS}
        game["world"]["used"] = {}

        for card in game["players"][0]["cards"].values():
            card["tags"] = []

        return game

    def test_only_the_right_profession_repairs(self):
        game = self.game()
        world = game["world"]
        world["systems"]["generator"] = 0
        self.deny("NO_SKILL", game, 0, "generator")
        game["players"][0]["cards"]["job"]["tags"] = ["energy"]
        parts = world["supplies"]["parts"]
        self.thing(game, 0, "generator")
        self.assertEqual(world["systems"]["generator"], 50)
        self.thing(game, 0, "generator")
        self.assertEqual((world["systems"]["generator"], world["supplies"]["parts"]), (100, parts - 1))

    def test_a_skill_card_repairs_slower_and_parts_are_needed(self):
        game = self.game()
        game["players"][0]["cards"]["hobby"]["tags"] = ["water"]
        game["world"]["systems"]["water"] = 0
        self.thing(game, 0, "water")
        self.assertEqual(game["world"]["systems"]["water"], 34)
        game["world"]["supplies"]["parts"] = 0
        self.deny("NO_PARTS", game, 0, "water")

    def test_going_outside_needs_suit_power_and_door(self):
        game = self.game()
        world = game["world"]
        self.deny("NO_SUIT", game, 0, "exit")
        self.thing(game, 0, "locker")
        world["systems"]["generator"] = 0
        self.deny("NO_POWER", game, 0, "exit")
        world["systems"].update(generator=100, door=0)
        self.deny("DOOR_BROKEN", game, 0, "exit")
        world["systems"]["door"] = 100
        self.thing(game, 0, "exit")
        self.assertEqual(bunker_world.zone_of(game, 0), "out")
        self.deny("WRONG_PLACE", game, 0, "pantry")

        food = world["supplies"]["food"]
        self.thing(game, 0, "shop")
        self.deny("ALREADY", game, 0, "shop")
        self.thing(game, 0, "hatch")
        self.assertGreater(world["supplies"]["food"], food)
        self.assertEqual((bunker_world.zone_of(game, 0), world["bags"]), ("in", {}))

    def test_exiled_stay_outside(self):
        game = self.game()
        game["players"][0]["out"] = True
        self.deny("EXILED", game, 0, "hatch")
        self.thing(game, 0, "farm")

    def test_distance_depends_on_the_view(self):
        far = (bunker_world.BY_ID["pantry"]["x"], 8.5)
        self.deny("TOO_FAR", self.game("2d"), 0, "pantry", at=far)
        self.thing(self.game("1d"), 0, "pantry", at=far)

    def test_bad_requests_are_refused(self):
        game = self.game()

        for value in (None, {}, {"id": "нет", "x": 1, "y": 1},
                      {"id": "pantry", "x": True, "y": 1}, {"id": "pantry", "x": float("nan"), "y": 1}):
            with self.assertRaises(StoryError):
                bunker_world.use(game, 0, value, random.Random(1), bunker.note)

    def test_every_thing_can_be_reached_and_used(self):
        for thing in bunker_world.MAP["things"]:
            game = self.game()
            game["players"][0]["cards"]["job"]["tags"] = ["med", "tech"]

            if thing["zone"] == "out":
                game["world"]["away"] = [0]

            try:
                self.assertTrue(self.thing(game, 0, thing["id"]))
            except StoryError as error:
                self.assertEqual(error.code, "NO_SUIT", thing["id"])

    def test_one_dimension_keeps_things_apart(self):
        inside = sorted(t["x"] for t in bunker_world.MAP["things"] if t["zone"] == "in")
        self.assertGreaterEqual(min(b - a for a, b in zip(inside, inside[1:])), 1.4)

    def test_bots_walk_inside_the_bunker_walls(self):
        for step in range(4000):
            x, y, _ = bunker_world.bot_position("ABCD2345", step % 16, step * 0.37, False)
            self.assertTrue(0 < x < bunker_world.MAP["width"] and 0 < y < 9, (x, y))

            # Из комнаты в коридор — только через дверной проём.
            if abs(y - bunker_world.ROOM_DEPTH) < 0.2:
                self.assertTrue(2 <= x % bunker_world.ROOM_WIDTH <= 4, (x, y))


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.game, _ = table(size=4, humans=2)
        bunker_live.forget("LIVE0001")
        bunker_live.publish("LIVE0001", 1, self.game)
        self.host = bunker_live.issue("LIVE0001", 1)
        self.friend = bunker_live.issue("LIVE0001", 2)

    def test_friends_see_each_other_and_bots(self):
        bunker_live.tick(self.host, {"x": 5, "y": 7, "yaw": 1}, True)
        seen = bunker_live.tick(self.friend, {"x": 9, "y": 7, "yaw": 0})
        self.assertEqual(seen["you"], 1)
        self.assertEqual(len(seen["players"]), 3)
        host = next(p for p in seen["players"] if p["seat"] == 0)
        self.assertEqual((host["x"], host["voice"], host["bot"]), (5.0, True, False))

    def test_voice_signals_reach_only_the_addressee(self):
        bunker_live.tick(self.host, signals=[{"to": 1, "data": "offer"}, {"to": 3, "data": "bot"},
                                             {"to": 0, "data": "self"}, {"to": 1, "data": "x" * 17000}])
        self.assertEqual(bunker_live.tick(self.friend)["signals"], [{"from": 0, "data": "offer"}])
        self.assertEqual(bunker_live.tick(self.friend)["signals"], [])

    def test_stale_or_foreign_tickets_are_refused(self):
        for ticket in ("чужой", None, ""):
            with self.assertRaises(StoryError):
                bunker_live.tick(ticket)

        self.game["players"][1]["uid"] = None
        bunker_live.publish("LIVE0001", 2, self.game)

        with self.assertRaises(StoryError):
            bunker_live.tick(self.friend)

    def test_bad_positions_are_refused(self):
        with self.assertRaises(StoryError):
            bunker_live.tick(self.host, {"x": float("inf"), "y": 0, "yaw": 0})


class BalanceTests(unittest.TestCase):
    def test_bot_games_can_be_won_and_lost(self):
        results = []

        for seed in range(120):
            game, rng = table(size=4 + seed % 13, mode="basic", seed=seed)
            finish(game, rng)
            results.append(game["result"]["won"])

        self.assertIn(True, results)
        self.assertIn(False, results)


class SocialTests(unittest.TestCase):
    def game(self, humans=2):
        return table(size=8, humans=humans, seed=3)[0]

    def act(self, game, uid, kind, target, seed=1):
        return bunker.apply(game, uid, "social", {"kind": kind, "target": target}, random.Random(seed))

    def test_names_match_sex_and_all_are_adults(self):
        game = self.game(1)
        for player in game["players"][1:]:
            male = player["cards"]["bio"]["sex"] == "Мужчина"
            self.assertIn(player["name"], bunker.MALE_NAMES if male else bunker.FEMALE_NAMES)
        self.assertTrue(all(p["cards"]["bio"]["age"] >= bunker_social.ADULT for p in game["players"]))

    def test_player_chooses_name_and_sex(self):
        game = bunker.new_game(1, "Аккаунт", size=6, hero={"name": "  Анна  ", "sex": "f"})
        bunker.start(game, random.Random(1))
        self.assertEqual(game["players"][0]["name"], "Анна")
        self.assertEqual(game["players"][0]["cards"]["bio"]["sex"], "Женщина")

    def test_human_needs_consent(self):
        game = self.game()
        self.act(game, 1, "couple", 1)
        self.assertIsNone(bunker_social.partner(game, 0))
        self.assertEqual(bunker.view(game, 2)["offers"], [{"from": 0, "kind": "couple"}])
        self.act(game, 2, "accept", 0)
        self.assertEqual(bunker_social.partner(game, 0), 1)
        game["social"]["marks"].clear()
        before = game["world"]["morale"]
        self.act(game, 1, "night", 1)
        self.assertEqual(game["world"]["morale"], before)
        self.act(game, 2, "accept", 0)
        self.assertGreater(game["world"]["morale"], before)
        self.act(game, 2, "breakup", 0)
        self.assertIsNone(bunker_social.partner(game, 0))

    def test_bot_agrees_only_after_getting_close(self):
        game = self.game(1)
        self.assertIn("мало знакомы", self.act(game, 1, "couple", 2))
        for stage in range(3):
            game["round"] += 1
            self.act(game, 1, "talk", 2)
        with self.assertRaises(StoryError):
            self.act(game, 1, "talk", 2)
        self.act(game, 1, "couple", 2)
        self.assertEqual(bunker_social.partner(game, 0), 2)
        with self.assertRaises(StoryError):
            self.act(game, 1, "couple", 3)

    def test_children_only_for_man_and_woman(self):
        game = self.game(1)
        for seat, sex in ((0, "Мужчина"), (1, "Женщина")):
            cards = game["players"][seat]["cards"]
            cards["bio"].update(sex=sex, age=30, childfree=False)
            cards["health"]["title"] = "Здоров"
        game["social"]["couples"].append([0, 1])
        for stage in range(30):
            game["round"] += 1
            self.act(game, 1, "night", 1, seed=stage)
        self.assertEqual(game["social"]["pregnant"], [1])
        self.assertTrue(bunker._pair(game, [1]))

    def test_minor_is_refused(self):
        game = self.game(1)
        game["players"][1]["cards"]["bio"]["age"] = 17
        for kind in ("talk", "gift", "couple", "night"):
            with self.assertRaises(StoryError):
                self.act(game, 1, kind, 1)

    def test_finale_has_chances_and_story(self):
        game = self.game(1)
        for _ in range(400):
            if game["phase"] == "done":
                break
            bunker.force(game, random.Random(5))
        result = bunker.view(game, 1)["result"]
        self.assertEqual(len(result["story"]), bunker.ROUNDS)
        self.assertTrue(0 <= result["chances"]["out"] <= 45)
        self.assertTrue(3 <= result["chances"]["in"] <= 96)


class LimitTests(unittest.TestCase):
    def test_live_limit_is_separate(self):
        self.assertTrue(all(security.allow("a", 1.0) for _ in range(security.MAX_REQUESTS)))
        self.assertFalse(security.allow("a", 1.0))
        self.assertTrue(all(security.allow("live:a", 1.0, security.LIVE_REQUESTS)
                            for _ in range(security.LIVE_REQUESTS)))
        self.assertFalse(security.allow("live:a", 1.0, security.LIVE_REQUESTS))


if __name__ == "__main__":
    unittest.main()
