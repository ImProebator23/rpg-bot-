"""Большая стратегия: фокусы, заводы, исследования, законы и командующие.

Жанр игры тот же, что у пошаговых стратегий о державах, а правила, названия
и тексты свои. Только расчёты, без базы и сети. Всё состояние лежит в
state["grand"] стороны игрока; у соседей его нет, и на них это не влияет.
"""

import grand_data

PP_GAIN = 10
LAW_COST = 30
GENERAL_COST = 40
SLOTS = 2
TECH_LEVELS = 3
BUILD_COST = {"civ": 16, "mil": 16, "fort": 12}
MAX_FORTS = 5
# Снаряжение и люди (тыс.) на одну боевую единицу по порядку в жанре.
UNIT_NEEDS = ((10, 10), (20, 8), (25, 6), (30, 6))
# (людей всего, доход за ход, нужная поддержка)
DRAFT = ((100, 0, 0), (250, -3, 0), (500, -8, 50), (900, -15, 70))
# (выпуск снаряжения %, доход за ход, нужная поддержка)
ECONOMY = ((0, 0, 0), (25, -3, 40), (50, -8, 60))
# Дерево фокусов: (код, ветка, номер шага, нужен один из, исключает, эффекты)
FOCUSES = (
    ("i1", "industry", 1, (), (), {"civ": 1}),
    ("i2", "industry", 2, ("i1",), (), {"mil": 1}),
    ("i3", "industry", 3, ("i2",), (), {"civ": 2}),
    ("i4", "industry", 4, ("i3",), (), {"mil": 2, "equipment": 40}),
    ("a1", "army", 1, (), (), {"manpower": 60}),
    ("a2", "army", 2, ("a1",), (), {"equipment": 50}),
    ("a3", "army", 3, ("a2",), (), {"attack": 10}),
    ("a4", "army", 4, ("a3",), (), {"defense": 10, "army": 6}),
    ("p1", "rule", 1, (), (), {"pp": 40, "stability": 4}),
    ("p2", "rule", 2, ("p1",), (), {"support": 10}),
    ("p3a", "rule", 3, ("p2",), ("p3b",), {"support": 20, "attack": 5}),
    ("p3b", "rule", 3, ("p2",), ("p3a",), {"prestige": 8, "income": 8}),
    ("p4", "rule", 4, ("p3a", "p3b"), (), {"pp": 60, "defense": 5}),
)
TECHS = ("industry", "building", "weapons", "defense")
TECH_STEP = {"industry": 15, "building": 20, "weapons": 8, "defense": 8}
GENERALS = {"attack": ("attack", 10), "defense": ("defense", 10),
            "supply": ("output", 15)}
ACTIONS = ("grand_focus", "grand_research", "grand_build", "grand_draft",
           "grand_economy", "grand_general")


class GrandError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def fail(code, message):
    raise GrandError(code, message)


def names(setting):
    return grand_data.NAMES[grand_data.group(setting)]


def focuses_of(g):
    """Общее дерево и своя ветка страны."""

    national = grand_data.NATIONAL[g.get("nation", "modern")]

    return FOCUSES + tuple(
        (f"n{i}", "nation", i, (f"n{i - 1}",) if i > 1 else (), (), effects)
        for i, effects in enumerate(national["effects"], 1)
    )


def focus_title(state, setting, code):
    if code.startswith("n"):
        national = grand_data.NATIONAL[state["grand"].get("nation", "modern")]
        return national["focus"][int(code[1:]) - 1]

    return names(setting)["focus"][code]


