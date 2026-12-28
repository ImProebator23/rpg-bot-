"""Мир стратегии: деньги, производство, карта, договоры, санкции, совет.

Только расчёты, без базы и сети.
"""

import grand
import war_orgs
import war_reforms

START_FUNDS = 100
MAX_BUILD = 10
NEUTRAL_DEFENSE = 15
HOME_DEFENSE = 8
TREATIES = {
    "alliance": "Военный союз",
    "nonaggression": "Пакт о ненападении",
    "trade": "Торговый договор",
}
RESOLUTIONS = {
    "condemn": "Осуждение",
    "sanctions": "Коллективные санкции",
    "ceasefire": "Всеобщее перемирие",
}
NEUTRAL_VOTES = 6
FORCE_SHARE = {1: 0.25, 2: 0.5, 3: 1.0}


class RuleError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def empty_world(theme):
    return {
        "regions": {code: "" for code in theme["regions"]},
        "treaties": [],
        "offers": [],
        "sanctions": [],
        "resolution": None,
        "ceasefire_until": 0,
        "collective": {},
    }


def add_player(world, code):
    """Даёт новой стороне две свободные земли."""

    if code in world["regions"].values():
        return

    free = [key for key, owner in world["regions"].items() if not owner]

    for key in free[:2]:
        world["regions"][key] = code


def remove_player(world, code):
    for key, owner in world["regions"].items():
        if owner == code:
            world["regions"][key] = ""

    for name in ("treaties", "offers"):
        world[name] = [t for t in world[name] if code not in t["sides"]]

    world["sanctions"] = [s for s in world["sanctions"] if code not in s]
    war_orgs.forget(world, code)


def prepare_state(state, theme):
    state.setdefault("funds", START_FUNDS)

    if "units" not in state:
        first, second = list(theme["units"])[:2]
        state["units"] = {first: 4, second: 1}

    state.setdefault("queue", [])

    return state


def power(state, theme):
    total = sum(
        theme["units"][code]["power"] * count
        for code, count in state["units"].items()
        if code in theme["units"]
    )

    return total * (50 + state["army"]) / 100


def has_treaty(world, first, second, kinds):
    return any(
        treaty["kind"] in kinds and set(treaty["sides"]) == {first, second}
        for treaty in world["treaties"]
    )


def grand_bonus(state, key):
    """Надбавка большой стратегии; у соседей и в кооперативе её нет."""

    return state.get("grand", {}).get("bonus", {}).get(key, 0)


def income(code, state, world, turn, theme=None):
    owned = sum(1 for owner in world["regions"].values() if owner == code)
    base = state["economy"] // 2 + 10 * owned

    if theme:
        base += 3 * war_orgs.bonus(world, theme, code, "income")
        base += 4 * state.get("reforms", {}).get("economy", 0)
        base += 5 * state.get("advisors", {}).get("economy", 0)
        base += grand_bonus(state, "income")

    base += 8 * sum(
        1 for treaty in world["treaties"]
        if treaty["kind"] == "trade" and code in treaty["sides"]
    )
    against = sum(1 for _, target in world["sanctions"] if target == code)
    penalty = min(0.6, 0.15 * against)

    if world["collective"].get(code, 0) >= turn:
        penalty = min(0.8, penalty + 0.3)

    by_me = sum(1 for source, _ in world["sanctions"] if source == code)
    upkeep = sum(state["units"].values()) * 2

    return int(base * (1 - penalty)) - 3 * by_me - upkeep


# ------------------------------------------------------------
# Действия между ходами
# ------------------------------------------------------------

def diplomacy(world, me, action, target, kind, players, turn):
    """Меняет мир сразу. Возвращает (открытая новость или None)."""

    if action == "vote":
        resolution = world["resolution"]

        if not resolution:
            raise RuleError("NO_RESOLUTION", "Голосовать пока не за что.")
        if kind not in ("yes", "no", "abstain"):
            raise RuleError("INVALID_VOTE", "Голос: за, против, воздержаться.")

        resolution["votes"][me] = kind
        return None

    if target == me or target not in players:
        raise RuleError("UNKNOWN_SIDE", "Такой стороны в партии нет.")

    pair = [me, target]

    if action == "propose":
        if kind not in TREATIES:
            raise RuleError("UNKNOWN_TREATY", "Неизвестный договор.")
        if has_treaty(world, me, target, {kind}):
            raise RuleError("ALREADY_SIGNED", "Такой договор уже действует.")

        world["offers"] = [
            o for o in world["offers"]
            if not (o["sides"] == pair and o["kind"] == kind)
        ]
        world["offers"].append({"sides": pair, "kind": kind})
    elif action in ("accept", "reject"):
        offer = {"sides": [target, me], "kind": kind}

        if offer not in world["offers"]:
            raise RuleError("NO_OFFER", "Такого предложения нет.")

        world["offers"].remove(offer)

        if action == "accept":
            world["treaties"].append(offer)
    elif action == "cancel":
        # Честное расторжение: без штрафа, но действует сразу.
        world["treaties"] = [
            t for t in world["treaties"]
            if not (t["kind"] == kind and set(t["sides"]) == set(pair))
        ]
    elif action == "sanction":
        if pair not in world["sanctions"]:
            world["sanctions"].append(pair)
    elif action == "unsanction":
        if pair in world["sanctions"]:
            world["sanctions"].remove(pair)
    elif action == "resolution":
        if kind not in RESOLUTIONS:
            raise RuleError("UNKNOWN_RESOLUTION", "Неизвестный проект.")
        if world["resolution"]:
            raise RuleError("RESOLUTION_OPEN", "Сначала проголосуйте прежний.")

        world["resolution"] = {
            "kind": kind, "target": target, "author": me,
            "turn": turn, "votes": {me: "yes"},
        }
    else:
        raise RuleError("UNKNOWN_ACTION", "Неизвестное действие.")

    return None


