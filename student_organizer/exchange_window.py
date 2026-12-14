"""Export data, Import data, the differences left to look at, and undoing an import: the windows.

The work is in exchange.py and importing.py. Whatever replaces the data goes through
``App.replace_data``, which closes it first and opens it again. All windows here are modal.
"""

from __future__ import annotations

import sqlite3
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import exchange, importing
from .compat import FILE_MANAGER, open_path, ui_font
from .convert import reason
from .merge import Clash
from .times import format_time
from .widgets import ScrolledText, Table, center_on
from .window_fit import limit_panes, refit, wrap_label

WRAP = 460                          # pixels: texts wrap instead of widening the window
FILE_TYPES = [("ExpSoftware data", f"*{exchange.SUFFIX}"), ("All files", "*")]


def local_time(utc: str) -> str:
    """'Sun Dec 13, 4:10 PM', in this computer's time zone."""
    try:
        when = datetime.fromisoformat(utc.replace("Z", "+00:00")).astimezone()
    except ValueError:
        return ""
    return f"{when:%a %b} {when.day}, " + " ".join(format_time(when))


def there(computer: str) -> str:
    return computer or "the other computer"


class Ask(tk.Toplevel):
    """A text and some buttons of our own; ``answer`` is the one that was clicked, or ``cancel``."""

    def __init__(self, parent, title: str, text: str, buttons: list[str], cancel: str, focus: str = ""):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(False, False)        # (made narrower, a long text would need more height than a screen has)
        self.answer, self._cancel = cancel, cancel
        bar = ttk.Frame(self, padding=(12, 0, 12, 12))
        bar.pack(side="bottom", fill="x")
        self.buttons = {}
        for name in reversed(buttons):
            b = self.buttons[name] = ttk.Button(bar, text=name, command=lambda n=name: self.choose(n))
            b.pack(side="right", padx=(6, 0))
        ttk.Label(self, text=text, wraplength=WRAP, justify="left", padding=12).pack(anchor="w")
        self.protocol("WM_DELETE_WINDOW", lambda: self.choose(cancel))
        self.bind("<Escape>", lambda e: self.choose(cancel))
        center_on(self, parent)
        self.grab_set()
        self.buttons[focus or cancel].focus_set()
        self.wait_window(self)

    def choose(self, name: str) -> None:
        self.answer = name
        self.destroy()


# -- export -------------------------------------------------------------------------------------
def export_data(app) -> None:
    desktop = Path.home() / "Desktop"
    path = filedialog.asksaveasfilename(
        parent=app, title="Export data", initialfile=exchange.suggested_name(), defaultextension=exchange.SUFFIX,
        filetypes=FILE_TYPES, **({"initialdir": str(desktop)} if desktop.is_dir() else {}))
    if not path:
        return
    path = Path(path)
    try:
        with app.busy():
            missing = exchange.export(app.db, path)
    except (exchange.BadExport, OSError, sqlite3.Error) as exc:
        messagebox.showwarning("Export data", f"The data was not exported.\n\n{_why(exc)}", parent=app)
        return
    show = f"Show in {FILE_MANAGER}"
    text = (f"Saved to:\n{path}\n\nThis file holds everything about your students. It has no password, so anyone who "
            "gets it can read it. Delete it after you have imported it on the other computer.\n\nOn the other "
            "computer: File > Import data.")
    if missing:
        text += (f"\n\nFiles that are NOT in it ({len(missing)}):\n" + "\n".join(missing[:5])
                 + (f"\nand {len(missing) - 5} more" if len(missing) > 5 else ""))
    if Ask(app, "Export data", text, [show, "OK"], cancel="OK").answer == show:
        open_path(path.parent)


def _why(exc: Exception) -> str:
    return str(exc) if isinstance(exc, exchange.BadExport) else reason(exc)


