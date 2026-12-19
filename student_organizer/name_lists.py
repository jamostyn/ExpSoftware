"""Window for editing the subject list or the tag list."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from .compat import ui_font
from .db import Database
from .shared_parts import scroll
from .widgets import center_on, confirm
from .window_fit import wrap_label


# What each list is called, and the line at the top of its window.
WORDING = {"subject": "Subjects you tutor. Changes apply to every student.",
           "tag": "Tags you can give students. Changes apply to every student."}


class NameListDialog(tk.Toplevel):
    """Add, rename, reorder and delete subjects (or, with kind='tag', tags).

    After it closes, ``renames`` maps original names to their new names so an
    open student form can keep the right boxes ticked.
    """

    def __init__(self, parent, db: Database, kind: str = "subject"):
        super().__init__(parent)
        self.db = db
        self.kind = kind
        self.renames: dict[str, str] = {}
        self.changed = False
        self.title(f"{kind.capitalize()} list")
        self.transient(parent)
        self.resizable(True, True)

        f = ttk.Frame(self, padding=12)
        f.grid(sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        f.columnconfigure(0, weight=1)
        f.rowconfigure(1, weight=1)
        note = ttk.Label(f, text=WORDING[kind], style="Sub.TLabel")
        note.grid(row=0, column=0, columnspan=3, sticky="we", pady=(0, 6))
        wrap_label(note)
        self.listbox = tk.Listbox(f, height=5, width=34, activestyle="none",
                                  font=ui_font(10), exportselection=False)
        sb = ttk.Scrollbar(f, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=sb.set)
        scroll.add(self.listbox)
        self.listbox.grid(row=1, column=0, sticky="nsew")
        sb.grid(row=1, column=1, sticky="ns")
        self.listbox.bind("<Double-1>", lambda e: self._rename())

        btns = ttk.Frame(f, padding=(10, 0, 0, 0))
        btns.grid(row=1, column=2, sticky="n")
        for text, cmd in (("Add…", self._add), ("Rename…", self._rename),
                          ("Delete", self._delete), ("Move up", lambda: self._move(-1)),
                          ("Move down", lambda: self._move(1))):
            ttk.Button(btns, text=text, command=cmd, width=12).pack(pady=2)
        ttk.Button(self, text="Close", command=self.destroy).grid(row=1, column=0, sticky="e",
                                                                  padx=12, pady=(0, 12))
        self.bind("<Escape>", lambda e: self.destroy())
        self._rows: list = []
        self._load()
        center_on(self, parent)
        self.grab_set()
        self.wait_window(self)

    def _load(self, select_id=None):
        self._rows = self.db.list_names(self.kind)
        self.listbox.delete(0, "end")
        for r in self._rows:
            n = r["student_count"]
            suffix = f"   ({n} student{'s' if n != 1 else ''})" if n else ""
            self.listbox.insert("end", r["name"] + suffix)
        for i, r in enumerate(self._rows):
            if r["id"] == select_id:
                self.listbox.selection_set(i)
                self.listbox.see(i)

    def _selected(self):
        sel = self.listbox.curselection()
        return self._rows[sel[0]] if sel else None

    def _add(self):
        name = simpledialog.askstring(f"Add {self.kind}", f"{self.kind.capitalize()} name:",
                                      parent=self)
        if name is None:
            return
        try:
            sid = self.db.add_name(self.kind, name)
        except ValueError as exc:
            messagebox.showerror(f"Add {self.kind}", str(exc), parent=self)
            return
        self.changed = True
        self._load(select_id=sid)

    def _rename(self):
        row = self._selected()
        if row is None:
            return
        name = simpledialog.askstring(f"Rename {self.kind}", "New name:", initialvalue=row["name"],
                                      parent=self)
        if name is None or name.strip() == row["name"]:
            return
        try:
            self.db.rename_name(self.kind, row["id"], name)
        except ValueError as exc:
            messagebox.showerror(f"Rename {self.kind}", str(exc), parent=self)
            return
        old = row["name"]
        original = next((k for k, v in self.renames.items() if v == old), old)
        self.renames[original] = name.strip()
        self.changed = True
        self._load(select_id=row["id"])

    def _delete(self):
        row = self._selected()
        if row is None:
            return
        n = row["student_count"]
        msg = f"Remove '{row['name']}' from the list?"
        if n:
            msg += f"\n\n{n} student{'s' if n != 1 else ''} currently {'have' if n != 1 else 'has'} " \
                   f"this {self.kind}. It will be taken off their profile."
        if confirm(self, f"Delete {self.kind}", msg):
            self.db.delete_name(self.kind, row["id"])
            self.changed = True
            self._load()

    def _move(self, delta):
        row = self._selected()
        if row is None:
            return
        self.db.move_name(self.kind, row["id"], delta)
        self.changed = True
        self._load(select_id=row["id"])