# ------------------------------------------------------------
# Расчёт хода
# ------------------------------------------------------------

def break_treaties(world, breaker, victim, kinds, players, events):
    broken = [
        t for t in world["treaties"]
        if t["kind"] in kinds and set(t["sides"]) == {breaker, victim}
    ]

    for treaty in broken:
        world["treaties"].remove(treaty)
        war_orgs.violation(world, breaker, victim)
        state = players[breaker]["state"]
        state["prestige"] = max(0, state["prestige"] - 15)
        state["stability"] = max(0, state["stability"] - 5)
        events.append(
            f"⚠️ {players[breaker]['name']} нарушает «{TREATIES[treaty['kind']]}» "
            f"со стороной {players[victim]['name']}: авторитет −15."
        )


def vote_result(world, theme, turn, players, die, events):
    resolution = world["resolution"]

    if not resolution:
        return

    world["resolution"] = None
    target = resolution["target"]

    if target not in players:
        return

    votes = resolution["votes"]
    yes = sum(1 for v in votes.values() if v == "yes")
    no = sum(1 for v in votes.values() if v == "no")
    # Нейтральные участники голосуют охотнее против тех, кого не уважают.
    support = 0 if resolution["kind"] == "ceasefire" else (
        (50 - players[target]["state"]["prestige"]) // 15
    )
    neutral_yes = max(0, min(NEUTRAL_VOTES, die(f"council:{turn}") // 4
                             + support))
    yes += neutral_yes
    no += NEUTRAL_VOTES - neutral_yes
    vetoes = [
        players[code]["name"] for code, v in votes.items()
        if v == "no" and code in theme["veto"]
    ]
    title = f"{RESOLUTIONS[resolution['kind']]} ({players[target]['name']})"
    head = f"🏛 {theme['council']}: «{title}». За {yes}, против {no}."

    if vetoes:
        events.append(f"{head} ВЕТО: {', '.join(vetoes)}.")
        return
    if yes <= no:
        events.append(f"{head} Не принято.")
        return

    events.append(f"{head} ПРИНЯТО.")

    if resolution["kind"] == "condemn":
        state = players[target]["state"]
        state["prestige"] = max(0, state["prestige"] - 10)
    elif resolution["kind"] == "sanctions":
        world["collective"][target] = turn + 3
    else:
        world["ceasefire_until"] = turn + 2


