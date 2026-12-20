import re
from datetime import datetime, timedelta

from game_clock import (
    describe_datetime,
    get_countdown,
    get_elapsed_time,
)
from stories import StoryError


CALENDAR_VERSION = 1

MAX_YEAR = 9999
MIN_YEAR = 1

MAX_ELAPSED_MINUTES = 52_560_000
MAX_TOTAL_MINUTES = 9_223_372_036_854_775_807

DEFAULT_HOUR = 0
DEFAULT_MINUTE = 0

MONTH_NAMES = {
    "января": 1,
    "февраля": 2,
    "марта": 3,
    "апреля": 4,
    "мая": 5,
    "июня": 6,
    "июля": 7,
    "августа": 8,
    "сентября": 9,
    "октября": 10,
    "ноября": 11,
    "декабря": 12,
}

MONTH_PATTERN = "|".join(MONTH_NAMES)

START_PATTERN = re.compile(
    r"^\s*(?:"
    r"начинай(?:те)?(?:\s+(?:игру|историю))?"
    r"|начать(?:\s+(?:игру|историю))?"
    r"|начало(?:\s+(?:игры|истории))?"
    r"|дата\s+начала"
    r"|старт"
    r")\s*[:\-—]?\s*",
    re.IGNORECASE,
)

YEAR_FIRST_PATTERN = re.compile(
    rf"^(?P<year>\d{{1,4}})\s*"
    rf"(?:год(?:а|у)?|г\.?)"
    rf"[\s,;]+"
    rf"(?P<day>\d{{1,2}})\s+"
    rf"(?P<month>{MONTH_PATTERN})"
    rf"(?!\w)",
    re.IGNORECASE,
)

DAY_FIRST_PATTERN = re.compile(
    rf"^(?P<day>\d{{1,2}})\s+"
    rf"(?P<month>{MONTH_PATTERN})\s+"
    rf"(?P<year>\d{{1,4}})"
    rf"(?:\s*(?:год(?:а|у)?|г\.?))?"
    rf"(?!\w)",
    re.IGNORECASE,
)

NUMERIC_PATTERN = re.compile(
    r"^(?P<day>\d{1,2})\."
    r"(?P<month>\d{1,2})\."
    r"(?P<year>\d{1,4})(?!\d)"
)

ISO_PATTERN = re.compile(
    r"^(?P<year>\d{4})-"
    r"(?P<month>\d{1,2})-"
    r"(?P<day>\d{1,2})(?!\d)"
)

TIME_PATTERN = re.compile(
    r"^(?:[Tt]|[\s,;]+(?:в\s+)?)"
    r"(?P<hour>\d{1,2}):"
    r"(?P<minute>\d{2})"
    r"(?![\d:])",
    re.IGNORECASE,
)

INVALID_TIME_PATTERN = re.compile(
    r"^(?:[Tt]|[\s,;]+(?:в\s+)?)"
    r"\d+\s*:",
    re.IGNORECASE,
)

DATE_PATTERNS = (
    YEAR_FIRST_PATTERN,
    DAY_FIRST_PATTERN,
    NUMERIC_PATTERN,
    ISO_PATTERN,
)


class CalendarEngineError(StoryError):
    pass


def calendar_error(code, message):
    return CalendarEngineError(code, message, 400)


def validate_integer(value, minimum, maximum, name):
    if (
        type(value) is not int
        or value < minimum
        or value > maximum
    ):
        raise calendar_error(
            "INVALID_CALENDAR_VALUE",
            f"Некорректное значение: {name}.",
        )

    return value


def validate_total_minutes(value):
    return validate_integer(
        value,
        0,
        MAX_TOTAL_MINUTES,
        "игровые минуты",
    )


def validate_elapsed_minutes(value):
    return validate_integer(
        value,
        0,
        MAX_ELAPSED_MINUTES,
        "продолжительность действия",
    )


def validate_hemisphere(southern):
    if type(southern) is not bool:
        raise calendar_error(
            "INVALID_HEMISPHERE",
            "Некорректно указано полушарие.",
        )

    return southern


