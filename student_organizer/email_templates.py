"""Update email templates: the slots a template can use ([First name], [Sessions], ...),
filling them in, and the window for writing and naming templates. Templates are kept
in the data folder (Database.get_templates), never in the program.
"""

from __future__ import annotations

import re
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from .db import collapse, first_last
from .times import DATETIME_FMT
from .widgets import ScrolledText, center_on
from .window_fit import wrap_label

UPDATE = "My update"
RECIPIENTS = "Recipients"
EVERYONE = "Everyone"          # what [Recipients] says for several people, until the tutor changes it
# Every slot, in the order the editor offers them: (name, what it becomes).
SLOTS = [
    (RECIPIENTS, "the first name of the one person in To; with several people or nobody there, "
                 "the word in the box below"),
    ("Preferred name", "the student's preferred name (their first name if none is saved)"),
    ("First name", "the student's first name"),
    ("Last name", "the student's last name"),
    ("Full name", "the student's whole name"),
    ("Sessions", "the included sessions' dates, each with its subject in brackets"),
    (UPDATE, "what you write in the Write update window"),
]
# Offered until the tutor saves their own; made-up wording, no one's real template.
DEFAULT_TEMPLATES = [{"name": "Update", "text": (
    f"Hi [{RECIPIENTS}],\n\nHere is an update on [Preferred name]'s recent sessions ([Sessions]).\n\n"
    f"[{UPDATE}]\n\nThe AI summaries of those sessions are attached as one PDF.\n\nBest,\n")}]
_SLOT_RE = re.compile(r"\[([^\[\]\n]{1,40})\]")


def names(student) -> dict[str, str]:
    full = collapse(student["name"])
    first, last = first_last(student)
    preferred = (student["preferred_name"] or "").strip() or first
    return {"Preferred name": preferred, "First name": first, "Last name": last,
            "Full name": full}


def session_dates(rows, today: datetime | None = None) -> str:
    """'Dec 1 (Subject A), Dec 8 (Subject B) and Dec 9': oldest first; the year only
    when it isn't this year; the session's subject in brackets when it has one."""
    today = today or datetime.now()
    items = []
    for s in sorted(rows, key=lambda s: s["meeting_at"] or ""):
        try:
            when = datetime.strptime(s["meeting_at"], DATETIME_FMT)
            date = f"{when:%b} {when.day}" + (f", {when.year}" if when.year != today.year else "")
        except (TypeError, ValueError):
            date = s["meeting_at"] or "?"
        subject = (s["subject"] or "").strip()
        items.append(f"{date} ({subject})" if subject else date)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def slot_values(student, rows, update: str, greeting: str,
                today: datetime | None = None) -> dict[str, str]:
    """What each slot becomes; ``greeting`` is for [Recipients] (update_recipients.greeting)."""
    return {RECIPIENTS: greeting, **names(student), "Sessions": session_dates(rows, today),
            UPDATE: update.strip()}


def fill(template: str, values: dict[str, str]) -> str:
    """The template with each [slot] replaced (capitals don't matter; anything else in
    square brackets is left as typed). With no [My update] slot, the update goes
    between the template's middle paragraphs, so it is never lost."""
    lookup = {k.lower(): v for k, v in values.items()}
    has_update = False

    def swap(m):
        nonlocal has_update
        key = m.group(1).strip().lower()
        has_update |= key == UPDATE.lower()
        return lookup.get(key, m.group(0))
    text = _SLOT_RE.sub(swap, template)
    if has_update or not values.get(UPDATE):
        return text
    paragraphs = re.split(r"\n\s*\n", text.strip("\n"))
    middle = (len(paragraphs) + 1) // 2
    return "\n\n".join([*paragraphs[:middle], values[UPDATE], *paragraphs[middle:]]) + "\n"


def load(db, parent=None) -> list[dict]:
    """The saved templates, or the default if none; a damaged file is reported and
    the default used (the file is left alone)."""
    try:
        return db.get_templates() or [dict(t) for t in DEFAULT_TEMPLATES]
    except ValueError as exc:
        messagebox.showerror("Email templates", f"{exc}\n\nUsing the starting "
                             "template for now; your file has not been changed.", parent=parent)
        return [dict(t) for t in DEFAULT_TEMPLATES]


def load_several_word(db, parent=None) -> str:
    """The tutor's word for several recipients, or "Everyone"; a damaged file is reported."""
    try:
        return db.get_several_word() or EVERYONE
    except ValueError as exc:
        messagebox.showerror("Email templates", f"{exc}\n\nUsing \"{EVERYONE}\" for several "
                             "recipients. To repair it, save the word again in Email templates.",
                             parent=parent)
        return EVERYONE


