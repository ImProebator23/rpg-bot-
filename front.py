"""Фронт: провинции на карте, дивизии, снабжение, небо, море и мирные конференции.

Только расчёты и чтение файлов провинций. Состояние лежит в data["front"];
оно создаётся, когда игрок впервые открывает фронт.
"""

import functools
import json
import math
import os
import random
import zlib

import grand
import war_reforms
import war_world

ROOT = os.path.dirname(os.path.abspath(__file__))
STEP = 3.0
ISO = {
    "ru": "RUS", "us": "USA", "uk": "GBR", "de": "DEU", "fr": "FRA", "cn": "CHN",
    "jp": "JPN", "tr": "TUR", "it": "ITA", "ua": "UKR", "pl": "POL", "es": "ESP",
    "in": "IND",
}
SNAPSHOTS = (-500, -1, 400, 800, 1000, 1200, 1279, 1400, 1492, 1530, 1600, 1715,
             1815, 1880, 1900, 1914, 1920, 1930, 1938, 1945, 1960, 1994, 2000,
             2010)
# Батальоны конструктора: атака, оборона, снаряжение, люди (тыс.).
BATTALIONS = {"inf": (3, 5, 2, 3), "arm": (7, 3, 6, 1),
              "art": (5, 3, 4, 1), "eng": (1, 6, 2, 1)}
MAX_BATTALIONS = 6
MAX_TEMPLATES = 6
TEMPLATE_COST = 10
STACK = 3            # больше дивизий в провинции снабжению не прокормить
SUPPLY_RANGE = 22    # провинций от столицы
PLANE_COST = 8
SHIP_COST = 15
AIR_MISSIONS = ("fight", "support", "bomb")
NAVY_MISSIONS = ("guard", "raid")
DEALS = ("annex", "puppet", "return", "reparations")
ACTIONS = ("move", "stop", "deploy", "disband", "template", "drop_template",
           "plane", "ship", "air", "navy", "deal")


class FrontError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def fail(code, message):
    raise FrontError(code, message)


# ------------------------------------------------------------
# Карта
# ------------------------------------------------------------

def map_key(year):
    if year > 2011:
        return "now"
    if 1941 <= year <= 1944:
        return "1941"

    past = [y for y in SNAPSHOTS if y <= year]
    last = past[-1] if past else -500

    return {-500: "bc500", -1: "bc1"}.get(last, str(last))


@functools.lru_cache(maxsize=4)
def load(key):
    with open(os.path.join(ROOT, "provinces", f"{key}.json"), encoding="utf-8") as file:
        return json.load(file)


def invented(key):
    """Вымышленный материк для жанров: стороны делят его между собой."""

    _, seed, names = key.split("|")
    rng = random.Random(zlib.crc32(seed.encode()))
    sides = names.split(",")
    rows, cols, width = 12, 18, 3.4
    raw = []

    for row in range(rows):
        for col in range(cols):
            lon = (col - cols / 2 + (0.5 if row % 2 else 0)) * width
            lat = (row - rows / 2) * STEP
            edge = max(abs(lon) / (cols * width / 2), abs(lat) / (rows * STEP / 2))

            # Сплошной материк с неровными берегами и редкими озёрами.
            if edge + rng.random() * 0.35 < 1.05 and rng.random() > 0.04:
                raw.append([row, col, round(lon, 2), lat, width])

    seeds = []

    for number in range(len(sides)):
        angle = 2 * math.pi * number / len(sides)
        seeds.append((20 * math.cos(angle), 11 * math.sin(angle)))

    cells = [
        cell + [sides[min(range(len(seeds)), key=lambda i: math.hypot(
            cell[2] - seeds[i][0], cell[3] - seeds[i][1]
        ))]]
        for cell in raw
    ]

    return {"cells": cells, "cities": []}


