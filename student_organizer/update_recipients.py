"""Who an update email goes to: each contact with an email is put in To, in CC, or left out.
No window code; email_update.py shows the choices and the two address lines.

Rules: one contact is in only one of the three places; one address is listed once (To wins
over CC, and the same address under two contacts counts once).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .contact_roles import ROLE_PRIMARY

TO, CC, NOT_INCLUDED = "to", "cc", "none"
CHOICES = ((TO, "To"), (CC, "CC"), (NOT_INCLUDED, "Not included"))

ADDRESS_SEPARATOR = "; "      # what Outlook puts between addresses in its To and CC boxes


def email_of(contact) -> str:
    return (contact["email"] or "").strip()


def default_choices(contacts, absent=()) -> list[str]:
    """One choice per contact: the primary parent is in To (when they have an email and the
    student is not marked as having no parent: ``absent``, see contact_roles.absent_roles);
    everyone else is not included. Every contact with an email can still be chosen."""
    return [TO if c["role"] == ROLE_PRIMARY and ROLE_PRIMARY not in absent and email_of(c)
            else NOT_INCLUDED for c in contacts]


@dataclass
class Recipients:
    to: list = field(default_factory=list)       # the contacts that end up in To
    cc: list = field(default_factory=list)       # the contacts that end up in CC
    notes: list = field(default_factory=list)    # plain sentences about anything left out

    @property
    def to_line(self) -> str:
        return ADDRESS_SEPARATOR.join(email_of(c) for c in self.to)

    @property
    def cc_line(self) -> str:
        return ADDRESS_SEPARATOR.join(email_of(c) for c in self.cc)


def greeting(to, first_name_of, several: str) -> str:
    """Who "Hi" is said to: the first name of the only person in To, or the tutor's word for
    ``several`` people (also when there is nobody in To, or no name to use). CC doesn't count."""
    return (first_name_of(to[0]) if len(to) == 1 else "") or several


def resolve(contacts, choices, name_of=lambda c: c["name"]) -> Recipients:
    """The people in To and CC for these contacts and their choices (same order). A contact
    without an email is never included. An address is kept once, in To if it is chosen for
    both; the note says whose address was left out of CC."""
    out = Recipients()
    in_to: set[str] = set()
    in_cc: set[str] = set()
    for place, group, seen in ((TO, out.to, in_to), (CC, out.cc, in_cc)):
        for c, choice in zip(contacts, choices):
            email = email_of(c).lower()
            if choice != place or not email or email in seen:
                continue
            if place == CC and email in in_to:
                out.notes.append(f"{name_of(c) or email_of(c)} is already in To, "
                                 "so is left out of CC.")
                continue
            seen.add(email)
            group.append(c)
    return out
