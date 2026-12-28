"""Государство (или фракция) в обычной игре: один игрок, без напарников.

Работает в любой истории и не зависит от ответов ИИ. Остальными сторонами
управляет сервер; ИИ получает краткую сводку и учитывает её в сюжете.
"""

import copy
import json
import logging
import re

import advisors
import constitution
import grand
import genre_quests
import grand_data
import progress
import front
import realm_data
import realm_guide
import realm_history
import shop
import war_orgs
import war_reforms
import war_world
from database import db
from stories import StoryError, require_story
from war_data import GENRE_THEMES, STATS, THEMES

logger = logging.getLogger(__name__)

SCHEMA = """
    CREATE TABLE IF NOT EXISTS rpg_realms (
        story_id UUID PRIMARY KEY
            REFERENCES rpg_stories(id) ON DELETE CASCADE,
        data TEXT NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
"""

WORLD = "world"
MAX_BILLS = 30
MAX_STEPS = 3
SUMMARY_LIMIT = 1600
NPC_ORDER = ("ru", "us", "uk", "de", "fr", "cn", "jp", "tr", "it")
HISTORY_ROLES = {
    "ru": "russia", "de": "germany", "uk": "britain", "fr": "france",
    "us": "usa", "jp": "japan", "tr": "ottoman", "cn": "china",
}
BILL_TYPES = {
    "law": "Закон", "amendment": "Конституционная поправка",
    "decree": "Указ",
}
AMENDMENT_COST = 25
VOTE_COSTS = {"parliament": 25, "people": 40}
CHARTER_COST = 15
MAX_TEXT = 800
MAX_TEXTS = 60
DEFAULT_GENRES = {"custom": WORLD}

_ready = False


def fail(code, message, status=409):
    raise StoryError(code, message, status)


def ensure_schema():
    global _ready

    if not _ready:
        with db() as conn:
            conn.execute(SCHEMA)

        _ready = True


def setting_for(genre):
    """Какой набор подходит жанру истории."""

    theme = GENRE_THEMES.get(genre)

    if theme in ("politics", "history") or theme not in THEMES:
        return WORLD

    return theme


def period_of(code, year):
    for period in realm_data.COUNTRIES[code][3]:
        if period["from"] <= year <= period["to"]:
            return period

    return None


def guess_year(text):
    match = re.search(r"(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)", text or "")

    return int(match.group(1)) if match else None


def story_year(text):
    """Год из игровой даты сюжета: «15 июня 1941 года, 22:00»."""

    text = text or ""

    if "до н" in text:
        return None

    match = re.search(r"(?<!\d)(\d{1,4})\s*(?:год|г\.)", text)
    year = int(match.group(1)) if match else guess_year(text)

    return year if year and 1 <= year <= 2100 else None


# Кем играет человек: имя в начале текста, «я — …» или «играю за …».
_LEADERS = {
    "de": r"гитлер|бисмарк|кайзер",
    "ru": r"сталин|ленин|хрущ[её]в|брежнев|горбач[её]в|ельцин|путин"
          r"|п[её]тр (?:i|перв\w+)|екатерин|иван грозн\w+|николай (?:ii|втор\w+)",
    "uk": r"черчилл|чемберлен|тэтчер|королева виктория",
    "us": r"рузвельт|трумэн|кеннеди|линкольн|рейган|трамп|джордж вашингтон",
    "fr": r"наполеон|де голл|людовик",
    "it": r"муссолини",
    "cn": r"мао(?: цзэдун)?|дэн сяопин|си цзиньпин",
    "jp": r"хирохито|тодзио",
    "tr": r"ататюрк|эрдоган",
}
_LANDS = {
    "de": r"германи|третий рейх|рейх", "ru": r"росси|ссср|советск|русь",
    "us": r"сша|америк", "uk": r"британи|великобритани|англи", "fr": r"франци",
    "it": r"итали", "cn": r"кита", "jp": r"япони", "tr": r"турци|османск",
}
_TITLES = (
    r"(?:(?:адольф|иосиф|виссарионович|уинстон|франклин|бенито|шарль|владимир"
    r"|борис|михаил|леонид|никита|гарри|гарольд|джон|авраам|отто|фюрер|канцлер"
    r"|президент|император|царь|король|товарищ|генсек|вождь|сэр)(?:а|ом|у)?\s+)*"
)
_END = r"(?:ь|ем|ым|ом|ой|а|у|я|ю|е|ы|и)?(?!\w)"


def hero_country(text):
    """Код страны героя или пустая строка, если он не назван явно."""

    text = " ".join(str(text or "").lower().split())[:600]
    found = []

    for code, names in _LEADERS.items():
        name = f"{_TITLES}(?:{names}){_END}"

        for pattern in (
            rf"^\W*{name}(?=\s*(?:[.,:;!—–-]|$|начина))",
            rf"(?<!\w)(?:я|ты|играю за|играть за|в роли|за роль)\s*[—–:-]?\s*{name}",
        ):
            match = re.search(pattern, text)

            if match:
                found.append((match.start(), code))

    for code, lands in _LANDS.items():
        match = re.search(
            rf"(?<!\w)(?:игра\w+ за|за страну|управля\w+|возглавля\w+|правлю)"
            rf"\s+(?:{lands})", text)

        if match:
            found.append((match.start(), code))

    return min(found)[1] if found else ""


def story_hero(conn, story):
    """Страна героя по первому действию игрока, названию и описанию."""

    row = conn.execute(
        "SELECT content FROM rpg_messages WHERE story_id = %s "
        "AND role = 'user' ORDER BY turn_number LIMIT 1",
        (story["id"],),
    ).fetchone()

    for text in (row["content"] if row else "",
                 story.get("description"), story.get("title")):
        code = hero_country(text)

        if code:
            return code

    return ""


