from dataclasses import dataclass


CATALOG_VERSION = 1

RARITIES = {
    "common": {
        "title": "Обычное",
        "color": "#A9B4C7",
        "points": 10,
    },
    "uncommon": {
        "title": "Необычное",
        "color": "#53D6A0",
        "points": 25,
    },
    "rare": {
        "title": "Редкое",
        "color": "#629EFF",
        "points": 50,
    },
    "epic": {
        "title": "Эпическое",
        "color": "#B69AFF",
        "points": 100,
    },
    "legendary": {
        "title": "Легендарное",
        "color": "#E8C77A",
        "points": 250,
    },
}


CATEGORIES = {
    "journey": "Путешествие",
    "stories": "Истории",
    "characters": "Персонажи",
    "relationships": "Отношения",
    "inventory": "Инвентарь",
    "quests": "Задания",
    "time": "Игровое время",
    "exploration": "Исследование",
    "special": "Особые достижения",
}


@dataclass(frozen=True, slots=True)
class Achievement:
    code: str
    title: str
    description: str
    category: str
    rarity: str
    metric: str
    target: int
    icon: str
    secret: bool = False

    @property
    def points(self):
        return RARITIES[self.rarity]["points"]


ACHIEVEMENTS = (
    Achievement(
        "first_step",
        "Первый шаг",
        "Сделайте первый игровой ход.",
        "journey", "common",
        "total_turns", 1, "👣",
    ),
    Achievement(
        "journey_10",
        "Путь начинается",
        "Сделайте 10 игровых ходов.",
        "journey", "common",
        "total_turns", 10, "🛤️",
    ),
    Achievement(
        "journey_50",
        "Искатель приключений",
        "Сделайте 50 игровых ходов.",
        "journey", "uncommon",
        "total_turns", 50, "🧭",
    ),
    Achievement(
        "journey_100",
        "Опытный путешественник",
        "Сделайте 100 игровых ходов.",
        "journey", "rare",
        "total_turns", 100, "🗺️",
    ),
    Achievement(
        "journey_500",
        "Странник",
        "Сделайте 500 игровых ходов.",
        "journey", "epic",
        "total_turns", 500, "🌍",
    ),
    Achievement(
        "journey_1000",
        "Тысяча решений",
        "Сделайте 1000 игровых ходов.",
        "journey", "legendary",
        "total_turns", 1000, "👑",
    ),
    Achievement(
        "journey_5000",
        "Бесконечный путь",
        "Сделайте 5000 игровых ходов.",
        "journey", "legendary",
        "total_turns", 5000, "♾️",
        True,
    ),
    Achievement(
        "first_story",
        "Чистый лист",
        "Создайте первую историю.",
        "stories", "common",
        "total_stories", 1, "📖",
    ),
    Achievement(
        "stories_5",
        "Автор судеб",
        "Создайте 5 историй или сюжетных веток.",
        "stories", "uncommon",
        "total_stories", 5, "📚",
    ),
    Achievement(
        "stories_20",
        "Создатель миров",
        "Создайте 20 историй или сюжетных веток.",
        "stories", "rare",
        "total_stories", 20, "🌌",
    ),
    Achievement(
        "first_branch",
        "А что, если?",
        "Создайте альтернативную сюжетную ветку.",
        "stories", "uncommon",
        "branches", 1, "🔀",
    ),
    Achievement(
        "branches_3",
        "Переплетение судеб",
        "Имейте 3 сюжетные ветки одновременно.",
        "stories", "rare",
        "branches", 3, "🌳",
    ),
    Achievement(
        "long_story",
        "Большая история",
        "Достигните 100 ходов в одной истории.",
        "stories", "rare",
        "longest_story", 100, "📜",
    ),
    Achievement(
        "saga",
        "Настоящая сага",
        "Достигните 500 ходов в одной истории.",
        "stories", "legendary",
        "longest_story", 500, "🏛️",
    ),
    Achievement(
        "first_npc",
        "Знакомство",
        "Встретьте первого персонажа.",
        "characters", "common",
        "characters", 1, "👤",
    ),
    Achievement(
        "characters_5",
        "Круг знакомых",
        "Соберите 5 персонажей в одной истории.",
        "characters", "uncommon",
        "characters", 5, "👥",
    ),
    Achievement(
        "characters_20",
        "Многолюдный мир",
        "Соберите 20 персонажей в одной истории.",
        "characters", "rare",
        "characters", 20, "🏙️",
    ),
    Achievement(
        "characters_50",
        "Целая вселенная",
        "Соберите 50 персонажей в одной истории.",
        "characters", "epic",
        "characters", 50, "🌐",
    ),
    Achievement(
        "trust_25",
        "Первые признаки доверия",
        "Достигните 25 единиц доверия персонажа.",
        "relationships", "uncommon",
        "max_trust", 25, "🤝",
    ),
    Achievement(
        "trust_75",
        "Надёжный союзник",
        "Достигните 75 единиц доверия персонажа.",
        "relationships", "rare",
        "max_trust", 75, "🛡️",
    ),
    Achievement(
        "trust_100",
        "Безграничное доверие",
        "Достигните максимального доверия персонажа.",
        "relationships", "epic",
        "max_trust", 100, "💎",
    ),
    Achievement(
        "respect_75",
        "Заслуженное уважение",
        "Достигните 75 единиц уважения персонажа.",
        "relationships", "rare",
        "max_respect", 75, "🎖️",
    ),
    Achievement(
        "affection_50",
        "Дорогое сердцу",
        "Достигните 50 единиц привязанности.",
        "relationships", "rare",
        "max_affection", 50, "💜",
    ),
    Achievement(
        "affection_100",
        "Неразрывная связь",
        "Достигните максимальной привязанности.",
        "relationships", "legendary",
        "max_affection", 100, "💞",
        True,
    ),
    Achievement(
        "hostility_100",
        "Заклятый враг",
        "Достигните максимальной враждебности персонажа.",
        "relationships", "epic",
        "max_hostility", 100, "⚔️",
        True,
    ),
    Achievement(
        "first_item",
        "Первая находка",
        "Получите первый предмет.",
        "inventory", "common",
        "inventory_slots", 1, "📦",
    ),
    Achievement(
        "inventory_10",
        "Всё своё ношу с собой",
        "Займите 10 ячеек инвентаря.",
        "inventory", "uncommon",
        "inventory_slots", 10, "🎒",
    ),
    Achievement(
        "inventory_50",
        "Коллекционер",
        "Займите 50 ячеек инвентаря.",
        "inventory", "epic",
        "inventory_slots", 50, "🧳",
    ),
    Achievement(
        "first_quest",
        "Новая цель",
        "Получите первое задание.",
        "quests", "common",
        "quests_total", 1, "🎯",
    ),
    Achievement(
        "complete_quest",
        "Дело сделано",
        "Выполните первое задание.",
        "quests", "uncommon",
        "quests_completed", 1, "✅",
    ),
    Achievement(
        "complete_10",
        "Человек дела",
        "Выполните 10 заданий в одной истории.",
        "quests", "rare",
        "quests_completed", 10, "🏆",
    ),
    Achievement(
        "complete_50",
        "Мастер приключений",
        "Выполните 50 заданий в одной истории.",
        "quests", "legendary",
        "quests_completed", 50, "🏅",
    ),
    Achievement(
        "game_day",
        "День из жизни",
        "Проживите 24 игровых часа в одной истории.",
        "time", "common",
        "game_minutes", 1440, "☀️",
    ),
    Achievement(
        "game_week",
        "Семь дней",
        "Проживите неделю в одной истории.",
        "time", "uncommon",
        "game_minutes", 10080, "📅",
    ),
    Achievement(
        "game_month",
        "Тридцать дней",
        "Проживите 30 дней в одной истории.",
        "time", "rare",
        "game_minutes", 43200, "🌙",
    ),
    Achievement(
        "game_year",
        "Год спустя",
        "Проживите 365 дней в одной истории.",
        "time", "legendary",
        "game_minutes", 525600, "⌛",
    ),
    Achievement(
        "first_event",
        "Мир не стоит на месте",
        "Дождитесь первого запланированного события.",
        "exploration", "common",
        "events_completed", 1, "🔔",
    ),
    Achievement(
        "events_20",
        "Свидетель эпохи",
        "Переживите 20 событий в одной истории.",
        "exploration", "rare",
        "events_completed", 20, "🕰️",
    ),
    Achievement(
        "first_save",
        "Точка возврата",
        "Создайте ручное сохранение.",
        "special", "common",
        "manual_savepoints", 1, "💾",
    ),
    Achievement(
        "bookmarks_10",
        "Хранитель воспоминаний",
        "Добавьте 10 сообщений в закладки одной истории.",
        "special", "epic",
        "bookmarks", 10, "🔖",
        True,
    ),
)


