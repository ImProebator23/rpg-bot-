"""Как было на самом деле: войска, договоры, войны и союзы на дату сюжета.

Только данные и расчёты, без базы и сети.
"""

import re

ANY = (9999, 12, 31)

NAMES = {
    "ru": "Россия / СССР", "us": "США", "uk": "Великобритания",
    "de": "Германия", "fr": "Франция", "it": "Италия", "jp": "Япония",
    "cn": "Китай", "tr": "Турция", "ua": "Украина", "pl": "Польша",
    "es": "Испания", "in": "Индия",
}

TITLES = {
    "alliance": "военный союз", "nonaggression": "пакт о ненападении",
    "trade": "торговый договор",
}

_MONTHS = ("январ", "феврал", "март", "апрел", "ма[йя]", "июн", "июл",
           "август", "сентябр", "октябр", "ноябр", "декабр")


def day_of(text, year):
    """(год, месяц, число) из даты сюжета; без месяца — середина июля."""

    low = str(text or "").lower()

    for number, stem in enumerate(_MONTHS, 1):
        found = re.search(rf"(?:\b(\d{{1,2}})\s+)?\b{stem}[а-я]*", low)

        if found:
            return year, number, int(found.group(1) or 15)

    return year, 7, 15


def _t(first, second, kind, start, end, name):
    return (f"t:{first}:{second}:{kind}:{start[0]}", first, second, kind,
            start, end, name)


# Договоры между сторонами игры.
TREATIES = (
    _t("de", "it", "alliance", (1882, 5, 20), (1915, 5, 23), "Тройственный союз"),
    _t("ru", "fr", "alliance", (1894, 1, 4), (1917, 11, 7), "франко-русский союз"),
    _t("uk", "jp", "alliance", (1902, 1, 30), (1923, 8, 17), "англо-японский союз"),
    _t("uk", "fr", "nonaggression", (1904, 4, 8), (1939, 9, 3), "Сердечное согласие"),
    _t("ru", "uk", "nonaggression", (1907, 8, 31), (1917, 11, 7), "англо-русское соглашение"),
    _t("de", "tr", "alliance", (1914, 8, 2), (1918, 10, 30), "германо-турецкий союз"),
    _t("fr", "pl", "alliance", (1921, 2, 19), (1940, 6, 22), "франко-польский союз"),
    _t("ru", "de", "trade", (1922, 4, 16), (1933, 1, 30), "Рапалльский договор"),
    _t("ru", "de", "nonaggression", (1926, 4, 24), (1934, 1, 26), "Берлинский договор"),
    _t("ru", "pl", "nonaggression", (1932, 7, 25), (1939, 9, 17), "советско-польский пакт"),
    _t("ru", "fr", "nonaggression", (1932, 11, 29), (1935, 5, 2), "советско-французский пакт"),
    _t("ru", "it", "nonaggression", (1933, 9, 2), (1941, 6, 22), "советско-итальянский пакт"),
    _t("de", "pl", "nonaggression", (1934, 1, 26), (1939, 4, 28), "декларация Германии и Польши"),
    _t("ru", "fr", "alliance", (1935, 5, 2), (1939, 8, 23), "пакт о взаимопомощи"),
    _t("de", "es", "nonaggression", (1939, 3, 31), (1945, 5, 8), "договор о дружбе"),
    _t("de", "it", "alliance", (1939, 5, 22), (1943, 9, 8), "Стальной пакт"),
    _t("de", "ru", "nonaggression", (1939, 8, 23), (1941, 6, 22), "пакт Молотова — Риббентропа"),
    _t("de", "ru", "trade", (1939, 8, 19), (1941, 6, 22), "торговое соглашение Германии и СССР"),
    _t("uk", "pl", "alliance", (1939, 8, 25), (1945, 7, 5), "англо-польский союз"),
    _t("uk", "tr", "alliance", (1939, 10, 19), (1945, 5, 8), "договор о взаимопомощи"),
    _t("de", "jp", "alliance", (1940, 9, 27), (1945, 5, 8), "Тройственный пакт"),
    _t("it", "jp", "alliance", (1940, 9, 27), (1943, 9, 8), "Тройственный пакт"),
    _t("ru", "jp", "nonaggression", (1941, 4, 13), (1945, 8, 9), "пакт о нейтралитете"),
    _t("de", "tr", "nonaggression", (1941, 6, 18), (1944, 8, 2), "договор о дружбе"),
    _t("ru", "uk", "alliance", (1941, 7, 12), (1945, 9, 2), "англо-советское соглашение"),
    _t("ru", "us", "alliance", (1942, 1, 1), (1945, 9, 2), "Декларация Объединённых Наций"),
    _t("us", "uk", "alliance", (1942, 1, 1), ANY, "союз США и Великобритании"),
    _t("us", "cn", "alliance", (1942, 1, 1), (1949, 10, 1), "союз США и Китая"),
    _t("ru", "pl", "alliance", (1945, 4, 21), (1991, 7, 1), "договор о дружбе и взаимопомощи"),
    _t("ru", "cn", "alliance", (1950, 2, 14), (1979, 4, 3), "советско-китайский союз"),
    _t("us", "jp", "alliance", (1951, 9, 8), ANY, "договор безопасности"),
    _t("ru", "in", "nonaggression", (1971, 8, 9), ANY, "договор о мире и дружбе"),
    _t("us", "cn", "trade", (1979, 7, 7), ANY, "торговое соглашение"),
    _t("ru", "tr", "trade", (1997, 12, 15), ANY, "торговое партнёрство"),
    _t("ru", "ua", "nonaggression", (1997, 5, 31), (2014, 3, 1), "договор о дружбе"),
    _t("ru", "cn", "nonaggression", (2001, 7, 16), ANY, "договор о добрососедстве"),
    _t("ru", "cn", "trade", (2001, 7, 16), ANY, "торговое партнёрство"),
    _t("ru", "in", "trade", (2000, 10, 3), ANY, "стратегическое партнёрство"),
)


