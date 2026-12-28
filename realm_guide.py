"""Пояснения разделов: что можно сделать, что это даёт и сколько стоит.

Только расчёты. Числа берутся из тех же правил, по которым идёт игра.
"""

import advisors
import grand
import war_orgs
import war_reforms
import war_world

GUARD = 70  # контрразведка, с которой соседи не совершают набегов


def chance(bonus, need):
    """Шанс в процентах, что кубик d20 с надбавкой даст не меньше need."""

    return 5 * max(0, min(20, 21 + bonus - need))


def build(data, theme):
    """{раздел: [строки]} для окна «Государство»."""

    me = data["country"]
    world = data["world"]
    state = data["sides"][me]["state"]
    money = theme["money"]
    funds = state["funds"]
    income = war_world.income(me, state, world, data["period"], theme)
    others = [code for code in data["sides"] if code != me]
    persuade = (state["prestige"] - 50) // 8 + advisors.level(state, "diplomacy")
    catalogue = war_orgs.catalogue(world, theme)
    joined = sum(me in war_orgs.members(world, key) for key in catalogue)
    own = sum(org.get("head") == me for org in catalogue.values())
    partners = {
        side for treaty in world["treaties"] if me in treaty["sides"]
        for side in treaty["sides"]
    } - {me}
    regions = sum(owner == me for owner in world["regions"].values())
    troops = sum(state["units"].values())
    signed = sum(me in world["laws"].get(code, []) for code in theme["laws"])
    labels = theme["labels"]["reforms"]
    done = state.get("reforms", {})

    reforms = [
        "Реформа идёт 2 хода и даёт +6 к показателю. Всего 3 уровня.",
        "Указом: сразу, но стабильность −5. Голосованием: если большинство "
        "за, стабильность +3.",
    ]

    for code, title in labels.items():
        rank = done.get(code, 0)

        if rank >= war_reforms.MAX_REFORM:
            reforms.append(f"{title}: проведена полностью.")
            continue

        gain = f"{theme['stats'][code].lower()} {state[code]} → " \
               f"{min(100, state[code] + war_reforms.REFORM_GAIN)}"
        extra = {
            "economy": ", доход +4 за ход",
            "intel": ", наступление сильнее",
            "counter": f", с {GUARD} нет набегов",
        }.get(code, "")
        price = war_reforms.cost(state, code)
        lack = "" if funds >= price else f", не хватает {price - funds}"
        reforms.append(f"{title}: {gain}{extra}. Цена {price}{lack}.")

    g = state.get("grand")
    extra = {} if not g else {
        "focus": [
            "Фокус — это курс страны. Одновременно идёт один, занимает 2–3 хода.",
            "Ветки идут по порядку. На третьем шаге власти надо выбрать один "
            "из двух путей, второй закроется.",
        ],
        "industry": [
            "Обычные заводы строят новые здания и, если построены тобой, дают "
            "доход +4.",
            "Военные делают снаряжение. Без снаряжения и людей войска не "
            "заказать.",
        ],
        "research": [
            f"Слотов: {grand.SLOTS}. Уровней у направления: "
            f"{grand.TECH_LEVELS}. Денег не стоит, только ходы.",
        ],
        "mobil": [
            f"Политической власти: {g['pp']}, +{grand.PP_GAIN} за ход.",
            f"Смена порядка стоит {grand.LAW_COST}, командующий — "
            f"{grand.GENERAL_COST}.",
            "Строгий порядок даёт больше людей и снаряжения, но требует "
            "поддержки и снижает доход. Во время войны поддержка растёт.",
        ],
    }

    return {
        **extra,
        "power": [
            f"{money}: {funds}, доход {income:+d} за ход.",
            "Армия — сила в боях. Экономика — доход (половина показателя за "
            "ход). Стабильность и авторитет — голоса и договоры.",
            f"Разведка выше 50 усиливает наступление. Контрразведка от "
            f"{GUARD} защищает от набегов.",
            "Поднять показатели можно реформами и советниками.",
        ],
        "advisors": [
            f"Мест: {advisors.SLOTS}. Занято: "
            f"{len(state.get('advisors', {}))}. Свободно: "
            f"{advisors.SLOTS - len(state.get('advisors', {}))}.",
            f"Найм стоит {advisors.price(0)}, повышение — "
            f"{advisors.price(1)} и {advisors.price(2)}. "
            f"Уровней: {advisors.MAX_LEVEL}.",
            "Увольнение освобождает место, деньги не возвращаются.",
        ],
        "constitution": [
            "Можно переписать статью или добавить новую.",
            "Голос парламента: 25, нужно больше 60%. Голос народа: 40, нужно "
            "больше 50%.",
            f"Денег хватит на голосований парламента: {funds // 25}.",
        ],
        "bills": [
            f"Принято актов: {len(data['bills'])}. Закон бесплатен, поправка "
            "25, указ действует сразу.",
            "Принятая поправка даёт авторитет +2.",
        ],
        "laws": [
            f"Подписано: {signed} из {len(theme['laws'])}. Присоединение "
            "бесплатно и даёт авторитет +3, выход — авторитет −8.",
        ],
        "reforms": reforms,
        "referendum": [
            "Вотум доверия: победа — стабильность +8 и авторитет +3. "
            "Поражение — стабильность −12 и пятая часть казны.",
            f"Сейчас за власть проголосует примерно "
            f"{war_reforms.share(state, 10.5, 'confidence')}%.",
            f"Свой вопрос стоит {war_reforms.QUESTION_COST}: принят — "
            "стабильность +5, отклонён — −3.",
        ],
        "diplomacy": [
            f"Сторон: {len(others)}, с договорами: {len(partners)}.",
            f"Предложение договора примут с шансом {chance(persuade, 9)}%. "
            "Под санкциями не соглашаются.",
            f"С кем идёт война, договор не подпишут. Мир примут с шансом "
            f"{chance(persuade, 14)}%.",
            "Торговый договор: доход +8 за ход. Пакт о ненападении: защита "
            "от набегов. Военный союз: защита и помощь в обороне.",
            "Санкции: у тебя −3 дохода за ход, у цели −15% дохода.",
            f"{theme['council']}: осуждение отнимает у цели 10 авторитета, "
            "санкции режут её доход на 3 хода, перемирие штрафует нападения.",
        ],
        "army": [
            f"Сила армии: {round(war_world.power(state, theme))}. Войск: "
            f"{troops}, содержание {troops * 2} за ход.",
            f"Твоих регионов: {regions}, каждый даёт +10 дохода за ход.",
            f"За один приказ можно заказать до {war_world.MAX_BUILD} единиц "
            "каждого вида. Приказы исполняются на следующем ходу.",
        ],
        "orgs": [
            f"Ты состоишь: {joined} из {len(catalogue)}. Своих организаций: "
            f"{own} из {war_orgs.MAX_OWN}.",
            f"Заявку на вступление одобрят с шансом "
            f"{chance(persuade, war_orgs.ENTRY_ROLL)}% (где приём по "
            "голосованию).",
            f"Основать свою: {war_orgs.CREATE_COST}. Усиление: 40 за каждый "
            f"текущий уровень, максимум {war_orgs.MAX_LEVEL}.",
        ],
        "log": [
            f"Каждый ход приносит доход ({income:+d}), достраивает войска, "
            "решает бои, голосования и реформы.",
            "Ход державы идёт вместе с твоими ходами в чате, или нажми "
            "кнопку «Следующий ход державы».",
        ],
    }