def create_calendar_date(year, month, day, hour=0, minute=0):
    validate_integer(year, MIN_YEAR, MAX_YEAR, "год")
    validate_integer(month, 1, 12, "месяц")
    validate_integer(day, 1, 31, "день")
    validate_integer(hour, 0, 23, "часы")
    validate_integer(minute, 0, 59, "минуты")

    try:
        return datetime(
            year,
            month,
            day,
            hour,
            minute,
        )

    except ValueError as exc:
        raise calendar_error(
            "INVALID_CALENDAR_DATE",
            "Указанной календарной даты не существует.",
        ) from exc


def serialize_date(value):
    if not isinstance(value, datetime):
        raise calendar_error(
            "INVALID_CALENDAR_DATE",
            "Ожидалась календарная дата.",
        )

    if (
        value.tzinfo is not None
        or value.second
        or value.microsecond
    ):
        raise calendar_error(
            "INVALID_CALENDAR_DATE",
            "Игровая дата должна иметь точность до минуты.",
        )

    return value.isoformat(timespec="minutes")


def parse_calendar_date(value):
    if isinstance(value, datetime):
        serialize_date(value)
        return value

    if not isinstance(value, str):
        raise calendar_error(
            "INVALID_CALENDAR_DATE",
            "Некорректный формат календарной даты.",
        )

    value = value.strip()

    formats = (
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d %H:%M",
        "%d.%m.%Y %H:%M",
        "%Y-%m-%d",
        "%d.%m.%Y",
    )

    for date_format in formats:
        try:
            return datetime.strptime(value, date_format)
        except ValueError:
            continue

    raise calendar_error(
        "INVALID_CALENDAR_DATE",
        "Не удалось прочитать календарную дату.",
    )


def extract_start_datetime(text):
    if not isinstance(text, str):
        raise calendar_error(
            "INVALID_START_TEXT",
            "Начальное описание должно быть текстом.",
        )

    if len(text) > 10_000:
        raise calendar_error(
            "START_TEXT_TOO_LONG",
            "Начальное описание слишком длинное.",
        )

    text = text.strip()

    if not text:
        return None

    prefix = START_PATTERN.match(text)

    if prefix:
        text = text[prefix.end():].lstrip()

    match = None

    for pattern in DATE_PATTERNS:
        match = pattern.match(text)

        if match:
            break

    if match is None:
        return None

    year = int(match.group("year"))
    day = int(match.group("day"))
    month_source = match.group("month").casefold()

    if month_source.isdigit():
        month = int(month_source)
    else:
        month = MONTH_NAMES[month_source]

    hour = DEFAULT_HOUR
    minute = DEFAULT_MINUTE

    remainder = text[match.end():]
    time_match = TIME_PATTERN.match(remainder)

    if time_match:
        hour = int(time_match.group("hour"))
        minute = int(time_match.group("minute"))

    elif INVALID_TIME_PATTERN.match(remainder):
        raise calendar_error(
            "INVALID_START_TIME",
            "Время необходимо указать в формате ЧЧ:ММ.",
        )

    return create_calendar_date(
        year,
        month,
        day,
        hour,
        minute,
    )


def is_leap_year(year):
    validate_integer(year, MIN_YEAR, MAX_YEAR, "год")

    return (
        year % 400 == 0
        or (year % 4 == 0 and year % 100 != 0)
    )


def days_in_month(year, month):
    validate_integer(year, MIN_YEAR, MAX_YEAR, "год")
    validate_integer(month, 1, 12, "месяц")

    if month == 2:
        return 29 if is_leap_year(year) else 28

    if month in (4, 6, 9, 11):
        return 30

    return 31


def advance_calendar(start_date, minutes):
    start = parse_calendar_date(start_date)

    validate_total_minutes(minutes)

    try:
        return start + timedelta(minutes=minutes)

    except (OverflowError, ValueError) as exc:
        raise calendar_error(
            "CALENDAR_OVERFLOW",
            "Игровая дата вышла за пределы календаря.",
        ) from exc


def calculate_game_minutes(previous_minutes, elapsed_minutes):
    previous = validate_total_minutes(previous_minutes)
    elapsed = validate_elapsed_minutes(elapsed_minutes)

    result = previous + elapsed

    validate_total_minutes(result)

    return result