def take_side(data, hero):
    """Ставит игрока за страну героя, если он сам не выбрал другую."""

    if (
        data["setting"] != WORLD or not hero or data.get("picked")
        or data["country"] == hero or not period_of(hero, data["year"])
    ):
        return False

    fresh = build(WORLD, data["year"], 0, hero, "")
    keep_people(data["sides"][data["country"]]["state"],
                fresh["sides"][hero]["state"])

    for key in ("bills", "log", "texts", "period", "story_turns",
                "story_year", "date"):
        if key in data:
            fresh[key] = data[key]

    data.clear()
    data.update(fresh)
    add_log(data, [f"👤 Ты играешь за: {data['sides'][hero]['name']}."])

    return True


def start_from_story(story, hero):
    """Держава сразу по сюжету: год из игровой даты, страна по герою."""

    year = story_year(story.get("game_time"))

    if (
        setting_for(story.get("genre")) != WORLD or not year
        or not hero or not period_of(hero, year)
    ):
        return None

    data = build(WORLD, year, 0, hero, "")
    data["date"] = str(story["game_time"])[:60]
    data["story_year"] = year
    data["story_turns"] = story["total_turns"]

    return data


def follow(data, game_time):
    """Держава живёт по времени сюжета: дата и год берутся из игры."""

    data["date"] = " ".join(str(game_time or "").split())[:60]

    if data["setting"] != WORLD:
        return

    year = story_year(data["date"])

    # Ручной выбор года держится, пока сюжет не перейдёт в другой год.
    if year is None or year == data.get("story_year"):
        return

    data["story_year"] = year

    if year != data["year"]:
        move_to(data, year)


def nation_of(data):
    return grand_data.nation_key(data["setting"], data["country"], data["year"])


def grand_state(data):
    state = data["sides"][data["country"]]["state"]
    grand.ensure(state, grand_size(data), nation_of(data))

    return state


def keep_people(old, new):
    """Оплаченные советники и проведённые реформы не пропадают."""

    for key in ("advisors", "reforms", "grand", "quests"):
        if old.get(key):
            new[key] = copy.deepcopy(old[key])


def move_to(data, year):
    """Переносит державу в другой год, сохраняя казну, законы и журнал."""

    old, me = data["year"], data["country"]
    available = choices({"setting": WORLD, "year": year})

    if (old < 1946) == (year < 1946) and all(c in available for c in data["sides"]):
        data["year"] = year
        theme = theme_for(data)

        for code, side in data["sides"].items():
            side["name"] = side_name(data, theme, code)

        war_orgs.ensure(data["world"], theme, data["sides"])
    else:
        state = data["sides"][me]["state"]
        name = data["sides"][me]["name"]
        fresh = build(WORLD, year, 0, me if me in available else "custom",
                      data["name"] or name)

        for key in ("bills", "log", "texts", "period", "story_turns",
                    "story_year", "date"):
            if key in data:
                fresh[key] = data[key]

        new = fresh["sides"][fresh["country"]]["state"]

        for key in ("funds", *STATS):
            new[key] = state[key]

        keep_people(state, new)

        data.clear()
        data.update(fresh)

    add_log(data, [f"📅 В истории наступил {year} год."])


# ------------------------------------------------------------
# Тема для эпохи или жанра
# ------------------------------------------------------------

def world_theme(year, day=None):
    day = day or (year, 12, 31)
    old = year < 1946
    base = THEMES["history" if old else "politics"]
    orgs = {}

    for code, org in realm_data.WORLD_ORGS.items():
        if not org["from"] <= year <= org["to"]:
            continue

        if day < realm_history.ORG_SINCE.get(code, day):
            continue

        members = [
            key for key, first, last in org["spans"] if first <= year <= last
            and day >= realm_history.JOINED.get((code, key), day)
        ]
        orgs[code] = {
            "name": org["name"], "group": org["group"],
            "bonus": org["bonus"], "about": org["about"],
            "pact": org["pact"], "leave": org["leave"], "only": None,
            "join": "open" if members == ["*"] else "vote",
            "members": members,
        }

    laws = {
        code: law for code, law in realm_data.WORLD_LAWS.items()
        if law["from"] <= year <= law["to"]
    }
    veto = base["veto"] if year >= 1945 else ()

    units = base["units"]

    if old:
        names = realm_history.unit_names(year)
        units = {
            code: {**unit, "name": names.get(code, unit["name"])}
            for code, unit in units.items()
        }

    return {
        **base, "units": units, "orgs": orgs, "laws": laws, "veto": veto,
        "council": (
            "Совет Безопасности ООН" if year >= 1945
            else "Лига Наций" if year >= 1920 else "Конгресс держав"
        ),
    }


def theme_for(data):
    if data["setting"] == WORLD:
        return world_theme(data["year"], today(data))

    return THEMES[data["setting"]]


def grand_size(data):
    """Размер армии по настоящим данным: от него число военных заводов."""

    if data["setting"] != WORLD:
        return None

    return realm_history.army_size(data["country"], data["year"])


def today(data):
    """Дата сюжета, если она того же года, что и держава."""

    year = data["year"]
    text = data.get("date", "")

    if story_year(text) != year:
        text = ""

    return realm_history.day_of(text, year)


