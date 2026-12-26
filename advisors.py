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
        {"role": TITLES[key], "office": offices.get(key, ""), "text": text}
        for key, text in result.items()
    ]