class TemplatesDialog(tk.Toplevel):
    """Add, name, write and delete update email templates. ``on_save(templates)`` runs
    after saving (the Write update window refreshes its list)."""

    def __init__(self, parent, db, on_save=lambda templates: None):
        super().__init__(parent)
        self.title("Email templates")
        self.transient(parent)
        self.db, self.on_save = db, on_save
        self.templates = load(db, parent)
        self.current: int | None = None

        side = ttk.Frame(self, padding=(12, 12, 6, 12))
        side.pack(side="left", fill="y")
        ttk.Label(side, text="Templates").pack(anchor="w")
        ttk.Button(side, text="Delete", command=self.delete).pack(side="bottom", fill="x")
        ttk.Button(side, text="New", command=self.new).pack(side="bottom", fill="x", pady=(6, 2))
        self.listbox = tk.Listbox(side, height=6, width=22, exportselection=False)
        self.listbox.pack(fill="y", expand=True)
        self.listbox.bind("<<ListboxSelect>>", lambda e: self._show(self._picked()))

        main = ttk.Frame(self, padding=(6, 12, 12, 12))
        main.pack(side="left", fill="both", expand=True)
        bar = ttk.Frame(main)           # packed first: a short window squeezes the text, not Save
        bar.pack(side="bottom", anchor="e", pady=(8, 0))
        ttk.Button(bar, text="Save", command=self.save).pack(side="left", padx=4)
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="left")
        shared = ttk.Frame(main)        # for all templates, so apart from the chosen one's boxes
        shared.pack(side="bottom", fill="x")
        ttk.Label(shared, text="Word for several recipients (all templates)").pack(side="left")
        self.word_var = tk.StringVar(value=load_several_word(db, parent))
        ttk.Entry(shared, textvariable=self.word_var, width=16).pack(side="left", padx=6)
        ttk.Separator(main).pack(side="bottom", fill="x", pady=8)
        row = ttk.Frame(main)
        row.pack(fill="x")
        ttk.Label(row, text="Name").pack(side="left")
        self.name_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.name_var, width=30).pack(side="left", padx=6)
        self.box = ScrolledText(main, height=8, width=70)
        self.box.pack(fill="both", expand=True, pady=(6, 4))
        ttk.Label(main, text="Insert at the cursor (filled in for each email):").pack(anchor="w")
        slots = ttk.Frame(main)
        slots.pack(fill="x")
        for n, (slot, _) in enumerate(SLOTS):
            ttk.Button(slots, text=f"[{slot}]", command=lambda s=slot: self.insert(s)).grid(
                row=n // 3, column=n % 3, sticky="w", padx=(0, 4), pady=1)
        meanings = ttk.Label(main, foreground="#555555", text="  ".join(
            f"[{slot}]: {meaning}." for slot, meaning in SLOTS))
        meanings.pack(fill="x", pady=(4, 0))
        wrap_label(meanings)

        self._refresh_list()
        self._show(0)
        self.bind("<Escape>", lambda e: self.destroy())
        center_on(self, parent)

    def _picked(self) -> int | None:
        sel = self.listbox.curselection()
        return sel[0] if sel else None

    def _keep(self) -> None:
        """Put what is in the boxes back into the template being edited."""
        if self.current is not None and self.current < len(self.templates):
            self.templates[self.current] = {"name": self.name_var.get().strip(),
                                            "text": self.box.get()}

    def _refresh_list(self) -> None:
        self.listbox.delete(0, "end")
        for t in self.templates:
            self.listbox.insert("end", t["name"] or "(no name)")

    def _show(self, index: int | None) -> None:
        if index is None or index == self.current:
            return
        self._keep()
        self._refresh_list()
        self.current = index if self.templates else None
        if self.current is None:
            self.name_var.set("")
            self.box.set("")
            return
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(self.current)
        self.name_var.set(self.templates[self.current]["name"])
        self.box.set(self.templates[self.current]["text"])

    def insert(self, slot: str) -> None:
        self.box.text.insert("insert", f"[{slot}]")
        self.box.text.focus_set()

    def new(self) -> None:
        self._keep()
        self.templates.append({"name": f"Template {len(self.templates) + 1}",
                               "text": DEFAULT_TEMPLATES[0]["text"]})
        self.current = None
        self._show(len(self.templates) - 1)

    def delete(self) -> None:
        if self.current is None:
            return
        del self.templates[self.current]
        self.current = None
        self._refresh_list()
        self._show(0 if self.templates else None)

    def save(self) -> None:
        self._keep()
        names_ = [t["name"].lower() for t in self.templates]
        if any(not n for n in names_) or len(set(names_)) != len(names_):
            messagebox.showwarning("Email templates",
                                   "Give every template its own name.", parent=self)
            return
        try:
            self.db.set_templates(self.templates)
            self.db.set_several_word(self.word_var.get())
        except OSError as exc:
            messagebox.showerror("Email templates",
                                 f"Couldn't save the templates:\n\n{exc}", parent=self)
            return
        self.on_save(self.templates)
        self.destroy()
