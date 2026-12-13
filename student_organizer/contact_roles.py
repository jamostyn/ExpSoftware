"""Which of a student's contacts are the two the tutor needs: the primary parent and the
counselor. No window code and no imports from the app, so the database layer can use it.

A contact's ``role`` is stored with it (``contacts.role``): ROLE_PRIMARY, ROLE_COUNSELOR, or
empty for everyone else. The relationship is typed freely ("Stepmother", "School counselor"),
so the words below are only used to sort contacts made before roles existed (the version 14
upgrade); after that the role, not the wording, says who is who.
"""

from __future__ import annotations

ROLE_PRIMARY = "primary_parent"
ROLE_COUNSELOR = "counselor"
ROLES = ("", ROLE_PRIMARY, ROLE_COUNSELOR)

# The student's tick boxes that say "this student has none": role -> the `students` column.
# The one home of that pairing (the check, the form and the defaults all read it).
ABSENT_MARKS = {ROLE_PRIMARY: "no_parent", ROLE_COUNSELOR: "no_counselor"}


def absent_roles(student) -> frozenset:
    """The roles this student is marked as not having (``student`` is its row)."""
    return frozenset(role for role, mark in ABSENT_MARKS.items() if student[mark])

# Words looked for inside a typed relationship (lower case). "Grandparent" counts as a parent,
# as it always did for the missing-contact check.
PARENT_WORDS = ("parent", "mother", "father", "guardian", "mom", "dad")
COUNSELOR_WORDS = ("counselor", "counsellor")

# The relationship given to a contact typed in the Primary parent box without one (and to
# contacts made from the old parent name / email / phone fields), and to one typed in the
# Counselor box of a new student.
PARENT = "Parent"
COUNSELOR_RELATIONSHIP = "Counselor"


def reachable(contact) -> bool:
    """True if the contact has an email or a phone number."""
    return bool((contact["email"] or "").strip() or (contact["phone"] or "").strip())


def _has_word(relationship: str | None, words) -> bool:
    text = (relationship or "").lower()
    return any(w in text for w in words)


def _pick(contacts: list, words) -> int | None:
    """Index of the first contact whose relationship has one of the words and who can be
    reached; failing that, the first one whose relationship has one."""
    matching = [i for i, c in enumerate(contacts) if _has_word(c["relationship"], words)]
    return next((i for i in matching if reachable(contacts[i])), matching[0] if matching else None)


def choose_roles(contacts: list) -> list[str]:
    """The role of each contact (same order), for contacts made before roles existed: the
    first parent-type contact with an email or phone is the primary parent (else the first
    parent-type one), the counselor is picked the same way, everyone else has no role."""
    roles = [""] * len(contacts)
    parent = _pick(contacts, PARENT_WORDS)
    if parent is not None:
        roles[parent] = ROLE_PRIMARY
    rest = [i for i in range(len(contacts)) if i != parent]
    counselor = _pick([contacts[i] for i in rest], COUNSELOR_WORDS)
    if counselor is not None:
        roles[rest[counselor]] = ROLE_COUNSELOR
    return roles
