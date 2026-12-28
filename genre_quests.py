"""Особое дело жанра: свой отряд и своё хозяйство у каждого жанра.

Только расчёты. Состояние лежит в state["quests"] стороны игрока.
Деньги — казна державы, поэтому всё связано с остальной игрой.
"""

MAX_PEOPLE = 4
HIRE = 40
MAX_LEVEL = 5
# Что дают четыре постройки любого жанра и сколько за уровень.
OUTPUT = (("funds", 6), ("manpower", 10), ("equipment", 5), ("pp", 4))


def _genre(team, roles, jobs, base, buildings):
    return {
        "team": team, "roles": tuple(roles.split(", ")),
        # (название, сложность, добыча, опыт)
        "jobs": tuple((title, level, pay, xp) for title, (level, pay, xp) in zip(
            jobs.split("; "), ((1, 35, 45), (2, 70, 100), (3, 120, 200)))),
        "base": base,
        # (код, название, что даёт, сколько)
        "items": tuple((what, title, what, amount) for title, (what, amount) in zip(
            buildings.split("; "), OUTPUT)),
    }


GENRES = {
    "kingdoms": _genre(
        "👑 Королевская свита",
        "Рыцарь, Герольд, Лазутчик, Казначей, Инженер",
        "Объехать дальние уезды; Усмирить мятежных баронов; Добыть корону предков",
        "🏰 Домен",
        "Ярмарка; Слободы; Кузницы; Королевский совет",
    ),
    "fantasy": _genre(
        "🗡 Отряд героев",
        "Рыцарь, Следопыт, Чародейка, Жрец, Плут",
        "Зачистить руины; Охота на чудовище; Поход за артефактом",
        "🏯 Твердыня",
        "Торговый двор; Казармы; Рунная кузня; Башня магов",
    ),
    "mythology": _genre(
        "⚡ Избранники богов",
        "Полубог, Оракул, Укротитель, Жрица, Мореход",
        "Очистить святилище; Одолеть гидру; Спуститься в царство теней",
        "🏛 Святилище",
        "Сокровищница даров; Священная роща; Горн титанов; Алтарь оракула",
    ),
    "wuxia": _genre(
        "🥋 Ученики школы",
        "Мечник, Лекарь, Странник, Мастер кулака, Стратег",
        "Защитить деревню; Выиграть турнир школ; Вернуть утраченный свиток",
        "⛩ Школа боевых искусств",
        "Чайный дом; Двор учеников; Оружейная; Зал старейшин",
    ),
    "isekai": _genre(
        "✨ Партия призванных",
        "Мечник, Маг, Хилер, Лучница, Торговец",
        "Задание гильдии; Пройти подземелье; Победить генерала тьмы",
        "🏡 Своя деревня",
        "Лавка из другого мира; Дома переселенцев; Мастерская; Гильдия",
    ),
    "ancient": _genre(
        "🦅 Доверенные люди",
        "Центурион, Посол, Купец, Жрец, Лазутчик",
        "Проводить караван; Договориться с варварами; Покорить дальнюю провинцию",
        "🏺 Полис",
        "Агора; Кварталы; Мастерские; Сенат",
    ),
    "space": _genre(
        "🚀 Экипаж",
        "Пилот, Бортинженер, Ксенолог, Десантник, Навигатор",
        "Разведать астероиды; Спасти дрейфующий корабль; Пройти за кромку карты",
        "🪐 Колонии",
        "Шахтёрский мир; Мир-сад; Орбитальная кузница; Научная станция",
    ),
    "cyber": _genre(
        "💾 Команда взлома",
        "Нетраннер, Соло, Техник, Фиксер, Медтех",
        "Взломать склад данных; Выкрасть прототип; Обрушить сеть корпорации",
        "🌃 Свой район",
        "Чёрный рынок; Капсульные дома; Цех имплантов; Пиратский узел связи",
    ),
    "superheroes": _genre(
        "🦸 Команда героев",
        "Силач, Телепат, Изобретатель, Летун, Тень",
        "Остановить ограбление; Спасти город; Отразить вторжение",
        "🏢 Штаб",
        "Фонд поддержки; Тренировочный зал; Лаборатория гаджетов; Пресс-служба",
    ),
    "steampunk": _genre(
        "⚙️ Экспедиция",
        "Аэронавт, Механик, Алхимик, Дуэлянт, Репортёр",
        "Перегнать дирижабль; Добыть чертежи; Долететь до полюса",
        "🏭 Мануфактуры",
        "Торговый пассаж; Рабочие кварталы; Паровой цех; Клуб изобретателей",
    ),
    "survival": _genre(
        "🎒 Вылазки",
        "Охотник, Медик, Разведчик, Механик, Следопыт",
        "Обыскать склад; Найти чистую воду; Пройти мёртвый город",
        "🏚 Убежище",
        "Меновая лавка; Жилой блок; Верстаки; Радиорубка",
    ),
    "zombie": _genre(
        "🧟 Отряд зачистки",
        "Снайпер, Врач, Водитель, Сапёр, Разведчик",
        "Добыть лекарства; Вывезти выживших; Найти следы вакцины",
        "🚧 Лагерь выживших",
        "Пункт обмена; Бараки; Гараж; Лаборатория вакцины",
    ),
    "horror": _genre(
        "🕯 Исследователи",
        "Медиум, Священник, Скептик, Архивариус, Фотограф",
        "Осмотреть пустой дом; Провести обряд; Закрыть разлом",
        "🏚 Старая усадьба",
        "Антикварная лавка; Гостевые комнаты; Мастерская оберегов; Тайная библиотека",
    ),
    "detective": _genre(
        "🔎 Сыскное бюро",
        "Следователь, Эксперт, Информатор, Оперативник, Архивист",
        "Найти пропажу; Раскрыть убийство; Разоблачить покровителя банды",
        "🗂 Бюро",
        "Приёмная клиентов; Курсы стажёров; Криминалистическая лаборатория; Связи в прокуратуре",
    ),
    "spy": _genre(
        "🕵️ Агентура",
        "Связной, Взломщик, Вербовщик, Наблюдатель, Боевик",
        "Добыть сведения; Внедриться к сопернику; Операция века",
        "📡 Резидентура",
        "Фирма прикрытия; Разведшкола; Техотдел; Центр перехвата",
    ),
    "crime": _genre(
        "🕶 Бригада",
        "Решала, Водитель, Медвежатник, Кассир, Вышибала",
        "Взыскать долг; Взять инкассаторов; Ограбить казино",
        "🎰 Подпольная империя",
        "Игорный дом; Свои кварталы; Подпольный цех; Купленные чиновники",
    ),
    "business": _genre(
        "💼 Команда компании",
        "Продажник, Разработчик, Юрист, Маркетолог, Финансист",
        "Закрыть крупного клиента; Запустить продукт; Выйти на биржу",
        "🏙 Компания",
        "Отдел продаж; Отдел кадров; Производство; Отдел рекламы",
    ),
    "romance": _genre(
        "💞 Близкий круг",
        "Лучшая подруга, Старый друг, Сваха, Стилист, Репортёр",
        "Устроить вечер; Погасить сплетни; Организовать свадьбу сезона",
        "🌹 Светский салон",
        "Модная лавка; Гостиная; Ателье; Литературные вечера",
    ),
    "adventure": _genre(
        "🧭 Экспедиция",
        "Проводник, Археолог, Лётчик, Переводчик, Носильщик",
        "Пройти джунгли; Открыть гробницу; Найти затерянный город",
        "⛺ Базовый лагерь",
        "Фактория; Палаточный городок; Мастерская; Географическое общество",
    ),
    "western": _genre(
        "🤠 Ватага",
        "Стрелок, Ковбой, Шериф, Доктор, Следопыт",
        "Перегнать стадо; Поймать бандита; Отстоять город",
        "🐎 Ранчо",
        "Салун; Бараки ковбоев; Кузница; Телеграф",
    ),
    "pirates": _genre(
        "🏴\u200d☠️ Абордажная команда",
        "Боцман, Канонир, Штурман, Корабельный врач, Лазутчик",
        "Перехватить торговца; Взять форт; Найти клад капитана",
        "⚓ Пиратская гавань",
        "Портовая таверна; Вербовочный двор; Верфь; Совет капитанов",
    ),
}
GIVES = {"funds": "казна", "manpower": "люди", "equipment": "снаряжение",
         "pp": "политическая власть"}
