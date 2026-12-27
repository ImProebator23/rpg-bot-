"""Советники: подсказки по текущему положению. Работают без ИИ."""

import war_orgs
import war_reforms
import war_world
from war_data import STATS

TITLES = {
    "army": "Военный советник",
    "diplomacy": "Советник по дипломатии",
    "intel": "Начальник разведки",
    "economy": "Советник по хозяйству",
    "interior": "Советник по внутренним делам",
    "law": "Советник по законам",
}


SLOTS = 3
MAX_LEVEL = 3
ACTIONS = ("advisor_hire", "advisor_upgrade", "advisor_fire")

# Что даёт один уровень советника. Числа те же, что в расчётах хода.
ARMY_GAIN = 2
INTEL_ATTACK = 5
INCOME = 5
STABILITY_GAIN = 2
LAW_VOTES = 3


class AdvisorError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def level(state, code):
    return state.get("advisors", {}).get(code, 0)


def price(current):
    """Цена найма (current = 0) или повышения."""

    return 60 + 30 * current


def effect(code, rank):
    return {
        "army": f"армия +{ARMY_GAIN * rank} каждый ход",
        "diplomacy": f"шанс на договор и приём в организацию +{5 * rank}%",
        "intel": f"сила наступления +{INTEL_ATTACK * rank}%",
        "economy": f"доход +{INCOME * rank} каждый ход",
        "interior": f"стабильность +{STABILITY_GAIN * rank} каждый ход",
        "law": f"голоса за твои акты и вопросы +{LAW_VOTES * rank}%",
    }[code]


def act(money, state, action, code):
    """Нанимает, повышает или увольняет. Возвращает строку для журнала."""

    if code not in TITLES or action not in ACTIONS:
        raise AdvisorError("UNKNOWN_ADVISOR", "Такого советника нет.")

    team = state.setdefault("advisors", {})
    current = team.get(code, 0)
    title = TITLES[code]

    if action == "advisor_fire":
        if not current:
            raise AdvisorError("NOT_HIRED", "Этот советник не нанят.")

        del team[code]
        return f"🧭 {title} уволен, место свободно."

    if action == "advisor_hire":
        if current:
            raise AdvisorError("HIRED", "Этот советник уже на службе.")
        if len(team) >= SLOTS:
            raise AdvisorError(
                "NO_SLOTS", f"Все {SLOTS} места заняты: сначала уволь кого-то."
            )
    else:
        if not current:
            raise AdvisorError("NOT_HIRED", "Сначала найми советника.")
        if current >= MAX_LEVEL:
            raise AdvisorError("MAX_LEVEL", "Это уже высший уровень.")

    cost = price(current)

    if state.get("funds", 0) < cost:
        raise AdvisorError("NO_FUNDS", f"Не хватает: нужно {cost} ({money}).")

    state["funds"] -= cost
    team[code] = current + 1

    return f"🧭 {title}: уровень {current + 1}, {effect(code, current + 1)}."


def after_turn(state):
    """Советники, которые меняют показатели каждый ход."""

    for code, stat, gain in (("army", "army", ARMY_GAIN),
                             ("interior", "stability", STABILITY_GAIN)):
        if level(state, code):
            war_reforms.shift(state, stat, gain * level(state, code))


def team(data, theme):
    """Все советники: кто нанят, что даёт и сколько стоит."""

    state = data["sides"][data["country"]]["state"]
    items = []

    for advice in advise(data, theme):
        code = advice["code"]
        current = level(state, code)
        top = current >= MAX_LEVEL
        items.append({
            **advice,
            "level": current,
            "max": MAX_LEVEL,
            "now": effect(code, current) if current else "",
            "next": "" if top else effect(code, current + 1),
            "cost": 0 if top else price(current),
        })

    used = len(state.get("advisors", {}))

    return {"slots": SLOTS, "used": used, "free": max(0, SLOTS - used),
            "items": items}


def strength(theme, state):
    return sum(
        theme["units"][code]["power"] * count
        for code, count in state.get("units", {}).items()
        if code in theme["units"]
    )


def advise(data, theme):
    """Возвращает [{role, office, text}] для всех разделов."""

    me = data["country"]
    world = data["world"]
    state = data["sides"][me]["state"]
    others = [code for code in data["sides"] if code != me]
    catalogue = war_orgs.catalogue(world, theme)
    offices = theme["roles"].get(me, {}).get("offices") or theme["sections"]
    result = {}

    mine = strength(theme, state)
    rival = max(
        others, key=lambda c: strength(theme, data["sides"][c]["state"]),
        default=None,
    )
    cheap = min(theme["units"].values(), key=lambda unit: unit["cost"])
    top = strength(theme, data["sides"][rival]["state"]) if rival else 0

    if mine < top:
        result["army"] = (
            f"Мы слабее соседей (сила {mine} против {top}). "
            f"Дешевле всего усилиться так: {cheap['name']}, "
            f"цена {cheap['cost']}."
        )
    else:
        free = [
            title for code, title in theme["regions"].items()
            if not world["regions"].get(code)
        ]
        result["army"] = (
            f"Сила на нашей стороне. Свободная цель: {free[0]}."
            if free else "Сила на нашей стороне. Держи оборону."
        )

    partners = {
        c for t in world["treaties"] if me in t["sides"] for c in t["sides"]
    }
    free = [c for c in others if c not in partners]

    if world["resolution"]:
        result["diplomacy"] = "Идёт голосование: определи нашу позицию."
    elif free:
        result["diplomacy"] = (
            f"С кем нет договора: {data['sides'][free[0]]['name']}. "
            "Начни с торгового."
        )
    else:
        result["diplomacy"] = "Договоры есть со всеми. Береги их."

    result["intel"] = (
        f"Самая сильная армия у стороны: {data['sides'][rival]['name']}."
        if rival else "Соперников не видно."
    )

    reforms = [
        (code, title)
        for code, title in theme["labels"]["reforms"].items()
        if state.get("reforms", {}).get(code, 0) < 3
    ]

    if state["funds"] < 40:
        result["economy"] = (
            "Казна почти пуста: не начинай дорогого, заключай торговые "
            "договоры и переходи к следующему периоду."
        )
    elif reforms and not state.get("reform"):
        code, title = reforms[0]
        result["economy"] = (
            f"Есть средства на реформу «{title}» "
            f"({war_reforms.cost(state, code)})."
        )
    else:
        result["economy"] = f"В казне {state['funds']}. Копи на оборону."

    if state["stability"] < 45:
        result["interior"] = (
            "Стабильность низкая. Избегай указов и непопулярных решений, "
            "проведи реформу."
        )
    elif state["prestige"] < 45:
        result["interior"] = "Авторитет низкий: держи договоры и обещания."
    else:
        result["interior"] = (
            "Внутри спокойно: можно вынести вопрос на голосование."
        )

    weakest = min(STATS, key=lambda key: state[key])
    fitting = [
        org for code, org in catalogue.items()
        if org["bonus"] == weakest and me not in war_orgs.members(world, code)
    ]

    if fitting:
        result["law"] = (
            f"Наше слабое место — {theme['stats'][weakest].lower()}. "
            f"Поможет вступление: {fitting[0]['name']}."
        )
    elif data["bills"]:
        result["law"] = "Проверь, не пора ли поправить основной закон."
    else:
        result["law"] = "Своих законов нет: начни с одного понятного всем."

    return [
        {"code": key, "role": TITLES[key], "office": offices.get(key, ""),
         "text": text}
        for key, text in result.items()
    ]