def sync_history(data):
    """Приводит договоры, войны и союзы к тому, что было на эту дату.

    Свою сторону после начала игры не меняет: решает игрок, а о настоящем
    событии пишет в журнал.
    """

    if data["setting"] != WORLD:
        return

    world, me, sides = data["world"], data["country"], data["sides"]
    day = today(data)
    theme = theme_for(data)
    war_orgs.ensure(world, theme, sides)
    first = "history" not in world
    known = world.setdefault("history", {})
    wars = world.setdefault("wars", [])
    now = {}

    for key, a, b, kind, _, _, name in realm_history.treaties_on(day):
        if a in sides and b in sides:
            now[key] = ["treaty", a, b, kind, name]

    for key, a, b, _, _, name in realm_history.wars_on(day):
        if a in sides and b in sides:
            now[key] = ["war", a, b, "", name]

    for key, a, b, _, _ in realm_history.sanctions_on(day):
        if a in sides and b in sides:
            now[key] = ["sanction", a, b, "", ""]

    for code, org in theme["orgs"].items():
        for side in sides:
            if side in org["members"]:
                now[f"o:{code}:{side}"] = ["org", side, code, "", org["name"]]

    def apply(item, begins):
        what, a, b, kind, _ = item

        if what == "org":
            names = world["members"].setdefault(b, [])

            if begins and a not in names:
                names.append(a)
            elif not begins and a in names:
                names.remove(a)
        elif what == "treaty":
            old = [t for t in world["treaties"]
                   if set(t["sides"]) == {a, b} and t["kind"] == kind]

            if begins and not old:
                world["treaties"].append({"sides": [a, b], "kind": kind})
            elif not begins:
                for treaty in old:
                    world["treaties"].remove(treaty)
        elif what == "war":
            pair = sorted([a, b])

            if begins and pair not in wars:
                wars.append(pair)
                world["treaties"] = [
                    t for t in world["treaties"] if set(t["sides"]) != {a, b}
                ]
            elif not begins and pair in wars:
                wars.remove(pair)
        elif begins and [a, b] not in world["sanctions"]:
            world["sanctions"].append([a, b])
        elif not begins and [a, b] in world["sanctions"]:
            world["sanctions"].remove([a, b])

    # Сначала окончания, потом начала: война отменяет прежние договоры.
    changes = [(known[k], False) for k in known if k not in now]
    changes += [(now[k], True) for k in now if k not in known]
    changes.sort(key=lambda c: (c[1], c[0][0] == "war"))

    for item, begins in changes:
        what, a, b, kind, name = item
        mine = me == a or (what != "org" and me == b)

        if mine and not first:
            if name:
                add_log(data, [
                    f"📜 По истории: {name} — "
                    f"{'начинается' if begins else 'заканчивается'}. "
                    "Решать тебе."
                ])
            continue

        apply(item, begins)

    world["history"] = now


def at_war(world, first, second):
    return sorted([first, second]) in world.get("wars", [])


def eras_of(setting):
    theme = THEMES[setting]

    return theme.get("eras") or realm_data.ERAS.get(setting, ())


def side_name(data, theme, code):
    if code == data["country"] and data.get("name"):
        return data["name"]

    if data["setting"] == WORLD:
        if code in realm_data.COUNTRIES:
            period = period_of(code, data["year"])
            return period["title"] if period \
                else realm_data.COUNTRIES[code][0]

        return "Своя страна"

    return theme["roles"][code]["name"]


def side_flag(data, theme, code):
    if data["setting"] == WORLD:
        return realm_data.COUNTRIES[code][1] \
            if code in realm_data.COUNTRIES else "🏳️"

    return theme["roles"][code]["flag"]


def start_stats(data, theme, code):
    if data["setting"] == WORLD:
        roles = theme["roles"]
        key = HISTORY_ROLES.get(code) if data["year"] < 1946 else code
        role = roles.get(key)
        stats = dict(role["stats"]) if role else {k: 55 for k in STATS}
    else:
        stats = dict(theme["roles"][code]["stats"])

    return war_world.prepare_state(stats, theme)


def choices(data):
    """Стороны, доступные в выбранном наборе."""

    if data["setting"] == WORLD:
        return [
            code for code in realm_data.COUNTRIES
            if period_of(code, data["year"])
        ] + ["custom"]

    return list(THEMES[data["setting"]]["roles"])


def build(setting, year, era, country, name):
    """Новое состояние государства."""

    if setting != WORLD and setting not in THEMES:
        fail("UNKNOWN_SETTING", "Неизвестный набор.", 400)

    data = {
        "setting": setting, "year": 0, "era": 0, "country": country,
        "name": " ".join(str(name).split())[:40], "period": 1,
        "story_turns": 0, "bills": [], "log": [], "orders": {},
    }

    if setting == WORLD:
        if type(year) is not int or not 1 <= year <= 2100:
            fail("INVALID_YEAR", "Год: от 1 до 2100.", 400)

        data["year"] = year
    else:
        eras = eras_of(setting)

        if type(era) is not int or not 0 <= era < len(eras):
            fail("INVALID_ERA", "Выбери эпоху.", 400)

        data["era"] = era

    available = choices(data)

    if country not in available:
        fail("UNKNOWN_COUNTRY", "Такой стороны в этой эпохе нет.", 400)

    if country == "custom" and len(data["name"]) < 2:
        fail("NAME_REQUIRED", "Придумай название.", 400)

    if country != "custom":
        data["name"] = ""

    theme = theme_for(data)
    order = NPC_ORDER if setting == WORLD else tuple(theme["roles"])
    others = [
        code for code in order
        if code != country and code != "custom" and code in available
    ][:4]
    world = war_world.empty_world(theme)
    sides = {}

    for code in [country, *others]:
        war_world.add_player(world, code)
        sides[code] = {
            "name": side_name(data, theme, code),
            "state": start_stats(data, theme, code),
        }
        size = realm_history.army_size(code, year) if setting == WORLD else None

        if size:
            sides[code]["state"]["units"] = dict(zip(theme["units"], size))

    owners = realm_history.lands(year, sides) if setting == WORLD else None

    if owners:
        world["regions"] = {
            region: owners.get(region, "") for region in world["regions"]
        }

        # Стороне без земель на этой карте достаётся одна свободная.
        for code in sides:
            free = [r for r, owner in world["regions"].items() if not owner]

            if free and code not in world["regions"].values():
                world["regions"][free[-1]] = code

    war_orgs.ensure(world, theme, sides)
    data["world"] = world
    data["sides"] = sides

    return data


# ------------------------------------------------------------
# Действия
# ------------------------------------------------------------

def roller(user_id, story_id, data):
    """Кубик зависит от периода: повторная попытка его не перебросит."""

    return lambda key: progress.server_die(
        user_id, f"realm:{story_id}:{key}", data["period"]
    )


def players_of(data):
    return {
        code: {
            "name": side["name"], "state": side["state"],
            "orders": data["orders"] if code == data["country"] else {},
        }
        for code, side in data["sides"].items()
    }


