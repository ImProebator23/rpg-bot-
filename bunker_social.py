"""«Бункер»: знакомства, пары и дети.

Все персонажи — взрослые (18+). Живому игроку пара и ночь вдвоём
достаются только с его согласия. Откровенных сцен в игре нет.
"""

from stories import StoryError

ADULT = 18
MOTHER_AGE = 45
PREGNANCY_CHANCE = 0.35
TOGETHER = 40         # столько симпатии нужно, чтобы бот согласился быть вместе


def fail(code, message, status=409):
    raise StoryError(code, message, status)


def create():
    return {"bonds": {}, "couples": [], "offers": [], "pregnant": [], "marks": {}}


def _pair_key(a, b):
    return f"{min(a, b)}-{max(a, b)}"


def affinity(game, a, b):
    return game["social"]["bonds"].get(_pair_key(a, b), 0)


def _add(game, a, b, value):
    bonds = game["social"]["bonds"]
    bonds[_pair_key(a, b)] = max(0, min(100, affinity(game, a, b) + value))


def partner(game, seat):
    for a, b in game["social"]["couples"]:
        if seat in (a, b):
            return b if seat == a else a

    return None


def pregnant(game, seat):
    return seat in game["social"]["pregnant"]


def _adult(game, seat):
    return game["players"][seat]["cards"]["bio"]["age"] >= ADULT


def _once(game, a, b, kind):
    key = f"{_pair_key(a, b)}:{kind}"

    if game["social"]["marks"].get(key) == game["round"]:
        fail("ALREADY", "На этом этапе это уже было. Дождись следующего.")

    game["social"]["marks"][key] = game["round"]


def _morale(game, value):
    world = game["world"]
    world["morale"] = max(0, min(100, world["morale"] + value))


def _can_bear(game, seat):
    cards = game["players"][seat]["cards"]

    return not cards["bio"]["childfree"] and cards["health"]["title"] != "Бесплодие"


def _join_couple(game, a, b, note):
    game["social"]["couples"].append([a, b])
    note(game, f"💞 {game['players'][a]['name']} и {game['players'][b]['name']} теперь вместе.")


def _night(game, a, b, rng, note):
    _add(game, a, b, 10)
    _morale(game, 5)
    sexes = {game["players"][i]["cards"]["bio"]["sex"]: i for i in (a, b)}

    if len(sexes) < 2 or not (_can_bear(game, a) and _can_bear(game, b)):
        return

    mother = sexes["Женщина"]

    if (game["players"][mother]["cards"]["bio"]["age"] <= MOTHER_AGE
            and not pregnant(game, mother) and rng.random() < PREGNANCY_CHANCE):
        game["social"]["pregnant"].append(mother)
        note(game, f"🤰 {game['players'][mother]['name']} ждёт ребёнка.")


def drop_offers(game, seat):
    """Игрок ушёл: его предложения и предложения ему больше не действуют."""

    social = game.get("social")

    if social:
        social["offers"] = [o for o in social["offers"] if seat not in (o["from"], o["to"])]


