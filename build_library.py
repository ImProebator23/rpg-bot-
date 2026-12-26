"""Собирает web/library.json: библиотеку для чтения и игры без сети.

Запуск после изменения стран, организаций или жанров:
    python build_library.py
"""

import json
import os

import constitution
import realm_data
from war_data import THEMES

PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "web", "library.json"
)


def entry(org, council=""):
    return {
        "name": org["name"],
        "charter": [a["text"] for a in constitution.charter(org, council)],
    }


def chapters(items):
    return [
        [part["title"], [a["text"] for a in part["articles"]]]
        for part in items
    ]


def library():
    countries = [
        {
            "code": code, "name": name, "flag": flag, "url": url,
            "periods": [
                {
                    "from": p["from"], "to": p["to"], "title": p["title"],
                    "constitution": chapters(constitution.for_period(p)),
                }
                for p in periods
            ],
        }
        for code, (name, flag, url, periods)
        in realm_data.COUNTRIES.items()
    ]
    orgs = [
        {
            **entry({
                **org,
                "join": "open" if any(s[0] == "*" for s in org["spans"])
                else "vote",
            }),
            "from": org["from"], "to": org["to"],
        }
        for org in realm_data.WORLD_ORGS.values()
    ]
    laws = [
        {k: law[k] for k in ("name", "about", "from", "to")}
        for law in realm_data.WORLD_LAWS.values()
    ]
    genres = []

    for code, theme in THEMES.items():
        if code in ("politics", "history"):
            continue

        eras = theme.get("eras") or realm_data.ERAS.get(code, ())
        genres.append({
            "code": code, "title": theme["title"],
            "eras": [
                {
                    "name": era[0],
                    "constitution": chapters(
                        constitution.for_genre(theme, era[0], era[1])
                    ),
                }
                for era in eras
            ],
            "orgs": [
                entry(org, theme["council"])
                for org in theme["orgs"].values()
            ],
            "laws": [
                {"name": law["name"], "about": law["about"]}
                for law in theme["laws"].values()
            ],
            "places": list(theme["regions"].values()),
            "factions": [
                role["name"] for key, role in theme["roles"].items()
                if key != "custom"
            ],
            "allies": [unit["name"] for unit in theme["units"].values()],
            "money": theme["money"],
        })

    return {"countries": countries, "orgs": orgs, "laws": laws,
            "genres": genres}


def dump():
    return json.dumps(
        library(), ensure_ascii=False, separators=(",", ":")
    ) + "\n"


if __name__ == "__main__":
    with open(PATH, "w", encoding="utf-8", newline="\n") as file:
        file.write(dump())

    print(PATH, os.path.getsize(PATH))
