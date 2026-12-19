"""Remembers which data folder the app points at, and this computer's preferences.

The only thing stored outside the data folder is a tiny settings.json in the
per-user settings folder:
    Windows:  %APPDATA%\\StudentOrganizer
    macOS:    ~/Library/Application Support/StudentOrganizer
    Linux:    ~/.config/StudentOrganizer
It holds a folder path and preferences, never any student information.
"""

from __future__ import annotations

import json
from pathlib import Path

from .compat import config_dir

# What people see (window titles, About, messages). Change it here only.
DISPLAY_NAME = "ExpSoftware"
# Internal id, NOT shown anywhere: it names the settings folder above, which is how the app finds
# the data folder. Renaming it would make every installed copy forget its data. Keep it.
APP_NAME = "StudentOrganizer"
MEETING_TIME = "17:00"  # a new meeting's starting time until the user picks another


def state_path(name: str) -> Path:
    """A file (or folder) of the app's own in the per-user settings folder, e.g. the update
    check's note. Never in the data folder."""
    return config_dir(APP_NAME) / name


def _settings_path() -> Path:
    return config_dir(APP_NAME) / "settings.json"


def load() -> dict:
    try:
        return json.loads(_settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(settings: dict) -> None:
    _settings_path().write_text(json.dumps(settings, indent=2), encoding="utf-8")


def get_data_dir() -> Path | None:
    value = load().get("data_dir")
    return Path(value) if value else None


def set_data_dir(path: Path) -> None:
    settings = load()
    settings["data_dir"] = str(Path(path))
    save(settings)


def get_meeting_time() -> str:
    """'HH:MM' (24-hour): the time a new meeting starts at."""
    value = load().get("meeting_time")
    return value if isinstance(value, str) and len(value) == 5 else MEETING_TIME


def set_meeting_time(hhmm: str) -> None:
    settings = load()
    settings["meeting_time"] = hhmm
    save(settings)


# -- dev mode's settings (``--dev``; student_organizer/dev_only) ------------------
# Kept in their own section of settings.json, so released and dev copies share the file without a
# released copy ever reading them. Released code never calls these.
DEV_SECTION = "dev"
TABLE_COPY_FORMAT = "table_copy_format"   # where copied tables are meant to be pasted: a tables.FORMATS key


def get_dev_setting(key: str, default=None):
    section = load().get(DEV_SECTION)
    return section.get(key, default) if isinstance(section, dict) else default


def set_dev_setting(key: str, value) -> None:
    settings = load()
    section = settings.get(DEV_SECTION)
    settings[DEV_SECTION] = {**(section if isinstance(section, dict) else {}), key: value}
    save(settings)


def get_table_copy_format() -> str:
    """The saved table copy format, '' if none. The box turns '' or anything unknown into its default
    (rich_tables.copy_format: Word or Google Docs), so a mistyped file never stops a copy."""
    value = get_dev_setting(TABLE_COPY_FORMAT, "")
    return value if isinstance(value, str) else ""


def set_table_copy_format(key: str) -> None:
    set_dev_setting(TABLE_COPY_FORMAT, key)
