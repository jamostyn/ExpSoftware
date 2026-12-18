"""What the note-taking window (notes_window.py) decides without any window: which of a student's
other sessions it lists and in what order, what a search matches, and when the notes being typed
are saved. No window code."""

from __future__ import annotations

from datetime import datetime

from . import sessions

AUTOSAVE_MS = 1000      # notes are saved this long after the typing stops
NO_MATCH = "No session matches the search."


def past_sessions(rows, current_id: int | None, query: str = "", now: datetime | None = None) -> list:
    """The sessions to read while taking notes for ``current_id``: the student's other sessions
    that have started, newest first (one without a date last), narrowed by ``query``: every word
    typed must appear in the session's date, subject, title, AI summary or notes."""
    shown = [s for s in sessions.started(rows, now) if s["id"] != current_id]
    shown.sort(key=lambda s: s["meeting_at"] or "", reverse=True)
    words = query.lower().split()
    if not words:
        return shown
    return [s for s in shown if all(w in _searchable(s) for w in words)]


def _searchable(session) -> str:
    parts = (sessions.session_label(session), session["meeting_at"], session["subject"],
             session["title"], session["ai_summary"], session["notes"])
    return " ".join(p for p in parts if p).lower()


def list_values(session) -> tuple:
    """A session's row in the list: date, subject, title, and a mark when it has notes."""
    when = sessions.session_label(session).split(",")[0]       # 'Tue 9 Dec 2026'
    return (when, session["subject"] or "", session["title"] or "",
            "notes" if sessions.has_notes(session) else "")


def count_line(shown: int, total: int, query: str) -> str:
    """The line under the list: how many are shown."""
    if not total:
        return "No other sessions yet."
    if not query.strip():
        return f"{total} other session{'s' if total != 1 else ''}"
    return f"{shown} of {total} match" if shown else NO_MATCH


def beside(left: int, top: int, width: int, win_width: int, area: tuple) -> tuple[int, int]:
    """Where the notes window opens: at the right of the main window (``left``, ``top``, ``width``)
    when ``area`` (the screen's usable left, top, right, bottom) has room for ``win_width`` there;
    otherwise against the right edge of the screen, so the main window stays as visible as it can.
    It is a separate window and can be moved."""
    x = left + width
    if x + win_width > area[2]:
        x = area[2] - win_width
    return max(area[0], x), max(area[1], min(top, area[3] - 200))


class Autosave:
    """Saves what is being typed. ``read()`` gives the current ``(plain, formatted)`` texts,
    ``save(plain, formatted)`` stores them; ``first`` is what was stored when the window opened.
    ``flush()`` (on a timer, when another session is looked at, and on closing) saves only
    when something differs from what is stored, so it is safe to call as often as wanted."""

    def __init__(self, read, save, first: tuple[str, str]):
        self.read, self.save, self.stored = read, save, first

    def flush(self) -> bool:
        """Save now if the notes changed; True when something was saved."""
        current = self.read()
        if current == self.stored:
            return False
        self.save(*current)
        self.stored = current
        return True