@functools.lru_cache(maxsize=8)
def atlas(key):
    """(провинции по id, соседи, столицы из карты)."""

    source = invented(key) if key.startswith("gen|") else load(key)
    cells = {f"{c[0]}:{c[1]}": tuple(c) for c in source["cells"]}
    rows = {}

    for name, cell in cells.items():
        rows.setdefault(cell[0], []).append(name)

    near = {}

    for name, (row, _, lon, lat, width, _) in cells.items():
        found = []

        for other in (row - 1, row, row + 1):
            for target in rows.get(other, ()):
                # Считается по обеим провинциям, чтобы соседство было взаимным.
                there = cells[target]
                reach = max(STEP, width, there[4]) * 1.4

                if target != name and gap(there, lon, (lat + there[3]) / 2) < reach:
                    found.append(target)

        near[name] = tuple(found)

    return cells, near, source["cities"]


def gap(cell, lon, lat):
    east = abs(cell[2] - lon) % 360
    east = min(east, 360 - east)

    return math.hypot(east * math.cos(math.radians(lat)), cell[3] - lat)


def owner(front, name):
    return front["owner"].get(name) or atlas(front["map"])[0][name][5]


def lands(front):
    """{сторона или нейтральная страна: [провинции]}."""

    found = {}

    for name in atlas(front["map"])[0]:
        found.setdefault(owner(front, name), []).append(name)

    return found


def coastal(front, name):
    return len(atlas(front["map"])[1][name]) < 6


# ------------------------------------------------------------
# Создание
# ------------------------------------------------------------

def at_war(data, first, second):
    return sorted([first, second]) in data["world"].get("wars", [])


def allied(data, first, second):
    return first == second or war_world.has_treaty(
        data["world"], first, second, {"alliance"}
    )


def default_templates(words):
    return [
        {"name": words["units"]["inf"] + " дивизия", "parts": ["inf", "inf", "inf", "art"]},
        {"name": words["units"]["arm"] + " дивизия", "parts": ["arm", "arm", "arm", "inf"]},
    ]


def stats(template):
    parts = template["parts"]
    attack, defense, gear, men = (
        sum(BATTALIONS[p][i] for p in parts) for i in range(4)
    )

    return {
        "attack": attack, "defense": defense, "gear": gear, "men": men,
        "speed": 2 if parts.count("arm") * 2 > len(parts) else 1,
        "supply": len(parts) + parts.count("arm"),
    }


def build(data, key):
    sides = list(data["sides"])
    me = data["country"]
    front = {
        "map": key, "owner": {}, "divs": [], "home": {}, "base": {},
        "air": {}, "fleet": {}, "next": 1, "conference": None, "turn": 0,
        "missions": {"air": "fight", "navy": "guard"}, "origin": {},
    }
    cells, near, cities = atlas(key)
    invented_map = key.startswith("gen|")

    if not invented_map:
        codes = {ISO[s]: s for s in sides if s in ISO}

        for name, cell in cells.items():
            if cell[5] in codes:
                front["owner"][name] = codes[cell[5]]

    held = lands(front)
    rng = random.Random(zlib.crc32(f"{key}|{me}".encode()))

    # Своей или пропавшей с карты стороне отводится свободная область.
    for side in sides:
        if held.get(side):
            continue

        free = [n for n in cells if owner(front, n) not in sides]
        area = [rng.choice(free)]

        for name in area:
            area += [x for x in near[name] if x in free and x not in area]

            if len(area) >= 12:
                break

        for name in area[:12]:
            front["owner"][name] = side

        held = lands(front)

    for side in sides:
        mine = held[side]
        capital = next((c for c in cities if c[3] and c[3] == ISO.get(side)), None)

        if capital:
            front["home"][side] = min(mine, key=lambda n: gap(cells[n], capital[1], capital[2]))
        else:
            middle = (sum(cells[n][2] for n in mine) / len(mine),
                      sum(cells[n][3] for n in mine) / len(mine))
            front["home"][side] = min(mine, key=lambda n: gap(cells[n], *middle))

        units = list(data["sides"][side]["state"].get("units", {}).values())
        foot = max(4, min(14, 2 * (units[0] if units else 4)))
        fast = max(1, min(5, 2 * (units[1] if len(units) > 1 else 1)))
        border = [n for n in mine if any(owner(front, x) in sides and owner(front, x) != side for x in near[n])]
        places = [front["home"][side], *sorted(border), *sorted(mine, key=lambda n: gap(cells[n], *cells[front["home"][side]][2:4]))]

        for number in range(foot + fast):
            place = next(
                (p for p in places if sum(d["cell"] == p for d in front["divs"]) < 1),
                front["home"][side],
            )
            add_division(front, side, place, 1 if number >= foot else 0)

        front["base"][side] = foot + fast
        front["air"][side] = 10 + 2 * fast
        front["fleet"][side] = 8 if any(coastal(front, n) for n in mine) else 0

    return front