def _w(first, second, start, end, name):
    return (f"w:{first}:{second}:{start[0]}", first, second, start, end, name)


def _many(left, right, start, end, name):
    return tuple(
        _w(first, second, start, end, name)
        for first in left.split() for second in right.split()
    )


WARS = (
    *_many("de", "ru", (1914, 8, 1), (1918, 3, 3), "Первая мировая война"),
    *_many("de", "fr", (1914, 8, 3), (1918, 11, 11), "Первая мировая война"),
    *_many("de", "uk", (1914, 8, 4), (1918, 11, 11), "Первая мировая война"),
    *_many("de", "jp", (1914, 8, 23), (1918, 11, 11), "Первая мировая война"),
    *_many("de", "it", (1916, 8, 28), (1918, 11, 11), "Первая мировая война"),
    *_many("de", "us", (1917, 4, 6), (1918, 11, 11), "Первая мировая война"),
    *_many("tr", "ru", (1914, 11, 2), (1918, 3, 3), "Первая мировая война"),
    *_many("tr", "uk fr", (1914, 11, 5), (1918, 10, 30), "Первая мировая война"),
    *_many("jp", "cn", (1937, 7, 7), (1945, 9, 2), "японо-китайская война"),
    *_many("de", "pl", (1939, 9, 1), (1945, 5, 8), "Вторая мировая война"),
    *_many("ru", "pl", (1939, 9, 17), (1941, 7, 30), "Польский поход"),
    *_many("de", "uk", (1939, 9, 3), (1945, 5, 8), "Вторая мировая война"),
    *_many("de", "fr", (1939, 9, 3), (1940, 6, 22), "Вторая мировая война"),
    *_many("it", "uk", (1940, 6, 10), (1943, 9, 8), "Вторая мировая война"),
    *_many("it", "fr", (1940, 6, 10), (1940, 6, 24), "Вторая мировая война"),
    *_many("de it", "ru", (1941, 6, 22), (1945, 5, 8), "Великая Отечественная война"),
    *_many("jp", "us uk", (1941, 12, 7), (1945, 9, 2), "война на Тихом океане"),
    *_many("de it", "us", (1941, 12, 11), (1945, 5, 8), "Вторая мировая война"),
    *_many("ru", "jp", (1945, 8, 9), (1945, 9, 2), "советско-японская война"),
    *_many("us uk fr tr", "cn", (1950, 10, 19), (1953, 7, 27), "Корейская война"),
    *_many("ru", "ua", (2022, 2, 24), ANY, "война России и Украины"),
)

SANCTIONS = tuple(
    (f"s:{source}:ru:2022", source, "ru", (2022, 2, 24), ANY)
    for source in "us uk de fr it pl es jp".split()
)

# Точные даты там, где года мало: появление организации и вступление в неё.
ORG_SINCE = {
    "league": (1920, 1, 10), "axis": (1940, 9, 27), "allies": (1941, 7, 12),
    "un": (1945, 10, 24), "nato": (1949, 4, 4), "warsaw": (1955, 5, 14),
    "anticomintern": (1936, 11, 25),
}
JOINED = {
    ("allies", "us"): (1942, 1, 1), ("allies", "cn"): (1942, 1, 1),
    ("allies", "fr"): (1942, 9, 24), ("allies", "in"): (1942, 1, 1),
    ("allies", "pl"): (1942, 1, 1),
}

# Тысяч человек в вооружённых силах (для 1914 года — армия с резервом).
_WW = {
    "us": (None, None, 1620, 3970, 9020, 11410, 11430),
    "de": (4522, 5762, 7309, 8410, 9480, 9420, 7830),
    "uk": (480, 2273, 3383, 4091, 4761, 4967, 5090),
    "ru": (None, 5000, 7100, 11340, 11858, 12225, 12100),
    "it": (1740, 2340, 3227, 3810, 3815, None, None),
    "jp": (None, 1630, 2420, 2840, 3700, 5380, 7730),
    "fr": (5000, 7000, None, None, None, None, None),
}
_1914 = {"ru": 5971, "fr": 4017, "uk": 975, "it": 1251, "us": 200,
         "jp": 800, "de": 4500, "tr": 210}

