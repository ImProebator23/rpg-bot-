"""«Бункер»: карта, поломки, припасы и действия персонажей.

Мир хранится в состоянии партии (game["world"]). Координаты — клетки:
коридор и комнаты сверху от него; поверхность лежит ниже, отдельной полосой.
"""

import math
import random

import bunker_data as data
from stories import StoryError

VIEWS = {"3d": "3D — от первого лица", "2d": "2D — вид сверху", "1d": "1D — вид сбоку"}
ROOM_WIDTH = 6
ROOM_DEPTH = 6
CORRIDOR = (6, 9)
SURFACE = (20, 36)
REACH = 2.4
TOOL_REACH_1D = 1.8

# Система: название, значок, чем чинить.
SYSTEMS = {
    "door": ("Гермодверь", "🚪", ("build", "tech", "defense")),
    "generator": ("Генератор", "⚡", ("energy",)),
    "vents": ("Вентиляция", "🌀", ("tech", "build")),
    "water": ("Водоочистка", "💧", ("water", "build")),
    "greenhouse": ("Лампы теплицы", "🌱", ("food", "energy")),
    "medbay": ("Медблок", "🩺", ("med",)),
    "lab": ("Лаборатория", "🔬", ("science",)),
    "radio": ("Радиостанция", "📻", ("link", "tech")),
    "armory": ("Замки оружейной", "🔫", ("defense",)),
}

# Комнаты слева направо: название, цвет пола, предметы.
ROOMS = (
    ("Шлюз", "#6b5b3e", (("door", "system"), ("locker", "locker"), ("exit", "airlock"))),
    ("Генераторная", "#5a3b3b", (("generator", "system"), ("tools", "tools"))),
    ("Вентиляция", "#3b4f5a", (("vents", "system"),)),
    ("Водоочистка", "#2f5560", (("water", "system"), ("tap", "tap"))),
    ("Теплица", "#36573a", (("greenhouse", "system"), ("beds", "garden"))),
    ("Кухня и склад", "#5c4a30", (("stove", "cook"), ("pantry", "eat"))),
    ("Жилой отсек", "#463a5c", (("bed", "sleep"), ("mirror", "look"))),
    ("Комната отдыха", "#5c3a52", (("chess", "play"), ("gym", "train"))),
    ("Медпункт", "#4a5f66", (("medbay", "system"), ("cabinet", "medicine"))),
    ("Лаборатория", "#3f4a66", (("lab", "system"), ("books", "read"))),
    ("Радиорубка", "#3c4a3c", (("radio", "system"), ("cameras", "camera"))),
    ("Оружейная", "#55403a", (("armory", "system"), ("rack", "guard"))),
)

THINGS = {
    "locker": ("Шкаф с костюмами", "🧥"), "exit": ("Выход наружу", "⬆"),
    "tools": ("Верстак", "🧰"), "tap": ("Кран", "🚰"), "beds": ("Грядки", "🥬"),
    "stove": ("Плита", "🍲"), "pantry": ("Припасы", "🥫"), "bed": ("Койка", "🛏"),
    "mirror": ("Зеркало", "🪞"), "chess": ("Шахматы", "♟"), "gym": ("Тренажёр", "🏋"),
    "cabinet": ("Аптечный шкаф", "💊"), "books": ("Книги", "📚"),
    "cameras": ("Камеры", "🖥"), "rack": ("Пост охраны", "🛡"),
}

# Поверхность: ключ, название, значок, что можно найти, x, y.
OUTSIDE = (
    ("hatch", "Люк в бункер", "⬇", None, 3, 28),
    ("wreck", "Разбитый грузовик", "🚚", "parts", 14, 24),
    ("shop", "Разграбленный магазин", "🏚", "food", 27, 32),
    ("tower", "Водонапорная башня", "🗼", "water", 39, 23),
    ("pharmacy", "Аптека", "⚕", "meds", 50, 31),
    ("depot", "Склад деталей", "📦", "parts", 61, 25),
    ("farm", "Заброшенный огород", "🌽", "food", 69, 33),
)

SUPPLIES = {"food": "еда", "water": "вода", "parts": "запчасти", "meds": "лекарства"}


def fail(code, message, status=400):
    raise StoryError(code, message, status)


def _walls():
    """Стены бункера прямоугольниками [x, y, ширина, толщина]."""

    width = ROOM_WIDTH * len(ROOMS)
    thick = 0.3
    walls = [[0, -thick, width, thick], [0, CORRIDOR[1], width, thick],
             [-thick, -thick, thick, CORRIDOR[1] + 2 * thick],
             [width, -thick, thick, CORRIDOR[1] + 2 * thick]]

    for index in range(len(ROOMS)):
        left = index * ROOM_WIDTH

        if index:
            walls.append([left - thick / 2, 0, thick, ROOM_DEPTH])

        # Стена в коридор с дверным проёмом посередине.
        walls.append([left, ROOM_DEPTH - thick / 2, 2, thick])
        walls.append([left + 4, ROOM_DEPTH - thick / 2, 2, thick])

    return walls