def add_log(data, lines):
    data["log"] = (data["log"] + [line for line in lines if line])[-40:]


def flush(data):
    """Переносит новости мира в журнал."""

    add_log(data, data["world"].get("bulletin", []))
    data["world"]["bulletin"] = []


def act(data, die, action, target, kind):
    """Договоры, санкции, организации, реформы и суд."""

    theme = theme_for(data)
    world = data["world"]
    players = players_of(data)
    me = data["country"]
    war_orgs.ensure(world, theme, players)

    try:
        if action == "declare":
            declare_war(data, target)
        elif action in genre_quests.ACTIONS:
            add_log(data, [genre_quests.act(
                players[me]["state"], data["setting"], action, kind, die,
            )])
        elif action in grand.ACTIONS:
            grand.ensure(players[me]["state"], grand_size(data), nation_of(data))
            add_log(data, [grand.act(
                players[me]["state"], data["setting"], action, kind
            )])
        elif action == "peace":
            make_peace(data, die, target)
        elif action in advisors.ACTIONS:
            add_log(data, [advisors.act(
                theme["money"], players[me]["state"], action, kind
            )])
        elif action in war_reforms.ACTIONS:
            war_orgs.announce(world, war_reforms.act(
                theme, players[me], action, kind, data["period"]
            ))
        elif action in war_orgs.ACTIONS:
            war_orgs.act(world, theme, me, action, target, kind, players)
            answer(data, theme, die, action, target, kind, players)
        else:
            war_world.diplomacy(
                world, me, action, target, kind, players, data["period"]
            )

            if action == "propose":
                respond(data, die, target, kind, players)
            elif action == "sanction":
                war_orgs.announce(
                    world, f"🚫 Санкции против: {players[target]['name']}."
                )
    except (
        war_world.RuleError, war_orgs.OrgError, war_reforms.ReformError,
        advisors.AdvisorError, grand.GrandError, genre_quests.QuestError,
    ) as error:
        fail(error.code, error.message)

    flush(data)


def make_peace(data, die, target):
    """Предложение мира: чем выше авторитет, тем охотнее соглашаются."""

    world, me = data["world"], data["country"]

    if not at_war(world, me, target):
        fail("NO_WAR", "С этой стороной нет войны.")

    state = data["sides"][me]["state"]
    roll = die(f"peace:{target}") + (state["prestige"] - 50) // 8
    roll += advisors.level(state, "diplomacy")
    title = data["sides"][target]["name"]

    if roll >= 14:
        world["wars"].remove(sorted([me, target]))

        if data.get("front"):
            front.give_back(data["front"], me, target)

        add_log(data, [f"🕊 {title} соглашается на мир."])
    else:
        add_log(data, [f"⛔ {title} отклоняет мир."])


def declare_war(data, target):
    world, me = data["world"], data["country"]

    if target == me or target not in data["sides"]:
        fail("UNKNOWN_SIDE", "Такой стороны в партии нет.")
    if at_war(world, me, target):
        fail("AT_WAR", "Война уже идёт.")

    world.setdefault("wars", []).append(sorted([me, target]))
    world["treaties"] = [
        t for t in world["treaties"] if set(t["sides"]) != {me, target}
    ]
    war_reforms.shift(data["sides"][me]["state"], "prestige", -8)
    add_log(data, [f"⚔️ Объявлена война: {data['sides'][target]['name']}."])


def front_key(data):
    if data["setting"] == WORLD:
        return front.map_key(data["year"])

    names = ",".join(data["sides"])

    return f"gen|{data['setting']}:{data['era']}|{names}"


def front_state(data):
    """Фронт текущей эпохи; если сменилась карта или стороны — новый."""

    grand_state(data)
    key = front_key(data)
    current = data.get("front")

    if not current or current["map"] != key or set(current["home"]) != set(data["sides"]):
        data["front"] = front.build(data, key)

        if current and "templates" in current:
            data["front"]["templates"] = current["templates"]

    return data["front"]


def front_act(data, die, action, value):
    """Приказ на фронте."""

    sync_history(data)

    try:
        text = front.act(front_state(data), data, action, value)
    except front.FrontError as error:
        fail(error.code, error.message)

    if text:
        add_log(data, [text])


def front_view(data):
    sync_history(data)

    return front.view(front_state(data), data)


def respond(data, die, target, kind, players):
    """Ответ другой стороны на предложение договора."""

    world = data["world"]
    me = data["country"]
    against = [me, target] in world["sanctions"]
    roll = die(f"treaty:{target}:{kind}")
    roll += (players[me]["state"]["prestige"] - 50) // 8
    roll += advisors.level(players[me]["state"], "diplomacy")
    accepted = roll >= 9 and not against and not at_war(world, me, target)
    offer = {"sides": [me, target], "kind": kind}

    if offer in world["offers"]:
        world["offers"].remove(offer)

    if accepted:
        world["treaties"].append(offer)

    title = war_world.TREATIES[kind]
    war_orgs.announce(
        world,
        f"{'✅' if accepted else '⛔'} {players[target]['name']} "
        f"{'принимает' if accepted else 'отклоняет'}: {title}.",
    )


def answer(data, theme, die, action, target, kind, players):
    """Другие стороны отвечают на заявку или иск сразу."""

    world = data["world"]
    me = data["country"]

    if action == "org_join":
        request = {"org": kind, "by": me}

        if request not in world["applications"]:
            return

        world["applications"].remove(request)
        org = war_orgs.catalogue(world, theme)[kind]
        roll = die(f"entry:{kind}")
        roll += (players[me]["state"]["prestige"] - 50) // 8
        roll += advisors.level(players[me]["state"], "diplomacy")

        if roll >= war_orgs.ENTRY_ROLL:
            war_orgs.admit(
                world, kind, me, players[me]["name"], org["name"]
            )
        else:
            war_orgs.announce(world, f"⛔ {org['name']}: в приёме отказано.")
    elif action == "sue":
        world["cases"].remove({"by": me, "against": target})
        world["violations"].remove({"by": target, "against": me})

        if die(f"court:{target}") >= 9:
            fine = min(war_orgs.COURT_FINE, players[target]["state"]["funds"])
            players[target]["state"]["funds"] -= fine
            players[me]["state"]["funds"] += fine
            war_orgs.shift(players[target], "prestige", -3)
            war_orgs.announce(
                world,
                f"⚖️ {players[target]['name']} признаёт суд и платит {fine}.",
            )
        else:
            war_orgs.shift(players[target], "prestige", -15)
            war_orgs.announce(
                world,
                f"⚖️ {players[target]['name']} не признаёт суд: авторитет −15.",
            )