# -- import -------------------------------------------------------------------------------------
class ImportWindow(tk.Toplevel):
    """What importing this file would do, before anything is changed. ``go``: the person said Import."""

    def __init__(self, parent, prepared: importing.Prepared, sections):
        super().__init__(parent)
        self.title("Import data")
        self.transient(parent)
        self.go = False
        self.keep_deleted = tk.BooleanVar(self, value=False)
        bar = ttk.Frame(self, padding=(12, 6, 12, 12))
        bar.pack(side="bottom", fill="x")
        cancel = ttk.Button(bar, text="Cancel", command=self.destroy)
        cancel.pack(side="right", padx=(6, 0))
        start = ttk.Button(bar, text="Import", command=self._import)
        start.pack(side="right")
        deletes = bool(prepared.report.deleted)
        if deletes:
            ttk.Checkbutton(self, text="Delete nothing here: keep these entries", variable=self.keep_deleted).pack(
                side="bottom", anchor="w", padx=12)
        exported = prepared.exported
        head = ttk.Label(self, text=f"From {there(exported.computer)}, exported {local_time(exported.at)}. "
                         "Nothing has changed yet.", wraplength=WRAP, padding=(12, 12, 12, 6))
        head.pack(side="top", fill="x")
        wrap_label(head)
        self.text = ScrolledText(self, height=18, width=76, readonly=True)
        self.text.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        write_sections(self.text, sections)
        self.bind("<Escape>", lambda e: self.destroy())
        center_on(self, parent)
        self.grab_set()
        (cancel if deletes else start).focus_set()
        self.wait_window(self)

    def _import(self) -> None:
        self.go = True
        self.destroy()


def write_sections(box: ScrolledText, sections) -> None:
    text = box.text
    text.configure(state="normal")
    text.delete("1.0", "end")
    text.tag_configure("heading", font=ui_font(10, "bold"), spacing1=8, spacing3=2)
    text.tag_configure("line", lmargin1=12, lmargin2=24)
    for heading, lines in sections:
        text.insert("end", heading + "\n", "heading")
        for line in lines:
            text.insert("end", line + "\n", "line")
    text.configure(state="disabled")


def import_data(app) -> None:
    path = filedialog.askopenfilename(parent=app, title="Import data", filetypes=FILE_TYPES)
    if not path:
        return
    agreed: list = []
    prepared = None
    try:
        while prepared is None:
            try:
                with app.busy():
                    prepared = importing.prepare(app.db.data_dir, Path(path), agreed=agreed)
            except Clash as clash:
                if not messagebox.askyesno(
                        "Import data", f"On the other computer you said that these are the same student: "
                        f"{' and '.join(clash.names)}.\n\nOn this computer you said they are two different ones.\n\n"
                        "Make them one student here too? With No, nothing is imported.", icon="warning", parent=app):
                    return
                agreed.append(clash.pair)
    except (exchange.BadExport, OSError, sqlite3.Error) as exc:
        messagebox.showwarning("Import data", f"Nothing was imported.\n\n{_why(exc)}", parent=app)
        return
    try:
        if prepared.nothing_new:
            messagebox.showinfo("Import data", "There is nothing new in this file: everything in it is already here.",
                                parent=app)
            return
        window = ImportWindow(app, prepared, importing.preview(prepared, importing.newest_import(app.db.conn)))
        if not window.go:
            return
        keep = window.keep_deleted.get()
        done = app.replace_data("Import data", lambda folder: importing.carry_out(prepared, keep, agreed))
    finally:
        prepared.close()
    if done is None:
        return
    r = done.report
    text = (f"Import done. Added: {len(r.added) + len(r.back)}, changed: {len(r.changed)}, deleted: {len(r.deleted)}.\n\n"
            + "".join(f"{note}\n\n" for note in done.notes)
            + f"Your data from before the import is saved in:\n{done.kept}")
    left = importing.count_open(app.db.conn)
    if not left:
        Ask(app, "Import data", text, ["OK"], cancel="OK")
        return
    text += f"\n\nThere {'is 1 difference' if left == 1 else f'are {left} differences'} for you to look at. Nothing is lost if you wait."
    if Ask(app, "Import data", text, ["Look at them now", "Later"], cancel="Later", focus="Look at them now").answer != "Later":
        DifferencesWindow(app)


# -- undo ---------------------------------------------------------------------------------------
def undo_import(app) -> None:
    last = importing.last_import(app.db.conn, app.db.data_dir)
    if last is None:
        messagebox.showinfo("Undo last import", "There is no import to undo, or its copy is no longer in the backups "
                            "folder.", parent=app)
        return
    count = "" if last.since is None else f" ({last.since} {'change' if last.since == 1 else 'changes'})"
    since = ("Nothing was changed here since then." if last.since == 0 else "Everything you have changed, added or decided "
             f"since then is undone too, email templates included{count}.")
    yes = "Undo import" if last.since == 0 else "Undo import and everything since"
    text = (f"Undo the import of {local_time(last.at)} from {there(last.computer)}?\n\n{since}\n\nA copy of your data as it is "
            "now is saved in the backups folder. Files that the import added stay in the data folder.")
    if Ask(app, "Undo last import", text, [yes, "Cancel"], cancel="Cancel").answer != yes:
        return
    done = app.replace_data("Undo last import", importing.undo)
    if done:
        messagebox.showinfo("Undo last import", "The import was undone.\n\n" + "".join(f"{n}\n\n" for n in done.notes)
                            + f"Your data from just before is saved in:\n{done.kept}", parent=app)