def describe_calendar_date(value, southern=False):
    current = parse_calendar_date(value)

    validate_hemisphere(southern)

    description = dict(
        describe_datetime(current, southern)
    )

    description.update({
        "iso": serialize_date(current),
        "date": current.date().isoformat(),
        "time": f"{current.hour:02d}:{current.minute:02d}",
        "weekday_number": current.isoweekday(),
        "day_of_year": current.timetuple().tm_yday,
        "days_in_month": days_in_month(
            current.year,
            current.month,
        ),
        "leap_year": is_leap_year(current.year),
        "southern_hemisphere": southern,
    })

    return description


def build_calendar_state(
    start_date,
    game_minutes=0,
    southern=False,
):
    start = parse_calendar_date(start_date)

    validate_total_minutes(game_minutes)
    validate_hemisphere(southern)

    current = advance_calendar(start, game_minutes)

    return {
        "version": CALENDAR_VERSION,
        "enabled": True,
        "calendar_start": serialize_date(start),
        "game_minutes": game_minutes,
        "start": describe_calendar_date(start, southern),
        "current": describe_calendar_date(current, southern),
        "elapsed": get_elapsed_time(game_minutes),
        "southern_hemisphere": southern,
    }


def resolve_calendar_settings(
    settings,
    action="",
    first_turn=False,
):
    if settings is None:
        settings = {}

    if not isinstance(settings, dict):
        raise calendar_error(
            "INVALID_CALENDAR_SETTINGS",
            "Некорректные настройки игрового мира.",
        )

    if type(first_turn) is not bool:
        raise calendar_error(
            "INVALID_FIRST_TURN",
            "Некорректный признак первого хода.",
        )

    result = dict(settings)

    southern = result.get("southern_hemisphere", False)

    validate_hemisphere(southern)

    existing = result.get("calendar_start")

    if existing is not None and existing != "":
        start = parse_calendar_date(existing)

        result["calendar_start"] = serialize_date(start)
        result["calendar_version"] = CALENDAR_VERSION

        return result

    if not first_turn:
        return result

    start = extract_start_datetime(action)

    if start is None:
        return result

    result["calendar_start"] = serialize_date(start)
    result["calendar_version"] = CALENDAR_VERSION
    result["southern_hemisphere"] = southern

    return result


def get_calendar_from_settings(settings, game_minutes):
    if not isinstance(settings, dict):
        raise calendar_error(
            "INVALID_CALENDAR_SETTINGS",
            "Некорректные настройки календаря.",
        )

    validate_total_minutes(game_minutes)

    start = settings.get("calendar_start")

    if start is None or start == "":
        return None

    southern = settings.get("southern_hemisphere", False)

    return build_calendar_state(
        start,
        game_minutes,
        southern,
    )


def calculate_scene_clock(
    settings,
    previous_minutes,
    elapsed_minutes,
    fallback_time="",
):
    total = calculate_game_minutes(
        previous_minutes,
        elapsed_minutes,
    )

    calendar = get_calendar_from_settings(
        settings,
        total,
    )

    if not isinstance(fallback_time, str):
        raise calendar_error(
            "INVALID_FALLBACK_TIME",
            "Некорректное текстовое время сцены.",
        )

    if calendar is not None:
        game_time = calendar["current"]["formatted"]
    else:
        game_time = fallback_time.strip()

    return {
        "calendar_enabled": calendar is not None,
        "game_time": game_time,
        "previous_minutes": previous_minutes,
        "elapsed_minutes": elapsed_minutes,
        "game_minutes": total,
        "elapsed": get_elapsed_time(elapsed_minutes),
        "total_elapsed": get_elapsed_time(total),
        "calendar": calendar,
    }