def found(data, die, title, bonus, about, pact):
    theme = theme_for(data)
    players = players_of(data)
    war_orgs.ensure(data["world"], theme, players)

    try:
        war_orgs.create(
            data["world"], theme, data["country"], title, bonus, about, pact,
            players,
        )
    except war_orgs.OrgError as error:
        fail(error.code, error.message)

    key = next(
        k for k, o in data["world"]["own"].items()
        if o["name"] == " ".join(title.split())[:40]
    )

    # Новая организация не наследует правки устава распущенной.
    data["texts"] = {
        ref: value for ref, value in data.get("texts", {}).items()
        if not ref.startswith(f"o:{key}:")
    }

    for code, player in players.items():
        if code != data["country"] and die(f"join:{key}:{code}") >= 14:
            war_orgs.admit(
                data["world"], key, code, player["name"],
                data["world"]["own"][key]["name"],
            )

    flush(data)


def bill(data, die, kind, title, text):
    """Свой закон, поправка или указ."""

    theme = theme_for(data)
    title = " ".join(title.split())[:80]
    text = " ".join(text.split())[:600]
    state = data["sides"][data["country"]]["state"]

    if kind not in BILL_TYPES:
        fail("UNKNOWN_BILL", "Неизвестный вид акта.", 400)

    if len(title) < 3:
        fail("NAME_REQUIRED", "Название: минимум 3 знака.", 400)

    if len(data["bills"]) >= MAX_BILLS:
        fail("TOO_MANY", "Слишком много актов: сначала отмени лишние.")

    if any(b["title"].lower() == title.lower() for b in data["bills"]):
        fail("NAME_TAKEN", "Акт с таким названием уже есть.")

    name = f"{BILL_TYPES[kind]} «{title}»"

    if kind == "decree":
        passed, result = True, "подписан"
        war_reforms.shift(state, "stability", -3)
    else:
        if kind == "amendment":
            if state.get("funds", 0) < AMENDMENT_COST:
                fail("NO_FUNDS", f"Поправка стоит {AMENDMENT_COST}.")

            state["funds"] -= AMENDMENT_COST

        yes = war_reforms.share(state, die(f"bill:{kind}"), "custom")
        need = 60 if kind == "amendment" else 50
        passed = yes > need
        result = (
            f"за {yes}% (нужно больше {need}%), "
            f"{'принято' if passed else 'отклонено'}"
        )

        if passed and kind == "amendment":
            war_reforms.shift(state, "prestige", 2)

    if passed:
        data["bills"].append(
            {"type": kind, "title": title, "text": text,
             "period": data["period"]}
        )

    add_log(data, [f"📜 {name}: {result}."])


def repeal(data, title):
    kept = [b for b in data["bills"] if b["title"] != title]

    if len(kept) == len(data["bills"]):
        fail("NOT_FOUND", "Такого акта нет.", 404)

    data["bills"] = kept
    war_reforms.shift(
        data["sides"][data["country"]]["state"], "stability", -1
    )
    add_log(data, [f"🗑 Отменён акт «{title}»."])


def set_orders(data, build_order, region, force):
    theme = theme_for(data)
    units = {
        code: count for code, count in build_order.items()
        if code in theme["units"] and type(count) is int
        and 0 < count <= war_world.MAX_BUILD
    }

    if region and (
        region not in theme["regions"] or force not in war_world.FORCE_SHARE
    ):
        fail("INVALID_ORDER", "Некорректный приказ.", 400)

    data["orders"] = {"build": units}

    if region:
        data["orders"]["attack"] = {"region": region, "force": force}


def step(data, die):
    """Один период: деньги, производство, бои, голосования, реформы."""

    theme = theme_for(data)
    players = players_of(data)
    me = data["country"]
    mine = [k for k, v in data["world"]["regions"].items() if v == me]

    sync_history(data)
    players[me]["solo"] = True
    # Сильная контрразведка вовремя раскрывает подготовку набегов.
    guarded = data["sides"][me]["state"]["counter"] >= realm_guide.GUARD

    # Изредка соседи нападают, если с ними нет договора.
    for code, player in players.items():
        if code == me or not mine:
            continue

        # Воюющий враг бьёт часто, остальные соседи — изредка и без договора.
        if at_war(data["world"], me, code):
            raids = die(f"raid:{code}") >= 17
        else:
            raids = (
                not guarded and die(f"raid:{code}") == 20
                and not war_world.has_treaty(
                    data["world"], me, code, {"alliance", "nonaggression"}
                )
            )

        if raids:
            region = mine[die(f"where:{code}") % len(mine)]
            player["orders"] = {"attack": {"region": region, "force": 1}}

    own_state = data["sides"][me]["state"]
    grand.ensure(own_state, grand_size(data), nation_of(data))
    events, notes = war_world.process(
        data["world"], theme, data["period"], players, die
    )
    advisors.after_turn(own_state)
    fighting = any(at_war(data["world"], me, code) for code in data["sides"])
    notes[me] += grand.turn(own_state, data["setting"], fighting)
    notes[me] += genre_quests.turn(own_state, data["setting"], die)

    if data.get("front"):
        notes[me] += front.turn(front_state(data), data, die)
    moment = data.get("date") or (
        f"{data['year']} год" if data["setting"] == WORLD else "Новый ход")
    add_log(data, [f"— {moment} —", *events, *notes[me]])
    data["orders"] = {}
    data["period"] += 1


