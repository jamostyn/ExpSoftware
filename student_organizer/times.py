"""Everything about 'when': the stored format, typed times, and time zones.

A stored time is two things: the date and time as entered, and the UTC offset (in
minutes) of the zone it was entered in. Together they name one exact moment, so it
can be shown in whatever zone the computer is in now. ``db.py`` does that
conversion, so the rest of the app only ever sees times in the user's current zone.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .compat import resource_path

# Largest unit first, so that times sort correctly as plain text.
DATETIME_FMT = "%Y-%m-%d %H:%M"
# A date with no time of day (a to-do's deadline), stored the same way.
DATE_FMT = "%Y-%m-%d"

# The zones a student can be given: what is shown -> the standard (IANA) name that is
# stored. Their rules are bundled in assets/timezones (tools/update_timezones.py),
# because Python on Windows comes without any.
ZONES = {
    "US Eastern": "America/New_York",
    "US Central": "America/Chicago",
    "US Mountain": "America/Denver",
    "US Arizona": "America/Phoenix",
    "US Pacific": "America/Los_Angeles",
    "US Alaska": "America/Anchorage",
    "US Hawaii": "Pacific/Honolulu",
    "Puerto Rico": "America/Puerto_Rico",
    "Canada Atlantic": "America/Halifax",
    "Canada Newfoundland": "America/St_Johns",
    "Mexico City": "America/Mexico_City",
    "Bogotá / Lima": "America/Bogota",
    "São Paulo": "America/Sao_Paulo",
    "Buenos Aires": "America/Argentina/Buenos_Aires",
    "London": "Europe/London",
    "Paris / Berlin / Madrid": "Europe/Paris",
    "Athens": "Europe/Athens",
    "Istanbul": "Europe/Istanbul",
    "Moscow": "Europe/Moscow",
    "Lagos": "Africa/Lagos",
    "Cairo": "Africa/Cairo",
    "Johannesburg": "Africa/Johannesburg",
    "Nairobi": "Africa/Nairobi",
    "Dubai": "Asia/Dubai",
    "Karachi": "Asia/Karachi",
    "India": "Asia/Kolkata",
    "Dhaka": "Asia/Dhaka",
    "Bangkok / Vietnam": "Asia/Bangkok",
    "China": "Asia/Shanghai",
    "Hong Kong": "Asia/Hong_Kong",
    "Taiwan": "Asia/Taipei",
    "Singapore": "Asia/Singapore",
    "Philippines": "Asia/Manila",
    "Korea": "Asia/Seoul",
    "Japan": "Asia/Tokyo",
    "Perth": "Australia/Perth",
    "Sydney / Melbourne": "Australia/Sydney",
    "New Zealand": "Pacific/Auckland",
}


def now_str() -> str:
    return datetime.now().strftime(DATETIME_FMT)


def today_at(hhmm: str) -> str:
    """Today's date at a 'HH:MM' time, e.g. '2026-12-09 17:00'."""
    return f"{datetime.now():%Y-%m-%d} {hhmm}"


# -- typed times --------------------------------------------------------------
_TIME_RE = re.compile(r"(\d{1,2})(?::(\d{2}))?(?:\s*([ap])\.?m\.?)?", re.IGNORECASE | re.ASCII)


def _read_time(text: str) -> tuple[int, int, str]:
    """-> (hour as typed, minute, 'AM'/'PM' if the text itself settles it, else '')."""
    text = (text or "").strip()
    m = _TIME_RE.fullmatch(text)
    if m:
        hour, minute, half = int(m[1]), int(m[2] or 0), (m[3] or "").upper()
        if minute < 60:
            if 1 <= hour <= 12:
                return hour, minute, half + "M" if half else ""
            if hour < 24 and m[2] and not half:
                return hour, minute, "PM" if hour >= 12 else "AM"
    raise ValueError(f"Couldn't read the time '{text}'.\nUse something like 4:30 or 16:30.")


def stated_half(text: str) -> str:
    """'PM' for '4:30 pm' or '16:30', '' for '4:30' or text that isn't a time."""
    try:
        return _read_time(text)[2]
    except ValueError:
        return ""


def normalize_time(text: str, half: str) -> str:
    """A typed time plus the AM/PM choice -> 'HH:MM'. Raises ValueError with a friendly
    message if it can't be read, or if the two contradict each other."""
    hour, minute, stated = _read_time(text)
    if stated and stated != half:
        raise ValueError(f"The time says '{text.strip()}' but {half} is selected.\n"
                         "Change one of them so they match.")
    return f"{hour % 12 + (12 if half == 'PM' else 0):02d}:{minute:02d}"


