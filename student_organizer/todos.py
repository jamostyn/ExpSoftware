"""The to-do list: automatic to-dos worked out from the data each time (nothing stored),
plus the ones the tutor adds by hand (the todos table). No window code; todo_tab.py
shows them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from . import sessions
from .contact_roles import absent_roles
from .contacts import describe_missing, missing_contacts
from .times import DATETIME_FMT

# An active student with no parent message for this long gets a to-do (the owner, 2026-12-10).
MESSAGE_EVERY = timedelta(days=14)

# Where opening a to-do takes the tutor.
GO_MESSAGES = "messages"      # the student's Parent Messages tab
GO_STUDENT = "student"        # the student's own form (contacts)
GO_SESSION = "session"        # one session on the Sessions tab
GO_OVERVIEW = "overview"      # the student's Overview (a hand-added to-do about them)

AUTOMATIC = "Automatic"
MINE = "Mine"


@dataclass
class Todo:
    text: str
    student_id: int | None
    student: str              # name shown in the list ('' if not about one student)
    go: str | None            # one of GO_*; None: nothing to open
    kind: str = AUTOMATIC
    item_id: int | None = None    # the session (GO_SESSION) or hand-added to-do id
    done: bool = False


def _short(when: str | None) -> str:
    try:
        dt = datetime.strptime(when or "", DATETIME_FMT)
    except ValueError:
        return when or ""
    return f"{dt:%b} {dt.day}"


def automatic(db, now: datetime | None = None, name_of=lambda s: s["name"]) -> list[Todo]:
    """To-dos the data calls for, for active students:
    - no parent message sent for MESSAGE_EVERY (or ever),
    - missing a parent or counselor contact (contacts.REQUIRED_CONTACTS),
    - a session whose AI summary is overdue (sessions.NO_SUMMARY)."""
    now = now or datetime.now()
    last_sent = db.last_messages()
    contacts = db.contacts_by_student()
    out: list[Todo] = []
    for s in db.list_students():                    # active students only
        name = name_of(s)
        sent = last_sent.get(s["id"])
        try:
            stale = now - datetime.strptime(sent, DATETIME_FMT) >= MESSAGE_EVERY
        except (TypeError, ValueError):
            stale = True                            # nothing sent yet
        if stale:
            out.append(Todo(f"Send an update ({'last sent ' + _short(sent) if sent else 'nothing sent yet'})",
                            s["id"], name, GO_MESSAGES))
        missing = missing_contacts(contacts.get(s["id"], []), absent_roles(s))
        if missing:
            out.append(Todo(f"Add {describe_missing(missing)}", s["id"], name, GO_STUDENT))
        for m in db.list_meetings(s["id"]):
            if sessions.status(m, now) == sessions.NO_SUMMARY:
                out.append(Todo(f"Add the AI summary for the {_short(m['meeting_at'])} session",
                                s["id"], name, GO_SESSION, item_id=m["id"]))
    return out


def by_hand(db, include_done: bool = False, name_of=lambda s: s["name"]) -> list[Todo]:
    students = {s["id"]: s for s in db.list_students(include_inactive=True)}
    out = []
    for t in db.list_todos(include_done):
        s = students.get(t["student_id"])
        out.append(Todo(t["text"], t["student_id"], name_of(s) if s else "",
                        GO_OVERVIEW if s else None, MINE, t["id"], bool(t["done_at"])))
    return out


def everything(db, include_done: bool = False, now: datetime | None = None,
               name_of=lambda s: s["name"]) -> list[Todo]:
    """Hand-added first (the tutor's own), then automatic ones."""
    return by_hand(db, include_done, name_of) + automatic(db, now, name_of)
