"""The session form: its fields, the subjects it offers, and checking what was typed. The form
window itself is widgets.FormDialog; this holds only what goes in it."""

from __future__ import annotations

from .datepicker import DateTimeField
from .times import normalize_datetime

MEETING_FIELDS = [
    {"key": "meeting_at", "label": "Date / time", "kind": "custom", "make": DateTimeField},
    {"key": "duration_min", "label": "Length (minutes)", "width": 8},
    # Options are the student's subjects, filled in per session by App._meeting_fields.
    {"key": "subject", "label": "Subject", "kind": "combo", "readonly_combo": True, "options": []},
    {"key": "title", "label": "Title / focus"},
    {"key": "ai_summary", "label": "AI summary", "kind": "text", "height": 14, "paste": True,
     "rich": True, "weight": 3},
    {"key": "notes", "label": "My notes", "kind": "text", "height": 4, "rich": True},
]


def subject_choices(current_subjects: list[str], session_subject: str = "") -> list[str]:
    """The subjects a session can be given: the student's current ones, plus the one the
    session already has (it may since have been unticked or removed from the list)."""
    extra = [session_subject] if session_subject and session_subject not in current_subjects \
        else []
    return [*current_subjects, *extra]


def validate_meeting(v: dict, choices: list[str] = ()) -> dict:
    v["meeting_at"] = normalize_datetime(v["meeting_at"])
    if len(choices) > 1 and not v.get("subject"):
        raise ValueError("Choose the subject this session was for.")
    if v["duration_min"]:
        try:
            v["duration_min"] = int(float(v["duration_min"]))
        except ValueError:
            raise ValueError("Length should be a number of minutes.") from None
    else:
        v["duration_min"] = None
    return v