ACTIONS = ("quest_hire", "quest_go", "quest_heal", "quest_build")
HEAL = 25


class QuestError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def fail(code, message):
    raise QuestError(code, message)


def _ensure(state):
    return state.setdefault("quests", {"people": [], "levels": {}, "next": 1})


def build_cost(level):
    return 50 + 40 * level


def chance(person, need):
    """Шанс успеха в процентах."""

    return max(10, min(95, 55 + 15 * (person["level"] - need) - (20 if person["hurt"] else 0)))


def act(state, genre, action, kind, die):
    """kind: номер роли, код постройки или «человек:задание»."""

    spec = GENRES.get(genre)

    if not spec:
        fail("UNKNOWN_ACTION", "В этом жанре такого дела нет.")

    data = _ensure(state)

    if action == "quest_build":
        item = next((i for i in spec["items"] if i[0] == kind), None)

        if not item:
            fail("UNKNOWN_ACTION", "Такой постройки нет.")

        level = data["levels"].get(kind, 0)

        if level >= MAX_LEVEL:
            fail("MAX_LEVEL", "Это уже высший уровень.")
        if state["funds"] < build_cost(level):
            fail("NO_FUNDS", f"Не хватает средств: нужно {build_cost(level)}.")

        state["funds"] -= build_cost(level)
        data["levels"][kind] = level + 1

        return f"🏗 {item[1]}: уровень {level + 1}."

    if action == "quest_hire":
        if len(data["people"]) >= MAX_PEOPLE:
            fail("NO_PLACE", f"В отряде не больше {MAX_PEOPLE}.")
        if not kind.isdigit() or int(kind) >= len(spec["roles"]):
            fail("UNKNOWN_ROLE", "Такой роли нет.")
        if state["funds"] < HIRE:
            fail("NO_FUNDS", f"Не хватает средств: нужно {HIRE}.")

        state["funds"] -= HIRE
        role = spec["roles"][int(kind)]
        data["people"].append({
            "id": data["next"], "role": role, "level": 1, "xp": 0,
            "hurt": False, "job": None,
        })
        data["next"] += 1

        return f"🤝 Принят в команду: {role}."

    number, _, job = kind.partition(":")
    person = next((p for p in data["people"] if str(p["id"]) == number), None)

    if not person:
        fail("NO_PERSON", "Такого в отряде нет.")
    if person["job"] is not None:
        fail("BUSY", "Он уже на задании.")

    if action == "quest_heal":
        if not person["hurt"]:
            fail("HEALTHY", "Отдых не нужен.")
        if state["funds"] < HEAL:
            fail("NO_FUNDS", f"Не хватает средств: нужно {HEAL}.")

        state["funds"] -= HEAL
        person["hurt"] = False

        return f"❤️ {person['role']}: силы восстановлены."

    if action != "quest_go" or not job.isdigit() or int(job) >= len(spec["jobs"]):
        fail("UNKNOWN_JOB", "Такого задания нет.")

    person["job"] = int(job)

    return f"🧭 {person['role']}: взято задание «{spec['jobs'][int(job)][0]}»."


