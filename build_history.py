"""Собирает web/history/*.json — карты мира по эпохам.

Границы: проект historical-basemaps (A. Ourednik), лицензия GPL-3.0,
https://github.com/aourednik/historical-basemaps — границы приблизительные.

    python build_history.py <папка с world_*.geojson>
"""

import json
import os
import sys
import zlib

from history_names import NAMES

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "web", "history")

SNAPSHOTS = (
    ("bc500", -500), ("bc1", -1), ("400", 400), ("800", 800), ("1000", 1000),
    ("1200", 1200), ("1279", 1279), ("1400", 1400), ("1492", 1492),
    ("1530", 1530), ("1600", 1600), ("1715", 1715), ("1815", 1815),
    ("1880", 1880), ("1900", 1900), ("1914", 1914), ("1920", 1920),
    ("1930", 1930), ("1938", 1938), ("1945", 1945), ("1960", 1960),
    ("1994", 1994), ("2000", 2000), ("2010", 2010),
)

# Названия стран игры → коды на карте, чтобы работали отношения.
CODES = {
    "Россия": "RUS", "Российская империя": "RUS", "СССР": "RUS",
    "Русское царство": "RUS", "Великое княжество Московское": "RUS",
    "Киевская Русь": "RUS", "США": "USA", "Великобритания": "GBR",
    "Англия": "GBR", "Англия и Ирландия": "GBR", "Германия": "DEU",
    "Германская империя": "DEU", "Пруссия": "DEU", "ФРГ": "DEU",
    "Франция": "FRA", "Королевство Франция": "FRA", "Китай": "CHN",
    "Империя Цин": "CHN", "Империя Мин": "CHN", "Японская империя": "JPN",
    "Япония": "JPN", "Турция": "TUR", "Османская империя": "TUR",
    "Италия": "ITA", "Королевство Италия": "ITA", "Украина": "UKR",
    "Польша": "POL", "Речь Посполитая": "POL", "Испания": "ESP",
    "Кастилия": "ESP", "Индия": "IND", "Британская Индия": "IND",
    "Иран": "IRN", "Персия": "IRN", "Израиль": "ISR", "Бразилия": "BRA",
    "Казахстан": "KAZ", "Белоруссия": "BLR", "КНДР": "PRK",
    "Южная Корея": "KOR", "Саудовская Аравия": "SAU", "Египет": "EGY",
    "Канада": "CAN", "Австралия": "AUS",
}