# (тысяч человек, танки, самолёты, корабли), оценки на 2026 год.
_2026 = {
    "us": (1328, 4650, 13201, 472), "cn": (2035, 5870, 3304, 841),
    "ru": (1320, 5630, 4237, 747), "in": (1455, 4614, 2296, 294),
    "fr": (200, 222, 972, 166), "uk": (185, 213, 664, 72),
    "de": (184, 320, 617, 65), "jp": (247, 1004, 1459, 158),
    "it": (166, 200, 800, 184), "tr": (425, 2231, 1069, 186),
    "ua": (850, 1850, 235, 38), "pl": (250, 798, 457, 63),
    "es": (122, 298, 440, 175),
}


def forces(code, year):
    """(тысяч человек, танки, самолёты, корабли) или None, если данных нет."""

    if year >= 2024:
        return _2026.get(code)

    if 1939 <= year <= 1945:
        value = _WW.get(code, (None,) * 7)[year - 1939]
    elif year == 1914:
        value = _1914.get(code)
    else:
        value = None

    return (value, None, None, None) if value else None


# Кому принадлежали земли игры там, где это однозначно.
_LANDS_1914 = {"ru": "r2 r3 r6", "de": "r1", "tr": "r5 r4", "uk": "r8"}
_LANDS_1941 = {"de": "r3 r4", "ru": "r1 r2 r6", "uk": "r5 r8", "jp": "r7"}


def lands(year, sides):
    """{регион: сторона} для 1914 и 1940–1941 годов, иначе None."""

    table = (
        _LANDS_1914 if year == 1914
        else _LANDS_1941 if 1940 <= year <= 1941 else None
    )

    if not table:
        return None

    return {
        region: code for code, regions in table.items() if code in sides
        for region in regions.split()
    }


def army_size(code, year):
    """Стартовое число основных и подвижных соединений по настоящей силе."""

    found = forces(code, year)

    if not found:
        return None

    # Масштаб такой, чтобы казна могла содержать армию.
    main = found[0] / (300 if year >= 2024 else 1500)
    main = max(2, min(7, round(main)))

    return main, max(1, main // 3)


def unit_names(year):
    """Названия войск для лет до 1946 года."""

    if year < 1917:
        return {"cavalry": "Кавалерийский корпус"}

    if year < 1930:
        return {"cavalry": "Бронесилы и конница"}

    return {"infantry": "Армейский корпус", "cavalry": "Танковый корпус",
            "artillery": "Авиационный корпус"}


def treaties_on(day):
    return [r for r in TREATIES if r[4] <= day < r[5]]


def wars_on(day):
    return [r for r in WARS if r[3] <= day < r[4]]


def sanctions_on(day):
    return [r for r in SANCTIONS if r[3] <= day < r[4]]


def _date(day):
    return f"{day[2]:02d}.{day[1]:02d}.{day[0]}"


def _number(value):
    return f"{value:,}".replace(",", " ")


def reference(me, sides, day, orgs):
    """Справка «как было на самом деле» по разделам окна «Государство»."""

    year = day[0]
    army = []

    for code in [me, *(c for c in sides if c != me)]:
        found = forces(code, year)

        if not found:
            continue

        people, tanks, planes, ships = found
        text = f"{NAMES.get(code, code)}: {_number(people * 1000)} человек"

        if tanks is not None:
            text += (f", танков {_number(tanks)}, самолётов {_number(planes)},"
                     f" кораблей {_number(ships)}")

        army.append(text + (" (ты)." if code == me else "."))

    if army:
        army.insert(0, "Оценки на 2026 год." if year >= 2024
                    else "Армии с резервом на август 1914 года." if year == 1914
                    else f"Численность вооружённых сил за {year} год.")
    else:
        army = [f"Точных данных о численности за {year} год в игре нет."]

    diplomacy = [
        f"Война: {NAMES.get(b if a == me else a)} — {name}, с {_date(start)}."
        for _, a, b, start, _, name in wars_on(day) if me in (a, b)
    ] + [
        f"{NAMES.get(b if a == me else a)}: {TITLES[kind]} — {name}, "
        f"с {_date(start)}."
        for _, a, b, kind, start, _, name in treaties_on(day) if me in (a, b)
    ] + [
        f"Санкции против тебя: {NAMES.get(a)}, с {_date(start)}."
        for _, a, b, start, _ in sanctions_on(day) if b == me
    ]

    unions = [
        f"{org['name']}: {', '.join(NAMES.get(c, c) for c in org['members'])}."
        for org in orgs.values()
        if me in org["members"] and org["members"] != ["*"]
    ]

    return {
        "army": army,
        "diplomacy": diplomacy or ["Договоров и войн на эту дату в игре нет."],
        "orgs": unions or ["Ни в одном из союзов этой даты ты не состоял."],
    }
