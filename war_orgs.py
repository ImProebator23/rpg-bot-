"""Международные организации, право и суд для политики и истории.

Только расчёты, без базы и сети. Составы — среди сторон игры, на конец 2026.
"""

MAX_LEVEL = 5
CREATE_COST = 80
MAX_OWN = 2
COURT_FINE = 50
ENTRY_ROLL = 11

BONUSES = {
    "income": "доход +3 за уровень",
    "defense": "оборона +4% за уровень",
    "intel": "разведка: +1 к кубику на уровнях 2–3, +2 на 4–5",
    "stability": "стабильность +1 за ход с уровня 2",
    "prestige": "авторитет +1 за ход с уровня 2",
}

EUROPE = ("uk", "fr", "de", "ua", "tr", "custom")
NOBODY = ("custom",)


def _org(code, name, group, bonus, members, about, join="vote",
         only=None, pact=False, leave=3):
    """members: стороны игры через пробел, "*" — все, включая свою."""

    return code, {
        "name": name, "group": group, "bonus": bonus,
        "members": members.split(), "about": about, "join": join,
        "only": list(only) if only else None, "pact": pact, "leave": leave,
    }


_EIGHT = "ru us uk cn fr de ua tr custom"
_ALL = "*"

U, S, W, R, J, E, N = (
    "Всеобщие", "Специализированные учреждения", "Безопасность и союзы",
    "Региональные и политические", "Суд и правопорядок",
    "Экономика и финансы", "Неправительственные",
)

