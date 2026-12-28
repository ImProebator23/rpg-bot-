"""Режет карты на провинции: provinces/<ключ>.json для режима «Фронт».

    python build_provinces.py
"""

import json
import math
import os

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "provinces")
STEP = 3.0
SOUTH, NORTH = -54.0, 75.0


def inside(ring, x, y):
    hit = False
    px, py = ring[-2], ring[-1]

    for i in range(0, len(ring), 2):
        cx, cy = ring[i], ring[i + 1]

        if (cy > y) != (py > y) and x < (px - cx) * (y - cy) / (py - cy) + cx:
            hit = not hit

        px, py = cx, cy

    return hit


def grid():
    """Центры провинций: (ряд, колонка, долгота, широта, ширина)."""

    row, lat = 0, SOUTH

    while lat <= NORTH:
        count = max(1, round(360 * math.cos(math.radians(lat)) / STEP))
        width = 360 / count

        for col in range(count):
            lon = -180 + width * (col + (0.75 if row % 2 else 0.25))
            yield row, col, lon, lat, width

        row, lat = row + 1, lat + STEP


# Колонии и занятые земли в названиях карт: чьи они на самом деле.
HELD = (("под Германией", "DEU"), ("под Италией", "ITA"), ("(Германия)", "DEU"),
        ("(Италия)", "ITA"), ("зона СССР", "RUS"), ("зона США", "USA"),
        ("оккупация США", "USA"), ("зона Франции", "FRA"),
        ("зона Британии", "GBR"), ("(Франция)", "FRA"), ("(Британия)", "GBR"),
        ("Французск", "FRA"), ("Британск", "GBR"))


def holder(country, lon, lat):
    name = country.get("name", "")
    found = next((code for mark, code in HELD if mark in name), "")

    # Заморские земли занятых стран (Гренландия и другие) захватчику не достаются.
    if "под " in name and not (-12 <= lon <= 45 and 34 <= lat <= 72):
        return country["id"]

    return found or country["id"]


def cells(world):
    shapes = []

    for country in world["countries"]:
        for ring in country["rings"]:
            xs, ys = ring[0::2], ring[1::2]
            shapes.append((min(xs), min(ys), max(xs), max(ys), ring, country))

    found = []

    for row, col, lon, lat, width in grid():
        # Центр и четыре точки вокруг: так не теряются берега и малые страны.
        for dx, dy in ((0, 0), (-0.3, -0.3), (0.3, 0.3), (-0.3, 0.3), (0.3, -0.3)):
            x, y = (lon + dx * width) * 10, (lat + dy * STEP) * 10
            code = next((
                s[5] for s in shapes
                if s[0] <= x <= s[2] and s[1] <= y <= s[3] and inside(s[4], x, y)
            ), None)

            if code:
                found.append([row, col, round(lon, 2), lat, round(width, 2),
                              holder(code, lon, lat)])
                break

    return found


def main():
    os.makedirs(OUT, exist_ok=True)
    sources = {"now": os.path.join(ROOT, "web", "world.json")}
    folder = os.path.join(ROOT, "web", "history")

    for name in os.listdir(folder):
        if name.endswith(".json"):
            sources[name[:-5]] = os.path.join(folder, name)

    for key, path in sorted(sources.items()):
        with open(path, encoding="utf-8") as file:
            world = json.load(file)

        result = {"cells": cells(world), "cities": [
            [c[0], c[1], c[2], c[4]] for c in world["cities"] if c[3]
        ]}

        with open(os.path.join(OUT, f"{key}.json"), "w", encoding="utf-8") as file:
            json.dump(result, file, ensure_ascii=False, separators=(",", ":"))

        print(key, len(result["cells"]))


if __name__ == "__main__":
    main()
