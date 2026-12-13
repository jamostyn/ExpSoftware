"""A note in the data folder saying which computer has it open.

Each computer is meant to have its own folder. If two do share one (a network drive, or a
service such as iCloud that keeps folders the same), they must not have the app open at the
same time: one computer's changes would be lost. The note lets the second computer warn
before that happens. It is only a warning, because a crash, a computer switched off or a folder
copied while the app was open leaves the note behind.
"""

from __future__ import annotations

import json
import os
import socket
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .times import format_time

NOTE = "in-use.json"


def this_computer() -> str:
    """'Pats-MacBook-Pro' (the network name, which is what both computers can see)."""
    name = socket.gethostname()
    return name.removesuffix(".local") or "this computer"


def read(folder: Path) -> dict | None:
    """The note, or None if there is none (or it can't be read: then there is nothing
    useful to say)."""
    try:
        note = json.loads((Path(folder) / NOTE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return note if isinstance(note, dict) and note.get("computer") else None


def other_computer(folder: Path) -> dict | None:
    """The note, if it was left by a different computer. A note from this computer means
    the app was already closed here (or crashed), so it is ignored."""
    note = read(folder)
    return note if note and note["computer"] != this_computer() else None


def claim(folder: Path) -> str:
    """Leave the note. Returns its token ('' if the folder can't be written to)."""
    token = uuid.uuid4().hex
    note = {"computer": this_computer(), "token": token,
            "since": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    temp = Path(folder) / (NOTE + ".tmp")
    try:
        temp.write_text(json.dumps(note), encoding="utf-8")
        os.replace(temp, Path(folder) / NOTE)  # never leaves a half-written note
    except OSError:
        return ""
    return token


def still_ours(folder: Path, token: str) -> bool:
    """False once another computer has opened the folder and replaced the note."""
    note = read(folder)
    return note is None or note.get("token") == token


def release(folder: Path, token: str) -> None:
    """Remove the note, unless another computer has replaced it since."""
    if token and (read(folder) or {}).get("token") == token:
        try:
            (Path(folder) / NOTE).unlink()
        except OSError:
            pass


def describe(note: dict) -> str:
    """'Pats-PC since Tue Dec 8, 4:10 PM' (in this computer's time zone)."""
    try:
        since = datetime.fromisoformat(note["since"]).astimezone()
    except (KeyError, TypeError, ValueError):
        return note["computer"]
    return f"{note['computer']} since {since:%a %b} {since.day}, {' '.join(format_time(since))}"