POLITICS_ORGS = dict((
    _org("un", "ООН", U, "prestige", _ALL,
         "193 государства. Мир, безопасность, международное право. Органы: "
         "Совет Безопасности, Генассамблея, Секретариат, МС ООН, ЭКОСОС.",
         join="open", leave=20),
    _org("unicef", "ЮНИСЕФ", U, "prestige", _ALL,
         "Детский фонд ООН.", join="open"),
    _org("unhcr", "УВКБ ООН", U, "stability", _ALL,
         "Агентство по делам беженцев.", join="open"),
    _org("who", "ВОЗ", S, "stability", "ru uk cn fr de ua tr custom",
         "Здравоохранение и пандемии. США и Аргентина вышли в 2026 году.",
         join="open"),
    _org("unesco", "ЮНЕСКО", S, "prestige", "ru uk cn fr de ua tr custom",
         "Образование, наука, культура. США выходят с 31.12.2026.",
         join="open"),
    _org("fao", "ФАО", S, "stability", _ALL,
         "Продовольствие и сельское хозяйство.", join="open"),
    _org("ilo", "МОТ", S, "stability", _ALL,
         "Трудовые стандарты и права работников.", join="open"),
    _org("icao", "ИКАО", S, "income", _ALL,
         "Правила и безопасность гражданской авиации.", join="open"),
    _org("imo", "ИМО", S, "income", _ALL,
         "Торговое судоходство и безопасность на море.", join="open"),
    _org("upu", "Всемирный почтовый союз", S, "income", _ALL,
         "Единые правила международной почты.", join="open"),
    _org("itu", "МСЭ", S, "intel", _ALL,
         "Радиочастоты, орбиты, стандарты связи.", join="open"),
    _org("wipo", "ВОИС", S, "income", _ALL,
         "Авторские права и патенты.", join="open"),
    _org("wmo", "ВМО", S, "defense", _ALL,
         "Обмен данными о погоде и климате.", join="open"),
    _org("iaea", "МАГАТЭ", S, "prestige", _ALL,
         "Мирный атом и контроль нераспространения.", join="open"),
    _org("opcw", "ОЗХО", S, "defense", _ALL,
         "Запрещение химического оружия.", join="open"),
    _org("wco", "Всемирная таможенная организация", S, "income", _ALL,
         "Таможенные стандарты.", join="open"),
    _org("wto", "ВТО", E, "income", _ALL,
         "Правила торговли и торговые споры.", leave=8),
    _org("imf", "МВФ", E, "income", _ALL,
         "Финансовая стабильность и кредиты государствам.", leave=8),
    _org("wb", "Всемирный банк", E, "income", _ALL,
         "Кредиты на развитие.", leave=5),
    _org("g7", "G7", E, "prestige", "us uk fr de",
         "Клуб крупных развитых экономик."),
    _org("g20", "G20", E, "income", "ru us uk cn fr de tr",
         "Крупнейшие экономики мира."),
    _org("brics", "БРИКС", E, "income", "ru cn",
         "11 стран: Бразилия, Россия, Индия, Китай, ЮАР, Иран, Египет, "
         "Эфиопия, ОАЭ, Саудовская Аравия, Индонезия."),
    _org("oecd", "ОЭСР", E, "income", "us uk fr de tr",
         "Экономическое сотрудничество развитых стран."),
    _org("opec", "ОПЕК", E, "income", "",
         "11 экспортёров нефти (ОАЭ вышли в мае 2026)."),
    _org("opecplus", "ОПЕК+", E, "income", "ru",
         "ОПЕК и союзные экспортёры, согласуют добычу."),
    _org("eaeu", "ЕАЭС", E, "income", "ru",
         "Евразийский экономический союз."),
    _org("apec", "АТЭС", E, "income", "ru us cn",
         "Экономика Азиатско-Тихоокеанского региона."),
    _org("fatf", "ФАТФ", E, "intel", "us uk fr de cn tr",
         "Борьба с отмыванием денег. Членство России приостановлено."),
    _org("nato", "НАТО", W, "defense", "us uk fr de tr",
         "32 страны. Нападение на одного касается всех.",
         pact=True, leave=8),
    _org("csto", "ОДКБ", W, "defense", "ru",
         "Россия, Беларусь, Казахстан, Кыргызстан, Таджикистан, Армения "
         "(участие приостановлено).", pact=True, leave=8),
    _org("aukus", "AUKUS", W, "defense", "us uk",
         "США, Британия, Австралия.", pact=True),
    _org("quad", "QUAD", W, "intel", "us",
         "Диалог США, Индии, Японии и Австралии."),
    _org("sco", "ШОС", W, "stability", "ru cn",
         "10 стран Евразии: безопасность и экономика."),
    _org("osce", "ОБСЕ", W, "stability", "ru us uk fr de ua tr",
         "Безопасность и наблюдение за выборами в Европе."),
    _org("eu", "Европейский союз", R, "income", "fr de",
         "27 государств с общими законами, парламентом и судом.",
         only=EUROPE, leave=12),
    _org("coe", "Совет Европы", R, "stability", "uk fr de ua tr",
         "46 стран: права человека и верховенство права.", only=EUROPE),
    _org("cis", "СНГ", R, "stability", "ru",
         "Объединение постсоветских стран."),
    _org("asean", "АСЕАН", R, "income", "",
         "11 стран Юго-Восточной Азии.", only=NOBODY),
    _org("au", "Африканский союз", R, "stability", "",
         "55 государств Африки.", only=NOBODY),
    _org("oas", "Организация американских государств", R, "stability", "us",
         "Страны Америки.", only=("us", "custom")),
    _org("las", "Лига арабских государств", R, "prestige", "",
         "Арабские страны.", only=NOBODY),
    _org("gcc", "ССАГПЗ", R, "income", "",
         "Совет сотрудничества стран Залива.", only=NOBODY),
    _org("mercosur", "МЕРКОСУР", R, "income", "",
         "Общий рынок Южной Америки.", only=NOBODY),
    _org("oic", "Организация исламского сотрудничества", R, "prestige", "tr",
         "Мусульманские страны."),
    _org("turkic", "Организация тюркских государств", R, "prestige", "tr",
         "Тюркоязычные страны."),
    _org("arctic", "Арктический совет", R, "stability", "ru us",
         "Арктические государства."),
    _org("icj", "Международный Суд ООН", J, "prestige", _ALL,
         "Споры между государствами. Дело слушается только с согласия "
         "сторон.", join="open"),
    _org("pca", "Постоянная палата третейского суда", J, "prestige", _ALL,
         "Арбитраж в Гааге.", join="open"),
    _org("icc", "МУС", J, "prestige", "uk fr de ua",
         "Около 125 стран. Судит людей за тягчайшие преступления. Не входит "
         "в систему ООН.", join="open", leave=5),
    _org("echr", "ЕСПЧ", J, "stability", "uk fr de ua tr",
         "Жалобы граждан на государства, 46 стран Совета Европы.",
         only=EUROPE, leave=8),
    _org("interpol", "Интерпол", J, "intel", _ALL,
         "196 стран: розыск, терроризм, киберпреступность, наркотики.",
         join="open"),
    _org("europol", "Европол", J, "intel", "fr de",
         "Полицейское сотрудничество ЕС.", only=EUROPE),
    _org("icrc", "Красный Крест (МККК)", N, "prestige", _ALL,
         "Помощь пострадавшим и соблюдение законов войны.", join="open"),
    _org("ioc", "МОК", N, "prestige", _ALL,
         "Олимпийское движение.", join="open"),
    _org("fifa", "ФИФА", N, "prestige", _ALL,
         "Мировой футбол.", join="open"),
))