def _things():
    things = []

    for index, (_, _, items) in enumerate(ROOMS):
        left = index * ROOM_WIDTH
        places = [(1.3, 1.3), (4.7, 1.3), (3, 4.2)] if len(items) > 2 else [(1.5, 1.6), (4.5, 1.6)]

        for (key, kind), (dx, dy) in zip(items, places):
            title, icon = SYSTEMS[key][:2] if kind == "system" else THINGS[key]
            things.append({"id": key, "kind": kind, "title": title, "icon": icon,
                           "x": left + dx, "y": dy, "zone": "in"})

    for key, title, icon, loot, x, y in OUTSIDE:
        things.append({"id": key, "kind": "hatch" if key == "hatch" else "loot", "title": title,
                       "icon": icon, "loot": loot, "x": x, "y": y, "zone": "out"})

    return things


MAP = {
    "width": ROOM_WIDTH * len(ROOMS), "corridor": list(CORRIDOR), "surface": list(SURFACE),
    "rooms": [{"title": title, "color": color, "x": i * ROOM_WIDTH, "w": ROOM_WIDTH, "h": ROOM_DEPTH}
              for i, (title, color, _) in enumerate(ROOMS)],
    "walls": _walls(), "things": _things(),
}
BY_ID = {thing["id"]: thing for thing in MAP["things"]}


# ------------------------------------------------------------
# Начало партии и этапы
# ------------------------------------------------------------