def turn(state, genre, die):
    """Ход: задания возвращаются, постройки приносят своё."""

    data, spec = state.get("quests"), GENRES.get(genre)

    if not data or not spec:
        return []

    events = []

    for code, _, what, amount in spec["items"]:
        gain = amount * data["levels"].get(code, 0)

        if not gain:
            continue

        if what == "funds":
            state["funds"] += gain
        elif "grand" in state:
            state["grand"][what] += gain

    # Изредка на хозяйство нападают: теряется один уровень.
    built = [c for c, _, _, _ in spec["items"] if data["levels"].get(c)]

    if built and die("quest:raid") == 1:
        code = built[die("quest:which") % len(built)]
        data["levels"][code] -= 1
        title = next(i[1] for i in spec["items"] if i[0] == code)
        events.append(f"🔥 Нападение: {title}, потерян уровень.")

    for person in list(data["people"]):
        if person["job"] is None:
            continue

        title, need, pay, xp = spec["jobs"][person["job"]]
        person["job"] = None

        if die(f"quest:{person['id']}") * 5 <= chance(person, need):
            state["funds"] += pay
            person["xp"] += xp

            while person["level"] < MAX_LEVEL and person["xp"] >= 100 * person["level"]:
                person["xp"] -= 100 * person["level"]
                person["level"] += 1

            events.append(f"🏆 {person['role']}: «{title}» — успех, добыча {pay}.")
        elif person["hurt"]:
            data["people"].remove(person)
            events.append(f"🕯 Команду после провала «{title}» покидает {person['role']}.")
        else:
            person["hurt"] = True
            events.append(f"🩸 {person['role']}: «{title}» — провал, нужен отдых.")

    return events


def view(state, genre):
    """Экран жанрового дела или None, если у жанра его нет."""

    spec = GENRES.get(genre)

    if not spec:
        return None

    data = state.get("quests") or {"people": [], "levels": {}}

    return {
        "base": {
            "title": spec["base"], "max": MAX_LEVEL,
            "items": [{
                "code": code, "title": title, "level": data["levels"].get(code, 0),
                "gives": f"{GIVES[what]} +{amount} за ход за уровень",
                "cost": build_cost(data["levels"].get(code, 0)),
            } for code, title, what, amount in spec["items"]],
        },
        "team": {
            "title": spec["team"], "max": MAX_PEOPLE, "hire": HIRE,
            "heal": HEAL, "roles": list(spec["roles"]),
            "people": [{
                "id": p["id"], "role": p["role"], "level": p["level"], "xp": p["xp"],
                "need": 100 * p["level"], "hurt": p["hurt"],
                "job": None if p["job"] is None else spec["jobs"][p["job"]][0],
                "jobs": [{"title": t, "pay": pay, "chance": chance(p, need)}
                         for t, need, pay, _ in spec["jobs"]],
            } for p in data["people"]],
        },
    }