_OLD = "russia germany britain france usa japan ottoman china custom"

HISTORY_ORGS = dict((
    _org("concert", "Европейский концерт", U, "stability",
         "russia britain france germany",
         "Великие державы вместе решают судьбы Европы после 1815 года."),
    _org("league", "Лига Наций", U, "prestige", "britain france japan china",
         "Первая всемирная организация мира, с 1920 года.", leave=10),
    _org("holy", "Священный союз", W, "stability", "russia germany",
         "Союз монархов против революций.", pact=True),
    _org("three", "Союз трёх императоров", W, "defense", "russia germany",
         "Согласие монархий.", pact=True),
    _org("entente", "Антанта", W, "defense", "russia britain france",
         "Военно-политическое согласие.", pact=True, leave=8),
    _org("triple", "Тройственный союз", W, "defense", "germany",
         "Германия, Австро-Венгрия, Италия.", pact=True, leave=8),
    _org("hansa", "Ганзейский союз", E, "income", "germany",
         "Союз торговых городов."),
    _org("post", "Всемирный почтовый союз", S, "income", _ALL,
         "С 1874 года.", join="open"),
    _org("telegraph", "Международный телеграфный союз", S, "intel", _ALL,
         "С 1865 года, предшественник МСЭ.", join="open"),
    _org("labour", "Международная организация труда", S, "stability",
         "britain france japan china", "С 1919 года.", join="open"),
    _org("hague", "Гаагская палата третейского суда", J, "prestige", _ALL,
         "Арбитраж между державами с 1899 года.", join="open"),
    _org("pcij", "Палата международного правосудия", J, "prestige",
         "britain france japan china",
         "Суд при Лиге Наций. Дело слушается с согласия сторон.",
         join="open"),
    _org("police", "Комиссия уголовной полиции", J, "intel",
         "france germany", "Предшественник Интерпола, с 1923 года."),
    _org("redcross", "Красный Крест", N, "prestige", _ALL,
         "С 1863 года.", join="open"),
    _org("olympic", "Олимпийский комитет", N, "prestige", _ALL,
         "С 1894 года.", join="open"),
))


def _law(name, parties, about):
    return {"name": name, "parties": parties.split(), "about": about}


_NAMES_ALL = _EIGHT

POLITICS_LAWS = {
    "geneva": _law("Женевские конвенции", _NAMES_ALL,
                   "Защита раненых, пленных и мирных жителей."),
    "npt": _law("Договор о нераспространении ядерного оружия", _NAMES_ALL,
                "Не распространять ядерное оружие, мирный атом под контролем."),
    "unclos": _law("Конвенция по морскому праву", "ru uk cn fr de ua custom",
                   "Воды, шельф, свобода судоходства."),
    "cwc": _law("Конвенция о запрещении химоружия", _NAMES_ALL,
                "Запрет химического оружия."),
    "vienna": _law("Венская конвенция о дипломатических сношениях",
                   _NAMES_ALL, "Неприкосновенность дипломатов."),
    "space": _law("Договор по космосу", _NAMES_ALL,
                  "Космос не принадлежит никому."),
    "genocide": _law("Конвенция о геноциде", _NAMES_ALL,
                     "Предупреждать и наказывать геноцид."),
    "paris": _law("Парижское соглашение по климату",
                  "ru uk cn fr de ua tr custom", "Сокращение выбросов."),
}

_OLD_NAMES = _OLD