def production(code, player, theme, turn, notes):
    state = player["state"]
    waiting = []

    for item in state["queue"]:
        if item["ready"] <= turn:
            unit = item["unit"]
            state["units"][unit] = state["units"].get(unit, 0) + item["count"]
            notes.append(
                f"🏭 Готово: {theme['units'][unit]['name']} ×{item['count']}."
            )
        else:
            waiting.append(item)

    state["queue"] = waiting

    for unit, count in (player["orders"].get("build") or {}).items():
        info = theme["units"][unit]
        affordable = min(count, max(0, state["funds"]) // info["cost"])
        stock = state.get("grand")

        if stock:
            gear, men = grand.needs(theme, unit)
            enough = min(affordable, stock["equipment"] // gear,
                         stock["manpower"] // men)

            if enough < affordable:
                notes.append(f"🪖 Не хватило снаряжения или людей: {info['name']}.")
                affordable = count = enough

            stock["equipment"] -= affordable * gear
            stock["manpower"] -= affordable * men

        if affordable:
            state["funds"] -= affordable * info["cost"]
            state["queue"].append({
                "unit": unit, "count": affordable,
                "ready": turn + info["turns"],
            })
            notes.append(
                f"🏭 Заказано: {info['name']} ×{affordable}, "
                f"готовность на ходу {turn + info['turns']}."
            )

        if affordable < count:
            notes.append(f"💸 Не хватило средств: {info['name']}.")


def lose(state, share):
    """Убирает долю войск, начиная с самых многочисленных."""

    total = sum(state["units"].values())
    losses = min(total, round(total * share))

    for _ in range(losses):
        unit = max(state["units"], key=state["units"].get)
        state["units"][unit] -= 1

        if not state["units"][unit]:
            del state["units"][unit]

    return losses


def battles(world, theme, turn, players, die, events, notes):
    attacks = []

    for code, player in players.items():
        order = player["orders"].get("attack")

        if order:
            attacks.append((code, order["region"], order["force"]))

    committed = {code: FORCE_SHARE[force] for code, _, force in attacks}
    # Порядок сражений решает кубик, а не очерёдность в списке.
    attacks.sort(key=lambda item: (-die(f"first:{item[0]}:{turn}"), item[0]))

    for code, region, force in attacks:
        attacker = players[code]
        defender_code = world["regions"].get(region)
        name = theme["regions"][region]

        if defender_code == code:
            continue

        if world["ceasefire_until"] >= turn:
            state = attacker["state"]
            state["prestige"] = max(0, state["prestige"] - 15)
            events.append(
                f"⚠️ {attacker['name']} нарушает перемирие: авторитет −15."
            )

        share = FORCE_SHARE[force]
        roll = die(f"battle:{code}:{region}:{turn}")
        attack = power(attacker["state"], theme) * share * (0.7 + roll / 33)
        attack *= 1 + 0.05 * attacker["state"].get("advisors", {}).get("intel", 0)

        if attacker.get("solo"):
            # В одиночной державе сильная разведка помогает наступать.
            attack *= 1 + max(0, attacker["state"]["intel"] - 50) / 500

        if defender_code in players:
            defender = players[defender_code]
            break_treaties(
                world, code, defender_code,
                {"alliance", "nonaggression"}, players, events,
            )
            war_orgs.violation(world, code, defender_code)

            for pact in war_orgs.shared_pacts(
                world, theme, code, defender_code
            ):
                war_orgs.shift(attacker, "prestige", -15)
                events.append(
                    f"⚠️ {attacker['name']} нападает на соратника по союзу "
                    f"«{pact}»: авторитет −15."
                )

            if code in war_orgs.members(world, "un") \
                    and defender_code in war_orgs.members(world, "un"):
                war_orgs.shift(attacker, "prestige", -5)
                events.append(
                    f"⚖️ {attacker['name']} нарушает Устав ООН "
                    "(запрет применения силы): авторитет −5."
                )

            lands = sum(
                1 for v in world["regions"].values() if v == defender_code
            )
            free = 1 - committed.get(defender_code, 0) / 2
            defense = (
                power(defender["state"], theme) * free / max(1, lands)
                + HOME_DEFENSE
            )

            helpers = war_orgs.defenders(world, theme, defender_code, code)
            helpers |= {
                side
                for treaty in world["treaties"]
                if treaty["kind"] == "alliance"
                and defender_code in treaty["sides"]
                for side in treaty["sides"]
                if side not in (code, defender_code)
            }

            for ally in sorted(helpers & set(players)):
                defense += power(players[ally]["state"], theme) * 0.2
                notes[ally].append(f"🤝 Союзнику послана помощь: {name}.")

            defense *= 1 + 0.04 * war_orgs.bonus(
                world, theme, defender_code, "defense"
            )
            defense *= 1 + grand_bonus(defender["state"], "defense") / 100
        else:
            defender = None
            defense = NEUTRAL_DEFENSE

        attack *= 1 + grand_bonus(attacker["state"], "attack") / 100
        won = attack > defense
        lost = lose(attacker["state"], share * (0.1 if won else 0.3))
        notes[code].append(f"⚔️ {name}: наши потери — {lost} ед.")

        if defender:
            hurt = lose(defender["state"], 0.2 if won else 0.05)
            notes[defender_code].append(f"🛡 {name}: наши потери — {hurt} ед.")

        if won:
            world["regions"][region] = code
            events.append(
                f"⚔️ {attacker['name']}: {theme['attack'].lower()} удался, "
                f"«{name}» переходит под контроль."
            )
        else:
            events.append(
                f"🛡 «{name}»: {theme['attack'].lower()} стороны "
                f"{attacker['name']} отбит."
            )


def process(world, theme, turn, players, die):
    """
    players: {код: {"name", "state", "orders"}}. Меняет мир и состояния.
    die(ключ) -> 1..20. Возвращает (открытые факты, личные заметки).
    """

    events = []
    notes = {code: [] for code in players}
    war_orgs.ensure(world, theme, players)
    war_orgs.turn_step(world, theme, turn, players, die, events)
    vote_result(world, theme, turn, players, die, events)

    for source, target in world["sanctions"]:
        if source in players and target in players:
            break_treaties(
                world, source, target, {"alliance", "trade"}, players, events
            )

    for code, player in players.items():
        earned = income(code, player["state"], world, turn, theme)
        player["state"]["funds"] = max(0, player["state"]["funds"] + earned)
        notes[code].append(f"💰 {theme['money']}: {earned:+d} за ход.")
        production(code, player, theme, turn, notes[code])

    battles(world, theme, turn, players, die, events, notes)
    war_reforms.step(theme, turn, players, die, events, notes)

    return events, notes
