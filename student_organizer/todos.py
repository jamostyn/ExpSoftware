"""The to-do list: automatic to-dos worked out from the data each time (nothing stored),
plus the ones the tutor adds by hand (the todos table). No window code; todo_tab.py
shows them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import sessions
from .contact_roles import absent_roles
from .contacts import describe_missing, missing_contacts
from .times import DATE_FMT, DATETIME_FMT

# An active student with no parent message for this long gets a to-do (the owner, 2026-12-10).
MESSAGE_EVERY = timedelta(days=14)
# ... but only about sessions this recent: an update on older ones is less use (the owner, 2026-12-13).
UPDATE_WORTH = timedelta(days=30)

# Where opening a to-do takes the tutor.
GO_MESSAGES = "messages"      # the student's Parent Messages tab
GO_STUDENT = "student"        # the student's own form (contacts)
GO_SESSION = "session"        # one session on the Sessions tab
GO_OVERVIEW = "overview"      # the student's Overview (a hand-added to-do about them)

AUTOMATIC = "Automatic"
MINE = "Mine"

# A deadline is a date (no time), stored as 'YYYY-MM-DD' (times.DATE_FMT); '' means none.
# Automatic to-dos have none.
OVERDUE, TODAY, LATER, NO_DUE = "overdue", "today", "later", ""
DUE_HELP = "Type the date like 2026-12-31 or 12/31/2026, pick it from the calendar, or leave it empty."


@dataclass
class Todo:
    text: str
    student_id: int | None
    student: str              # name shown in the list ('' if not about one student)
    go: str | None            # one of GO_*; None: nothing to open
    kind: str = AUTOMATIC
    item_id: int | None = None    # the session (GO_SESSION) or hand-added to-do id
    done: bool = False
    due: str = ""             # 'YYYY-MM-DD', or '' (always '' for automatic ones)


def parse_due(text: str | None) -> str:
    """What was typed (or picked) -> 'YYYY-MM-DD', or '' when empty. Raises ValueError with a
    message for the person when it isn't a real date."""
    text = (text or "").strip()
    if not text:
        return ""
    for fmt in (DATE_FMT, "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime(DATE_FMT)
        except ValueError:
            pass
    raise ValueError(f"“{text}” is not a date I can read. " + DUE_HELP)


def _due_date(due: str | None) -> date | None:
    try:
        return datetime.strptime(due or "", DATE_FMT).date()
    except ValueError:
        return None


def due_state(due: str | None, today: date) -> str:
    """OVERDUE (before today), TODAY, LATER, or NO_DUE (none, or unreadable)."""
    when = _due_date(due)
    if when is None:
        return NO_DUE
    return OVERDUE if when < today else TODAY if when == today else LATER


def due_label(due: str | None, today: date, done: bool = False) -> str:
    """What the Due column shows. The words carry the meaning (colour is only a help):
    'Overdue · Dec 10', 'Today', 'Dec 20' (with the year when it isn't this one). A ticked-off
    to-do is never overdue."""
    when = _due_date(due)
    if when is None:
        return ""
    shown = f"{when:%b} {when.day}" + ("" if when.year == today.year else f", {when.year}")
    state = due_state(due, today)
    if done or state == LATER:
        return shown
    return "Today" if state == TODAY else f"Overdue · {shown}"


def sorted_todos(items: list[Todo]) -> list[Todo]:
    """Open before done; then soonest deadline first (overdue ones come first on their own);
    then those with no deadline: the tutor's own, then the automatic ones, each in its given
    order."""
    def key(t: Todo):
        when = _due_date(t.due)
        return (t.done, when is None, when or date.min, t.kind != MINE)
    return sorted(items, key=key)         # stable: ties keep their order


def counts(items: list[Todo], today: date) -> tuple[int, int]:
    """(still to do, of those overdue)"""
    open_ = [t for t in items if not t.done]
    return len(open_), sum(due_state(t.due, today) == OVERDUE for t in open_)


def tab_title(base: str, items: list[Todo], today: date) -> str:
    """'To-do', 'To-do (5)' or 'To-do (5, 2 overdue)'."""
    n, late = counts(items, today)
    if not n:
        return base
    return f"{base} ({n}, {late} overdue)" if late else f"{base} ({n})"


def student_labels(choices: list[tuple[int, str]]) -> list[tuple[str, int]]:
    """[(id, name)] -> [(label, id)] where every label is different: students who share a name
    are numbered in list order ('Sam Lee (1)', 'Sam Lee (2)'), so a chosen label always means
    one student."""
    seen: dict[str, int] = {}
    total: dict[str, int] = {}
    for _, name in choices:
        total[name] = total.get(name, 0) + 1
    out = []
    for sid, name in choices:
        if total[name] > 1:
            seen[name] = seen.get(name, 0) + 1
            out.append((f"{name} ({seen[name]})", sid))
        else:
            out.append((name, sid))
    return out


def _short(when: str | None) -> str:
    try:
        dt = datetime.strptime(when or "", DATETIME_FMT)
    except ValueError:
        return when or ""
    return f"{dt:%b} {dt.day}"


def automatic(db, now: datetime | None = None, name_of=lambda s: s["name"],
              only: int | None = None) -> list[Todo]:
    """To-dos the data calls for, for active students:
    - no parent message or update sent for MESSAGE_EVERY (or ever), and a session in the last
      UPDATE_WORTH that none has covered (sessions.without_update),
    - missing a parent or counselor contact (contacts.REQUIRED_CONTACTS),
    - a session whose AI summary is overdue (sessions.NO_SUMMARY).
    ``only``: just this student's."""
    now = now or datetime.now()
    last_message = db.last_messages()
    updates = db.updates_by_student()
    contacts = db.contacts_by_student()
    out: list[Todo] = []
    for s in db.list_students():                    # active students only
        if only is not None and s["id"] != only:
            continue
        name = name_of(s)
        meetings = db.list_meetings(s["id"])
        last_update, included = updates.get(s["id"], (None, ()))
        sent = max(filter(None, (last_message.get(s["id"]), last_update)), default=None)
        try:
            stale = now - datetime.strptime(sent, DATETIME_FMT) >= MESSAGE_EVERY
        except (TypeError, ValueError):
            stale = True                            # nothing sent yet
        n = len(sessions.without_update(meetings, sent, included, UPDATE_WORTH, now)) if stale else 0
        if n:
            out.append(Todo(f"Send an update ({n} session{'' if n == 1 else 's'}, "
                            f"{'last sent ' + _short(sent) if sent else 'nothing sent yet'})",
                            s["id"], name, GO_MESSAGES))
        missing = missing_contacts(contacts.get(s["id"], []), absent_roles(s))
        if missing:
            out.append(Todo(f"Add {describe_missing(missing)}", s["id"], name, GO_STUDENT))
        for m in meetings:
            if sessions.status(m, now) == sessions.NO_SUMMARY:
                out.append(Todo(f"Add the AI summary for the {_short(m['meeting_at'])} session",
                                s["id"], name, GO_SESSION, item_id=m["id"]))
    return out


def by_hand(db, include_done: bool = False, name_of=lambda s: s["name"],
            only: int | None = None) -> list[Todo]:
    """The tutor's own to-dos: those about active students or about nobody. ``only``: just this
    student's, even if the student is inactive."""
    if only is None:
        students = {s["id"]: s for s in db.list_students()}        # active students only
        shown = {None, *students}
    else:
        students = {only: db.get_student(only)}
        shown = {only}
    out = []
    for t in db.list_todos(include_done):
        if t["student_id"] not in shown:
            continue
        s = students.get(t["student_id"])
        out.append(Todo(t["text"], t["student_id"], name_of(s) if s else "",
                        GO_OVERVIEW if s else None, MINE, t["id"], bool(t["done_at"]),
                        t["due"] if _due_date(t["due"]) else ""))
    return out


def student_choices(db, name_of=lambda s: s["name"]) -> list[tuple[int, str]]:
    """[(id, name)] a to-do can be about on All to-dos: active students, because a to-do about
    anyone else would not show there."""
    return [(s["id"], name_of(s)) for s in db.list_students()]


def everything(db, include_done: bool = False, now: datetime | None = None,
               name_of=lambda s: s["name"], student_id: int | None = None) -> list[Todo]:
    """Every to-do (none of an inactive student's) in the order sorted_todos gives; with
    ``student_id`` only that student's, active or not."""
    return sorted_todos(by_hand(db, include_done, name_of, student_id)
                        + automatic(db, now, name_of, student_id))