def normalize_datetime(text: str) -> str:
    """'YYYY-MM-DD AM|PM <typed time>' (what DateTimeField gives) -> 'YYYY-MM-DD HH:MM'."""
    day, _, rest = text.partition(" ")
    half, _, typed = rest.partition(" ")
    return f"{day} {normalize_time(typed, half)}"


def format_time(when: datetime) -> tuple[str, str]:
    """('4:30', 'PM'): how a time is shown for editing; normalize_time reads it back."""
    return f"{when.hour % 12 or 12}:{when.minute:02d}", "PM" if when.hour >= 12 else "AM"


# -- the user's own time zone (always the computer's) -------------------------
def _minutes(delta: timedelta | None) -> int:
    return round(delta.total_seconds() / 60) if delta else 0


def my_zone() -> tuple[str, int]:
    """(name, UTC offset in minutes) of the computer's time zone right now."""
    now = datetime.now().astimezone()
    return now.tzname() or "", _minutes(now.utcoffset())


def describe_my_zone() -> str:
    """'EST (UTC-5)', 'IST (UTC+5:30)'."""
    name, offset = my_zone()
    hours, minutes = divmod(abs(offset), 60)
    return (f"{name} (UTC{'-' if offset < 0 else '+'}{hours}"
            + (f":{minutes:02d}" if minutes else "") + ")")


def local_offset(at: str) -> int:
    """UTC offset, in the computer's zone, of a date and time entered there. Depends on
    the date: summer and winter differ."""
    try:
        return _minutes(datetime.strptime(at, DATETIME_FMT).astimezone().utcoffset())
    except (TypeError, ValueError, OverflowError, OSError):
        return 0


def _moment(at: str, offset: int | None) -> datetime:
    zone = timezone(timedelta(minutes=local_offset(at) if offset is None else offset))
    return datetime.strptime(at, DATETIME_FMT).replace(tzinfo=zone)


def to_utc(at: str | None, offset: int | None) -> str | None:
    """A stored time as UTC text, for sorting. Unreadable values come back unchanged."""
    try:
        return _moment(at, offset).astimezone(timezone.utc).strftime(DATETIME_FMT)
    except (TypeError, ValueError, OverflowError, OSError):
        return at


def to_local(at: str | None, offset: int | None) -> str | None:
    """A stored time in the computer's zone now. Unreadable values come back unchanged."""
    try:
        return _moment(at, offset).astimezone().strftime(DATETIME_FMT)
    except (TypeError, ValueError, OverflowError, OSError):
        return at


# -- a student's time zone ----------------------------------------------------
def zone_label(key: str) -> str:
    """'America/New_York' -> 'US Eastern' (the stored name if it isn't on the list)."""
    return next((label for label, k in ZONES.items() if k == key), key or "")


@lru_cache(maxsize=None)
def load_zone(key: str) -> ZoneInfo | None:
    """The zone's rules: the computer's own if it has them (kept up to date by the
    system), else the bundled copy. None if there are neither."""
    try:
        return ZoneInfo(key)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return bundled_zone(key)


def bundled_zone(key: str) -> ZoneInfo | None:
    if key not in ZONES.values():
        return None
    try:
        with open(resource_path("assets") / "timezones" / key, "rb") as f:
            return ZoneInfo.from_file(f, key=key)
    except (OSError, ValueError):
        return None


def in_zone(local: str, key: str) -> str:
    """A time in the user's zone -> the same moment in a student's zone ('' if unknown)."""
    zone = load_zone(key) if key else None
    try:
        return datetime.strptime(local, DATETIME_FMT).astimezone(zone).strftime(
            DATETIME_FMT) if zone else ""
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def describe_zone_now(key: str, now: datetime | None = None) -> str:
    """'Mon 1:42 PM  ·  US Pacific, 3 hours behind you' ('' if no zone is set)."""
    zone = load_zone(key) if key else None
    if zone is None:
        return zone_label(key)
    now = (now or datetime.now()).astimezone()
    there = now.astimezone(zone)
    gap = _minutes(there.utcoffset()) - _minutes(now.utcoffset())
    if gap:
        hours = abs(gap) / 60
        relation = (f"{hours:g} hour{'' if hours == 1 else 's'} "
                    f"{'ahead of' if gap > 0 else 'behind'} you")
    else:
        relation = "same time as you"
    return f"{there:%a} {' '.join(format_time(there))}  ·  {zone_label(key)}, {relation}"