def add_division(front, side, cell, template):
    front["divs"].append({
        "id": front["next"], "side": side, "cell": cell, "t": template,
        "hp": 100, "org": 100, "to": None,
    })
    front["next"] += 1


def templates(front, data, side):
    """Свои шаблоны есть только у игрока."""

    words = grand.names(data["setting"])

    if side != data["country"]:
        return default_templates(words)

    if "templates" not in front:
        front["templates"] = default_templates(words)

    return front["templates"]


def template_of(front, data, division):
    own = templates(front, data, division["side"])

    return own[division["t"]] if division["t"] < len(own) else own[0]


# ------------------------------------------------------------
# Пути и снабжение
# ------------------------------------------------------------

def passable(front, data, side, name):
    holder = owner(front, name)

    return allied(data, side, holder) or at_war(data, side, holder)


def path(front, data, side, start, goal):
    """Кратчайший путь по своим, союзным и вражеским землям; без start."""

    near = atlas(front["map"])[1]
    came = {start: None}
    queue = [start]

    for name in queue:
        if name == goal:
            break

        for other in near[name]:
            if other not in came and passable(front, data, side, other):
                came[other] = name
                queue.append(other)

    if goal not in came:
        return None

    route = []

    while goal != start:
        route.append(goal)
        goal = came[goal]

    return route[::-1]


def sea_route(front, data, side, start, goal):
    """Высадка: морем с берега на берег, если на море преимущество."""

    cells = atlas(front["map"])[0]

    if not (coastal(front, start) and coastal(front, goal) and passable(front, data, side, goal)):
        return False

    enemies = [s for s in data["sides"] if at_war(data, side, s)]
    stronger = all(front["fleet"].get(side, 0) > front["fleet"].get(e, 0) for e in enemies)

    return stronger and front["fleet"].get(side, 0) > 0 and gap(cells[goal], *cells[start][2:4]) <= 18


def supplied(front, data, side):
    """Провинции, до которых доходит снабжение."""

    cells, near, _ = atlas(front["map"])
    home = front["home"].get(side)
    mine = [n for n in cells if owner(front, n) == side]

    if not mine:
        return set()

    if home not in mine:
        home = mine[0]

    reach = {home: 0}
    queue = [home]
    # Флот подвозит по морю к своим берегам, пока враг не сильнее на море.
    enemies = [s for s in data["sides"] if at_war(data, side, s)]

    if front["fleet"].get(side, 0) > 0 and all(
        front["fleet"].get(side, 0) >= front["fleet"].get(e, 0) for e in enemies
    ):
        for name in mine:
            if coastal(front, name) and gap(cells[name], *cells[home][2:4]) <= 40:
                reach[name] = 4
                queue.append(name)

    for name in queue:
        if reach[name] >= SUPPLY_RANGE:
            continue

        for other in near[name]:
            if other not in reach and allied(data, side, owner(front, other)):
                reach[other] = reach[name] + 1
                queue.append(other)

    return set(reach)


