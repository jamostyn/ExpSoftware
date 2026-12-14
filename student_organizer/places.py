"""A place in the main window, as Back and Forward remember it (history.py). No window code."""

from __future__ import annotations

from typing import NamedTuple


class Place(NamedTuple):
    page: str                       # which page is on top: the page's widget name (opaque here)
    student_id: int | None          # the selected student
    tab: str                        # which of the student's tabs: the tab's widget name (opaque here)
    session_id: int | None = None   # the session a jump showed (only on the Sessions tab)


def exists(place: Place, db) -> bool:
    """Whether the student (and session) of this place are still there."""
    if place.student_id is not None and db.get_student(place.student_id) is None:
        return False
    if place.session_id is not None:
        session = db.get_meeting(place.session_id)
        return session is not None and session["student_id"] == place.student_id
    return True
