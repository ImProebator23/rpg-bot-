"""«Бункер»: правила настольной игры, боты и хранение партий.

Состояние партии — обычный словарь. Правила не зависят от базы: их можно
проверять отдельно. Игрок видит только то, что ему положено (view).
"""

import json
import random
import secrets
import threading

import bunker_data as data
import bunker_live
import bunker_social
import bunker_world
from database import db
from stories import StoryError

MIN_PLAYERS = 4
MAX_PLAYERS = 16
ROUNDS = 10
CATEGORIES = (
    ("job", "Профессия"), ("bio", "Биология"), ("health", "Здоровье"),
    ("hobby", "Хобби"), ("bag", "Багаж"), ("fact", "Факт"),
    ("skill", "Навык"), ("trait", "Характер"), ("phobia", "Фобия"), ("secret", "Секрет"),
)
NAMES = dict(CATEGORIES)


def _plan(count):
    """Когда изгоняют: в первом этапе никогда, дальше равномерно до десятого."""

    plan = [0] * ROUNDS
    exiles = count - count // 2

    for j in range(exiles):
        plan[ROUNDS - 1 - j * (ROUNDS - 1) // exiles] += 1

    return tuple(plan)


# Сколько изгоняют на каждом из десяти этапов при 4–16 игроках.
SCHEDULE = {count: _plan(count) for count in range(MIN_PLAYERS, MAX_PLAYERS + 1)}
# Колода каждой карты (биология составляется отдельно).
DECKS = {
    "job": data.PROFESSIONS, "health": data.HEALTH, "hobby": data.HOBBIES,
    "bag": data.BAGGAGE, "fact": data.FACTS, "skill": data.SKILLS,
    "trait": data.TRAITS, "phobia": data.PHOBIAS, "secret": data.SECRETS,
}
# Версия правил: партии старого образца возвращаются в комнату ожидания.
RULES_VERSION = 3
MODES = {"basic": "Базовый", "story": "История выживания"}
MALE_NAMES = (
    "Аркадий", "Глеб", "Егор", "Захар", "Кирилл", "Матвей", "Олег", "Роман",
    "Тимур", "Денис", "Илья", "Артём", "Марк", "Богдан", "Степан", "Юрий",
)
FEMALE_NAMES = (
    "Вера", "Дарина", "Жанна", "Инга", "Лада", "Нина", "Полина", "Софья",
    "Алина", "Марина", "Ольга", "Ксения", "Таисия", "Юлия", "Эмма", "Яна",
)
SEXES = {"m": "Мужчина", "f": "Женщина"}
CHAT_LIMIT = 80
MESSAGE_LIMIT = 300
USEFUL_NEEDED = 5


def fail(code, message, status=400):
    raise StoryError(code, message, status)


# ------------------------------------------------------------
# Карты
# ------------------------------------------------------------

def _bio(rng, sex=None):
    sex = sex or rng.choice(("Мужчина", "Женщина"))
    age = rng.randint(18, 75)
    childfree = rng.random() < 0.1
    title = f"{sex}, {age} {_years(age)}" + (", чайлдфри" if childfree else "")

    return {"title": title, "tags": [], "sex": sex, "age": age, "childfree": childfree}


def _years(age):
    if 11 <= age % 100 <= 14:
        return "лет"

    return {1: "год", 2: "года", 3: "года", 4: "года"}.get(age % 10, "лет")


def _health(title, bad):
    return {"title": title, "tags": [], "bad": bad}


def _card(row):
    return {"title": row[0], "tags": list(row[1])}


def _decks(rng):
    """Перемешанные колоды на всю партию."""

    decks = {code: list(rows) for code, rows in DECKS.items()}

    for deck in decks.values():
        rng.shuffle(deck)

    return decks


def _draw(game, category, rng):
    """Новая карта взамен старой (для особых условий)."""

    used = {p["cards"][category]["title"] for p in game["players"]}
    source = DECKS[category]
    row = rng.choice([row for row in source if row[0] not in used] or list(source))

    return _health(*row) if category == "health" else _card(row)


# ------------------------------------------------------------
# Ход партии
# ------------------------------------------------------------

def new_game(host, name, scenario="", mode="basic", size=8, view="3d", solo=False, hero=None):
    """Комната до начала партии."""

    if mode not in MODES:
        fail("BAD_MODE", "Нет такого режима.")
    if view not in bunker_world.VIEWS:
        fail("BAD_VIEW", "Нет такого вида.")
    if scenario and scenario not in data.CATASTROPHES:
        fail("BAD_SCENARIO", "Нет такой катастрофы.")

    return {
        "phase": "lobby", "host": host, "mode": mode, "scenario": scenario,
        "size": clamp_size(size), "players": [_seat(host, name, hero)],
        "view": view, "solo": bool(solo), "rules": RULES_VERSION,
        "chat": [], "log": [],
    }


def clamp_size(size):
    if not isinstance(size, int) or isinstance(size, bool):
        fail("BAD_SIZE", "Укажи число игроков.")

    return max(MIN_PLAYERS, min(MAX_PLAYERS, size))


def _seat(uid, name, hero=None):
    """hero — кем человек хочет играть: имя персонажа и пол (m или f)."""

    hero = hero or {}
    custom = " ".join(hero["name"].split())[:20] if isinstance(hero.get("name"), str) else ""
    pref = hero.get("sex") if hero.get("sex") in SEXES else ""

    return {"uid": uid, "name": custom or (name or "Игрок").strip()[:30] or "Игрок",
            "bot": uid is None, "pref": pref}


def join(game, uid, name, hero=None):
    if seat_of(game, uid) is not None:
        return
    if game["phase"] != "lobby":
        fail("GAME_STARTED", "Партия уже началась.", 409)
    if len(game["players"]) >= MAX_PLAYERS:
        fail("ROOM_FULL", "За столом уже нет мест.", 409)

    game["players"].append(_seat(uid, name, hero))
    game["size"] = max(game["size"], len(game["players"]))


def leave(game, uid, rng):
    """Уход из-за стола: в начатой партии место занимает бот."""

    seat = seat_of(game, uid)

    if seat is None:
        return

    if game["phase"] == "lobby":
        del game["players"][seat]
    else:
        player = game["players"][seat]
        player.update(uid=None, bot=True, ready=False)
        bunker_social.drop_offers(game, seat)
        player["name"] = f"{player['name']} (бот)"[:36]

    humans = [p["uid"] for p in game["players"] if p["uid"] is not None]

    if game["host"] == uid and humans:
        game["host"] = humans[0]

    if game["phase"] not in ("lobby", "done") and humans:
        advance(game, rng)


def seat_of(game, uid):
    for index, player in enumerate(game["players"]):
        if uid is not None and player["uid"] == uid:
            return index

    return None


def say(game, seat, text):
    game["chat"].append({"seat": seat, "name": game["players"][seat]["name"], "text": text})
    del game["chat"][:-CHAT_LIMIT]


def note(game, text):
    game["log"].append(text)
    del game["log"][:-60]


def alive(game):
    return [i for i, p in enumerate(game["players"]) if not p["out"]]


def start(game, rng):
    """Раздача: катастрофа, бункер, угрозы и карты персонажей."""

    if game["phase"] != "lobby":
        fail("GAME_STARTED", "Партия уже началась.", 409)

    taken = {p["name"] for p in game["players"]}
    free = {sex: [n for n in names if n not in taken]
            for sex, names in (("m", MALE_NAMES), ("f", FEMALE_NAMES))}

    for names in free.values():
        rng.shuffle(names)

    # Боты: мужчин и женщин поровну.
    first = rng.choice(("m", "f"))

    while len(game["players"]) < game["size"]:
        sex = first if len(game["players"]) % 2 else ("f" if first == "m" else "m")
        name = free[sex].pop() if free[sex] else f"Бот {len(game['players'])}"
        game["players"].append(_seat(None, name, {"sex": sex}))
        game["players"][-1]["name"] = name

    count = len(game["players"])
    decks = _decks(rng)
    specials = list(data.SPECIALS)
    rng.shuffle(specials)

    for index, player in enumerate(game["players"]):
        cards = {code: _card(decks[code][index]) for code in DECKS if code != "health"}
        cards.update(bio=_bio(rng, SEXES.get(player.get("pref"))), health=_health(*decks["health"][index]))
        player.update(
            cards=cards,
            open=[], out=False, ready=False, used=False,
            immune=False, double=False, mute=False,
            special=specials[index % len(specials)],
        )

    scenario = game["scenario"] or rng.choice(list(data.CATASTROPHES))
    bunker = rng.sample(data.BUNKER_CARDS, ROUNDS)
    threats = rng.sample(data.THREATS, ROUNDS)
    game.update(
        scenario=scenario, round=0, seats=count // 2,
        schedule=list(SCHEDULE[count]),
        bunker=[_card(row) for row in bunker],
        threats=[{"title": t, "tags": list(tags), "gone": False} for t, tags in threats],
        place={
            "months": rng.choice((6, 9, 12, 18, 24, 36)),
            "area": rng.choice((40, 60, 90, 120, 200)),
        },
        votes={}, candidates=None, left=0, turn=None, result=None, chat=[], log=[],
        world=bunker_world.create(game["view"], count, rng),
        social=bunker_social.create(),
    )
    note(game, f"Партия началась: {count} за столом, мест в бункере {game['seats']}.")
    _new_round(game, rng)
    advance(game, rng)


def _new_round(game, rng):
    game["round"] += 1
    game.update(phase="reveal", turn=alive(game)[0], votes={}, candidates=None)
    game["left"] = game["schedule"][game["round"] - 1]

    for player in game["players"]:
        player.update(ready=False, immune=False, double=False, mute=False)

    index = game["round"] - 1
    note(game, f"Этап {game['round']}. В бункере: {game['bunker'][index]['title']}. "
               f"Угроза: {game['threats'][index]['title']}.")
    bunker_world.next_stage(game, rng, note)
    bunker_social.next_stage(game, rng, note)


def _next_turn(game):
    later = [i for i in alive(game) if i > game["turn"]]

    if later:
        game["turn"] = later[0]
    else:
        game.update(phase="discuss", turn=None)


def reveal(game, seat, category, rng):
    if game["phase"] != "reveal" or game["turn"] != seat:
        fail("NOT_YOUR_TURN", "Сейчас не твоя очередь.", 409)

    player = game["players"][seat]

    # В первом раунде открывается профессия (если её уже не выбили допросом).
    if game["round"] == 1 and "job" not in player["open"]:
        category = "job"
    if category not in NAMES or category in player["open"]:
        fail("BAD_CARD", "Выбери закрытую карту.")

    player["open"].append(category)
    note(game, f"{player['name']} открывает карту «{NAMES[category]}»: "
               f"{player['cards'][category]['title']}.")

    _next_turn(game)


def _start_vote(game, rng, candidates=None):
    game.update(phase="revote" if candidates else "vote", votes={}, candidates=candidates)

    for player in game["players"]:
        player["ready"] = False

    # Если под защитой все, защита не действует: кто-то должен уйти.
    if all(game["players"][i]["immune"] for i in alive(game)):
        for player in game["players"]:
            player["immune"] = False

    if not candidates:
        _bot_specials(game, rng)


def _targets(game, seat):
    pool = game["candidates"] or alive(game)

    return [i for i in pool if i != seat and not game["players"][i]["out"]
            and not game["players"][i]["immune"]]


def _voters(game):
    """Голосуют все, включая изгнанных; кроме лишённых голоса."""

    return [i for i, p in enumerate(game["players"]) if not p["mute"] and _targets(game, i)]


def vote(game, seat, target, rng):
    if game["phase"] not in ("vote", "revote"):
        fail("NO_VOTE", "Сейчас нет голосования.", 409)
    if seat not in _voters(game):
        fail("NO_VOICE", "Ты не голосуешь в этот раз.", 409)
    if target not in _targets(game, seat):
        fail("BAD_TARGET", "За этого игрока голосовать нельзя.")

    game["votes"][str(seat)] = target


def _tally(game, rng):
    score = {}

    for voter, target in game["votes"].items():
        voter = game["players"][int(voter)]

        if not voter["mute"] and not game["players"][target]["immune"]:
            score[target] = score.get(target, 0) + (2 if voter["double"] else 1)

    if not score:
        # Все голоса пропали (например, из-за неприкосновенности).
        pool = [i for i in alive(game) if not game["players"][i]["immune"]]
        score = {i: 0 for i in pool or alive(game)}

    top = max(score.values())
    leaders = sorted(i for i, value in score.items() if value == top)
    note(game, "Голоса: " + ", ".join(
        f"{game['players'][i]['name']} — {value}" for i, value in
        sorted(score.items(), key=lambda item: -item[1])) + ".")

    if len(leaders) > 1 and game["phase"] == "vote":
        note(game, "Ничья. Кандидаты оправдываются, затем переголосование.")
        _start_vote(game, rng, leaders)
        return

    loser = leaders[0] if len(leaders) == 1 else rng.choice(leaders)

    if len(leaders) > 1:
        note(game, "Снова ничья: решает жребий.")

    _exile(game, loser)
    game["left"] -= 1

    if game["left"] > 0:
        _start_vote(game, rng)
    else:
        _end_round(game, rng)


def _exile(game, seat):
    player = game["players"][seat]
    player["out"] = True
    player["open"] = [code for code, _ in CATEGORIES]
    note(game, f"🚪 {player['name']} изгнан и открывает все карты.")
    bunker_world.exile(game, seat)


def _end_round(game, rng):
    if game["round"] >= ROUNDS:
        _finish(game, rng)
    else:
        _new_round(game, rng)


def ready(game, seat, rng):
    """Обсуждение закончено: ждём всех людей, боты согласны сразу."""

    if game["phase"] != "discuss":
        fail("NOT_DISCUSSION", "Сейчас не обсуждение.", 409)

    game["players"][seat]["ready"] = True


def _after_discussion(game, rng):
    if game["left"] > 0:
        _start_vote(game, rng)
    else:
        _end_round(game, rng)


def advance(game, rng):
    """Двигает партию, пока не понадобится решение человека."""

    for _ in range(2000):
        phase = game["phase"]

        if phase in ("lobby", "done"):
            return

        humans = [p for p in game["players"] if not p["bot"]]

        if phase == "reveal":
            player = game["players"][game["turn"]]

            # Изгнанный или уже всё открывший пропускает очередь.
            if player["out"] or len(player["open"]) == len(CATEGORIES):
                _next_turn(game)
                continue
            if not player["bot"]:
                return

            reveal(game, game["turn"], _bot_card(game, player, rng), rng)
        elif phase == "discuss":
            if humans and not all(p["ready"] for p in humans):
                return

            _after_discussion(game, rng)
        else:
            voters = _voters(game)

            for seat in voters:
                if game["players"][seat]["bot"] and str(seat) not in game["votes"]:
                    game["votes"][str(seat)] = _bot_vote(game, seat, rng)

            if any(str(seat) not in game["votes"] for seat in voters):
                return

            _tally(game, rng)

    raise RuntimeError("Партия бункера не остановилась.")


def force(game, rng):
    """Ведущий не ждёт молчунов: за них решает случай и логика ботов."""

    if game["phase"] == "reveal":
        player = game["players"][game["turn"]]
        reveal(game, game["turn"], _bot_card(game, player, rng), rng)
    elif game["phase"] == "discuss":
        for player in game["players"]:
            player["ready"] = True
    elif game["phase"] in ("vote", "revote"):
        for seat in _voters(game):
            game["votes"].setdefault(str(seat), _bot_vote(game, seat, rng))
    else:
        fail("NOTHING_TO_SKIP", "Пропускать нечего.", 409)

    advance(game, rng)


# ------------------------------------------------------------
# Особые условия
# ------------------------------------------------------------

def use_special(game, seat, target, rng):
    if game["phase"] in ("lobby", "done"):
        fail("NOT_NOW", "Партия не идёт.", 409)

    player = game["players"][seat]
    code = player["special"]

    if player["used"]:
        fail("USED", "Особое условие уже сыграно.", 409)

    other = None

    if code in data.TARGETED:
        if (not isinstance(target, int) or isinstance(target, bool)
                or not 0 <= target < len(game["players"]) or target == seat):
            fail("BAD_TARGET", "Выбери другого игрока.")

        other = game["players"][target]

    voting = game["phase"] in ("vote", "revote")

    if code == "revote":
        if not voting:
            fail("NOT_NOW", "Эта карта играется во время голосования.", 409)
        game["votes"] = {}
    elif code == "immune":
        if player["out"]:
            fail("NOT_NOW", "Изгнанному неприкосновенность не нужна.", 409)
        if len([i for i in alive(game) if not game["players"][i]["immune"]]) < 2:
            fail("NOT_NOW", "Сейчас кого-то всё равно придётся изгнать.", 409)
        player["immune"] = True
        game["votes"] = {k: v for k, v in game["votes"].items() if v != seat}
        if game["candidates"]:
            game["candidates"] = [i for i in game["candidates"] if i != seat]
            if len(game["candidates"]) < 2:
                game.update(phase="vote", candidates=None, votes={})
    elif code == "double":
        player["double"] = True
    elif code == "mute":
        other["mute"] = True
        game["votes"].pop(str(target), None)
    elif code == "heal":
        player["cards"]["health"] = _health("Полностью здоров", False)
    elif code == "infect":
        other["cards"]["health"] = _draw(game, "health", rng)
    elif code in ("swap_bag", "swap_job"):
        key = "bag" if code == "swap_bag" else "job"
        player["cards"][key], other["cards"][key] = other["cards"][key], player["cards"][key]
    elif code == "new_hobby":
        player["cards"]["hobby"] = _draw(game, "hobby", rng)
    elif code == "expose":
        closed = [c for c, _ in CATEGORIES if c not in other["open"]]
        if not closed:
            fail("BAD_TARGET", "У этого игрока всё уже открыто.")
        other["open"].append(rng.choice(closed))
    elif code == "seat":
        later = [i for i in range(game["round"], ROUNDS) if game["schedule"][i]]
        pending = max(0, game["left"])
        if not later and not pending:
            fail("NOT_NOW", "Изгнаний больше не будет.", 409)
        game["seats"] += 1
        # Снимается самое позднее изгнание.
        if later:
            game["schedule"][later[-1]] -= 1
        else:
            game["left"] -= 1
    elif code == "calm":
        shown = [t for t in game["threats"][:game["round"]] if not t["gone"]]
        if not shown:
            fail("NOT_NOW", "Открытых угроз нет.", 409)
        rng.choice(shown)["gone"] = True

    player["used"] = True
    title = data.SPECIALS[code][0]
    note(game, f"✨ {player['name']}: особое условие «{title}»"
               + (f" → {other['name']}" if other else "") + ".")

    # Если изгонять в этом раунде стало некого, голосование не нужно.
    if game["phase"] in ("vote", "revote") and game["left"] <= 0:
        _end_round(game, rng)

    advance(game, rng)


# ------------------------------------------------------------
# Боты
# ------------------------------------------------------------

def _needs(game):
    needs = list(data.CATASTROPHES[game["scenario"]][2])

    for threat in game["threats"][:game["round"]]:
        if not threat["gone"]:
            needs.extend(threat["tags"])

    return needs


def _worth(game, card, code):
    """Насколько открытая карта помогает выжить."""

    needs = _needs(game)
    value = sum(1.0 + needs.count(tag) * 0.6 for tag in card["tags"])

    if code == "health":
        value = -2.5 if card["bad"] else 1.0
    elif code == "bio":
        value = -1.0 if card["age"] > 60 else (1.0 if 20 <= card["age"] <= 45 else 0.3)
        value -= 0.5 if card["childfree"] else 0

    return value


def _public_score(game, seat):
    player = game["players"][seat]

    # Закрытая карта неизвестна: считается средней.
    return sum(
        _worth(game, player["cards"][code], code) if code in player["open"] else 0.6
        for code, _ in CATEGORIES
    )


def _bot_card(game, player, rng):
    if game["round"] == 1 and "job" not in player["open"]:
        return "job"

    closed = [c for c, _ in CATEGORIES if c not in player["open"]]

    return max(closed, key=lambda c: _worth(game, player["cards"][c], c) + rng.random())


def _bot_vote(game, seat, rng):
    return min(_targets(game, seat),
               key=lambda i: _public_score(game, i) + rng.random() * 2.5)


def _bot_specials(game, rng):
    """Боты играют особые условия, когда это им выгодно."""

    living = alive(game)
    worst = sorted(living, key=lambda i: _public_score(game, i))[:2]

    for seat, player in enumerate(game["players"]):
        if not player["bot"] or player["used"] or game["left"] <= 0:
            continue

        code = player["special"]

        if (code == "immune" and seat in worst and len(living) > 2 and rng.random() < 0.6) \
                or (code == "double" and rng.random() < 0.35) \
                or (code == "heal" and player["cards"]["health"]["bad"] and rng.random() < 0.6):
            if code == "immune":
                player["immune"] = True
            elif code == "double":
                player["double"] = True
            else:
                player["cards"]["health"] = _health("Полностью здоров", False)

            player["used"] = True
            note(game, f"✨ {player['name']}: особое условие «{data.SPECIALS[code][0]}».")


# ------------------------------------------------------------
# Финал
# ------------------------------------------------------------

def _useful(cards, tags):
    return [c["title"] for c in cards if set(c["tags"]) & set(tags)]


def _cards_of(game, seats):
    return [game["players"][i]["cards"][code] for i in seats for code, _ in CATEGORIES]


def _pair(game, seats):
    """Есть ли будущий ребёнок или мужчина и женщина, способные продолжить род."""

    if any(bunker_social.pregnant(game, i) for i in seats):
        return True

    fit = {
        game["players"][i]["cards"]["bio"]["sex"] for i in seats
        if not game["players"][i]["cards"]["bio"]["childfree"]
        and game["players"][i]["cards"]["bio"]["age"] <= 50
        and game["players"][i]["cards"]["health"]["title"] != "Бесплодие"
    }

    return len(fit) == 2


def _face(game, seats, extra, threat, rng, lines):
    """Одна угроза для группы. Возвращает выживших."""

    if not seats:
        return []

    found = _useful(_cards_of(game, seats) + extra, threat["tags"])

    if len(found) >= USEFUL_NEEDED:
        lines.append(f"✅ {threat['title']}: справились ({', '.join(found[:3])}).")
        return seats

    lot = rng.choice(list(seats) + [None])

    if lot is None:
        lines.append(f"💀 {threat['title']}: помочь было нечем, группа погибла.")
        return []

    lines.append(f"🕯 {threat['title']}: гибнет {game['players'][lot]['name']}.")

    return [i for i in seats if i != lot]


def _chances(game, inside, outside, needs, won):
    """Оценка шансов для экрана финала, в процентах."""

    world = game["world"]
    working = len(world["systems"]) - len(bunker_world.broken(world))
    useful = len(_useful(_cards_of(game, inside) + game["bunker"], needs)) if inside else 0
    value = 10 + min(useful, 8) * 6 + working * 3 + world["morale"] // 10
    value += 10 if world["supplies"]["food"] and world["supplies"]["water"] else 0
    value = max(55, min(96, value)) if won else max(3, min(38, value))
    lone = len(_useful(_cards_of(game, outside), needs)) if outside else 0

    return {"in": value if inside else 0, "out": min(45, 3 + min(lone, 6) * 5) if outside else 0}


def _finish(game, rng):
    inside = alive(game)
    outside = [i for i in range(len(game["players"])) if i not in inside]
    title, _, needs = data.CATASTROPHES[game["scenario"]]
    rebirth = len(game["players"]) >= 8
    lines = []

    for player in game["players"]:
        player["open"] = [code for code, _ in CATEGORIES]

    if game["mode"] == "story":
        threats = [t for t in game["threats"] if not t["gone"]] or game["threats"]
        lines.append("Бункер встречает угрозу.")
        inside = _face(game, inside, game["bunker"], rng.choice(threats), rng, lines)
        lines.append("Изгнанные встречают две угрозы.")

        for threat in rng.sample(threats, min(2, len(threats))):
            outside = _face(game, outside, [], threat, rng, lines)

        found = _useful(_cards_of(game, inside) + game["bunker"], needs) if inside else []
        won = len(found) >= USEFUL_NEEDED

        if inside:
            lines.append(f"{title}: полезных карт {len(found)} из нужных {USEFUL_NEEDED}.")
        if outside:
            lines.append("Снаружи уцелели: "
                         + ", ".join(game["players"][i]["name"] for i in outside) + ".")
    else:
        won = bool(inside)

    for reason in bunker_world.verdict(game["world"]):
        won = False
        lines.append(reason)

    if won and rebirth and not _pair(game, inside):
        won = False
        lines.append("Выжившие не смогут продолжить род: человечество угаснет.")

    for i in inside:
        if bunker_social.pregnant(game, i):
            lines.append(f"👶 {game['players'][i]['name']} ждёт ребёнка: у бункера есть будущее.")

    chances = _chances(game, inside, [i for i in range(len(game["players"])) if i not in inside], needs, won)
    winners = inside if won else []
    names = ", ".join(game["players"][i]["name"] for i in inside) or "никто"
    lines.append(f"В бункере: {names}.")

    if won:
        lines.extend((
            "Через 3 месяца: вахты расписаны, припасы посчитаны, спорят уже только о мелочах.",
            "Через 6 месяцев: первая большая поломка пережита вместе.",
            "Через 9 месяцев: появились свои традиции и первые новости снаружи.",
            f"Через {game['place']['months']} месяцев: дверь открывается. Вы выжили.",
        ))
    else:
        lines.extend((
            "Через 3 месяца: начались ссоры, и некому было их остановить.",
            "Через 6 месяцев: припасы тают, ошибки копятся.",
            "Бункер замолчал. Эта группа не пережила катастрофу.",
        ))

    game.update(phase="done", turn=None, votes={}, candidates=None,
                result={"won": won, "winners": winners, "lines": lines, "chances": chances,
                        "inside": inside,
                        "story": [{"find": card["title"], "threat": threat["title"]}
                                  for card, threat in zip(game["bunker"], game["threats"])]})
    note(game, "Партия окончена.")


# ------------------------------------------------------------
# Что видит игрок
# ------------------------------------------------------------

def catalog():
    return {
        "scenarios": [{"key": k, "title": v[0], "story": v[1]}
                      for k, v in data.CATASTROPHES.items()],
        "modes": [{"key": k, "title": v} for k, v in MODES.items()],
        "views": [{"key": k, "title": v} for k, v in bunker_world.VIEWS.items()],
        "min": MIN_PLAYERS, "max": MAX_PLAYERS,
    }


def view(game, uid):
    seat = seat_of(game, uid)

    if seat is None:
        fail("NOT_IN_GAME", "Ты не за этим столом.", 404)

    scenario = data.CATASTROPHES.get(game["scenario"])
    result = {
        "phase": game["phase"], "mode": game["mode"], "mode_title": MODES[game["mode"]],
        "you": seat, "host": game["host"] == uid, "size": game["size"],
        "scenario": {"title": scenario[0], "story": scenario[1],
                     "needs": [data.TAGS[t] for t in scenario[2]]} if scenario else None,
        "chat": game["chat"], "log": game["log"], "view": game.get("view", "3d"),
        # Чат и голос — только там, где за столом могут быть живые друзья.
        "friends": not game.get("solo"),
    }

    if game["phase"] == "lobby":
        result["players"] = [{"name": p["name"]} for p in game["players"]]
        return result

    done = game["phase"] == "done"
    voting = game["phase"] in ("vote", "revote")
    me = game["players"][seat]
    special = data.SPECIALS[me["special"]]
    social = game["social"]
    mate = bunker_social.partner(game, seat)
    result.update({
        "offers": [{"from": o["from"], "kind": o["kind"]} for o in social["offers"] if o["to"] == seat],
        "partner": mate,
        "scenario_key": game["scenario"],
        "round": game["round"], "rounds": ROUNDS, "seats": game["seats"],
        "left": max(0, game["left"]), "turn": game["turn"], "place": game["place"],
        "bunker": [c["title"] for c in game["bunker"][:game["round"]]],
        "threats": [t["title"] for t in game["threats"][:game["round"]] if not t["gone"]],
        "players": [{
            "name": p["name"], "bot": p["bot"], "out": p["out"], "ready": p["ready"],
            "immune": p["immune"], "voted": str(i) in game["votes"],
            # Пол и пара видны всем: это не тайна карт.
            "sex": p["cards"]["bio"]["sex"], "partner": bunker_social.partner(game, i),
            "pregnant": bunker_social.pregnant(game, i),
            "affinity": bunker_social.affinity(game, seat, i) if i != seat else 0,
            "cards": [{
                "code": code, "label": label,
                "title": p["cards"][code]["title"] if code in p["open"] else None,
            } for code, label in CATEGORIES],
        } for i, p in enumerate(game["players"])],
        "mine": [{
            "code": code, "label": label, "title": me["cards"][code]["title"],
            "open": code in me["open"],
        } for code, label in CATEGORIES],
        "special": {"title": special[0], "text": special[1], "used": me["used"],
                    "targeted": me["special"] in data.TARGETED},
        "targets": _targets(game, seat) if voting and seat in _voters(game) else [],
        "my_vote": game["votes"].get(str(seat)),
        "candidates": game["candidates"],
        "result": game["result"] if done else None,
        "world": _world_view(game, seat),
    })

    return result


def _world_view(game, seat):
    world = game["world"]

    return {
        "systems": {key: {"title": row[0], "icon": row[1], "state": world["systems"][key]}
                    for key, row in bunker_world.SYSTEMS.items()},
        "supplies": world["supplies"], "morale": world["morale"], "suits": world["suits"],
        "gear": seat in world["gear"], "bag": world["bags"].get(str(seat), {}),
        "zone": bunker_world.zone_of(game, seat),
    }


# ------------------------------------------------------------
# Хранение
# ------------------------------------------------------------

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS rpg_bunker_games (
        code TEXT PRIMARY KEY,
        state TEXT NOT NULL,
        version BIGINT NOT NULL DEFAULT 1,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS rpg_bunker_members (
        user_id BIGINT PRIMARY KEY
            REFERENCES rpg_users(telegram_id) ON DELETE CASCADE,
        code TEXT NOT NULL
            REFERENCES rpg_bunker_games(code) ON DELETE CASCADE
    )
    """,
)

_schema_lock = threading.Lock()
_schema_ready = False


def ensure_schema():
    global _schema_ready

    with _schema_lock:
        if _schema_ready:
            return

        with db() as conn:
            for statement in SCHEMA:
                conn.execute(statement)

        _schema_ready = True


def parse_code(argument):
    if not isinstance(argument, str) or not argument.startswith("bunker_"):
        return None

    code = argument[len("bunker_"):]

    if len(code) != 8 or not all(c.isascii() and c.isalnum() for c in code):
        return None

    return code.upper()


def _user_name(conn, user_id):
    row = conn.execute(
        "SELECT first_name FROM rpg_users WHERE telegram_id = %s", (user_id,)
    ).fetchone()

    return row["first_name"] if row else "Игрок"


def _load(conn, code):
    row = conn.execute(
        "SELECT state, version FROM rpg_bunker_games WHERE code = %s FOR UPDATE", (code,)
    ).fetchone()

    if not row:
        return None, 0

    game = json.loads(row["state"])

    if game.get("rules") != RULES_VERSION:
        _reset(game)
        game.update(rules=RULES_VERSION, view="3d", solo=False)

    return game, row["version"]


def _save(conn, code, game, version):
    conn.execute(
        "UPDATE rpg_bunker_games SET state = %s, version = %s, updated_at = NOW() "
        "WHERE code = %s",
        (json.dumps(game, ensure_ascii=False), version + 1, code),
    )


def _current(conn, user_id):
    row = conn.execute(
        "SELECT code FROM rpg_bunker_members WHERE user_id = %s", (user_id,)
    ).fetchone()

    return row["code"] if row else None


def _show(game, code, user_id, version):
    bunker_live.publish(code, version, game)
    result = view(game, user_id)
    result.update(code=code, version=version)

    return result


def current(user_id):
    """Партия игрока или None."""

    ensure_schema()

    with db() as conn:
        code = _current(conn, user_id)

        if not code:
            return None

        game, version = _load(conn, code)

        if game is None or seat_of(game, user_id) is None:
            return None

        return _show(game, code, user_id, version)


def _quit(conn, user_id, rng):
    code = _current(conn, user_id)

    if not code:
        return

    game, version = _load(conn, code)
    conn.execute("DELETE FROM rpg_bunker_members WHERE user_id = %s", (user_id,))

    if game is None:
        return

    leave(game, user_id, rng)

    if any(p["uid"] is not None for p in game["players"]):
        _save(conn, code, game, version)
    else:
        conn.execute("DELETE FROM rpg_bunker_games WHERE code = %s", (code,))
        bunker_live.forget(code)
        return

    bunker_live.publish(code, version + 1, game)


def create(user_id, scenario, mode, size, solo, view="3d", rng=None, hero=None):
    ensure_schema()
    rng = rng or random.SystemRandom()

    with db() as conn:
        game = new_game(user_id, _user_name(conn, user_id), scenario, mode, size, view, solo, hero)

        if solo:
            start(game, rng)

        _quit(conn, user_id, rng)
        conn.execute(
            "DELETE FROM rpg_bunker_games WHERE updated_at < NOW() - INTERVAL '7 days'"
        )
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        code = "".join(secrets.choice(alphabet) for _ in range(8))
        conn.execute(
            "INSERT INTO rpg_bunker_games (code, state) VALUES (%s, %s)",
            (code, json.dumps(game, ensure_ascii=False)),
        )
        conn.execute(
            "INSERT INTO rpg_bunker_members (user_id, code) VALUES (%s, %s)", (user_id, code)
        )

        return _show(game, code, user_id, 1)


def enter(user_id, code, rng=None, hero=None):
    ensure_schema()
    rng = rng or random.SystemRandom()

    with db() as conn:
        game, version = _load(conn, code)

        if game is None:
            fail("ROOM_NOT_FOUND", "Приглашение недействительно.", 404)

        if seat_of(game, user_id) is None:
            join(game, user_id, _user_name(conn, user_id), hero)
            _quit(conn, user_id, rng)
            conn.execute(
                "INSERT INTO rpg_bunker_members (user_id, code) VALUES (%s, %s)",
                (user_id, code),
            )
            _save(conn, code, game, version)
            version += 1

        return _show(game, code, user_id, version)


def quit_game(user_id, rng=None):
    ensure_schema()

    with db() as conn:
        _quit(conn, user_id, rng or random.SystemRandom())


def _reset(game):
    """Назад в комнату ожидания с теми же людьми."""

    game["players"] = [_seat(p["uid"], p["name"], {"sex": p.get("pref")})
                       for p in game["players"] if p["uid"] is not None]
    game.pop("world", None)
    game.pop("social", None)
    game.update(phase="lobby", scenario="", chat=[], log=[])


def live_ticket(user_id):
    """Пропуск к быстрым обращениям своего стола."""

    ensure_schema()

    with db() as conn:
        code = _current(conn, user_id)
        game, version = _load(conn, code) if code else (None, 0)

    if game is None or seat_of(game, user_id) is None:
        fail("ROOM_NOT_FOUND", "Партия не найдена.", 404)

    bunker_live.publish(code, version, game)

    return bunker_live.issue(code, user_id)


def apply(game, user_id, action, value, rng):
    """Одно действие игрока за столом."""

    seat = seat_of(game, user_id)

    if seat is None:
        fail("NOT_IN_GAME", "Ты не за этим столом.", 404)

    if action == "say":
        if game.get("solo"):
            fail("NO_CHAT", "В игре с ботами чата нет.", 409)
        text = " ".join(value.split()) if isinstance(value, str) else ""
        if not text or len(text) > MESSAGE_LIMIT:
            fail("BAD_MESSAGE", f"Сообщение — от 1 до {MESSAGE_LIMIT} символов.")
        say(game, seat, text)
        return

    if action in ("start", "force", "again", "size") and game["host"] != user_id:
        fail("NOT_HOST", "Это может только хозяин стола.", 403)

    if action == "start":
        start(game, rng)
        return
    if action == "size":
        if game["phase"] != "lobby":
            fail("NOT_NOW", "Партия уже идёт.", 409)
        game["size"] = max(len(game["players"]), clamp_size(value))
        return
    if action == "again":
        if game["phase"] != "done":
            fail("NOT_NOW", "Партия ещё идёт.", 409)
        _reset(game)
        return

    if game["phase"] in ("lobby", "done"):
        fail("NOT_NOW", "Партия не идёт.", 409)

    if action == "use":
        return bunker_world.use(game, seat, value, rng, note)
    if action == "social":
        return bunker_social.act(game, seat, value, rng, note)

    if action == "reveal":
        reveal(game, seat, value, rng)
    elif action == "ready":
        ready(game, seat, rng)
    elif action == "vote":
        if not isinstance(value, int) or isinstance(value, bool):
            fail("BAD_TARGET", "Выбери игрока.")
        vote(game, seat, value, rng)
    elif action == "special":
        use_special(game, seat, value, rng)
        return
    elif action == "force":
        force(game, rng)
        return
    else:
        fail("UNKNOWN_ACTION", "Неизвестное действие.")

    advance(game, rng)


def act(user_id, action, value, rng=None):
    ensure_schema()
    rng = rng or random.SystemRandom()

    with db() as conn:
        code = _current(conn, user_id)
        game, version = _load(conn, code) if code else (None, 0)

        if game is None:
            fail("ROOM_NOT_FOUND", "Партия не найдена.", 404)

        message = apply(game, user_id, action, value, rng)
        _save(conn, code, game, version)
        result = _show(game, code, user_id, version + 1)

        if message:
            result["message"] = message

        return result