HISTORY_LAWS = {
    "vienna1815": _law("Акт Венского конгресса",
                       "russia britain france germany custom",
                       "Границы и равновесие в Европе."),
    "paris1856": _law("Парижская декларация о морской войне",
                      "russia britain france germany ottoman custom",
                      "Запрет каперства, правила блокады."),
    "geneva1864": _law("Женевская конвенция 1864", _OLD_NAMES,
                       "Защита раненых на поле боя."),
    "hague1907": _law("Гаагские конвенции", _OLD_NAMES,
                      "Законы и обычаи войны."),
    "versailles": _law("Устав Лиги Наций", "britain france japan china",
                       "Мирное решение споров."),
}

# Словарь права для интерфейса.
GLOSSARY = (
    ("Право", "все охраняемые государством или сообществом правила: "
     "конституции, законы, указы, решения судов."),
    ("Законодательство", "совокупность письменных нормативных актов."),
    ("Юриспруденция", "наука и практика о законах, судах и правовой "
     "системе."),
    ("Нормативная база", "правила и стандарты одной сферы."),
    ("Международное право", "договоры, конвенции, уставы и резолюции между "
     "государствами и организациями."),
    ("Правовые институты", "организации и органы, которые создают, "
     "применяют и контролируют право."),
    ("Внутреннее право организации", "её регламенты, кадровые и "
     "административные нормы."),
)


# ------------------------------------------------------------
# Состояние в мире
# ------------------------------------------------------------

def catalogue(world, theme):
    """Постоянные организации сеттинга вместе с созданными игроками."""

    return {**theme.get("orgs", {}), **world.get("own", {})}


def ensure(world, theme, codes):
    """Добавляет разделы мира и записывает новые стороны по их статусу."""

    for key, empty in (
        ("members", {}), ("levels", {}), ("own", {}), ("laws", {}),
        ("seeded", []), ("applications", []), ("violations", []),
        ("cases", []), ("bulletin", []),
    ):
        world.setdefault(key, empty)

    if not theme.get("orgs"):
        return

    for code in codes:
        if code in world["seeded"]:
            continue

        world["seeded"].append(code)

        for key, org in theme["orgs"].items():
            if code in org["members"] or (
                "*" in org["members"] and code != ""
            ):
                world["members"].setdefault(key, []).append(code)

        for key, law in theme.get("laws", {}).items():
            if code in law["parties"]:
                world["laws"].setdefault(key, []).append(code)


def forget(world, code):
    """Сторона покидает партию."""

    for group in ("members", "laws"):
        for names in world.get(group, {}).values():
            if code in names:
                names.remove(code)

    for key in [k for k, o in world.get("own", {}).items()
                if o["head"] == code]:
        del world["own"][key]
        world["members"].pop(key, None)

    if code in world.get("seeded", []):
        world["seeded"].remove(code)

    for name in ("applications", "violations", "cases"):
        world[name] = [
            item for item in world.get(name, [])
            if code not in (item.get("by"), item.get("against"))
        ]


def members(world, key):
    return world.get("members", {}).get(key, [])


def level(world, key):
    return world.get("levels", {}).get(key, 1)


def bonus(world, theme, code, kind):
    """Лучший уровень нужной пользы среди организаций стороны (не складывается)."""

    return max((
        level(world, key)
        for key, org in catalogue(world, theme).items()
        if org["bonus"] == kind and code in members(world, key)
    ), default=0)


def defenders(world, theme, victim, attacker):
    """Кто обязан помочь: соратники по оборонным союзам."""

    found = set()

    for key, org in catalogue(world, theme).items():
        names = members(world, key)

        if org["pact"] and victim in names:
            found.update(names)

    return found - {victim, attacker}


def shared_pacts(world, theme, first, second):
    return [
        org["name"]
        for key, org in catalogue(world, theme).items()
        if org["pact"]
        and first in members(world, key)
        and second in members(world, key)
    ]


# ------------------------------------------------------------
# Действия
# ------------------------------------------------------------

class OrgError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def announce(world, text):
    world["bulletin"] = (world.get("bulletin", []) + [text])[-30:]


def shift(player, stat, delta):
    state = player["state"]
    state[stat] = max(0, min(100, state[stat] + delta))


def pay(player, cost, money):
    if player["state"].get("funds", 0) < cost:
        raise OrgError("NO_FUNDS", f"Не хватает: нужно {cost} ({money}).")

    player["state"]["funds"] -= cost


def admit(world, key, code, name, org_name):
    world["members"].setdefault(key, []).append(code)
    announce(world, f"🤝 {name} вступает: {org_name}.")