# ------------------------------------------------------------
# Действия игрока
# ------------------------------------------------------------

def act(front, data, action, value):
    """value — словарь из запроса. Возвращает строку для журнала или ""."""

    me = data["country"]
    state = data["sides"][me]["state"]
    stock = state["grand"]
    words = grand.names(data["setting"])
    mine = {d["id"]: d for d in front["divs"] if d["side"] == me}

    def chosen():
        ids = value.get("ids")

        if not isinstance(ids, list) or not ids or not all(i in mine for i in ids if isinstance(i, int)) \
                or not all(isinstance(i, int) for i in ids):
            fail("NO_DIVISION", "Выбери свою дивизию.")

        return [mine[i] for i in ids]

    def pick(key, limit):
        number = value.get(key)

        if not isinstance(number, int) or not 0 <= number < limit:
            fail("BAD_VALUE", "Неверный выбор.")

        return number

    if action == "move":
        goal = value.get("to")

        if goal not in atlas(front["map"])[0]:
            fail("NO_CELL", "Такой провинции нет.")

        moved = 0

        for division in chosen():
            if goal != division["cell"] and (
                path(front, data, me, division["cell"], goal)
                or sea_route(front, data, me, division["cell"], goal)
            ):
                division["to"] = goal
                moved += 1

        if not moved:
            fail("NO_PATH", "Туда не пройти: нужна война, союз или превосходство на море.")

        return ""

    if action == "stop":
        for division in chosen():
            division["to"] = None

        return ""

    if action == "disband":
        for division in chosen():
            stock["manpower"] += stats(template_of(front, data, division))["men"]
            front["divs"].remove(division)

        return "🪖 Дивизии распущены, люди вернулись в резерв."

    own = templates(front, data, me)

    if action == "deploy":
        number = pick("t", len(own))
        need = stats(own[number])

        if stock["equipment"] < need["gear"] or stock["manpower"] < need["men"]:
            fail("NO_STOCK", f"Нужно: {words['equipment'].lower()} {need['gear']}, людей {need['men']} тыс.")

        cells = [n for n in atlas(front["map"])[0] if owner(front, n) == me]

        if not cells:
            fail("NO_LAND", "Негде формировать: не осталось своей земли.")

        place = value.get("to") if value.get("to") in cells else front["home"].get(me)
        stock["equipment"] -= need["gear"]
        stock["manpower"] -= need["men"]
        add_division(front, me, place if place in cells else cells[0], number)

        return f"🪖 Сформирована: {own[number]['name']}."

    if action == "template":
        parts = value.get("parts")
        name = " ".join(str(value.get("name", "")).split())[:30]

        if not isinstance(parts, list) or not 1 <= len(parts) <= MAX_BATTALIONS \
                or not all(isinstance(p, str) and p in BATTALIONS for p in parts):
            fail("BAD_TEMPLATE", f"В дивизии от 1 до {MAX_BATTALIONS} батальонов.")
        if not name:
            fail("BAD_NAME", "Назови шаблон.")
        if len(own) >= MAX_TEMPLATES:
            fail("TOO_MANY", f"Шаблонов не больше {MAX_TEMPLATES}.")
        if stock["pp"] < TEMPLATE_COST:
            fail("NO_PP", f"Нужно {TEMPLATE_COST} политической власти.")

        stock["pp"] -= TEMPLATE_COST
        own.append({"name": name, "parts": parts})

        return f"📐 Новый шаблон: {name}."

    if action == "drop_template":
        number = pick("t", len(own))

        if number < 2:
            fail("BASE_TEMPLATE", "Основные шаблоны удалить нельзя.")
        if any(d["t"] == number for d in mine.values()):
            fail("IN_USE", "По этому шаблону ещё служат дивизии.")

        del own[number]

        for division in mine.values():
            division["t"] -= division["t"] > number

        return ""

    if action in ("plane", "ship"):
        key, cost, title = ("air", PLANE_COST, words["plane"]) if action == "plane" \
            else ("fleet", SHIP_COST, words["ship"])

        if stock["equipment"] < cost:
            fail("NO_STOCK", f"Нужно снаряжения: {cost}.")
        if action == "ship" and not any(
            coastal(front, n) for n in atlas(front["map"])[0] if owner(front, n) == me
        ):
            fail("NO_COAST", "Без выхода к морю флот не построить.")

        stock["equipment"] -= cost
        front[key][me] = front[key].get(me, 0) + 1

        return f"🛠 Построено: {title} (+1)."

    if action in ("air", "navy"):
        mission = value.get("mission")

        if mission not in (AIR_MISSIONS if action == "air" else NAVY_MISSIONS):
            fail("BAD_VALUE", "Такой задачи нет.")

        front["missions"][action] = mission
        return ""

    if action == "deal":
        return peace_deal(front, data, value.get("mission"))

    fail("UNKNOWN_ACTION", "Неизвестное действие.")