def create(view, count, rng):
    return {
        "view": view,
        "systems": {key: 100 for key in SYSTEMS},
        "supplies": {"food": count * 3, "water": count * 3, "parts": 5, "meds": 3},
        "morale": 70, "suits": max(2, count // 3),
        "gear": [], "away": [], "bags": {}, "used": {},
    }


def broken(world):
    return [key for key, state in world["systems"].items() if state < 100]


def breakdown(world, tags, rng, count=1):
    """Угроза этапа ломает подходящие по смыслу системы."""

    names = []

    for _ in range(count):
        whole = [k for k, v in world["systems"].items() if v >= 100]
        fitting = [k for k in whole if set(SYSTEMS[k][2]) & set(tags)]

        if not whole:
            break

        key = rng.choice(fitting or whole)
        world["systems"][key] = 0
        names.append(SYSTEMS[key][0])

    return names


def next_stage(game, rng, note):
    """Между этапами: расход припасов, работа ботов и новые поломки."""

    world = game["world"]
    inside = [i for i, p in enumerate(game["players"]) if not p["out"]]
    bots = [i for i in inside if game["players"][i]["bot"]]

    if game["round"] > 1:
        need = math.ceil(len(inside) / 2)

        for key in ("food", "water"):
            gathered = (len(bots) + 1) // 3 if world["systems"]["water" if key == "water" else "greenhouse"] >= 100 else 0
            world["supplies"][key] = max(0, world["supplies"][key] + gathered - need)

        # Боты сами поддерживают порядок, но без людей этого хватает не всегда.
        _morale(world, (2 if bots else 0) - 3 - 2 * len(broken(world)))

        for seat in bots:
            keys = [k for k in broken(world) if _skill(game, seat, SYSTEMS[k][2])]

            if keys and world["supplies"]["parts"] > 0 and rng.random() < 0.75:
                key = rng.choice(keys)
                world["systems"][key] = 100
                world["supplies"]["parts"] -= 1
                note(game, f"🔧 {game['players'][seat]['name']} чинит: {SYSTEMS[key][0]}.")

        if bots:
            world["supplies"]["parts"] += 1

    threat = game["threats"][game["round"] - 1]
    names = breakdown(world, threat["tags"], rng, 2 if len(inside) >= 10 else 1)

    if names:
        note(game, f"💥 Поломка: {', '.join(names)}.")


def exile(game, seat):
    """Изгнанный оказывается на поверхности насовсем."""

    world = game.get("world")

    if not world:
        return

    for key in ("gear", "away"):
        if seat in world[key]:
            world[key].remove(seat)

    world["bags"].pop(str(seat), None)


def zone_of(game, seat):
    world = game["world"]

    return "out" if game["players"][seat]["out"] or seat in world["away"] else "in"


def verdict(world):
    """Что мир бункера говорит о шансах группы: список причин провала."""

    reasons = []
    working = len(SYSTEMS) - len(broken(world))

    if working < 5:
        reasons.append(f"Системы развалились: работает только {working} из {len(SYSTEMS)}.")
    if not world["supplies"]["food"]:
        reasons.append("Еда кончилась.")
    if not world["supplies"]["water"]:
        reasons.append("Вода кончилась.")
    if not world["morale"]:
        reasons.append("Люди потеряли волю и перессорились.")

    return reasons


# ------------------------------------------------------------
# Действия персонажа
# ------------------------------------------------------------

def _skill(game, seat, tags):
    """2 — это профессия игрока, 1 — навык из других карт, 0 — не умеет."""

    cards = game["players"][seat]["cards"]

    if set(cards["job"].get("tags", ())) & set(tags):
        return 2

    return 1 if any(set(card.get("tags", ())) & set(tags) for card in cards.values()) else 0


def near(view, thing, x, y):
    if view == "1d":
        return abs(thing["x"] - x) <= TOOL_REACH_1D

    return math.hypot(thing["x"] - x, thing["y"] - y) <= REACH


def _once(game, seat, key, message="Здесь ты уже поработал на этом этапе."):
    mark = f"{seat}:{key}"

    if game["world"]["used"].get(mark) == game["round"]:
        fail("ALREADY", message, 409)

    game["world"]["used"][mark] = game["round"]


def _morale(world, value):
    world["morale"] = max(0, min(100, world["morale"] + value))


def use(game, seat, value, rng, note):
    """Действие с предметом. Возвращает сообщение только для этого игрока."""

    world = game.get("world")

    if not world:
        fail("NOT_NOW", "Партия не идёт.", 409)

    thing = BY_ID.get(value.get("id")) if isinstance(value, dict) else None
    x, y = (value.get("x"), value.get("y")) if isinstance(value, dict) else (None, None)

    if (not thing or not all(isinstance(n, (int, float)) and not isinstance(n, bool)
                             and math.isfinite(n) for n in (x, y))):
        fail("BAD_THING", "Здесь нечего делать.")
    if thing["zone"] != zone_of(game, seat):
        fail("WRONG_PLACE", "Это с другой стороны гермодвери.", 409)
    if not near(world["view"], thing, x, y):
        fail("TOO_FAR", "Подойди ближе.", 409)

    player = game["players"][seat]
    supplies = world["supplies"]
    kind, key = thing["kind"], thing["id"]

    if kind == "system":
        title, _, tags = SYSTEMS[key]

        if world["systems"][key] >= 100:
            return f"{title}: всё исправно."

        skill = _skill(game, seat, tags)

        if not skill:
            wanted = ", ".join(data.TAGS[t] for t in tags)
            fail("NO_SKILL", f"Это не по твоей части. Нужен тот, кто понимает: {wanted}.", 403)
        if not supplies["parts"]:
            fail("NO_PARTS", "Нет запчастей. Их можно принести с поверхности.", 409)

        world["systems"][key] = min(100, world["systems"][key] + (50 if skill == 2 else 34))

        if world["systems"][key] < 100:
            return f"{title}: {world['systems'][key]}%. Продолжай."

        supplies["parts"] -= 1
        _morale(world, 4)
        note(game, f"🔧 {player['name']} чинит: {title}.")

        return f"{title}: починено."

    if kind == "locker":
        if seat in world["gear"]:
            world["gear"].remove(seat)
            world["suits"] += 1
            return "Костюм и противогаз снова в шкафу."
        if not world["suits"]:
            fail("NO_SUITS", "Свободных костюмов нет.", 409)

        world["suits"] -= 1
        world["gear"].append(seat)

        return "Костюм химзащиты и противогаз надеты."

    if kind == "airlock":
        if seat not in world["gear"]:
            fail("NO_SUIT", "Без костюма и противогаза наружу нельзя. Они в шкафу шлюза.", 409)
        if world["systems"]["generator"] < 100:
            fail("NO_POWER", "Нет питания: сначала почините генератор.", 409)
        if world["systems"]["door"] < 100:
            fail("DOOR_BROKEN", "Гермодверь сломана: сначала почините её.", 409)

        world["away"].append(seat)
        note(game, f"⬆ {player['name']} выходит на поверхность.")

        return "Ты на поверхности. Обыщи руины и вернись к люку."

    if kind == "hatch":
        if player["out"]:
            fail("EXILED", "Тебя изгнали: люк для тебя закрыт.", 403)
        if world["systems"]["door"] < 100:
            fail("DOOR_BROKEN", "Гермодверь заклинило. Кто-то внутри должен её починить.", 409)

        world["away"].remove(seat)
        bag = world["bags"].pop(str(seat), {})

        for name, amount in bag.items():
            supplies[name] += amount

        if bag:
            _morale(world, 3)
            found = ", ".join(f"{SUPPLIES[n]} {a}" for n, a in bag.items())
            note(game, f"⬇ {player['name']} возвращается с добычей: {found}.")

        return "Ты снова в бункере." + (" Добыча на складе." if bag else "")

    if kind == "loot":
        _once(game, seat, key, "Здесь ты уже всё обыскал. Возвращайся на следующем этапе.")
        amount = rng.randint(1, 3)
        name = thing["loot"]
        bag = world["bags"].setdefault(str(seat), {})
        bag[name] = bag.get(name, 0) + amount

        return f"Найдено: {SUPPLIES[name]} — {amount}."

    if kind == "garden":
        if world["systems"]["greenhouse"] < 100:
            fail("BROKEN", "Без ламп ничего не растёт. Почините теплицу.", 409)
        _once(game, seat, key)
        amount = 1 + _skill(game, seat, ("food",))
        supplies["food"] += amount

        return f"Собран урожай: еда +{amount}."

    if kind == "tap":
        if world["systems"]["water"] < 100:
            fail("BROKEN", "Вода мутная. Почините водоочистку.", 409)
        _once(game, seat, key)
        amount = 1 + _skill(game, seat, ("water",))
        supplies["water"] += amount

        return f"Набраны канистры: вода +{amount}."

    if kind == "medicine":
        if world["systems"]["medbay"] < 100:
            fail("BROKEN", "Медблок не работает.", 409)
        if not _skill(game, seat, ("med",)):
            fail("NO_SKILL", "Лекарства готовит только тот, кто разбирается в медицине.", 403)
        _once(game, seat, key)
        supplies["meds"] += 1

        return "Приготовлены лекарства: +1."

    if key == "stove":
        if not supplies["food"] or not supplies["water"]:
            fail("EMPTY", "Готовить не из чего.", 409)
        _once(game, seat, key)
        _morale(world, 4 + 4 * _skill(game, seat, ("food",)))

        return "Горячий обед поднял всем настроение."

    if kind == "eat":
        if not supplies["food"]:
            fail("EMPTY", "Припасы пусты.", 409)
        _once(game, seat, key, "Хватит: паёк на этап уже съеден.")
        supplies["food"] -= 1
        _morale(world, 2)

        return "Ты поел."

    if kind == "camera":
        if world["systems"]["radio"] < 100 or world["systems"]["generator"] < 100:
            return "На экранах помехи."

        return data.CATASTROPHES[game["scenario"]][1]

    if kind == "look":
        return "Ты выглядишь так: " + player["cards"]["bio"]["title"] + "."

    if kind == "tools":
        _once(game, seat, key)

        if _skill(game, seat, ("build", "tech")) and rng.random() < 0.7:
            supplies["parts"] += 1
            return "Из хлама получилась запчасть: +1."

        return "Ничего годного собрать не вышло."

    text, value = {
        "sleep": ("Ты выспался.", 3), "play": ("Партия в шахматы успокаивает.", 4),
        "train": ("Тренировка окончена.", 2), "read": ("Ты нашёл полезную главу.", 2),
        "guard": ("Ты проверил посты: всё тихо.", 2),
    }[kind]
    _once(game, seat, key)
    _morale(world, value)

    return text


# ------------------------------------------------------------
# Боты ходят по бункеру
# ------------------------------------------------------------

STEP = 14.0       # секунд на один переход
SPEED = 3.0       # клеток в секунду


def _target(code, seat, k, outside):
    rng = random.Random(f"{code}:{seat}:{k}")

    if outside:
        return rng.uniform(2, MAP["width"] - 2), rng.uniform(SURFACE[0] + 2, SURFACE[1] - 2)

    room = rng.randrange(len(ROOMS))

    return room * ROOM_WIDTH + rng.uniform(1.5, 4.5), rng.uniform(2.8, 5.0)


def bot_position(code, seat, now, outside):
    """Положение бота в этот миг: идёт из комнаты в комнату через двери."""

    now += seat * 3.7
    k = int(now // STEP)
    start, end = _target(code, seat, k - 1, outside), _target(code, seat, k, outside)

    if outside:
        path = [start, end]
    else:
        middle = sum(CORRIDOR) / 2 + (seat % 3 - 1) * 0.6
        doors = [int(p[0] // ROOM_WIDTH) * ROOM_WIDTH + 3 for p in (start, end)]
        path = [start, (doors[0], ROOM_DEPTH - 0.8), (doors[0], middle),
                (doors[1], middle), (doors[1], ROOM_DEPTH - 0.8), end]

    walked = (now - k * STEP) * SPEED

    for a, b in zip(path, path[1:]):
        length = math.hypot(b[0] - a[0], b[1] - a[1])

        if walked < length:
            part = walked / length
            yaw = math.atan2(b[1] - a[1], b[0] - a[0])

            return a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part, yaw

        walked -= length

    return end[0], end[1], math.pi / 2
