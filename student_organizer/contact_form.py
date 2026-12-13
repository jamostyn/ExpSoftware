"""The contact boxes on the student form: the Primary parent and Counselor sections, and the
Other contacts list with its small form. The rules about the contacts themselves (roles,
what counts as missing) are in contacts.py, which has no window code.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .contact_roles import COUNSELOR_RELATIONSHIP, PARENT
from .contacts import (PARENT_RELATIONSHIPS, RELATIONSHIPS, describe_contact, validate_contact)
from .phone_box import PhoneBox
from .widgets import FormDialog

CONTACT_FIELDS = [
    {"key": "relationship", "label": "Relationship to student", "kind": "combo",
     "options": RELATIONSHIPS},
    {"key": "name", "label": "Name (blank if the student)"},
    {"key": "email", "label": "Email"},
    {"key": "phone", "label": "Phone", "kind": "custom", "make": PhoneBox},
]

NO_COUNSELOR = "No counselor"       # the tick box that says the student has none
NAME_WIDTH, RELATIONSHIP_WIDTH = 28, 16     # characters


class ContactBox(ttk.Frame):
    """The boxes for one contact: Name, Email, Phone and, beside the name, either a
    Relationship box (``relationships``: the words it suggests) or a tick box (``none_label``).
    Ticking it greys out the three boxes but keeps what is typed in them: nothing is deleted.

    ``set(value)`` takes a dict (or None); ``get()`` gives a dict with relationship, name, email
    and phone, and ``no_counselor`` (True / False) when there is a tick box. Without a
    Relationship box the stored relationship ("School counselor") is kept as it was."""

    def __init__(self, master, relationships: list[str] | None = None,
                 none_label: str | None = None, default_relationship: str = ""):
        super().__init__(master)
        self.default_relationship = default_relationship
        self._kept_relationship = default_relationship
        self.vars = {k: tk.StringVar() for k in ("relationship", "name", "email")}
        self.none_var = tk.BooleanVar(value=False)
        self.has_tick = none_label is not None
        self.columnconfigure(1, weight=1)
        self._entries = []
        ttk.Label(self, text="Name").grid(row=0, column=0, sticky="e", padx=(0, 6), pady=2)
        self._entry(0, 1, "name", NAME_WIDTH)
        if relationships is not None:
            ttk.Label(self, text="Relationship").grid(row=0, column=2, sticky="e",
                                                      padx=(12, 6), pady=2)
            combo = ttk.Combobox(self, textvariable=self.vars["relationship"],
                                 values=relationships, width=RELATIONSHIP_WIDTH)
            combo.grid(row=0, column=3, sticky="w", pady=2)
            self._entries.append(combo)
        if self.has_tick:
            ttk.Checkbutton(self, text=none_label, variable=self.none_var,
                            command=self._sync).grid(row=0, column=2, columnspan=2, sticky="w",
                                                     padx=(12, 0), pady=2)
        ttk.Label(self, text="Email").grid(row=1, column=0, sticky="e", padx=(0, 6), pady=2)
        self._entry(1, 1, "email", NAME_WIDTH)
        ttk.Label(self, text="Phone").grid(row=1, column=2, sticky="e", padx=(12, 6), pady=2)
        self.phone = PhoneBox(self)
        self.phone.grid(row=1, column=3, sticky="w", pady=2)

    def _entry(self, row: int, column: int, key: str, width: int) -> None:
        entry = ttk.Entry(self, textvariable=self.vars[key], width=width)
        entry.grid(row=row, column=column, sticky="we" if column == 1 else "w", pady=2)
        self._entries.append(entry)

    def _sync(self) -> None:
        """Grey out the boxes while 'No counselor' is ticked; what is typed stays."""
        off = self.has_tick and self.none_var.get()
        for entry in (*self._entries, self.phone.country_entry, self.phone.number_entry,
                      self.phone.remove_button):
            entry.state(["disabled"] if off else ["!disabled"])

    def set(self, value) -> None:
        value = value or {}
        for key, var in self.vars.items():
            var.set(value.get(key) or "")
        self.phone.set(value.get("phone"))
        self._kept_relationship = value.get("relationship") or self.default_relationship
        if not self.vars["relationship"].get() and self._has_relationship_box():
            self.vars["relationship"].set(self.default_relationship)
        self.none_var.set(bool(value.get("no_counselor")))
        self._sync()

    def _has_relationship_box(self) -> bool:
        return any(isinstance(e, ttk.Combobox) for e in self._entries)

    def get(self) -> dict:
        got = {k: v.get().strip() for k, v in self.vars.items()}
        got["phone"] = self.phone.get()
        if not self._has_relationship_box():
            got["relationship"] = self._kept_relationship
        if self.has_tick:
            got["no_counselor"] = bool(self.none_var.get())
        return got

    def focus_set(self) -> None:
        self._entries[0].focus_set()


def edit_contact(parent, contact: dict | None = None) -> dict | None:
    """Open the contact form. Returns the contact, or None if cancelled."""
    dlg = FormDialog(parent, "Edit contact" if contact else "Add contact", CONTACT_FIELDS,
                     initial=contact, validate=validate_contact)
    return dlg.result


def contacts_field() -> dict:
    """The 'Other contacts' list on the student form: second and further parents and anyone else."""
    return {"key": "contacts", "label": "Other contacts", "kind": "records",
            "edit": edit_contact, "describe": describe_contact, "add_label": "Add contact…"}


def primary_parent_field() -> dict:
    return {"key": "primary_parent", "section": "Primary parent", "kind": "custom",
            "make": lambda master: ContactBox(master, relationships=PARENT_RELATIONSHIPS,
                                              default_relationship=PARENT)}


def counselor_field() -> dict:
    return {"key": "counselor", "section": "Counselor", "kind": "custom",
            "make": lambda master: ContactBox(master, none_label=NO_COUNSELOR,
                                              default_relationship=COUNSELOR_RELATIONSHIP)}