# ------------------------------------------------------------
# Конституция, уставы и конвенции
# ------------------------------------------------------------

def base_constitution(data, theme):
    if data["setting"] != WORLD:
        name, order = eras_of(data["setting"])[data["era"]]

        return constitution.for_genre(theme, name, order)

    period = period_of(data["country"], data["year"]) \
        if data["country"] in realm_data.COUNTRIES else None

    if period:
        return constitution.for_period(period)

    return constitution.constitution(
        data["name"], "республика", "глава государства", "народное собрание",
        "новый основной закон", list(theme["sections"].values()),
    )


def constitution_view(data, theme):
    texts = data.get("texts", {})
    chapters = base_constitution(data, theme)

    for part in chapters:
        for article in part["articles"]:
            changed = texts.get(f"c:{article['id']}")
            article["changed"] = bool(changed)
            article["text"] = changed or article["text"]

    added = [
        {"id": key[2:], "text": text, "changed": True}
        for key, text in texts.items() if key.startswith("c:n")
    ]

    if added:
        chapters.append({"title": "Новые статьи", "articles": added})

    return chapters


def charter_view(data, theme, code, org):
    texts = data.get("texts", {})
    articles = constitution.charter(org, theme["council"])

    for article in articles:
        changed = texts.get(f"o:{code}:{article['id']}")
        article["changed"] = bool(changed)
        article["text"] = changed or article["text"]

    return articles


def amend(data, die, ref, text, via):
    """Переписывает статью после голосования. Пустой текст — вернуть как было.

    ref: c:<статья>, c:new, o:<организация>:<статья>, l:<конвенция>.
    """

    theme = theme_for(data)
    world = data["world"]
    me = data["country"]
    state = data["sides"][me]["state"]
    war_orgs.ensure(world, theme, players_of(data))
    texts = data.setdefault("texts", {})
    text = " ".join(text.split())
    kind, _, rest = ref.partition(":")

    if text and not 10 <= len(text) <= MAX_TEXT:
        fail("INVALID_TEXT", f"Текст: от 10 до {MAX_TEXT} знаков.", 400)

    if kind == "c":
        if via not in VOTE_COSTS:
            fail("INVALID_VOTE", "Выбери: парламент или народ.", 400)

        known = {
            a["id"] for part in base_constitution(data, theme)
            for a in part["articles"]
        }

        if rest == "new":
            if not text:
                fail("INVALID_TEXT", "Напиши текст статьи.", 400)

            number = 1 + max(
                (int(k[3:]) for k in texts if k.startswith("c:n")), default=0
            )
            ref = f"c:n{number}"
        elif rest not in known and ref not in texts:
            fail("NOT_FOUND", "Такой статьи нет.", 404)

        cost = VOTE_COSTS[via]
        need = 60 if via == "parliament" else 50
        who = "Парламент" if via == "parliament" else "Народ"
        subject = f"статья {ref[2:]}"
    elif kind == "o":
        code, _, article = rest.partition(":")
        org = war_orgs.catalogue(world, theme).get(code)

        if not org or article not in {
            a["id"] for a in constitution.charter(org, theme["council"])
        }:
            fail("NOT_FOUND", "Такой статьи устава нет.", 404)

        if me not in war_orgs.members(world, code):
            fail("NOT_MEMBER", "Устав меняют только участники.")

        cost, need, who = CHARTER_COST, 50, "Участники"
        via = "members"
        subject = f"{org['name']}, статья {article}"
    elif kind == "l":
        law = theme["laws"].get(rest)

        if not law:
            fail("NOT_FOUND", "Такой конвенции нет.", 404)

        if me not in world["laws"].get(rest, []):
            fail("NOT_MEMBER", "Менять текст могут только участники.")

        cost, need, who = CHARTER_COST, 50, "Участники"
        via = "members"
        subject = law["name"]
    else:
        fail("NOT_FOUND", "Неизвестный документ.", 404)

    if not text and ref not in texts:
        fail("NOT_CHANGED", "Эту статью ещё не меняли.")

    if ref not in texts and len(texts) >= MAX_TEXTS:
        fail("TOO_MANY", "Слишком много изменений: верни что-нибудь назад.")

    if state["funds"] < cost:
        fail("NO_FUNDS", f"Голосование стоит {cost}.")

    state["funds"] -= cost
    # Кубик не зависит от текста: переписывая слова, результат не подобрать.
    yes = war_reforms.share(state, die(f"amend:{ref}:{via}"), "custom")
    passed = yes > need

    if passed:
        if text:
            texts[ref] = text
        else:
            texts.pop(ref, None)

    add_log(data, [
        f"🗳 {who}: {subject} — за {yes}% (нужно больше {need}%), "
        f"{'изменено' if passed else 'отклонено'}."
    ])


# ------------------------------------------------------------
# База
# ------------------------------------------------------------

def load(conn, story_id, lock=False):
    row = conn.execute(
        "SELECT data FROM rpg_realms WHERE story_id = %s"
        + (" FOR UPDATE" if lock else ""),
        (story_id,),
    ).fetchone()

    return json.loads(row["data"]) if row else None


def save(conn, story_id, data):
    conn.execute(
        "INSERT INTO rpg_realms (story_id, data) VALUES (%s, %s) "
        "ON CONFLICT (story_id) DO UPDATE SET data = EXCLUDED.data, "
        "updated_at = NOW()",
        (story_id, json.dumps(data, ensure_ascii=False)),
    )


def catch_up(data, user_id, story_id, total_turns):
    """Время идёт вместе с ходами истории."""

    behind = total_turns - data["story_turns"]

    for _ in range(min(MAX_STEPS, max(0, behind))):
        step(data, roller(user_id, story_id, data))

    data["story_turns"] = total_turns


