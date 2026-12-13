"""The contact boxes on the student form: the Primary parent and Counselor sections, and the
Other contacts list with its small form. The rules about the contacts themselves (roles,
what counts as missing) are in contacts.py, which has no window code.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .contact_roles import (ABSENT_MARKS, COUNSELOR_RELATIONSHIP, PARENT, ROLE_COUNSELOR,
                            ROLE_PRIMARY)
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

NO_COUNSELOR = "No counselor"       # the tick boxes that say the student has none
NO_PARENT = "No parent"
NAME_WIDTH, RELATIONSHIP_WIDTH = 28, 16     # characters


class ContactBox(ttk.Frame):
    """The boxes for one contact: Name, Email, Phone and, beside the name, either a
    Relationship box (``relationships``: the words it suggests) and, on a row of its own, an
    optional tick box (``none_label``, stored under ``none_key``). Ticking it greys out the
    boxes but keeps what is typed in them: nothing is deleted. One class serves both the
    Primary parent ("No parent") and the Counselor ("No counselor") sections.

    ``set(value)`` takes a dict (or None); ``get()`` gives a dict with relationship, name, email
    and phone, ``none_key`` (True / False) when there is a tick box, and the ``id`` it was set with
    (so saving changes that contact instead of making a new one). Without a
    Relationship box the stored relationship ("School counselor") is kept as it was."""

    def __init__(self, master, relationships: list[str] | None = None,
                 none_label: str | None = None, none_key: str = "",
                 default_relationship: str = ""):
        super().__init__(master)
        self.default_relationship = default_relationship
        self._kept_relationship = default_relationship
        self._kept_id = None            # which stored contact the boxes show
        self.vars = {k: tk.StringVar() for k in ("relationship", "name", "email")}
        self.none_var = tk.BooleanVar(value=False)
        self.has_tick = none_label is not None
        self.none_key = none_key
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
                            command=self._sync).grid(row=2, column=1, columnspan=3, sticky="w",
                                                     pady=2)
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
        """Grey out the boxes while the 'No ...' tick is ticked; what is typed stays."""
        off = self.has_tick and self.none_var.get()
        for entry in (*self._entries, self.phone.country_entry, self.phone.number_entry,
                      self.phone.remove_button):
            entry.state(["disabled"] if off else ["!disabled"])

    def set(self, value) -> None:
        value = value or {}
        self._kept_id = value.get("id")
        for key, var in self.vars.items():
            var.set(value.get(key) or "")
        self.phone.set(value.get("phone"))
        self._kept_relationship = value.get("relationship") or self.default_relationship
        if not self.vars["relationship"].get() and self._has_relationship_box():
            self.vars["relationship"].set(self.default_relationship)
        self.none_var.set(bool(value.get(self.none_key)))
        self._sync()

    def _has_relationship_box(self) -> bool:
        return any(isinstance(e, ttk.Combobox) for e in self._entries)

    def get(self) -> dict:
        got = {k: v.get().strip() for k, v in self.vars.items()}
        got["phone"] = self.phone.get()
        if not self._has_relationship_box():
            got["relationship"] = self._kept_relationship
        if self.has_tick:
            got[self.none_key] = bool(self.none_var.get())
        if self._kept_id:
            got["id"] = self._kept_id
        return got

    def focus_set(self) -> None:
        self._entries[0].focus_set()


def edit_contact(parent, contact: dict | None = None) -> dict | None:
    """Open the contact form. Returns the contact, or None if cancelled."""
    dlg = FormDialog(parent, "Edit contact" if contact else "Add contact", CONTACT_FIELDS,
                     initial=contact, validate=validate_contact)
    if dlg.result and contact and contact.get("id"):
        return {**dlg.result, "id": contact["id"]}      # still the same contact, whatever changed
    return dlg.result


def contacts_field() -> dict:
    """The 'Other contacts' list on the student form: second and further parents and anyone else."""
    return {"key": "contacts", "label": "Other contacts", "kind": "records",
            "edit": edit_contact, "describe": describe_contact, "add_label": "Add contact…"}


def primary_parent_field() -> dict:
    return {"key": "primary_parent", "section": "Primary parent", "kind": "custom",
            "make": lambda master: ContactBox(master, relationships=PARENT_RELATIONSHIPS,
                                              none_label=NO_PARENT,
                                              none_key=ABSENT_MARKS[ROLE_PRIMARY],
                                              default_relationship=PARENT)}


def counselor_field() -> dict:
    return {"key": "counselor", "section": "Counselor", "kind": "custom",
            "make": lambda master: ContactBox(master, none_label=NO_COUNSELOR,
                                              none_key=ABSENT_MARKS[ROLE_COUNSELOR],
                                              default_relationship=COUNSELOR_RELATIONSHIP)}
