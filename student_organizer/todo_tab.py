"""The to-do list, shown in two places: the All to-dos page (every student) and the To-do tab of the
selected student (only theirs). Both are this class; they show the same stored to-dos, so the app
reloads both after any change here. Double-click (or Open) goes where the to-do can be done; what
that means for each kind is decided by the app (``on_open``)."""

from __future__ import annotations

import tkinter as tk
from datetime import date
from tkinter import messagebox, ttk

from . import todos
from .compat import ui_font
from .datepicker import DueField
from .widgets import FieldError, FormDialog, Table, confirm
from .window_fit import wrap_label

NO_STUDENT = "(none)"
OVERDUE_COLOUR = "#c62828"      # only an extra: the Due column says "Overdue" in words

ALL_HINT = ("Every active student's to-dos. A student's own also show in their To-do tab. Automatic to-dos "
            "come from your data and go away once done (send the update, add the contact or "
            "summary). Double-click one to go there.")
STUDENT_HINT = ("Only this student's to-dos. Everyone's are under All to-dos. Automatic to-dos go "
                "away once done. Double-click one to go there.")


class TodoTab(ttk.Frame):
    """``load_todos(include_done, student_id)`` gives the list (todos.Todo), in order; ``students()``
    gives [(id, name)] for the form; ``current_student()`` the selected student's id;
    ``on_open(todo)`` goes to it; ``on_change(title)`` runs after each reload with the tab's title
    (with how many are still to do and how many of those are overdue); ``after_edit()`` runs after
    this tab saved a change, so the app can reload the other list too.

    ``student_id`` (a function) makes this one student's tab: only their to-dos, no Student column,
    and adding or editing is about them without asking. Left out, it is the page for all students.
    ``today`` is the computer's date (a function, so a test can move it)."""

    def __init__(self, master, db_of, load_todos, students, current_student, on_open,
                 on_change=lambda title: None, student_id=None, name="To-do",
                 after_edit=lambda: None, today=date.today):
        super().__init__(master, padding=12)
        self.db_of, self.load_todos, self.students = db_of, load_todos, students
        self.current_student, self.on_open, self.on_change = current_student, on_open, on_change
        self.student_id, self.name, self.after_edit = student_id, name, after_edit
        self.today = today
        self.items: dict[str, todos.Todo] = {}

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        # Same order as the list tabs: add, edit, delete, then the rest.
        ttk.Button(bar, text="+ Add to-do", command=self.add).pack(side="left")
        ttk.Button(bar, text="Edit", command=self.edit).pack(side="left", padx=4)
        ttk.Button(bar, text="Delete", command=self.delete).pack(side="left")
        ttk.Button(bar, text="Open", command=self.open_selected).pack(side="left", padx=(12, 0))
        ttk.Button(bar, text="Done", command=self.toggle_done).pack(side="left", padx=4)
        # "Show done" shares the hint's row, not the buttons': on a Mac the buttons and the tick
        # box together were wider than the smallest main window.
        note = ttk.Frame(self)
        note.pack(fill="x")
        self.show_done = tk.BooleanVar(value=False)
        ttk.Checkbutton(note, text="Show done", variable=self.show_done,
                        command=self.reload).pack(side="right", anchor="n", padx=(8, 0))
        hint = ttk.Label(note, style="Sub.TLabel", text=STUDENT_HINT if student_id else ALL_HINT)
        hint.pack(side="left", fill="x", expand=True)
        wrap_label(hint)

        columns = [("what", "To do", 380), ("due", "Due", 120)]
        if not student_id:
            columns.append(("student", "Student", 180))
        columns.append(("kind", "Type", 90))
        table = Table(self, columns, height=4, stretch_col="what")
        table.pack(fill="both", expand=True, pady=(6, 0))
        self.tree = table.tree
        self.tree.heading("due", command=self.reload)    # the date order, not the words' order
        self.tree.tag_configure("done", foreground="#888888")
        self.tree.tag_configure("overdue", foreground=OVERDUE_COLOUR, font=ui_font(10, "bold"))
        self.tree.bind("<Double-1>", lambda e: self.open_selected())
        self.tree.bind("<Return>", lambda e: self.open_selected())

    # -- showing ---------------------------------------------------------------
    def reload(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        today = self.today()
        mine = self.student_id() if self.student_id else None
        if self.db_of() is None or (self.student_id and mine is None):
            self.on_change(self.name)
            return
        for n, t in enumerate(self.load_todos(self.show_done.get(), mine)):
            iid = f"t{n}"
            self.items[iid] = t
            values = [("✓ " if t.done else "") + t.text, todos.due_label(t.due, today, t.done)]
            if not self.student_id:
                values.append(t.student)
            values.append(t.kind)
            late = not t.done and todos.due_state(t.due, today) == todos.OVERDUE
            self.tree.insert("", "end", iid=iid, values=values,
                             tags=("done",) if t.done else ("overdue",) if late else ())
        self.on_change(todos.tab_title(self.name, list(self.items.values()), today))

    def selected(self) -> todos.Todo | None:
        sel = self.tree.selection()
        return self.items.get(sel[0]) if sel else None

    def open_selected(self) -> None:
        t = self.selected()
        if t and t.go:
            self.on_open(t)

    # -- hand-added to-dos -------------------------------------------------------
    def _mine(self) -> todos.Todo | None:
        """The selected to-do if it is one the tutor added (the others can't be edited)."""
        t = self.selected()
        if t and t.kind == todos.MINE:
            return t
        if t:
            messagebox.showinfo("To-do", "Automatic to-dos go away by themselves once done. "
                                         "Double-click it to go there.", parent=self)
        return None

    def _form(self, title: str, todo: todos.Todo | None = None):
        """The add/edit form; returns (text, student id or None, due 'YYYY-MM-DD' or '') or None
        if cancelled. On a student's own tab it has no About box: the to-do stays theirs."""
        fixed = None
        if self.student_id:
            fixed = todo.student_id if todo else self.student_id()
            if fixed is None:
                messagebox.showinfo("To-do", "Choose a student first.", parent=self)
                return None
        labelled = todos.student_labels(self.students())     # every label means one student
        ids = dict(labelled)
        current = todo.student_id if todo else self.current_student()
        start = next((label for label, sid in labelled if sid == current), NO_STUDENT)

        def check(v):
            if not v["text"].strip():
                raise FieldError("text", "Write what needs doing.")
            try:
                v["due"] = todos.parse_due(v["due"])
            except ValueError as exc:
                raise FieldError("due", str(exc)) from None
            return v
        fields = [{"key": "text", "label": "To do"}]
        if not self.student_id:
            fields.append({"key": "student", "label": "About (optional)", "kind": "combo",
                           "readonly_combo": True, "options": [NO_STUDENT] + [l for l, _ in labelled]})
        fields.append({"key": "due", "label": "Due (optional)", "kind": "custom", "make": DueField})
        dlg = FormDialog(self, title, fields, validate=check, initial={
            "text": todo.text if todo else "", "student": start, "due": todo.due if todo else ""})
        if not dlg.result:
            return None
        got = dlg.result
        return got["text"], fixed if self.student_id else ids.get(got["student"]), got["due"]

    def _saved(self) -> None:
        self.reload()
        self.after_edit()

    def add(self) -> None:
        got = self._form("Add to-do")
        if got:
            self.db_of().add_todo(*got)
            self._saved()

    def edit(self) -> None:
        t = self._mine()
        if t:
            got = self._form("Edit to-do", t)
            if got:
                self.db_of().update_todo(t.item_id, *got)
                self._saved()

    def toggle_done(self) -> None:
        t = self._mine()
        if t:
            self.db_of().set_todo_done(t.item_id, not t.done)
            self._saved()

    def delete(self) -> None:
        t = self._mine()
        if t and confirm(self, "Delete to-do", f"Delete “{t.text}”?"):
            self.db_of().delete_todo(t.item_id)
            self._saved()