# ------------------------------------------------------------
# Ход
# ------------------------------------------------------------

def turn(front, data, die):
    """Один ход фронта. Возвращает строки для журнала."""

    me = data["country"]
    events = []
    front["turn"] += 1
    sides = list(data["sides"])
    enemies = {s: [e for e in sides if at_war(data, s, e)] for s in sides}
    air = sky(front, data, enemies, die, events)
    sea(front, data, enemies, die, events)
    command(front, data, enemies)
    reach = {s: supplied(front, data, s) for s in sides}
    fought = set()

    for division in front["divs"]:
        if division["cell"] not in reach[division["side"]]:
            division["org"] = max(10, division["org"] - 30)

    march(front, data, die, air, reach, fought, events)

    # Отдых: в тылу и со снабжением части приходят в себя.
    stock = data["sides"][me]["state"].get("grand")

    for division in front["divs"]:
        if division["id"] in fought or division["cell"] not in reach[division["side"]]:
            continue

        crowd = sum(d["cell"] == division["cell"] and d["side"] == division["side"] for d in front["divs"])
        division["org"] = min(100, division["org"] + (25 if crowd <= STACK else 5))

        if division["hp"] < 100:
            if division["side"] != me or (stock and stock["equipment"] > 0):
                division["hp"] = min(100, division["hp"] + 10)

                if division["side"] == me:
                    stock["equipment"] -= 1

    capitulations(front, data, enemies, events)

    return events


