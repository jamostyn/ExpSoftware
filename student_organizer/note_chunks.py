"""The notes a tutor types between sessions, and how they line up with the sessions on a
student's Notes page. No window code.

A typed note is a row of ``student_notes``. The one with an empty ``placed_at`` is the open draft (the
field at the bottom of the page, at most one per student). When the next session is recorded, the
draft closes: ``placed_at`` becomes that session's date and time, so the text is its own dated chunk
(headed with the day it was first typed) sitting just above that session.
"""

from __future__ import annotations

from datetime import datetime

from .times import DATETIME_FMT

TYPED, SESSION = "typed", "session"     # the two kinds of chunk on the page


def has_content(session) -> bool:
    """A session that is recorded: it has an AI summary or notes of the tutor's."""
    return bool((session["ai_summary"] or "").strip() or (session["notes"] or "").strip())


def closes_before(written_at: str, rows) -> str | None:
    """Where a draft first typed at ``written_at`` goes once a session is recorded: the date and
    time of the earliest recorded session (``rows``: sessions, any order) held on that day or later;
    None while there is none, so the draft stays open. Sessions held before the typing began are
    old news and never close it."""
    day = (written_at or "")[:10]
    later = sorted(s["meeting_at"] for s in rows
                   if has_content(s) and s["meeting_at"] and s["meeting_at"][:10] >= day)
    return later[0] if later else None


def open_drafts(notes) -> list:
    """The open drafts (``placed_at`` empty), newest first by day written, ties by text, never by id:
    two computers that each made a draft must show the same one (a merge can leave two)."""
    return sorted((n for n in notes if not n["placed_at"]),
                  key=lambda n: (n["written_at"] or "", n["text"] or ""), reverse=True)


def field_draft(notes):
    """The draft the field shows: the first of ``open_drafts``, or None."""
    drafts = open_drafts(notes)
    return drafts[0] if drafts else None


def page_order(typed, rows, field=None) -> list[tuple[str, object]]:
    """The page's chunks, oldest first: ``(TYPED, note row)`` for each closed typed note and
    ``(SESSION, session row)`` for each recorded session. ``field``: the row the field shows. A typed note sits right above the
    session it was closed by (same ``placed_at``); a tie between two sessions or two notes
    keeps the order they were written in (the sort is stable)."""
    # An open draft that is not the field's (a second one after two computers merged) is read-only here,
    # filed by the day it was written; one with no text is not shown.
    chunks = [(n["placed_at"] or n["written_at"], 0, n["written_at"], TYPED, n) for n in typed
              if (n["text"] or "").strip() and (n["placed_at"] or field is None or n["id"] != field["id"])]
    chunks += [(s["meeting_at"] or "", 1, s["meeting_at"] or "", SESSION, s) for s in rows if has_content(s)]
    chunks.sort(key=lambda c: c[:3])
    return [(kind, row) for _, _, _, kind, row in chunks]


def typed_title(note) -> str:
    """'Notes written Tue 9 Dec 2026' (the day the typing began)."""
    try:
        when = datetime.strptime(note["written_at"], DATETIME_FMT)
    except (TypeError, ValueError):
        return "Notes written " + (note["written_at"] or "(no date)")
    return f"Notes written {when:%a} {when.day} {when:%b %Y}"


def field_title(written_at: str | None) -> str:
    """The line above the field: what it is for, and since when its text has been there."""
    if not written_at:
        return "Next notes: just type here, they are saved as you type"
    return f"Notes since {typed_title({'written_at': written_at})[len('Notes written '):]}: saved as you type"


def top_line(total: int, left_out: int) -> str:
    """The line above the chunks: what is missing from them, or ''."""
    if not total:
        return "No sessions logged yet."
    if left_out == 1:
        return "1 session without an AI summary or notes is not shown."
    return f"{left_out} sessions without an AI summary or notes are not shown." if left_out else ""
