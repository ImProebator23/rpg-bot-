from datetime import datetime, timedelta

from database import db
from scene import format_duration
from stories import StoryError, require_story


MONTHS = (
    "января", "февраля", "марта", "апреля",
    "мая", "июня", "июля", "августа",
    "сентября", "октября", "ноября", "декабря",
)

WEEKDAYS = (
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
)

MAX_GAME_MINUTES = 9223372036854775807


class ClockError(StoryError):
    pass


def validate_minutes(value: int) -> int:
    if (
        type(value) is not int
        or value < 0
        or value > MAX_GAME_MINUTES
    ):
        raise ClockError(
            "INVALID_GAME_TIME",
            "Некорректное игровое время.",
        )

    return value


def create_datetime(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
) -> datetime:
    values = (year, month, day, hour, minute)

    if any(type(value) is not int for value in values):
        raise ClockError(
            "INVALID_DATE",
            "Дата должна состоять из целых чисел.",
        )

    try:
        return datetime(year, month, day, hour, minute)
    except (ValueError, OverflowError):
        raise ClockError(
            "INVALID_DATE",
            "Несуществующая дата или время.",
        ) from None


def parse_datetime(value: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ClockError(
            "INVALID_DATE",
            "Дата не указана.",
        )

    formats = (
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M",
        "%d.%m.%Y",
        "%Y-%m-%d",
    )

    for date_format in formats:
        try:
            return datetime.strptime(
                value.strip(),
                date_format,
            )
        except ValueError:
            continue

    raise ClockError(
        "INVALID_DATE_FORMAT",
        "Неверный формат игровой даты.",
    )


def advance_datetime(start: datetime, minutes: int) -> datetime:
    if not isinstance(start, datetime):
        raise ClockError(
            "INVALID_DATE",
            "Некорректная начальная дата.",
        )

    minutes = validate_minutes(minutes)

    try:
        return start + timedelta(minutes=minutes)
    except OverflowError:
        raise ClockError(
            "DATE_OVERFLOW",
            "Дата выходит за пределы календаря.",
        ) from None


def get_day_period(hour: int) -> str:
    if type(hour) is not int or not 0 <= hour <= 23:
        raise ClockError(
            "INVALID_HOUR",
            "Некорректный час.",
        )

    if hour < 5:
        return "Ночь"

    if hour < 8:
        return "Раннее утро"

    if hour < 12:
        return "Утро"

    if hour < 17:
        return "День"

    if hour < 22:
        return "Вечер"

    return "Ночь"


def get_season(month: int, southern: bool = False) -> str:
    if type(month) is not int or not 1 <= month <= 12:
        raise ClockError(
            "INVALID_MONTH",
            "Некорректный месяц.",
        )

    if type(southern) is not bool:
        raise ClockError(
            "INVALID_HEMISPHERE",
            "Некорректное полушарие.",
        )

    if southern:
        month = (month + 5) % 12 + 1

    if month in (12, 1, 2):
        return "Зима"

    if month in (3, 4, 5):
        return "Весна"

    if month in (6, 7, 8):
        return "Лето"

    return "Осень"


def format_game_date(value: datetime) -> str:
    return (
        f"{value.day} {MONTHS[value.month - 1]} "
        f"{value.year} года, "
        f"{value.hour:02d}:{value.minute:02d}"
    )


def describe_datetime(
    value: datetime,
    southern: bool = False,
) -> dict:
    return {
        "iso": value.isoformat(timespec="minutes"),
        "formatted": format_game_date(value),
        "year": value.year,
        "month": value.month,
        "day": value.day,
        "hour": value.hour,
        "minute": value.minute,
        "weekday": WEEKDAYS[value.weekday()],
        "period": get_day_period(value.hour),
        "season": get_season(value.month, southern),
    }


def calculate_deadline(
    current_minutes: int,
    delay_minutes: int,
) -> int:
    current_minutes = validate_minutes(current_minutes)
    delay_minutes = validate_minutes(delay_minutes)

    return validate_minutes(
        current_minutes + delay_minutes
    )


def get_countdown(
    current_minutes: int,
    target_minutes: int,
) -> dict:
    current_minutes = validate_minutes(current_minutes)
    target_minutes = validate_minutes(target_minutes)

    difference = target_minutes - current_minutes

    if difference > 0:
        status = "upcoming"
        text = format_duration(difference)

    elif difference == 0:
        status = "now"
        text = "Событие наступило"

    else:
        status = "overdue"
        text = f"Прошло: {format_duration(abs(difference))}"

    return {
        "status": status,
        "remaining_minutes": max(0, difference),
        "overdue_minutes": max(0, -difference),
        "text": text,
        "is_due": difference <= 0,
    }


def get_elapsed_time(minutes: int) -> dict:
    minutes = validate_minutes(minutes)

    days, remainder = divmod(minutes, 1440)
    hours, remaining = divmod(remainder, 60)

    return {
        "total_minutes": minutes,
        "days": days,
        "hours": hours,
        "minutes": remaining,
        "formatted": (
            format_duration(minutes)
            if minutes
            else "Начало истории"
        ),
    }


def build_calendar(
    start_date: str,
    elapsed_minutes: int,
    southern: bool = False,
) -> dict:
    start = parse_datetime(start_date)
    current = advance_datetime(start, elapsed_minutes)

    return {
        "start": describe_datetime(start, southern),
        "current": describe_datetime(current, southern),
        "elapsed": get_elapsed_time(elapsed_minutes),
    }


def get_story_clock(user_id: int, story_id) -> dict:
    with db() as conn:
        story = require_story(conn, user_id, story_id)

    settings = story.get("world_settings") or {}
    state = story.get("world_state") or {}

    result = {
        "game_time": story["game_time"],
        "game_minutes": story["game_minutes"],
        "location": story["current_location"],
        "turn_number": story["total_turns"],
        "elapsed": get_elapsed_time(story["game_minutes"]),
        "calendar": None,
        "next_event": state.get("next_event"),
        "minutes_to_event": state.get("minutes_to_event"),
    }

    start_date = settings.get("calendar_start")

    if start_date:
        result["calendar"] = build_calendar(
            start_date,
            story["game_minutes"],
            southern=settings.get("southern_hemisphere") is True,
        )

    return result