ACTIONS = (
    "org_join", "org_leave", "org_accept", "org_reject", "org_upgrade",
    "org_dissolve", "law_join", "law_leave", "sue", "court_accept",
    "court_reject",
)


def act(world, theme, me, action, target, key, players):
    """Действия с организациями, правом и судом. players: {код: строка}."""

    if not theme.get("orgs"):
        raise OrgError("NO_ORGS", "В этом сеттинге нет организаций.")

    if action in ("sue", "court_accept", "court_reject"):
        return court(
            world, theme["labels"]["court"], me, action, target, players
        )

    name = players[me]["name"]

    if action in ("law_join", "law_leave"):
        law = theme["laws"].get(key)

        if not law:
            raise OrgError("UNKNOWN_LAW", "Такого договора нет.")

        parties = world["laws"].setdefault(key, [])

        if action == "law_join" and me not in parties:
            parties.append(me)
            shift(players[me], "prestige", 3)
            announce(world, f"📜 {name} присоединяется: {law['name']}.")
        elif action == "law_leave" and me in parties:
            parties.remove(me)
            shift(players[me], "prestige", -8)
            announce(world, f"📜 {name} выходит: {law['name']} (авторитет −8).")
        return

    org = catalogue(world, theme).get(key)

    if not org:
        raise OrgError("UNKNOWN_ORG", "Такой организации нет.")

    names = world["members"].setdefault(key, [])
    request = {"org": key, "by": target}

    if action == "org_join":
        if me in names:
            raise OrgError("ALREADY_MEMBER", "Ты уже участник.")
        if org["only"] and me not in org["only"]:
            raise OrgError("WRONG_REGION", "Сторона не подходит по географии.")

        if org["join"] == "open":
            admit(world, key, me, name, org["name"])
        elif {"org": key, "by": me} not in world["applications"]:
            world["applications"].append({"org": key, "by": me})
            announce(world, f"📨 {name} подаёт заявку: {org['name']}.")
        return

    if action in ("org_accept", "org_reject"):
        if request not in world["applications"]:
            raise OrgError("NO_APPLICATION", "Такой заявки нет.")

        allowed = [org["head"]] if "head" in org else names

        if me not in allowed:
            raise OrgError("NOT_ALLOWED", "Решают участники организации.")

        if action == "org_reject":
            world["applications"].remove(request)
            announce(world, f"⛔ Заявка отклонена: {org['name']}.")
            return

        votes = world.setdefault("approvals", {})
        ballot = f"{key}:{target}"
        yes = set(votes.get(ballot, [])) | {me}
        votes[ballot] = sorted(yes)

        # Как в НАТО и ЕС: нужны голоса всех участников-игроков.
        if {code for code in allowed if code in players} <= yes:
            world["applications"].remove(request)
            votes.pop(ballot, None)
            admit(world, key, target, players[target]["name"], org["name"])
        return

    if me not in names:
        raise OrgError("NOT_MEMBER", "Сначала вступи в организацию.")

    if action == "org_leave":
        names.remove(me)
        shift(players[me], "prestige", -org["leave"])
        announce(
            world,
            f"🚪 {name} выходит: {org['name']} (авторитет −{org['leave']}).",
        )

        if org.get("head") == me:
            del world["own"][key]
            world["members"].pop(key, None)
    elif action == "org_upgrade":
        current = level(world, key)

        if current >= MAX_LEVEL:
            raise OrgError("MAX_LEVEL", "Уже высший уровень.")

        pay(players[me], 40 * current, theme["money"])
        world["levels"][key] = current + 1
        announce(
            world,
            f"📈 {name} усиливает: {org['name']}, уровень {current + 1}.",
        )
    elif action == "org_dissolve":
        if org.get("head") != me:
            raise OrgError("NOT_ALLOWED", "Распустить может только основатель.")

        del world["own"][key]
        world["members"].pop(key, None)
        world["levels"].pop(key, None)
        announce(world, f"💥 {name} распускает: {org['name']}.")
    else:
        raise OrgError("UNKNOWN_ACTION", "Неизвестное действие.")


