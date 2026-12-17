import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


TIMEZONE = ZoneInfo("Asia/Phnom_Penh")

REMINDER_PREFIX = re.compile(r"^\s*remind\s+me\s+to\s+", re.IGNORECASE)
DATE_PATTERN = re.compile(
    r"\b(?:"
    r"tomorrow|today|in\s+\d+\s+days?|"
    r"on\s+(?:next\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"next\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"on\s+\d{4}-\d{2}-\d{2}|\d{4}-\d{2}-\d{2}"
    r")\b",
    re.IGNORECASE,
)
TIME_PATTERN = re.compile(
    r"\bat\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
    re.IGNORECASE,
)
WEEKDAYS = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


def _resolve_date(value, now):
    normalized = value.lower().strip()

    if normalized.startswith("on "):
        normalized = normalized[3:]

    if normalized == "today":
        return now.date()
    if normalized == "tomorrow":
        return now.date() + timedelta(days=1)
    if normalized.startswith("in "):
        days = int(re.search(r"\d+", normalized).group())
        return now.date() + timedelta(days=days)

    explicit_date = re.fullmatch(r"\d{4}-\d{2}-\d{2}", normalized)
    if explicit_date:
        return datetime.strptime(normalized, "%Y-%m-%d").date()

    next_weekday = normalized.startswith("next ")
    weekday_name = normalized.removeprefix("next ").removeprefix("on ")
    target_weekday = WEEKDAYS.get(weekday_name)
    if target_weekday is None:
        raise ValueError("I couldn't understand that date.")

    days_ahead = (target_weekday - now.weekday()) % 7
    if next_weekday or days_ahead == 0:
        days_ahead = days_ahead or 7

    return now.date() + timedelta(days=days_ahead)


def parse_reminder_text(text, *, now=None):
    """Parse common natural-language reminder requests into a title and datetime."""
    prefix = REMINDER_PREFIX.match(text)
    if not prefix:
        raise ValueError("Start with: Remind me to ...")

    content = text[prefix.end():]
    date_match = DATE_PATTERN.search(content)
    time_match = TIME_PATTERN.search(content)
    if not date_match or not time_match:
        raise ValueError(
            "Include a date and time, for example: "
            "'Remind me to study Java tomorrow at 8 PM.'"
        )

    hour = int(time_match.group(1))
    minute = int(time_match.group(2) or 0)
    meridiem = (time_match.group(3) or "").lower()

    if minute > 59:
        raise ValueError("Please use a valid time.")
    if meridiem:
        if not 1 <= hour <= 12:
            raise ValueError("Please use a valid 12-hour time.")
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    elif time_match.group(2) is None or hour > 23:
        raise ValueError("Use AM/PM (such as 8 PM) or 24-hour time (such as 20:00).")

    current_time = now or datetime.now(TIMEZONE)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=TIMEZONE)
    else:
        current_time = current_time.astimezone(TIMEZONE)

    reminder_date = _resolve_date(date_match.group(), current_time)
    reminder_time = datetime.combine(
        reminder_date,
        time(hour=hour, minute=minute),
        tzinfo=TIMEZONE,
    )
    if reminder_time <= current_time:
        raise ValueError("That date and time has already passed. Please choose a future time.")

    title_content = content
    for match in sorted((date_match, time_match), key=lambda item: item.start(), reverse=True):
        title_content = (
            title_content[:match.start()] + " " + title_content[match.end():]
        )

    title = re.sub(r"\s+", " ", title_content).strip(" \t\r\n.,!?;:")
    if not title:
        raise ValueError("Please include what you want to be reminded about.")

    return title, reminder_time