def ensure(state, size=None, nation=None):
    """Заводит хозяйство стороне игрока; size — из настоящей численности."""

    if "grand" not in state:
        mil = 2 + (size[0] // 2 if size else 1)
        state["grand"] = {
            "pp": 50, "support": 50, "manpower": 100, "equipment": 80,
            "civ": 4, "mil": mil, "built": 0, "forts": 0, "construction": None,
            "research": {}, "tech": {}, "focus": None, "done": [],
            "draft": 0, "economy": 0, "general": "",
        }
        recount(state)

    if nation:
        state["grand"]["nation"] = nation

    return state["grand"]


def recount(state):
    """Надбавки, которые читает расчёт хода."""

    g = state["grand"]
    extra = {"attack": 0, "defense": 0, "income": 0, "output": 0}

    for code, _, _, _, _, effects in focuses_of(g):
        if code in g["done"]:
            for key in extra:
                extra[key] += effects.get(key, 0)

    extra["attack"] += TECH_STEP["weapons"] * g["tech"].get("weapons", 0)
    extra["defense"] += TECH_STEP["defense"] * g["tech"].get("defense", 0)
    extra["defense"] += 4 * g["forts"]
    extra["attack"] += (g["support"] - 50) // 5
    extra["output"] += TECH_STEP["industry"] * g["tech"].get("industry", 0)
    extra["output"] += ECONOMY[g["economy"]][0]
    extra["income"] += 4 * g["built"]
    extra["income"] += DRAFT[g["draft"]][1] + ECONOMY[g["economy"]][1]

    if g["general"]:
        key, value = GENERALS[g["general"]]
        extra[key] += value

    g["bonus"] = extra


def output(g):
    return int(g["mil"] * 3 * (100 + g["bonus"]["output"]) / 100)


def points(g):
    bonus = TECH_STEP["building"] * g["tech"].get("building", 0)
    return int(g["civ"] * (100 + bonus) / 100)


def needs(theme, unit):
    index = list(theme["units"]).index(unit)

    return UNIT_NEEDS[min(index, len(UNIT_NEEDS) - 1)]


def focus(g, code):
    return next((f for f in focuses_of(g) if f[0] == code), None)


def blocked(g, item):
    """Почему фокус сейчас не взять; пустая строка — можно."""

    code, _, _, need, excludes, _ = item

    if code in g["done"]:
        return "Выполнен."
    if any(other in g["done"] for other in excludes):
        return "Выбран другой путь."
    if need and not any(other in g["done"] for other in need):
        return "Сначала предыдущий фокус."
    if g["focus"]:
        return "Идёт другой фокус."

    return ""


def act(state, setting, action, kind):
    """Действие игрока. Возвращает строку для журнала."""

    g = ensure(state)
    words = names(setting)

    if action == "grand_focus":
        item = focus(g, kind)

        if not item:
            fail("UNKNOWN_FOCUS", "Такого фокуса нет.")

        reason = blocked(g, item)

        if reason:
            fail("FOCUS_BLOCKED", reason)

        g["focus"] = {"code": kind, "left": 2 if item[2] < 3 else 3}
        text = f"🎯 Начат фокус «{focus_title(state, setting, kind)}»."
    elif action == "grand_research":
        if kind not in TECHS:
            fail("UNKNOWN_TECH", "Такого направления нет.")
        if kind in g["research"]:
            fail("TECH_RUNNING", "Это уже изучается.")
        if g["tech"].get(kind, 0) >= TECH_LEVELS:
            fail("TECH_MAX", "Изучено полностью.")
        if len(g["research"]) >= SLOTS:
            fail("NO_SLOT", f"Заняты все слоты исследований: {SLOTS}.")

        g["research"][kind] = g["tech"].get(kind, 0) + 2
        text = f"🔬 Начато исследование «{words['tech'][kind]}»."
    elif action == "grand_build":
        if kind not in BUILD_COST:
            fail("UNKNOWN_BUILDING", "Такой постройки нет.")
        if g["construction"]:
            fail("BUILDING", "Сначала дождись конца стройки.")
        if kind == "fort" and g["forts"] >= MAX_FORTS:
            fail("FORT_MAX", "Больше укреплений не поставить.")

        g["construction"] = {"kind": kind, "progress": 0}
        text = f"🏗 Стройка: {words['build'][kind]}."
    elif action in ("grand_draft", "grand_economy"):
        key = action.removeprefix("grand_")
        table = DRAFT if key == "draft" else ECONOMY

        if not kind.isdigit() or int(kind) >= len(table):
            fail("UNKNOWN_LAW", "Такого закона нет.")

        level = int(kind)

        if level == g[key]:
            fail("SAME_LAW", "Этот порядок уже действует.")
        if level > g[key] and g["support"] < table[level][2]:
            fail("LOW_SUPPORT", f"Нужна поддержка {table[level][2]}.")
        if g["pp"] < LAW_COST:
            fail("NO_PP", f"Нужно {LAW_COST} политической власти.")

        g["pp"] -= LAW_COST
        g[key] = level
        g["manpower"] = min(g["manpower"], DRAFT[g["draft"]][0])
        text = f"📜 Введён порядок «{words[key][level]}»."
    elif action == "grand_general":
        if kind not in GENERALS:
            fail("UNKNOWN_GENERAL", "Такого командующего нет.")
        if g["general"] == kind:
            fail("SAME_GENERAL", "Он уже командует.")
        if g["pp"] < GENERAL_COST:
            fail("NO_PP", f"Нужно {GENERAL_COST} политической власти.")

        g["pp"] -= GENERAL_COST
        g["general"] = kind
        text = f"🎖 Назначен: {words['general'][kind]}."
    else:
        fail("UNKNOWN_ACTION", "Неизвестное действие.")

    recount(state)

    return text


def turn(state, setting, fighting):
    """Ход хозяйства. Возвращает строки для журнала."""

    g = ensure(state)
    words = names(setting)
    events = []

    g["pp"] = min(300, g["pp"] + PP_GAIN)

    if fighting:
        g["support"] = min(100, g["support"] + 2)

    cap = DRAFT[g["draft"]][0]
    g["manpower"] = min(cap, g["manpower"] + cap // 10)
    g["equipment"] += output(g)

    if g["construction"]:
        work = g["construction"]
        work["progress"] += points(g)

        if work["progress"] >= BUILD_COST[work["kind"]]:
            kind = work["kind"]

            if kind == "fort":
                g["forts"] += 1
            else:
                g[kind] += 1
                g["built"] += kind == "civ"

            events.append(f"🏗 Построено: {words['build'][kind]}.")
            g["construction"] = None

    for code in list(g["research"]):
        g["research"][code] -= 1

        if g["research"][code] <= 0:
            del g["research"][code]
            g["tech"][code] = g["tech"].get(code, 0) + 1
            events.append(f"🔬 Изучено: {words['tech'][code]}, "
                          f"уровень {g['tech'][code]}.")

    if g["focus"]:
        g["focus"]["left"] -= 1

        if g["focus"]["left"] <= 0:
            code = g["focus"]["code"]
            g["focus"] = None
            g["done"].append(code)
            apply(state, focus(g, code)[5])
            events.append(f"🎯 Фокус «{focus_title(state, setting, code)}» выполнен.")

    recount(state)

    return events


def apply(state, effects):
    """Разовые эффекты фокуса. Постоянные надбавки считает recount."""

    g = state["grand"]

    for key, value in effects.items():
        if key in ("civ", "mil", "equipment", "manpower", "pp"):
            g[key] += value
            g["built"] += value if key == "civ" else 0
        elif key == "support":
            g["support"] = min(100, g["support"] + value)
        elif key in ("army", "stability", "prestige"):
            state[key] = min(100, state[key] + value)


def describe_effects(setting, effects):
    words = names(setting)
    titles = {
        "civ": f"{words['build']['civ']} +{{}}",
        "mil": f"{words['build']['mil']} +{{}}",
        "equipment": f"{words['equipment']} +{{}}",
        "manpower": f"{words['manpower']} +{{}} тыс.",
        "pp": "политическая власть +{}", "support": "поддержка +{}",
        "attack": "наступление +{}%", "defense": "оборона +{}%",
        "income": "доход +{}", "army": "армия +{}",
        "stability": "стабильность +{}", "prestige": "авторитет +{}",
    }
    text = ", ".join(titles[k].format(v) for k, v in effects.items())

    return text[0].upper() + text[1:].rstrip(".") + "."


def view(state, setting, theme):
    """Всё для экрана: что есть, что можно и почему нельзя."""

    g = ensure(state)
    words = names(setting)
    focuses = [{
        "code": code, "branch": branch, "step": step,
        "title": focus_title(state, setting, code),
        "turns": 2 if step < 3 else 3,
        "effect": describe_effects(setting, effects),
        "done": code in g["done"],
        "active": bool(g["focus"]) and g["focus"]["code"] == code,
        "left": g["focus"]["left"]
        if g["focus"] and g["focus"]["code"] == code else 0,
        "reason": blocked(g, (code, branch, step, need, excludes, effects)),
    } for code, branch, step, need, excludes, effects in focuses_of(g)]
    techs = [{
        "code": code, "title": words["tech"][code],
        "level": g["tech"].get(code, 0), "max": TECH_LEVELS,
        "left": g["research"].get(code, 0),
        "turns": g["tech"].get(code, 0) + 2,
        "effect": {"industry": "выпуск снаряжения +15%",
                   "building": "стройка быстрее на 20%",
                   "weapons": "наступление +8%",
                   "defense": "оборона +8%"}[code],
    } for code in TECHS]
    laws = {
        key: [{
            "level": level, "title": words[key][level],
            "active": g[key] == level, "support": row[2],
            "text": (f"до {row[0]} тыс. людей" if key == "draft"
                     else f"выпуск +{row[0]}%") + f", доход {row[1]:+d}",
        } for level, row in enumerate(table)]
        for key, table in (("draft", DRAFT), ("economy", ECONOMY))
    }
    work = g["construction"]

    return {
        "words": {key: words[key] for key in
                  ("equipment", "manpower", "branches", "build")},
        "nation": grand_data.NATIONAL[g.get("nation", "modern")]["title"],
        "pp": g["pp"], "pp_gain": PP_GAIN, "support": g["support"],
        "manpower": g["manpower"], "equipment": g["equipment"],
        "civ": g["civ"], "mil": g["mil"], "forts": g["forts"],
        "output": output(g), "points": points(g), "bonus": g["bonus"],
        "construction": work and {
            "title": words["build"][work["kind"]],
            "progress": work["progress"], "need": BUILD_COST[work["kind"]],
        },
        "buildings": [{"code": code, "title": words["build"][code],
                       "cost": cost} for code, cost in BUILD_COST.items()],
        "focuses": focuses, "techs": techs, "slots": SLOTS,
        "busy": len(g["research"]), "laws": laws, "law_cost": LAW_COST,
        "generals": [{
            "code": code, "title": words["general"][code],
            "active": g["general"] == code,
            "effect": {"attack": "наступление +10%", "defense": "оборона +10%",
                       "supply": "выпуск снаряжения +15%"}[code],
        } for code in GENERALS],
        "general_cost": GENERAL_COST,
        "needs": [
            {"title": unit["name"], "equipment": needs(theme, code)[0],
             "manpower": needs(theme, code)[1]}
            for code, unit in theme["units"].items()
        ],
    }