# Исторические города: (название, долгота, широта, с года, по год, столица чего).
CITIES = (
    ("Москва", 37.6, 55.8, 1147, 9999, "RUS"),
    ("Санкт-Петербург", 30.3, 59.9, 1703, 1913, ""),
    ("Петроград", 30.3, 59.9, 1914, 1923, ""),
    ("Ленинград", 30.3, 59.9, 1924, 1990, ""),
    ("Санкт-Петербург", 30.3, 59.9, 1991, 9999, ""),
    ("Царицын", 44.5, 48.7, 1589, 1924, ""),
    ("Сталинград", 44.5, 48.7, 1925, 1960, ""),
    ("Волгоград", 44.5, 48.7, 1961, 9999, ""),
    ("Киев", 30.5, 50.45, 800, 9999, "UKR"),
    ("Новгород", 31.3, 58.5, 860, 1700, ""),
    ("Казань", 49.1, 55.8, 1000, 9999, ""),
    ("Византий", 29.0, 41.0, -600, 329, ""),
    ("Константинополь", 29.0, 41.0, 330, 1929, "TUR"),
    ("Стамбул", 29.0, 41.0, 1930, 9999, ""),
    ("Анкара", 32.9, 39.9, 1923, 9999, "TUR"),
    ("Рим", 12.5, 41.9, -753, 9999, "ITA"),
    ("Афины", 23.7, 38.0, -800, 9999, ""),
    ("Карфаген", 10.3, 36.85, -800, 698, ""),
    ("Александрия", 29.9, 31.2, -331, 9999, ""),
    ("Иерусалим", 35.2, 31.8, -1000, 9999, ""),
    ("Вавилон", 44.4, 32.5, -2000, -100, ""),
    ("Персеполь", 52.9, 29.9, -520, -330, ""),
    ("Багдад", 44.4, 33.3, 762, 9999, ""),
    ("Дамаск", 36.3, 33.5, -1000, 9999, ""),
    ("Мекка", 39.8, 21.4, 500, 9999, ""),
    ("Каир", 31.2, 30.0, 969, 9999, "EGY"),
    ("Париж", 2.35, 48.85, 500, 9999, "FRA"),
    ("Лондон", -0.1, 51.5, 50, 9999, "GBR"),
    ("Берлин", 13.4, 52.5, 1250, 9999, "DEU"),
    ("Вена", 16.4, 48.2, 1000, 9999, ""),
    ("Мадрид", -3.7, 40.4, 1560, 9999, "ESP"),
    ("Лиссабон", -9.1, 38.7, 700, 9999, ""),
    ("Амстердам", 4.9, 52.4, 1300, 9999, ""),
    ("Стокгольм", 18.1, 59.3, 1252, 9999, ""),
    ("Варшава", 21.0, 52.2, 1400, 9999, "POL"),
    ("Краков", 19.9, 50.1, 900, 9999, ""),
    ("Прага", 14.4, 50.1, 900, 9999, ""),
    ("Кёнигсберг", 20.5, 54.7, 1255, 1945, ""),
    ("Калининград", 20.5, 54.7, 1946, 9999, ""),
    ("Венеция", 12.3, 45.4, 700, 9999, ""),
    ("Пекин", 116.4, 39.9, 1000, 9999, "CHN"),
    ("Чанъань", 108.9, 34.3, -200, 1368, ""),
    ("Нанкин", 118.8, 32.1, 229, 9999, ""),
    ("Киото", 135.8, 35.0, 794, 1867, "JPN"),
    ("Эдо", 139.7, 35.7, 1457, 1867, ""),
    ("Токио", 139.7, 35.7, 1868, 9999, "JPN"),
    ("Сеул", 127.0, 37.55, 1394, 9999, "KOR"),
    ("Дели", 77.2, 28.6, 700, 9999, "IND"),
    ("Калькутта", 88.4, 22.6, 1690, 9999, ""),
    ("Тегеран", 51.4, 35.7, 1786, 9999, "IRN"),
    ("Самарканд", 66.9, 39.65, -500, 9999, ""),
    ("Каракорум", 102.8, 47.2, 1220, 1388, ""),
    ("Новый Амстердам", -74.0, 40.7, 1626, 1663, ""),
    ("Нью-Йорк", -74.0, 40.7, 1664, 9999, ""),
    ("Вашингтон", -77.0, 38.9, 1800, 9999, "USA"),
    ("Мехико", -99.1, 19.4, 1521, 9999, ""),
    ("Теночтитлан", -99.1, 19.4, 1325, 1520, ""),
    ("Куско", -72.0, -13.5, 1200, 9999, ""),
    ("Рио-де-Жанейро", -43.2, -22.9, 1565, 9999, "BRA"),
    ("Буэнос-Айрес", -58.4, -34.6, 1580, 9999, ""),
)

PALETTE = ("#c98a5e", "#7aa36b", "#6f86b8", "#b7a44e", "#9b72a8", "#5f9e9e",
           "#c06c78", "#8f9b57", "#7d8fc4", "#b98ab0", "#a98b6b", "#5d8f7b")

# Июнь 1941 года поверх карты 1938-го.
GERMANY_HOLDS = ("France", "Netherlands", "Belgium", "Luxembourg", "Denmark",
                 "Norway", "Greece", "Yugoslavia", "Czechoslovakia")
USSR_TOOK = ("Estonia", "Latvia", "Lithuania")


