"""A student's associated contacts: how they are worded, checked and edited.

A contact is a dict (or database row) with the keys in ``Database.CONTACT_FIELDS``.
The contact can be the student themself (relationship ``SELF``); their name may
then be left blank, because it is the student's own.
"""

from __future__ import annotations

from .db import PARENT, Database
from .widgets import FormDialog

SELF = "Student themself"
# Suggestions only: any other relationship can be typed in.
RELATIONSHIPS = [SELF, PARENT, "Mother", "Father", "Guardian", "Grandparent", "Sibling",
                 "Counselor", "Other"]

CONTACT_FIELDS = [
    {"key": "relationship", "label": "Relationship to student", "kind": "combo",
     "options": RELATIONSHIPS},
    {"key": "name", "label": "Name (blank if the student)"},
    {"key": "email", "label": "Email"},
    {"key": "phone", "label": "Phone"},
]


def validate_contact(v: dict) -> dict:
    if not v["relationship"]:
        raise ValueError("Choose or type the contact's relationship to the student.")
    if v["relationship"] == SELF:
        if not (v["email"] or v["phone"]):
            raise ValueError("Enter an email or phone number for the student.")
    elif not v["name"]:
        raise ValueError("Enter the contact's name.")
    return v


def contact_name(contact, student_name: str = "") -> str:
    """The contact's name; the student's own when the contact is the student."""
    return contact["name"] or (student_name if contact["relationship"] == SELF else "")


def describe_contact(contact, student_name: str = "") -> str:
    """One line, e.g. 'Pat Jones (Mother)  ·  pat@example.com  ·  555-0100'."""
    name = contact_name(contact, student_name)
    who = f"{name} ({contact['relationship']})" if name else contact["relationship"]
    return "  ·  ".join(x for x in (who, contact["email"], contact["phone"]) if x)


def recipients(contacts, student_name: str) -> list[str]:
    """Suggestions for a message's 'To' box. The first one is the default, so
    other people come before the student themself."""
    ordered = sorted(contacts, key=lambda c: c["relationship"] == SELF)
    out: list[str] = []
    for c in ordered:
        out += [x for x in (contact_name(c, student_name), c["email"], c["phone"])
                if x and x not in out]
    return out


# Every student should have at least one of each, reachable (an email or phone). The
# relationship is typed freely, so these are words to look for in it ("Stepmother",
# "School counselor" count).
REQUIRED_CONTACTS = (("a parent contact", ("parent", "mother", "father", "guardian", "mom", "dad")),
                     ("a counselor contact", ("counselor", "counsellor")))


def missing_contacts(contacts) -> list[str]:
    """What the student's contacts lack, e.g. ['a counselor contact']; [] if nothing."""
    reachable = [(c["relationship"] or "").lower() for c in contacts
                 if (c["email"] or "").strip() or (c["phone"] or "").strip()]
    return [label for label, words in REQUIRED_CONTACTS
            if not any(w in rel for rel in reachable for w in words)]


def describe_missing(missing: list[str]) -> str:
    """'a parent contact and a counselor contact' (for sentences)."""
    return " and ".join(missing)


ADDRESS_SEPARATOR = "; "      # what Outlook puts between addresses in its To box


def email_line(contacts) -> str:
    """The contacts' email addresses as one line to paste into an email's To box,
    each address once."""
    seen: list[str] = []
    for c in contacts:
        email = (c["email"] or "").strip()
        if email and email.lower() not in (s.lower() for s in seen):
            seen.append(email)
    return ADDRESS_SEPARATOR.join(seen)


def edit_contact(parent, contact: dict | None = None) -> dict | None:
    """Open the contact form. Returns the contact, or None if cancelled."""
    dlg = FormDialog(parent, "Edit contact" if contact else "Add contact", CONTACT_FIELDS,
                     initial=contact, validate=validate_contact)
    return dlg.result


def contacts_field() -> dict:
    """The 'Associated contacts' box on the student form."""
    return {"key": "contacts", "label": "Associated contacts", "kind": "records",
            "edit": edit_contact, "describe": describe_contact, "add_label": "Add contact…"}


def as_dicts(rows) -> list[dict]:
    """Database rows -> plain contacts the form can edit."""
    return [{k: r[k] for k in Database.CONTACT_FIELDS} for r in rows]


# -- the student's own email (the Email box on the student form) --------------------------
def _own(contacts: list[dict]) -> dict | None:
    """The contact the Email box stands for: the first 'Student themself' one that has an
    email, else the first 'Student themself' one."""
    mine = [c for c in contacts if c["relationship"] == SELF]
    return next((c for c in mine if (c["email"] or "").strip()), mine[0] if mine else None)


def own_email(contacts: list[dict]) -> str:
    """What the student form's Email box shows for these contacts."""
    c = _own(contacts)
    return (c["email"] or "").strip() if c else ""


def merge_own_email(initial: str, box: str, contacts: list[dict]) -> list[dict]:
    """The contacts to save, given the Email box and the contacts list as edited in the
    same form, and the email both showed when the form opened. If only one changed, that
    one wins; if both changed to different emails, raise ValueError."""
    listed = own_email(contacts)
    box_changed, list_changed = box != initial, listed != initial
    if box_changed and list_changed and box != listed:
        raise ValueError("The Email box and the 'Student themself' contact show different "
                         "emails. Change only one of them.")
    if not box_changed or box == listed:
        return contacts
    out = [dict(c) for c in contacts]
    target = _own(out)
    if box:
        if target is None:
            out.append({"relationship": SELF, "name": "", "email": box, "phone": ""})
        else:
            target["email"] = box
    elif target is not None:
        target["email"] = ""
        if not (target["phone"] or "").strip():
            out.remove(target)
    return out