# -- differences --------------------------------------------------------------------------------
class DifferencesWindow(tk.Toplevel):
    """What was changed on both computers, and students that may be the same: side by side."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Differences to look at")
        self.transient(app)
        self.items: list[importing.Difference] = []
        self.changed = False
        bar = ttk.Frame(self, padding=(12, 6, 12, 12))
        bar.pack(side="bottom", fill="x")
        ttk.Button(bar, text="Close", command=self.destroy).pack(side="right")
        self.first = ttk.Button(bar)
        self.first.pack(side="left")
        self.second = ttk.Button(bar)
        self.second.pack(side="left", padx=(6, 0))
        self.note = ttk.Label(self, wraplength=WRAP, padding=(12, 0), style="Sub.TLabel")
        self.note.pack(side="bottom", fill="x")
        wrap_label(self.note)
        paned = ttk.PanedWindow(self, orient="vertical")
        paned.pack(fill="both", expand=True, padx=12, pady=(12, 6))
        self.table = Table(paned, [("what", "Entry", 300), ("where", "What differs", 130)], height=4, stretch_col="what")
        paned.add(self.table, weight=1)
        both = ttk.Frame(paned)
        paned.add(both, weight=3)
        both.rowconfigure(1, weight=1)
        self.heads, self.texts = [], []
        for column in (0, 1):
            both.columnconfigure(column, weight=1, uniform="side")
            head = ttk.Label(both, wraplength=200)
            head.grid(row=0, column=column, sticky="new", padx=(0 if column == 0 else 6, 0), pady=(6, 2))
            wrap_label(head)
            text = ScrolledText(both, height=12, width=44, readonly=True)
            text.grid(row=1, column=column, sticky="nsew", padx=(0 if column == 0 else 6, 0))
            self.heads.append(head)
            self.texts.append(text)
        limit_panes(paned)
        self.table.bind_select(self._show)
        self._load(0)
        self.bind("<Escape>", lambda e: self.destroy())
        center_on(self, app)
        self.grab_set()
        self.wait_window(self)
        if self.changed:
            app.data_changed()

    def _load(self, row: int) -> None:
        """Read what is left; ``row``: which one to select."""
        self.items = importing.open_questions(self.app.db.path)
        self.table.load([(n, (d.what, d.where)) for n, d in enumerate(self.items)])
        if self.items:
            self.table.select(min(row, len(self.items) - 1))
        self._show()
        self.app.count_differences()

    def _selected(self) -> importing.Difference | None:
        n = self.table.selected_id()
        return self.items[n] if n is not None and n < len(self.items) else None

    def _show(self, _event=None) -> None:
        d = self._selected()
        for button in (self.first, self.second):
            button.state(["!disabled"] if d else ["disabled"])
        student = bool(d and d.student)
        self.first.configure(text="Same student" if student else "Keep the one in use",
                             command=self._same if student else lambda: self._decide(importing.keep_used))
        self.second.configure(text="Two different students" if student else "Use the other",
                              command=lambda: self._decide(importing.two_students if student else importing.use_other))
        if d is None:
            heads, texts = ("", ""), ("", "")
            note = "Nothing is left to look at."
        elif student:
            heads, texts = ("One student", "The other"), (d.a, d.b)
            note = "Same student: everything of both comes together under one. Nothing is deleted."
        else:
            heads = [f"{what} Saved on {there(by)}{', ' + local_time(at) if at else ''}" for what, (by, at) in (
                ("In use here.", d.a_from), ("The other text.", d.b_from))]
            texts = d.a, d.b
            note = "The text you don't pick stays stored in the data."
        for label, head in zip(self.heads, heads):
            label.configure(text=head)
        for box, text in zip(self.texts, texts):
            box.set(text)
        self.note.configure(text=note)
        refit(self)             # (other words on the buttons)

    def _decide(self, how) -> None:
        d, row = self._selected(), self.table.selected_id()
        try:
            how(self.app.db, d.uid)
        except (ValueError, sqlite3.Error) as exc:
            self.app.db.conn.rollback()
            messagebox.showwarning("Differences to look at", str(exc) if isinstance(exc, ValueError) else reason(exc),
                                   parent=self)
        self.changed = True
        self._load(row)

    def _same(self) -> None:
        d, row = self._selected(), self.table.selected_id()
        self.app.replace_data("Same student", lambda folder: importing.same_student(folder, d.uid), parent=self)
        if self.app.db is None:
            self.destroy()
            return
        self.changed = True
        self._load(row)