METRICS = frozenset(
    achievement.metric
    for achievement in ACHIEVEMENTS
)


def validate_catalog():
    codes = set()

    for achievement in ACHIEVEMENTS:
        if achievement.code in codes:
            raise ValueError(
                f"Duplicate achievement: {achievement.code}"
            )

        if achievement.rarity not in RARITIES:
            raise ValueError("Invalid rarity")

        if achievement.category not in CATEGORIES:
            raise ValueError("Invalid category")

        if not achievement.code.isidentifier():
            raise ValueError("Invalid achievement code")

        if not achievement.title.strip():
            raise ValueError("Empty achievement title")

        if not achievement.description.strip():
            raise ValueError("Empty achievement description")

        if (
            type(achievement.target) is not int
            or achievement.target <= 0
        ):
            raise ValueError("Invalid achievement target")

        if type(achievement.secret) is not bool:
            raise ValueError("Invalid secret flag")

        codes.add(achievement.code)

    return True


validate_catalog()


ACHIEVEMENT_INDEX = {
    achievement.code: achievement
    for achievement in ACHIEVEMENTS
}


def get_achievement(code):
    if not isinstance(code, str):
        return None

    return ACHIEVEMENT_INDEX.get(code)


def get_catalog_info():
    return {
        "version": CATALOG_VERSION,
        "total": len(ACHIEVEMENTS),
        "secret": sum(
            achievement.secret
            for achievement in ACHIEVEMENTS
        ),
        "maximum_points": sum(
            achievement.points
            for achievement in ACHIEVEMENTS
        ),
        "categories": dict(CATEGORIES),
        "rarities": {
            key: dict(value)
            for key, value in RARITIES.items()
        },
    }
