"""Реформы, референдумы и вотум доверия. Только расчёты."""

MAX_REFORM = 3
REFORM_TURNS = 2
REFORM_GAIN = 6
QUESTION_COST = 25
QUESTION_PAUSE = 3
CONFIDENCE_PAUSE = 4
MAX_QUESTION = 150

ACTIONS = ("reform_decree", "reform_vote", "ref_custom", "ref_confidence")


class ReformError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def cost(state, area):
    return 50 * (state.get("reforms", {}).get(area, 0) + 1)


def shift(state, stat, delta):
    state[stat] = max(0, min(100, state[stat] + delta))


def launch(state, area, turn):
    state["funds"] -= cost(state, area)
    state["reform"] = {"area": area, "ready": turn + REFORM_TURNS}


def check_reform(state, theme, area):
    if area not in theme["labels"]["reforms"]:
        raise ReformError("UNKNOWN_REFORM", "Неизвестная реформа.")
    if state.get("reform"):
        raise ReformError("REFORM_BUSY", "Прежняя реформа ещё идёт.")
    if state.get("reforms", {}).get(area, 0) >= MAX_REFORM:
        raise ReformError("REFORM_MAX", "Эта реформа уже доведена до конца.")
    if state.get("funds", 0) < cost(state, area):
        raise ReformError(
            "NO_FUNDS",
            f"Не хватает: нужно {cost(state, area)} ({theme['money']}).",
        )


def check_pause(state, kind, pause, turn):
    last = state.get("asked", {}).get(kind)

    if last is not None and turn - last < pause:
        raise ReformError(
            "TOO_OFTEN", f"Снова можно на ходу {last + pause}."
        )

    state.setdefault("asked", {})[kind] = turn


def act(theme, player, action, value, turn):
    """Возвращает открытую новость или None."""

    state = player["state"]
    words = theme["labels"]

    if action == "reform_decree":
        check_reform(state, theme, value)
        launch(state, value, turn)
        shift(state, "stability", -5)
        return (f"📜 {player['name']} начинает указом: "
                f"{words['reforms'][value]}.")

    if state.get("referendum"):
        raise ReformError("REFERENDUM_OPEN", "Голосование уже назначено.")

    if action == "reform_vote":
        check_reform(state, theme, value)
        ballot = {"type": "reform", "area": value}
        subject = words["reforms"][value]
    elif action == "ref_custom":
        question = " ".join(value.split())[:MAX_QUESTION]

        if len(question) < 5:
            raise ReformError("NO_QUESTION", "Напиши вопрос подлиннее.")
        if state.get("funds", 0) < QUESTION_COST:
            raise ReformError(
                "NO_FUNDS", f"Голосование стоит {QUESTION_COST}."
            )

        check_pause(state, "custom", QUESTION_PAUSE, turn)
        state["funds"] -= QUESTION_COST
        ballot = {"type": "custom", "text": question}
        subject = f"«{question}»"
    elif action == "ref_confidence":
        check_pause(state, "confidence", CONFIDENCE_PAUSE, turn)
        ballot = {"type": "confidence"}
        subject = "доверие власти"
    else:
        raise ReformError("UNKNOWN_ACTION", "Неизвестное действие.")

    state["referendum"] = ballot

    return f"🗳 {player['name']}: {words['referendum']}, {subject}."


def share(state, roll, kind):
    """Доля голосов «за» в процентах."""

    value = (
        50 + (state["stability"] - 50) / 2 + (state["prestige"] - 50) / 5
        + (roll - 10.5) * 2 - (3 if kind == "reform" else 0)
        + 3 * state.get("advisors", {}).get("law", 0)
    )

    return max(3, min(97, round(value)))


def step(theme, turn, players, die, events, notes):
    """В конце хода: сначала итоги голосований, затем готовые реформы."""

    words = theme.get("labels")

    if not words:
        return

    for code, player in players.items():
        state = player["state"]
        ballot = state.pop("referendum", None)

        if ballot:
            kind = ballot["type"]
            yes = share(state, die(f"ref:{code}:{turn}"), kind)
            passed = yes > 50
            head = (f"🗳 {words['referendum']} ({player['name']}): за {yes}%, "
                    f"{'ПРИНЯТО' if passed else 'ОТКЛОНЕНО'}")

            if kind == "reform":
                area = ballot["area"]
                head += f". {words['reforms'][area]}."

                if not passed:
                    shift(state, "prestige", -3)
                elif not state.get("reform") \
                        and state.get("funds", 0) >= cost(state, area):
                    launch(state, area, turn)
                    shift(state, "stability", 3)
                else:
                    notes[code].append("💸 На одобренную реформу нет средств.")
            elif kind == "custom":
                head += f". «{ballot['text']}»"
                shift(state, "stability", 5 if passed else -3)
            else:
                head += ". Доверие власти."
                shift(state, "stability", 8 if passed else -12)

                if passed:
                    shift(state, "prestige", 3)
                else:
                    state["funds"] -= state.get("funds", 0) // 5

            events.append(head)

        reform = state.get("reform")

        if reform and reform["ready"] <= turn:
            area = reform["area"]
            done = state.setdefault("reforms", {})
            done[area] = done.get(area, 0) + 1
            state["reform"] = None
            shift(state, area, REFORM_GAIN)
            events.append(
                f"🏗 {player['name']}: {words['reforms'][area].lower()} "
                f"проведена, уровень {done[area]}."
            )