def change(user_id, story_id, operation):
    """Читает, меняет и сохраняет состояние одной транзакцией."""

    ensure_schema()

    with db() as conn:
        story = require_story(conn, user_id, story_id)
        data = load(conn, story_id, lock=True)

        if not data:
            fail("NO_REALM", "Сначала выбери эпоху и сторону.")

        follow(data, story.get("game_time"))
        take_side(data, story_hero(conn, story))
        catch_up(data, user_id, story_id, story["total_turns"])
        operation(data, roller(user_id, story_id, data))
        save(conn, story_id, data)


def front_screen(user_id, story_id, action="", value=None):
    """Показывает фронт и исполняет приказ на нём."""

    result = {}

    def operation(data, die):
        if action:
            front_act(data, die, action, value or {})

        result.update(front_view(data))

    change(user_id, story_id, operation)

    return result


def setup(user_id, story_id, setting, year, era, country, name):
    ensure_schema()
    data = build(setting, year, era, country, name)

    if shop.owns(user_id, "elite_state"):
        empower(data)

    with db() as conn:
        story = require_story(conn, user_id, story_id)
        data["story_turns"] = story["total_turns"]
        # Выбранные игроком страна и год не перебиваются сюжетом.
        data["picked"] = True
        data["date"] = str(story.get("game_time") or "")[:60]
        data["story_year"] = story_year(data["date"])
        sync_history(data)
        save(conn, story_id, data)


def empower(data):
    """Покупка «Элита власти»."""

    state = data["sides"][data["country"]]["state"]
    state["funds"] += 200

    for key in STATS:
        state[key] = min(100, state[key] + 10)

    add_log(data, ["👑 Элита власти: казна и показатели усилены."])


def view(user_id, story_id):
    ensure_schema()
    elite = shop.owns(user_id, "elite_state")

    with db() as conn:
        story = require_story(conn, user_id, story_id)
        data = load(conn, story_id, lock=True)
        hero = story_hero(conn, story)
        before = json.dumps(data, ensure_ascii=False, sort_keys=True)
        created = False

        if data:
            follow(data, story.get("game_time"))
            created = take_side(data, hero)
            sync_history(data)
            catch_up(data, user_id, story_id, story["total_turns"])
        else:
            data = start_from_story(story, hero)
            created = data is not None

        if created and elite:
            empower(data)

        if data:
            sync_history(data)

        if data and json.dumps(data, ensure_ascii=False, sort_keys=True) != before:
            save(conn, story_id, data)

    result = present(data) if data else {"configured": False}
    result["options"] = {**options(story), "hero": hero}

    return result


def options(story):
    """Что можно выбрать при создании или смене эпохи."""

    text = f"{story.get('title', '')} {story.get('description', '')}"
    settings = [{"code": WORLD, "title": "🌍 Страны и история"}]

    for code, theme in THEMES.items():
        if code in ("politics", "history"):
            continue

        settings.append({
            "code": code, "title": theme["title"],
            "eras": [era[0] for era in eras_of(code)],
            "sides": [
                [key, f"{role['flag']} {role['name']}"]
                for key, role in theme["roles"].items()
            ],
        })

    return {
        "setting": setting_for(story.get("genre")),
        "year": story_year(story.get("game_time"))
        or guess_year(text) or realm_data.NOW,
        "settings": settings,
        "countries": [
            {
                "code": code, "flag": flag,
                "periods": [
                    [p["from"], p["to"], p["title"]] for p in periods
                ],
            }
            for code, (_, flag, _, periods)
            in realm_data.COUNTRIES.items()
        ],
    }


def government(data, theme):
    """Форма власти выбранной эпохи."""

    if data["setting"] != WORLD:
        name, order = eras_of(data["setting"])[data["era"]]

        return {"era": name, "form": order}

    code = data["country"]
    result = {
        "era": f"{data['year']} год",
        "form": "республика (новое государство)",
    }

    if code in realm_data.COUNTRIES:
        period = period_of(code, data["year"])
        result.update({
            key: period[key]
            for key in ("title", "form", "head", "parliament", "law",
                        "organs")
        })
        result["source"] = realm_data.COUNTRIES[code][2]

        if code == "ru" and data["year"] >= 1993:
            result["chapters"] = list(realm_data.CONSTITUTION_RF)

    return result