def sky(front, data, enemies, die, events):
    """Бои в воздухе. Возвращает {сторона: надбавка к атаке, %}."""

    me = data["country"]
    bonus = {}

    for side in enemies:
        mine = front["air"].get(side, 0)
        theirs = sum(front["air"].get(e, 0) for e in enemies[side])

        if not enemies[side] or not mine:
            continue

        mission = front["missions"]["air"] if side == me else "fight"
        share = mine / (mine + theirs)
        bonus[side] = round((share - 0.5) * 30) + (10 if mission == "support" and share >= 0.5 else 0)

        if mission == "bomb" and share >= 0.4:
            for enemy in enemies[side]:
                stock = data["sides"][enemy]["state"].get("grand")

                if stock:
                    stock["equipment"] = max(0, stock["equipment"] - max(1, mine // 3))
                elif die(f"bomb:{side}:{enemy}") >= 17 and front["base"][enemy] > 2:
                    front["base"][enemy] -= 1
                    events.append("✈️ Бомбардировки подорвали производство врага.")

    for side in enemies:
        if enemies[side] and front["air"].get(side, 0):
            risk = 6 if (side == me and front["missions"]["air"] == "fight") else 9
            lost = sum(die(f"air:{side}:{i}") <= risk for i in range(min(6, front["air"][side] // 3)))

            if lost and any(front["air"].get(e, 0) for e in enemies[side]):
                front["air"][side] = max(0, front["air"][side] - lost)

                if side == me:
                    events.append(f"✈️ Воздушные бои: потеряно самолётов {lost}.")

    return bonus


def sea(front, data, enemies, die, events):
    me = data["country"]

    for side in enemies:
        for enemy in enemies[side]:
            mine, theirs = front["fleet"].get(side, 0), front["fleet"].get(enemy, 0)

            if side == me and mine and theirs:
                ours = die(f"sea:{enemy}") + mine - theirs
                if ours >= 11:
                    front["fleet"][enemy] = max(0, theirs - 1 - (ours >= 20))
                    events.append(f"⚓ Морской бой выигран: у врага минус {theirs - front['fleet'][enemy]}.")
                else:
                    front["fleet"][side] = max(0, mine - 1)
                    events.append("⚓ Морской бой проигран: минус корабль.")

        if side == me and front["missions"]["navy"] == "raid" and front["fleet"].get(me, 0):
            for enemy in enemies[me]:
                if front["fleet"][me] > front["fleet"].get(enemy, 0) and front["base"][enemy] > 2 \
                        and die(f"convoy:{enemy}") >= 13:
                    front["base"][enemy] -= 1
                    events.append("🚢 Конвои врага перехвачены.")


def command(front, data, enemies):
    """Приказы соседям: идти на ближайшего врага и пополнять армию."""

    cells = atlas(front["map"])[0]
    held = lands(front)
    me = data["country"]

    for side in data["sides"]:
        if side == me or not enemies[side]:
            continue

        targets = [n for e in enemies[side] for n in held.get(e, ())]
        targets += [d["cell"] for d in front["divs"] if d["side"] in enemies[side]]
        army = [d for d in front["divs"] if d["side"] == side]

        if front["turn"] % 2 == 0 and len(army) < front["base"].get(side, 0) and held.get(side):
            home = front["home"][side]
            add_division(front, side, home if owner(front, home) == side else held[side][0], 0)

        for number, division in enumerate(army):
            # Каждая четвёртая дивизия остаётся в обороне.
            if number % 4 == 3 or not targets or division["org"] < 50:
                division["to"] = None
                continue

            here = cells[division["cell"]]
            options = sorted(targets, key=lambda n: gap(cells[n], here[2], here[3]))[:6]
            division["to"] = next((
                n for n in options
                if n == division["cell"] or path(front, data, side, division["cell"], n)
                or sea_route(front, data, side, division["cell"], n)
            ), None)


def march(front, data, die, air, reach, fought, events):
    me = data["country"]
    near = atlas(front["map"])[1]
    attacks = {}

    def hostile(side, name):
        return at_war(data, side, owner(front, name)) or any(
            d["cell"] == name and at_war(data, side, d["side"]) for d in front["divs"]
        )

    for division in list(front["divs"]):
        if not division["to"] or division["org"] < 30:
            continue

        side = division["side"]

        for _ in range(stats(template_of(front, data, division))["speed"]):
            if division["cell"] == division["to"]:
                break

            route = path(front, data, side, division["cell"], division["to"])
            by_sea = not route and sea_route(front, data, side, division["cell"], division["to"])

            if not route and not by_sea:
                division["to"] = None
                break

            step = division["to"] if by_sea else route[0]

            if hostile(side, step):
                if any(d["cell"] == step and at_war(data, side, d["side"]) for d in front["divs"]):
                    attacks.setdefault((step, side), []).append((division, by_sea))
                    break

                # Пустую вражескую провинцию занимают без боя.
                take(front, side, step)
                division["cell"] = step
                break

            division["cell"] = step

            if by_sea:
                break

        if division["cell"] == division["to"]:
            division["to"] = None

    for (target, side), group in attacks.items():
        defenders = [d for d in front["divs"] if d["cell"] == target and at_war(data, side, d["side"])]

        if not defenders:
            take(front, side, target)

            for division, _ in group:
                division["cell"] = target
            continue

        state = data["sides"][side]["state"]
        force = sum(
            stats(template_of(front, data, d))["attack"] * d["org"] / 100 * d["hp"] / 100
            * (0.6 if by_sea else 1) * (1 if d["cell"] in reach[side] else 0.5)
            for d, by_sea in group
        )
        # Удар с нескольких сторон сильнее.
        force *= 1 + 0.15 * (len({d["cell"] for d, _ in group}) - 1)
        force *= 1 + (war_world.grand_bonus(state, "attack") + air.get(side, 0)) / 100
        force *= 0.7 + die(f"front:{target}:{side}") / 33
        wall = sum(
            stats(template_of(front, data, d))["defense"] * (0.4 + 0.6 * d["org"] / 100) * d["hp"] / 100
            for d in defenders
        )
        wall *= 1 + war_world.grand_bonus(data["sides"][defenders[0]["side"]]["state"], "defense") / 100
        won = force > wall
        fought.update(d["id"] for d, _ in group)
        fought.update(d["id"] for d in defenders)

        for division, _ in group:
            division["org"] -= 20 if won else 40
            division["hp"] -= 10 if won else 20

        for division in defenders:
            division["org"] -= 50 if won else 20
            division["hp"] -= 25 if won else 10

        if me in (side, defenders[0]["side"]):
            ours = me == side
            events.append(
                f"⚔️ {'Наше наступление' if ours else 'Атака врага'}: "
                f"{'прорыв' if won else 'отбито'}."
            )

        if won:
            for division in defenders:
                retreat = [
                    n for n in near[target]
                    if owner(front, n) == division["side"] and n not in {d["cell"] for d, _ in group}
                    and not any(d["cell"] == n and at_war(data, d["side"], division["side"]) for d in front["divs"])
                ]

                if retreat and division["hp"] > 0:
                    division["cell"], division["to"] = retreat[0], None
                else:
                    division["hp"] = 0

            if all(d["hp"] <= 0 or d["cell"] != target for d in defenders):
                take(front, side, target)

                for division, _ in group:
                    division["cell"] = target

                    if division["to"] == target:
                        division["to"] = None

        for division, _ in group:
            division["org"] = max(10, division["org"])

        for division in defenders:
            division["org"] = max(10, division["org"])

    for division in list(front["divs"]):
        if division["hp"] <= 0:
            front["divs"].remove(division)

            if division["side"] == me:
                events.append("💀 Дивизия уничтожена.")


def take(front, side, name):
    front["origin"].setdefault(name, owner(front, name))
    front["owner"][name] = side


def taken(front, winner, loser):
    """Провинции, отнятые winner у loser."""

    return [n for n, was in front["origin"].items() if was == loser and owner(front, n) == winner]


def give_back(front, first, second):
    """Белый мир: занятое возвращается хозяевам."""

    for winner, loser in ((first, second), (second, first)):
        for name in taken(front, winner, loser):
            front["owner"][name] = front["origin"].pop(name)


def capitulations(front, data, enemies, events):
    me = data["country"]
    held = lands(front)

    for loser in data["sides"]:
        for winner in enemies[loser]:
            lost = len(taken(front, winner, loser))
            total = lost + len(held.get(loser, ()))

            if not total or not at_war(data, winner, loser):
                continue

            capital = owner(front, front["home"][loser]) == winner
            army = any(d["side"] == loser for d in front["divs"])
            done = (capital and lost / total >= 0.35) or (not army and lost / total >= 0.5) \
                or not held.get(loser)

            if not done:
                continue

            title = data["sides"][loser]["name"]

            if winner == me:
                if front["conference"] != loser:
                    front["conference"] = loser
                    events.append(f"🏳️ {title} капитулирует. Открыта мирная конференция.")
            elif loser == me:
                events.append("🏳️ Ты капитулировал. Занятые земли потеряны.")
                data["world"]["wars"].remove(sorted([winner, loser]))
                war_reforms.shift(data["sides"][me]["state"], "prestige", -15)
                front["origin"] = {n: w for n, w in front["origin"].items() if w != me}
            else:
                data["world"]["wars"].remove(sorted([winner, loser]))
                events.append(f"🏳️ {title} капитулирует.")


def peace_deal(front, data, kind):
    me, loser = data["country"], front["conference"]

    if not loser:
        fail("NO_CONFERENCE", "Конференция ещё не открыта.")
    if kind not in DEALS:
        fail("BAD_VALUE", "Такого решения нет.")

    state = data["sides"][me]["state"]
    world = data["world"]
    title = data["sides"][loser]["name"]
    won = taken(front, me, loser)
    pair = sorted([me, loser])

    if kind == "annex":
        for name in won:
            del front["origin"][name]

        war_reforms.shift(state, "prestige", -10)
        text = f"🗺 Присоединено провинций: {len(won)}. {title} признаёт новые границы."
    else:
        give_back(front, me, loser)

        if kind == "puppet":
            world["treaties"] += [{"sides": [me, loser], "kind": k} for k in ("alliance", "trade")]
            war_reforms.shift(state, "prestige", -5)
            text = f"🤝 {title} становится зависимым союзником."
        elif kind == "return":
            war_reforms.shift(state, "prestige", 15)
            text = f"🕊 Земли возвращены: {title} сохраняет свободу."
        else:
            state["funds"] += 30 + 5 * len(won)
            text = f"💰 {title} платит репарации: +{30 + 5 * len(won)}."

    if pair in world.get("wars", []):
        world["wars"].remove(pair)

    front["conference"] = None

    return text


# ------------------------------------------------------------
# Для экрана
# ------------------------------------------------------------

def view(front, data):
    me = data["country"]
    cells = atlas(front["map"])[0]
    words = grand.names(data["setting"])
    sides = list(data["sides"])
    reach = supplied(front, data, me)
    stock = data["sides"][me]["state"]["grand"]
    own = templates(front, data, me)
    loser = front["conference"]

    return {
        "map": None if front["map"].startswith("gen|") else front["map"],
        "me": me,
        "sides": [{
            "code": code, "name": data["sides"][code]["name"],
            "enemy": at_war(data, me, code), "ally": code != me and allied(data, me, code),
            "air": front["air"].get(code, 0), "fleet": front["fleet"].get(code, 0),
            "divisions": sum(d["side"] == code for d in front["divs"]),
        } for code in sides],
        # [id, долгота, широта, ширина, номер стороны или -1, снабжается]
        "cells": [
            [name, cell[2], cell[3], cell[4],
             sides.index(owner(front, name)) if owner(front, name) in sides else -1,
             int(name in reach)]
            for name, cell in cells.items()
        ],
        "capitals": [front["home"][s] for s in sides],
        "divisions": [{
            "id": d["id"], "side": sides.index(d["side"]), "cell": d["cell"],
            "name": template_of(front, data, d)["name"],
            "icon": "arm" if stats(template_of(front, data, d))["speed"] == 2 else "inf",
            "hp": d["hp"], "org": d["org"],
            "to": d["to"] if d["side"] == me else None,
        } for d in front["divs"]],
        "templates": [{**t, **stats(t)} for t in own],
        "battalions": [{
            "code": code, "title": words["units"][code], "attack": v[0],
            "defense": v[1], "gear": v[2], "men": v[3],
        } for code, v in BATTALIONS.items()],
        "max_battalions": MAX_BATTALIONS, "template_cost": TEMPLATE_COST,
        "equipment": stock["equipment"], "manpower": stock["manpower"], "pp": stock["pp"],
        "missions": front["missions"], "plane_cost": PLANE_COST, "ship_cost": SHIP_COST,
        "words": {k: words[k] for k in ("equipment", "plane", "ship", "air", "navy")},
        "conference": loser and {"name": data["sides"][loser]["name"], "provinces": len(taken(front, me, loser))},
        "log": data["log"][-6:],
    }
