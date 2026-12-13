"""The student form: its boxes, and turning what was typed into what is saved. The window
itself (FormDialog) is opened from app.py, which adds the subject and tag lists.

Contacts: the Primary parent and Counselor sections and the Other contacts list become one list
of contacts, each with its role (contacts.join_contacts); the "No parent" and "No counselor" ticks become the
student's ``no_parent`` / ``no_counselor`` marks (``contact_roles.ABSENT_MARKS``).
"""

from __future__ import annotations

from . import times
from .contact_form import contacts_field, counselor_field, primary_parent_field
from .contact_roles import ABSENT_MARKS, ROLE_COUNSELOR, ROLE_PRIMARY
from .contacts import (as_dicts, join_contacts, merge_own_email, own_email, split_contacts)
from .db import first_last
from .school import describe, parse_grad_date
from .widgets import FieldError

# The boxes down to the lists; the student's own Email box is not a column (it is the first
# "Student themself" contact with an email).
STUDENT_FIELDS = [
    {"key": "first_name", "label": "First name"},
    {"key": "last_name", "label": "Last name"},
    {"key": "preferred_name", "label": "Preferred name (optional)"},
    {"key": "email", "label": "Student's own email (optional)", "width": 40},
    {"key": "grad_date", "label": "Graduation date", "width": 18, "hint": describe},
    {"key": "time_zone", "label": "Time zone (optional)", "kind": "combo", "readonly_combo": True,
     "options": ["", *times.ZONES]},
    {"key": "active", "label": "Active student", "kind": "check", "default": True},
]


def contact_fields() -> list[dict]:
    """The three contact boxes, in the order they sit on the form (after Subjects and Tags)."""
    return [primary_parent_field(), counselor_field(), contacts_field()]


def _marks(student, role: str) -> dict:
    """The section's tick box as the form holds it: {'no_parent': True / False}."""
    mark = ABSENT_MARKS[role]
    return {mark: bool(student[mark])}


def form_values(student, db) -> dict:
    """What the form shows for an existing student (``student`` is its row)."""
    initial = dict(student)
    initial["subjects"] = db.get_student_subjects(student["id"])
    initial["tags"] = db.get_student_tags(student["id"])
    initial["time_zone"] = times.zone_label(student["time_zone"])
    contacts = as_dicts(db.list_contacts(student["id"]))
    primary, counselor, initial["contacts"] = split_contacts(contacts)
    initial["primary_parent"] = {**primary, **_marks(student, ROLE_PRIMARY)}
    initial["counselor"] = {**counselor, **_marks(student, ROLE_COUNSELOR)}
    initial["first_name"], initial["last_name"] = first_last(student)
    initial["email"] = own_email(contacts)
    return initial


def validate_student(v: dict, initial_email: str = "") -> dict:
    if not v["first_name"]:
        raise FieldError("first_name", "Enter the student's first name.")
    email = v.pop("email", "")
    if email and (email.count("@") != 1 or " " in email or email.startswith("@")
                  or email.endswith("@")):
        raise FieldError("email", "The student's email doesn't look right. It needs one @ "
                                  "and no spaces.")
    for key, label in (("primary_parent", "primary parent"), ("counselor", "counselor")):
        if getattr(v[key].get("phone"), "error", ""):
            raise FieldError(key, f"The {label}'s phone: {v[key]['phone'].error}")
    primary, counselor = v.pop("primary_parent"), v.pop("counselor")
    for role, section in ((ROLE_PRIMARY, primary), (ROLE_COUNSELOR, counselor)):
        v[ABSENT_MARKS[role]] = 1 if section.get(ABSENT_MARKS[role]) else 0
    contacts = join_contacts(primary, counselor, v["contacts"])
    v["contacts"] = merge_own_email(initial_email, email, contacts)
    v["active"] = 1 if v["active"] else 0
    # The form shows 'US Eastern'; 'America/New_York' is stored.
    v["time_zone"] = times.ZONES.get(v["time_zone"], v["time_zone"])
    v["grad_date"] = parse_grad_date(v.get("grad_date", ""))
    return v