def present(data):
    sync_history(data)
    theme = theme_for(data)
    world = data["world"]
    me = data["country"]
    state = data["sides"][me]["state"]
    war_orgs.ensure(world, theme, data["sides"])

    def name(code):
        return f"{side_flag(data, theme, code)} {data['sides'][code]['name']}"

    orgs = []

    for key, org in war_orgs.catalogue(world, theme).items():
        level = war_orgs.level(world, key)
        orgs.append({
            "code": key, "name": org["name"], "group": org["group"],
            "about": org["about"], "bonus": war_orgs.BONUSES[org["bonus"]],
            "pact": org["pact"], "level": level,
            "cost": 40 * level if level < war_orgs.MAX_LEVEL else 0,
            "joined": me in war_orgs.members(world, key),
            "members": [
                name(c) for c in war_orgs.members(world, key)
                if c in data["sides"]
            ],
            "leave": org["leave"], "own": org.get("head") == me,
            "charter": charter_view(data, theme, key, org),
        })

    words = theme["labels"]

    return {
        "configured": True,
        "setting": data["setting"],
        "year": data["year"],
        "era": data["era"],
        "country": me,
        "name": name(me),
        "period": data["period"],
        "date": data.get("date", ""),
        "labels": words,
        "government": government(data, theme),
        "stats": [[theme["stats"][key], state[key]] for key in STATS],
        "money": theme["money"],
        "funds": state["funds"],
        "income": war_world.income(me, state, world, data["period"], theme),
        "council": theme["council"],
        "attack": theme["attack"],
        "units": {
            code: {**unit, "have": state["units"].get(code, 0)}
            for code, unit in theme["units"].items()
        },
        "queue": [
            [theme["units"][q["unit"]]["name"], q["count"], q["ready"]]
            for q in state["queue"] if q["unit"] in theme["units"]
        ],
        "orders": data["orders"],
        "regions": [
            {
                "code": code, "name": title,
                "owner": name(world["regions"][code])
                if world["regions"][code] in data["sides"] else "",
                "mine": world["regions"][code] == me,
            }
            for code, title in theme["regions"].items()
        ],
        "sides": [[code, name(code)] for code in data["sides"] if code != me],
        "treaties": [
            [t["kind"], war_world.TREATIES[t["kind"]],
             next(c for c in t["sides"] if c != me)]
            for t in world["treaties"] if me in t["sides"]
        ],
        "sanctions": [t for s, t in world["sanctions"] if s == me],
        "resolution": world["resolution"],
        "orgs": orgs,
        "laws": [
            {
                "code": key, "name": law["name"], "about": law["about"],
                "signed": me in world["laws"].get(key, []),
                "text": data.get("texts", {}).get(f"l:{key}", law["about"]),
                "changed": f"l:{key}" in data.get("texts", {}),
            }
            for key, law in theme["laws"].items()
        ],
        "grounds": [
            v["by"] for v in world["violations"]
            if v["against"] == me and v["by"] in data["sides"]
        ],
        "bills": data["bills"],
        "bill_types": BILL_TYPES,
        "reforms": [
            {
                "code": code, "name": title,
                "level": state.get("reforms", {}).get(code, 0),
                "cost": war_reforms.cost(state, code),
            }
            for code, title in words["reforms"].items()
        ],
        "reform": state.get("reform"),
        "referendum": state.get("referendum"),
        "question_cost": war_reforms.QUESTION_COST,
        "create_cost": war_orgs.CREATE_COST,
        "bonuses": war_orgs.BONUSES,
        "glossary": theme["glossary"],
        "constitution": constitution_view(data, theme),
        "official_url": constitution.source_of(me)
        if data["setting"] == WORLD else "",
        "vote_costs": VOTE_COSTS,
        "charter_cost": CHARTER_COST,
        "advisors": advisors.team(data, theme),
        "quests": genre_quests.view(
            data["sides"][me]["state"], data["setting"]
        ),
        "grand": grand.view(
            grand_state(data), data["setting"], theme
        ),
        "guide": realm_guide.build(data, theme),
        "reality": realm_history.reference(
            me, data["sides"], today(data), theme["orgs"]
        ) if data["setting"] == WORLD else {},
        "wars": [
            {"code": code, "name": name(code)} for code in data["sides"]
            if code != me and at_war(world, me, code)
        ],
        "log": data["log"][-25:],
    }


def describe(data):
    """Краткая сводка для ИИ-рассказчика."""

    sync_history(data)
    theme = theme_for(data)
    world = data["world"]
    me = data["country"]
    state = data["sides"][me]["state"]
    power = government(data, theme)
    catalogue = war_orgs.catalogue(world, theme)
    lines = [
        f"Сторона игрока: {data['sides'][me]['name']}. "
        f"Эпоха: {power['era']}. Порядок власти: {power['form']}.",
    ]

    if power.get("parliament"):
        lines.append(
            f"Глава: {power['head']}; законодатель: {power['parliament']}; "
            f"основной закон: {power['law']}."
        )

    lines.append("Членство: " + (", ".join(
        org["name"] for key, org in catalogue.items()
        if me in war_orgs.members(world, key)
    ) or "нет") + ".")
    lines.append("Договоры: " + (", ".join(
        f"{war_world.TREATIES[t['kind']]} с "
        f"{data['sides'][next(c for c in t['sides'] if c != me)]['name']}"
        for t in world["treaties"] if me in t["sides"]
    ) or "нет") + ".")
    if data["setting"] == WORLD:
        real = realm_history.reference(
            me, data["sides"], today(data), theme["orgs"]
        )
        lines.append("Как было на самом деле на эту дату: "
                     + " ".join(real["diplomacy"][:8] + real["army"][:4]))

    enemies = [
        side["name"] for code, side in data["sides"].items()
        if code != me and at_war(world, me, code)
    ]

    if enemies:
        lines.append("Идёт война с: " + ", ".join(enemies) + ".")

    stock = state.get("grand")

    if stock:
        words = grand.names(data["setting"])
        done = ", ".join(
            grand.focus_title(state, data["setting"], code) for code in stock["done"]
        )
        lines.append(
            f"{words['build']['civ']}: {stock['civ']}, "
            f"{words['build']['mil']}: {stock['mil']}, "
            f"{words['draft'][stock['draft']]}, поддержка "
            f"{stock['support']}%."
            + (f" Курс страны: {done}." if done else "")
        )

    lines.append(", ".join(
        f"{theme['stats'][key]} {state[key]}" for key in STATS
    ) + f"; {theme['money']} {state['funds']}.")

    if data["bills"]:
        lines.append("Свои акты: " + "; ".join(
            f"{b['title']}: {b['text'][:100]}" for b in data["bills"][-6:]
        ))

    changed = [
        f"{key[2:]}: {text[:100]}"
        for key, text in data.get("texts", {}).items()
        if key.startswith("c:")
    ]

    if changed:
        lines.append("Изменения основного закона: " + "; ".join(changed[-4:]))

    if data["log"]:
        lines.append("Недавно: " + " ".join(data["log"][-6:]))

    return "\n".join(lines)[:SUMMARY_LIMIT]


def summary(story_id):
    """Сводка для хода. Любая ошибка не должна мешать игре."""

    try:
        ensure_schema()

        with db() as conn:
            data = load(conn, story_id)
            story = conn.execute(
                "SELECT * FROM rpg_stories WHERE id = %s", (story_id,),
            ).fetchone()

            if story:
                hero = story_hero(conn, story)

                if data:
                    follow(data, story["game_time"])
                    take_side(data, hero)
                else:
                    # ИИ знает страну героя ещё до открытия карты.
                    data = start_from_story(story, hero)

        return describe(data) if data else ""
    except Exception as error:
        logger.warning("Сводка государства: %s", type(error).__name__)

        return ""