def create(world, theme, me, title, kind, about, pact, players):
    if not theme.get("orgs"):
        raise OrgError("NO_ORGS", "В этом сеттинге нельзя создать организацию.")

    title = " ".join(title.split())[:40]
    about = " ".join(about.split())[:200]

    if len(title) < 3:
        raise OrgError("NAME_REQUIRED", "Название: минимум 3 знака.")
    if kind not in BONUSES:
        raise OrgError("UNKNOWN_BONUS", "Выбери направление организации.")
    if any(o["name"].lower() == title.lower()
           for o in catalogue(world, theme).values()):
        raise OrgError("NAME_TAKEN", "Такая организация уже есть.")
    if sum(o["head"] == me for o in world["own"].values()) >= MAX_OWN:
        raise OrgError("TOO_MANY", f"Не больше {MAX_OWN} своих организаций.")

    pay(players[me], CREATE_COST, theme["money"])
    number = 1

    while f"own{number}" in world["own"]:
        number += 1

    key = f"own{number}"
    world["own"][key] = {
        "name": title, "group": "Созданные игроками", "bonus": kind,
        "members": [], "about": about, "join": "vote", "only": None,
        "pact": bool(pact), "leave": 3, "head": me,
    }
    world["members"][key] = [me]
    world["levels"][key] = 1
    world["applications"] = [
        a for a in world["applications"] if a["org"] != key
    ]
    announce(world, f"🆕 {players[me]['name']} основывает: {title}.")


def court(world, title, me, action, target, players):
    """Суд жанра: иск по факту нападения или нарушения договора."""

    if target == me or target not in players:
        raise OrgError("UNKNOWN_SIDE", "Такой стороны в партии нет.")

    if action == "sue":
        fact = {"by": me, "against": target}
        offence = {"by": target, "against": me}

        if offence not in world["violations"]:
            raise OrgError("NO_GROUNDS", "Нет оснований: сторона не нападала "
                                         "на тебя и не нарушала договор.")
        if fact in world["cases"]:
            raise OrgError("CASE_OPEN", "Иск уже подан.")

        world["cases"].append(fact)
        announce(
            world,
            f"⚖️ {title}: {players[me]['name']} подаёт иск против стороны "
            f"{players[target]['name']}.",
        )
        return

    case = {"by": target, "against": me}

    if case not in world["cases"]:
        raise OrgError("NO_CASE", "Такого дела нет.")

    world["cases"].remove(case)
    world["violations"].remove({"by": me, "against": target})
    mine, theirs = players[me], players[target]

    if action == "court_accept":
        fine = min(COURT_FINE, max(0, mine["state"].get("funds", 0)))
        mine["state"]["funds"] = mine["state"].get("funds", 0) - fine
        theirs["state"]["funds"] = theirs["state"].get("funds", 0) + fine
        shift(mine, "prestige", -3)
        announce(
            world,
            f"⚖️ {title}: {mine['name']} выплачивает {fine} стороне "
            f"{theirs['name']}.",
        )
    else:
        shift(mine, "prestige", -15)
        announce(
            world,
            f"⚖️ {title}: {mine['name']} не признаёт его по иску стороны "
            f"{theirs['name']}: авторитет −15.",
        )


def violation(world, offender, victim):
    fact = {"by": offender, "against": victim}

    if "violations" in world and fact not in world["violations"]:
        world["violations"].append(fact)


def turn_step(world, theme, turn, players, die, events):
    """В конце хода: заявки без участников-игроков и ежеходная польза."""

    if not theme.get("orgs"):
        return

    for request in list(world.get("applications", [])):
        org = catalogue(world, theme).get(request["org"])
        code = request["by"]

        if not org or code not in players:
            world["applications"].remove(request)
            continue

        if "head" in org or any(
            c in players for c in members(world, request["org"])
        ):
            continue

        world["applications"].remove(request)
        roll = die(f"entry:{request['org']}:{code}:{turn}")
        roll += (players[code]["state"]["prestige"] - 50) // 10

        if roll >= ENTRY_ROLL:
            admit(world, request["org"], code, players[code]["name"],
                  org["name"])
        else:
            announce(
                world,
                f"⛔ {org['name']} отклоняет заявку: {players[code]['name']}.",
            )

    for code, player in players.items():
        for kind in ("stability", "prestige"):
            if bonus(world, theme, code, kind) >= 2:
                shift(player, kind, 1)

    events.extend(world.get("bulletin", []))
    world["bulletin"] = []