def simplify(points, tolerance):
    if len(points) < 3:
        return points

    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]

    while stack:
        first, last = stack.pop()
        ax, ay = points[first]
        bx, by = points[last]
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        best, index = 0.0, 0

        for i in range(first + 1, last):
            px, py = points[i]
            t = 0 if not length else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / length))
            gap = (px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2

            if gap > best:
                best, index = gap, i

        if best > tolerance * tolerance:
            keep[index] = True
            stack += [(first, index), (index, last)]

    return [p for p, k in zip(points, keep) if k]


def area(ring):
    return sum(ax * by - bx * ay for (ax, ay), (bx, by)
               in zip(ring, ring[1:] + ring[:1])) / 2


def clip(ring, edge, west):
    """Часть контура по одну сторону меридиана."""

    inside = (lambda p: p[0] <= edge) if west else (lambda p: p[0] >= edge)
    out = []

    for i, point in enumerate(ring):
        before = ring[i - 1]

        if inside(point) != inside(before):
            share = (edge - before[0]) / (point[0] - before[0])
            out.append((edge, before[1] + share * (point[1] - before[1])))

        if inside(point):
            out.append(point)

    return out


def centre(ring):
    total = area(ring)

    if abs(total) < 1e-9:
        return ring[0]

    x = sum((a[0] + b[0]) * (a[0] * b[1] - b[0] * a[1]) for a, b in zip(ring, ring[1:] + ring[:1]))
    y = sum((a[1] + b[1]) * (a[0] * b[1] - b[0] * a[1]) for a, b in zip(ring, ring[1:] + ring[:1]))

    return x / (6 * total), y / (6 * total)


def shapes(path):
    """Контуры по странам: {(название, владелец): [контуры]}."""

    with open(path, encoding="utf-8") as file:
        data = json.load(file)

    found = {}

    for feature in data["features"]:
        geometry = feature.get("geometry")

        if not geometry:
            continue

        props = feature["properties"]
        name = props.get("NAME") or ""
        owner = props.get("SUBJECTO") or name
        polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" \
            else [geometry["coordinates"]]

        for polygon in polygons:
            ring = [(float(x), float(y)) for x, y, *_ in polygon[0]]
            found.setdefault((name, owner), []).append(ring)

    return found


def occupied_1941(found):
    result = {}

    def add(name, owner, rings):
        result.setdefault((name, owner), []).extend(r for r in rings if len(r) > 2)

    for (name, owner), rings in found.items():
        if name in USSR_TOOK:
            add("USSR", "USSR", rings)
        elif name in GERMANY_HOLDS:
            add(f"{name}|под Германией", "Germany", rings)
        elif name == "Poland":
            add("Poland|под Германией", "Germany", [clip(r, 23.0, True) for r in rings])
            add("USSR", "USSR", [clip(r, 23.0, False) for r in rings])
        elif name == "Albania":
            add("Albania|под Италией", "Italy", rings)
        else:
            add(name, owner, rings)

    return result


def colour(owner):
    return PALETTE[zlib.crc32(owner.encode()) % len(PALETTE)]


def compose(found, year):
    countries, used = [], set()

    for (raw, owner), rings in sorted(found.items()):
        base, _, note = raw.partition("|")
        name = NAMES.get(base, "")

        if name and note:
            name = f"{name} ({note})"

        kept = []

        for ring in rings:
            if abs(area(ring)) < 0.35:
                continue

            flat = simplify(ring, 0.22)

            if len(flat) > 3:
                kept.append(flat)

        if not kept:
            continue

        largest = max(kept, key=lambda r: abs(area(r)))
        code = CODES.get(name, "")

        if not code or code in used:
            code = f"h{len(countries)}"

        used.add(code)
        x, y = centre(largest)
        countries.append({
            "id": code, "name": name, "en": "" if name else base,
            "people": 0, "gdp": 0, "color": colour(owner),
            "label": [round(x, 1), round(y, 1)],
            "rings": [[n for px, py in r for n in (round(px * 10), round(py * 10))]
                      for r in kept],
        })

    cities = [
        [name, lon, lat, 1 if capital else 0, capital]
        for name, lon, lat, first, last, capital in CITIES
        if first <= year <= last
    ]

    return {"year": year, "countries": countries, "cities": cities, "history": True}


def main(source):
    os.makedirs(OUT, exist_ok=True)
    index = []

    for key, year in SNAPSHOTS:
        found = shapes(os.path.join(source, f"world_{key}.geojson"))
        outputs = [(key, year, compose(found, year))]

        if key == "1938":
            outputs.append(("1941", 1941, compose(occupied_1941(found), 1941)))

        for name, start, world in outputs:
            path = os.path.join(OUT, f"{name}.json")

            with open(path, "w", encoding="utf-8") as file:
                json.dump(world, file, ensure_ascii=False, separators=(",", ":"))

            index.append((start, name))
            named = sum(bool(c["name"]) for c in world["countries"])
            print(name, len(world["countries"]), "named", named, os.path.getsize(path) // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1])