def describe_time_transition(
    settings,
    previous_minutes,
    elapsed_minutes,
):
    total = calculate_game_minutes(
        previous_minutes,
        elapsed_minutes,
    )

    previous = get_calendar_from_settings(
        settings,
        previous_minutes,
    )

    current = get_calendar_from_settings(
        settings,
        total,
    )

    if previous is None or current is None:
        return {
            "calendar_enabled": False,
            "elapsed_minutes": elapsed_minutes,
            "game_minutes": total,
            "days_crossed": None,
            "day_changed": False,
            "month_changed": False,
            "year_changed": False,
            "period_changed": False,
            "season_changed": False,
        }

    old = previous["current"]
    new = current["current"]

    old_date = parse_calendar_date(old["iso"])
    new_date = parse_calendar_date(new["iso"])

    days_crossed = (
        new_date.date() - old_date.date()
    ).days

    return {
        "calendar_enabled": True,
        "elapsed_minutes": elapsed_minutes,
        "game_minutes": total,
        "previous": old,
        "current": new,
        "days_crossed": days_crossed,
        "day_changed": days_crossed > 0,
        "month_changed": (
            old_date.year,
            old_date.month,
        ) != (
            new_date.year,
            new_date.month,
        ),
        "year_changed": old_date.year != new_date.year,
        "period_changed": old["period"] != new["period"],
        "season_changed": old["season"] != new["season"],
    }


def build_event_countdown(
    current_minutes,
    target_minutes,
    title,
    settings=None,
):
    validate_total_minutes(current_minutes)
    validate_total_minutes(target_minutes)

    if not isinstance(title, str) or not title.strip():
        raise calendar_error(
            "INVALID_EVENT_TITLE",
            "Не указано название события.",
        )

    if len(title.strip()) > 250:
        raise calendar_error(
            "INVALID_EVENT_TITLE",
            "Название события слишком длинное.",
        )

    if settings is None:
        settings = {}

    countdown = dict(
        get_countdown(
            current_minutes,
            target_minutes,
        )
    )

    calendar = get_calendar_from_settings(
        settings,
        target_minutes,
    )

    return {
        "title": title.strip(),
        "scheduled_game_minutes": target_minutes,
        "remaining_minutes": countdown["remaining_minutes"],
        "overdue_minutes": countdown["overdue_minutes"],
        "status": countdown["status"],
        "is_due": countdown["is_due"],
        "text": countdown["text"],
        "scheduled_date": (
            calendar["current"] if calendar else None
        ),
    }


def find_nearest_event(events, current_minutes, settings=None):
    validate_total_minutes(current_minutes)

    if not isinstance(events, (list, tuple)):
        raise calendar_error(
            "INVALID_EVENT_LIST",
            "Некорректный список игровых событий.",
        )

    available = []

    for event in events:
        if not isinstance(event, dict):
            raise calendar_error(
                "INVALID_EVENT",
                "Некорректные данные игрового события.",
            )

        if event.get("status", "pending") != "pending":
            continue

        target = event.get("scheduled_game_minutes")

        validate_total_minutes(target)

        available.append(event)

    if not available:
        return None

    nearest = min(
        available,
        key=lambda item: (
            item["scheduled_game_minutes"],
            str(item.get("id", "")),
        ),
    )

    return build_event_countdown(
        current_minutes,
        nearest["scheduled_game_minutes"],
        nearest.get("title"),
        settings,
    )


def build_calendar_context(settings, game_minutes, events=None):
    validate_total_minutes(game_minutes)

    calendar = get_calendar_from_settings(
        settings,
        game_minutes,
    )

    nearest_event = find_nearest_event(
        events if events is not None else [],
        game_minutes,
        settings,
    )

    context = {
        "calendar_enabled": calendar is not None,
        "game_minutes": game_minutes,
        "total_elapsed": get_elapsed_time(game_minutes),
        "nearest_event": nearest_event,
    }

    if calendar:
        current = calendar["current"]

        context["current"] = {
            "iso": current["iso"],
            "formatted": current["formatted"],
            "weekday": current["weekday"],
            "period": current["period"],
            "season": current["season"],
            "leap_year": current["leap_year"],
            "days_in_month": current["days_in_month"],
        }

    return context


def get_calendar_engine_info():
    return {
        "version": CALENDAR_VERSION,
        "minimum_year": MIN_YEAR,
        "maximum_year": MAX_YEAR,
        "maximum_elapsed_minutes": MAX_ELAPSED_MINUTES,
        "supports_leap_years": True,
        "supports_southern_hemisphere": True,
        "supports_event_countdown": True,
        "supports_russian_dates": True,
        "supports_text_time": True,
        "advances_while_offline": False,
    }
