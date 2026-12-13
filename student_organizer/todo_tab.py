"""The To-do tab: automatic and hand-added to-dos for all students in one list.
Double-click (or Open) goes where the to-do can be done; what that means for each kind
is decided by the app (``on_open``)."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from . import todos
from .widgets import FormDialog, Table, confirm
from .window_fit import wrap_label

NO_STUDENT = "(none)"


class TodoTab(ttk.Frame):
    """``load_todos(include_done)`` gives the list (todos.Todo); ``students()`` gives
    [(id, name)] for the hand-added form; ``current_student()`` the selected student's id;
    ``on_open(todo)`` goes to it; ``on_change(count)`` runs after each reload with how
    many are still to do (for the tab's title)."""

    def __init__(self, master, db_of, load_todos, students, current_student, on_open,
                 on_change=lambda count: None):
        super().__init__(master, padding=12)
        self.db_of, self.load_todos, self.students = db_of, load_todos, students
        self.current_student, self.on_open, self.on_change = current_student, on_open, on_change
        self.items: dict[str, todos.Todo] = {}

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 6))
        # Same order as the list tabs: add, edit, delete, then the rest.
        ttk.Button(bar, text="+ Add to-do", command=self.add).pack(side="left")
        ttk.Button(bar, text="Edit", command=self.edit).pack(side="left", padx=4)
        ttk.Button(bar, text="Delete", command=self.delete).pack(side="left")
        ttk.Button(bar, text="Open", command=self.open_selected).pack(side="left", padx=(12, 0))
        ttk.Button(bar, text="Done", command=self.toggle_done).pack(side="left", padx=4)
        self.show_done = tk.BooleanVar(value=False)
        ttk.Checkbutton(bar, text="Show done", variable=self.show_done,
                        command=self.reload).pack(side="right")
        hint = ttk.Label(self, style="Sub.TLabel", text=(
            "Automatic to-dos come from your data and go away once done (send the update, "
            "add the contact or summary). Double-click one to go there."))
        hint.pack(fill="x")
        wrap_label(hint)

        table = Table(self, [("what", "To do", 380), ("student", "Student", 180),
                             ("kind", "Type", 90)], height=4, stretch_col="what")
        table.pack(fill="both", expand=True, pady=(6, 0))
        self.tree = table.tree
        self.tree.tag_configure("done", foreground="#888888")
        self.tree.bind("<Double-1>", lambda e: self.open_selected())
        self.tree.bind("<Return>", lambda e: self.open_selected())

    # -- showing ---------------------------------------------------------------
    def reload(self) -> None:
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        if self.db_of() is None:
            self.on_change(0)
            return
        for n, t in enumerate(self.load_todos(self.show_done.get())):
            iid = f"t{n}"
            self.items[iid] = t
            self.tree.insert("", "end", iid=iid, values=(
                ("✓ " if t.done else "") + t.text, t.student, t.kind),
                tags=("done",) if t.done else ())
        self.on_change(sum(not t.done for t in self.items.values()))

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
        """The add/edit form; returns (text, student id or None) or None if cancelled."""
        choices = self.students()
        labels = [NO_STUDENT] + [name for _, name in choices]
        ids = {name: sid for sid, name in choices}
        current = todo.student_id if todo else self.current_student()
        start = next((name for sid, name in choices if sid == current), NO_STUDENT)

        def check(v):
            if not v["text"].strip():
                raise ValueError("Write what needs doing.")
            return v
        dlg = FormDialog(self, title, [
            {"key": "text", "label": "To do"},
            {"key": "student", "label": "About (optional)", "kind": "combo",
             "readonly_combo": True, "options": labels}],
            initial={"text": todo.text if todo else "", "student": start}, validate=check)
        if not dlg.result:
            return None
        return dlg.result["text"], ids.get(dlg.result["student"])

    def add(self) -> None:
        got = self._form("Add to-do")
        if got:
            self.db_of().add_todo(*got)
            self.reload()

    def edit(self) -> None:
        t = self._mine()
        if t:
            got = self._form("Edit to-do", t)
            if got:
                self.db_of().update_todo(t.item_id, *got)
                self.reload()

    def toggle_done(self) -> None:
        t = self._mine()
        if t:
            self.db_of().set_todo_done(t.item_id, not t.done)
            self.reload()

    def delete(self) -> None:
        t = self._mine()
        if t and confirm(self, "Delete to-do", f"Delete “{t.text}”?"):
            self.db_of().delete_todo(t.item_id)
            self.reload()