def act(game, seat, value, rng, note):
    """Одно действие в отношениях. Возвращает сообщение для игрока."""

    players = game["players"]
    kind, other = (value.get("kind"), value.get("target")) if isinstance(value, dict) else (None, None)

    if (not isinstance(other, int) or isinstance(other, bool)
            or not 0 <= other < len(players) or other == seat):
        fail("BAD_TARGET", "Выбери игрока.", 400)
    if not _adult(game, seat) or not _adult(game, other):
        fail("NOT_ADULT", "Отношения возможны только между взрослыми.", 403)

    me, him = players[seat], players[other]
    name = him["name"]
    social = game["social"]

    if kind in ("accept", "decline"):
        offer = next((o for o in social["offers"] if o["to"] == seat and o["from"] == other), None)

        if not offer:
            fail("NO_OFFER", "Такого предложения нет.")

        social["offers"].remove(offer)

        if kind == "decline":
            _add(game, seat, other, -10)
            return f"Ты отказал(а): {name}."

        if offer["kind"] == "couple":
            if partner(game, seat) is not None or partner(game, other) is not None:
                fail("TAKEN", "Кто-то из вас уже в паре.")
            _join_couple(game, seat, other, note)
            social["offers"] = [o for o in social["offers"] if o["kind"] != "couple"
                                or not {o["from"], o["to"]} & {seat, other}]
            return f"Вы с {name} теперь вместе."

        if partner(game, seat) != other:
            fail("NOT_COUPLE", "Вы больше не пара.")
        _night(game, seat, other, rng, note)
        return f"Вы провели ночь вместе: {name}."

    if kind == "breakup":
        if partner(game, seat) != other:
            fail("NOT_COUPLE", "Вы не пара.")

        social["couples"] = [c for c in social["couples"] if seat not in c]
        social["bonds"][_pair_key(seat, other)] = 10
        _morale(game, -3)
        note(game, f"💔 {me['name']} и {name} расстались.")

        return "Вы расстались."

    if game["world"] and (_side(game, seat) != _side(game, other)):
        fail("APART", "Вы по разные стороны гермодвери.")

    if kind == "talk":
        _once(game, seat, other, kind)
        _add(game, seat, other, 15)
        return f"Вы поговорили по душам: {name}. Симпатия {affinity(game, seat, other)}."

    if kind == "gift":
        if not game["world"]["supplies"]["food"]:
            fail("EMPTY", "Нечего подарить: припасы пусты.")
        _once(game, seat, other, kind)
        game["world"]["supplies"]["food"] -= 1
        _add(game, seat, other, 20)
        return f"Подарок принят: {name}. Симпатия {affinity(game, seat, other)}."

    if kind == "couple":
        if partner(game, seat) is not None:
            fail("TAKEN", "Ты уже в паре.")
        if partner(game, other) is not None:
            fail("TAKEN", f"{name} уже в паре.")
        _once(game, seat, other, kind)

        if not him["bot"]:
            social["offers"].append({"from": seat, "to": other, "kind": "couple"})
            return f"Предложение отправлено: {name} решает."

        if affinity(game, seat, other) < TOGETHER:
            return f"{name}: «Мы ещё мало знакомы». Нужна симпатия {TOGETHER}."

        _join_couple(game, seat, other, note)

        return f"{name} согласен(на). Вы вместе."

    if kind == "night":
        if partner(game, seat) != other:
            fail("NOT_COUPLE", "Сначала станьте парой.")
        _once(game, seat, other, kind)

        if not him["bot"]:
            social["offers"].append({"from": seat, "to": other, "kind": "night"})
            return f"Приглашение отправлено: {name} решает."

        _night(game, seat, other, rng, note)

        return f"Вы провели ночь вместе: {name}."

    fail("UNKNOWN_ACTION", "Неизвестное действие.", 400)


def _side(game, seat):
    return game["players"][seat]["out"] or seat in game["world"]["away"]


def next_stage(game, rng, note):
    """Между этапами: приглашения сгорают, боты живут своей жизнью."""

    social = game["social"]
    social["offers"] = []
    free = [i for i, p in enumerate(game["players"])
            if p["bot"] and not p["out"] and partner(game, i) is None and _adult(game, i)]

    if game["round"] > 1 and len(free) >= 2 and rng.random() < 0.3:
        a = rng.choice(free)
        others = [i for i in free if i != a]
        opposite = [i for i in others if game["players"][i]["cards"]["bio"]["sex"]
                    != game["players"][a]["cards"]["bio"]["sex"]]
        b = rng.choice(opposite or others)
        _add(game, a, b, TOGETHER)
        _join_couple(game, a, b, note)

    for a, b in social["couples"]:
        if (all(game["players"][i]["bot"] and not game["players"][i]["out"] for i in (a, b))
                and rng.random() < 0.3):
            _night(game, a, b, rng, note)
