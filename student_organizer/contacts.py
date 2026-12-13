"""A student's associated contacts: how they are worded, checked and sorted into the primary
parent, the counselor and everyone else. No window code (contact_form.py has the forms).

A contact is a dict (or database row) with the keys in ``Database.CONTACT_COLUMNS``. The
``role`` says whether it is the primary parent or the counselor (contact_roles.py). The contact
can be the student themself (relationship ``SELF``); their name may then be left blank,
because it is the student's own.
"""

from __future__ import annotations

from .contact_roles import (COUNSELOR_RELATIONSHIP, PARENT, ROLE_COUNSELOR, ROLE_PRIMARY,
                            reachable)
from .db import Database, collapse
from .phone_format import display as show_phone

SELF = "Student themself"
# Suggestions only: any other relationship can be typed in.
RELATIONSHIPS = [SELF, PARENT, "Mother", "Father", "Guardian", "Grandparent", "Sibling",
                 COUNSELOR_RELATIONSHIP, "Other"]
# What the Primary parent box suggests.
PARENT_RELATIONSHIPS = [PARENT, "Mother", "Father", "Guardian", "Grandparent"]


def validate_contact(v: dict) -> dict:
    if not v["relationship"]:
        raise ValueError("Choose or type the contact's relationship to the student.")
    if v["relationship"] == SELF:
        if not (v["email"] or v["phone"]):
            raise ValueError("Enter an email or phone number for the student.")
    elif not v["name"]:
        raise ValueError("Enter the contact's name.")
    if getattr(v["phone"], "error", ""):
        raise ValueError(v["phone"].error)
    return v


def contact_name(contact, student_name: str = "") -> str:
    """The contact's name; the student's own when the contact is the student."""
    return contact["name"] or (student_name if contact["relationship"] == SELF else "")


# Words of a name that are not the first or last name (compared without dots and capitals).
TITLES = {"mr", "mrs", "ms", "miss", "mx", "dr", "prof", "professor", "rev", "sir", "madam"}
AFTER_NAME = {"jr", "sr", "ii", "iii", "iv", "phd", "md", "edd", "esq"}
# Small words that belong to the last name after them ("Mrs. de la Cruz").
LAST_NAME_STARTS = {"de", "del", "della", "la", "le", "da", "di", "dos", "van", "von", "der",
                    "den", "bin", "al", "el", "st", "san"}


def greeting_name(name: str | None) -> str:
    """What to call someone after "Hi": the first name ("Maria Lopez" -> "Maria"), or the title
    and last name when the name starts with a title ("Dr. Ana Ruiz" -> "Dr. Ruiz"). Two people in
    one name ("Mr. and Mrs. Lee") keep it whole. '' when there is no name to use."""
    def plain(word):
        return word.replace(".", "").lower()
    if "@" in (name or ""):                     # an email address typed as the name
        return ""
    before, _, after = collapse(name).partition(",")
    words = before.split()
    later = [w for w in after.replace(",", " ").split() if plain(w) not in AFTER_NAME]
    if later:                                   # "Lopez, Maria"
        words = later + words
    while words and plain(words[-1]) in AFTER_NAME:
        words.pop()
    if any(plain(w) in ("and", "&") for w in words):
        return " ".join(words)
    title = words[0] if words and plain(words[0]) in TITLES else ""
    while words and plain(words[0]) in TITLES:
        words.pop(0)
    if not words or not title:
        return words[0] if words else ""
    start = len(words) - 1
    while start > 0 and plain(words[start - 1]) in LAST_NAME_STARTS:
        start -= 1
    return " ".join([title, *words[start:]])


def describe_contact(contact, student_name: str = "") -> str:
    """One line, e.g. 'Pat Jones (Mother)  ·  pat@example.com  ·  555-0100'."""
    name = contact_name(contact, student_name)
    who = f"{name} ({contact['relationship']})" if name else contact["relationship"]
    return "  ·  ".join(x for x in (who, contact["email"], show_phone(contact["phone"])) if x)


def recipients(contacts, student_name: str, absent=()) -> list[str]:
    """Suggestions for a message's 'To' box. The first one is the default, so
    other people come before the student themself, and a contact whose role the student is
    marked as not having (``absent``; the boxes are greyed) comes last. All stay selectable."""
    ordered = sorted(contacts, key=lambda c: (c["role"] in absent, c["relationship"] == SELF))
    out: list[str] = []
    for c in ordered:
        out += [x for x in (contact_name(c, student_name), c["email"], show_phone(c["phone"]))
                if x and x not in out]
    return out


# Every student should have each of these, reachable (an email or phone): the primary parent,
# and the counselor, unless the student is marked as having none of that role.
REQUIRED_CONTACTS = (("a parent contact", ROLE_PRIMARY), ("a counselor contact", ROLE_COUNSELOR))


def missing_contacts(contacts, absent=()) -> list[str]:
    """What the student's contacts lack, e.g. ['a counselor contact']; [] if nothing.
    ``absent`` (``contact_roles.absent_roles`` of the student) holds the roles the student is
    marked as not having; those are not asked for."""
    reached = {c["role"] for c in contacts if reachable(c)}
    return [label for label, role in REQUIRED_CONTACTS
            if role not in reached and role not in absent]


def describe_missing(missing: list[str]) -> str:
    """'a parent contact and a counselor contact' (for sentences)."""
    return " and ".join(missing)


def as_dicts(rows) -> list[dict]:
    """Database rows -> plain contacts the form can edit."""
    return [{k: r[k] for k in ("id", *Database.CONTACT_COLUMNS)} for r in rows]


# -- the primary parent, the counselor and the others -----------------------------------
def split_contacts(contacts: list[dict]) -> tuple[dict, dict, list[dict]]:
    """(primary parent, counselor, other contacts) of a student's contacts. A missing one is {}."""
    primary = next((c for c in contacts if c["role"] == ROLE_PRIMARY), {})
    counselor = next((c for c in contacts if c["role"] == ROLE_COUNSELOR), {})
    return primary, counselor, [c for c in contacts if not c["role"]]


def _typed(section: dict, relationship: str, role: str) -> list[dict]:
    """The one contact a section's boxes make, or none when every box is empty."""
    if not any(str(section.get(k) or "").strip() for k in ("name", "email", "phone")):
        return []
    return [{"relationship": (section.get("relationship") or "").strip() or relationship,
             "name": section["name"], "email": section["email"], "phone": str(section["phone"]),
             "role": role, **({"id": section["id"]} if section.get("id") else {})}]


def join_contacts(primary: dict, counselor: dict, others: list[dict]) -> list[dict]:
    """The contacts to save: the primary parent, the counselor (each only if something was
    typed), then the others, who have no role. A counselor with details typed is kept
    even when the student is marked as having none."""
    return [*_typed(primary, PARENT, ROLE_PRIMARY),
            *_typed(counselor, COUNSELOR_RELATIONSHIP, ROLE_COUNSELOR),
            *({**c, "role": ""} for c in others)]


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
