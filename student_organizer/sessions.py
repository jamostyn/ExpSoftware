"""What a logged session's state is: upcoming, waiting for its AI summary, or done, and how a
session's own texts are worded wherever they are shown (Sessions tab, Notes tab, the session panel
of Write update). No window code."""

from __future__ import annotations

from datetime import datetime, timedelta

from . import richtext
from .times import DATETIME_FMT

# AI summaries arrive about two hours after a session ends (the owner, 2026-12-09).
SUMMARY_DELAY = timedelta(hours=2)
# A session logged without a length is taken to be this long when working out its end.
DEFAULT_LENGTH_MIN = 60

UPCOMING = "Upcoming"
NO_SUMMARY = "Needs AI summary"


def _when(meeting_at: str | None) -> datetime | None:
    try:
        return datetime.strptime(meeting_at or "", DATETIME_FMT)
    except ValueError:
        return None


def ends_at(session) -> datetime | None:
    start = _when(session["meeting_at"])
    if start is None:
        return None
    minutes = session["duration_min"] or DEFAULT_LENGTH_MIN
    return start + timedelta(minutes=minutes)


def status(session, now: datetime | None = None) -> str:
    """UPCOMING if it hasn't started; NO_SUMMARY if it ended over SUMMARY_DELAY ago and
    has no AI summary; otherwise ''. ``session`` needs meeting_at (in the computer's
    current zone, as the database gives it), duration_min and ai_summary."""
    now = now or datetime.now()
    start, end = _when(session["meeting_at"]), ends_at(session)
    if start is None:
        return ""
    if start > now:
        return UPCOMING
    if not (session["ai_summary"] or "").strip() and now >= end + SUMMARY_DELAY:
        return NO_SUMMARY
    return ""


def started(rows, now: datetime | None = None) -> list:
    """The sessions there can be something to say about: all but the upcoming ones (one in progress,
    or without a readable date, stays). What an update can include and the session panel shows."""
    now = now or datetime.now()
    return [s for s in rows if status(s, now) != UPCOMING]


def since(sessions, last_update_at: str | None, now: datetime | None = None) -> set[int]:
    """Ids of sessions that took place after the last update was written (all past
    sessions if there was none). Upcoming sessions are never included."""
    now = now or datetime.now()
    after = _when(last_update_at)
    return {s["id"] for s in sessions
            if (start := _when(s["meeting_at"])) is not None and start <= now
            and (after is None or start > after)}


def without_update(rows, last_sent: str | None, included, within: timedelta,
                   now: datetime | None = None) -> set[int]:
    """Ids of the sessions an update is still worth sending for: started no longer than ``within``
    ago, not in a saved update (``included``: those ids), and after the last message or update
    (``last_sent``), so one left out on purpose doesn't ask again."""
    now = now or datetime.now()
    open_ = since(rows, last_sent, now) - set(included)
    return {s["id"] for s in rows if s["id"] in open_ and now - _when(s["meeting_at"]) <= within}


def session_label(s) -> str:
    """'Tue 9 Dec 2026, 5:00 PM' for a session's meeting_at."""
    try:
        when = datetime.strptime(s["meeting_at"], DATETIME_FMT)
    except (TypeError, ValueError):
        return s["meeting_at"] or "(no date)"
    return f"{when:%a} {when.day} {when:%b %Y}, " + f"{when:%I:%M %p}".lstrip("0")


# -- a session's texts, as shown --------------------------------------------------------------
NO_NOTES = "(no notes)"
BOLD = ("font:::b",)


def title_line(session) -> str:
    """'Tue 9 Dec 2026, 5:00 PM — Subject — Title' (the parts a session has)."""
    return session_label(session) + "".join(f" — {x}" for x in (session["subject"], session["title"]) if x)


def has_notes(session) -> bool:
    return bool((session["notes"] or "").strip())


def summary_runs(session, now: datetime | None = None, how_to_add: str = "") -> list[tuple[str, tuple]]:
    """The AI summary with its formatting, or a plain line saying why there is none
    (``how_to_add``: where the person is, how to add one)."""
    runs = richtext.load(session["ai_summary_rich"], session["ai_summary"])
    if runs:
        return runs
    if session["ai_summary"]:
        return [(session["ai_summary"], ())]
    if status(session, now) == UPCOMING:
        return [("(upcoming session)", ())]
    return [("(no AI summary yet" + (f" — {how_to_add}" if how_to_add else "") + ")", ())]


def notes_runs(session) -> list[tuple[str, tuple]]:
    """The tutor's own notes with their formatting; empty when there are none."""
    if not has_notes(session):
        return []
    return richtext.load(session["notes_rich"], session["notes"]) or [(session["notes"], ())]


def neighbour(session_ids: list[int], current: int | None, step: int) -> int | None:
    """The session ``step`` places along ``session_ids`` (which are in date order, oldest first),
    or None at either end or when ``current`` isn't in the list."""
    if current not in session_ids:
        return None
    i = session_ids.index(current) + step
    return session_ids[i] if 0 <= i < len(session_ids) else None


# -- the Notes tab ----------------------------------------------------------------------------
def with_notes(rows) -> tuple[list, int]:
    """(the sessions that have notes, in the order given; how many did not)."""
    kept = [s for s in rows if has_notes(s)]
    return kept, len(rows) - len(kept)


def notes_title(count: int) -> str:
    """'Notes' or 'Notes (3)'."""
    return f"Notes ({count})" if count else "Notes"


def notes_line(total: int, left_out: int) -> str:
    """The line above the notes: what is missing from them, or ''."""
    if not total:
        return "No sessions logged yet."
    if left_out == total:
        return "No session notes yet. Notes you write in a session show up here."
    if left_out == 1:
        return "1 session without notes is not shown."
    return f"{left_out} sessions without notes are not shown." if left_out else ""
