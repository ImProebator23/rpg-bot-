"""Собирает web/world.json из открытых карт Natural Earth (public domain).

Запуск: python build_world.py countries.geojson places.geojson
Источник: github.com/nvkelso/natural-earth-vector, набор 1:110m.
"""

import json
import os
import sys

PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "web", "world.json"
)


def ring(points):
    """[долгота, широта, ...] в десятых долях градуса."""

    flat = []

    for lon, lat in points:
        pair = [round(lon * 10), round(lat * 10)]

        if flat[-2:] != pair:
            flat.extend(pair)

    return flat


def build(countries_path, places_path):
    with open(countries_path, encoding="utf-8") as file:
        countries = json.load(file)["features"]

    with open(places_path, encoding="utf-8") as file:
        places = json.load(file)["features"]

    result = {"countries": [], "cities": []}

    for feature in countries:
        info = feature["properties"]
        shape = feature["geometry"]
        polygons = shape["coordinates"] \
            if shape["type"] == "MultiPolygon" else [shape["coordinates"]]
        result["countries"].append({
            "id": info["ADM0_A3"],
            "name": info["NAME_RU"],
            "part": info["CONTINENT"],
            "people": int(info["POP_EST"]),
            "gdp": int(info["GDP_MD"]),
            "label": [round(info["LABEL_X"], 1), round(info["LABEL_Y"], 1)],
            "rings": [ring(polygon[0]) for polygon in polygons],
        })

    for feature in places:
        info = feature["properties"]
        lon, lat = feature["geometry"]["coordinates"]
        result["cities"].append([
            info["NAME_RU"] or info["NAME"], round(lon, 2), round(lat, 2),
            int(info["ADM0CAP"]), info["ADM0_A3"],
        ])

    with open(PATH, "w", encoding="utf-8", newline="\n") as file:
        json.dump(result, file, ensure_ascii=False, separators=(",", ":"))

    print(PATH, os.path.getsize(PATH), len(result["countries"]),
          len(result["cities"]))


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
