"""The Notes tab of a student: the tutor's own notes of every session that has some, one box per
session, newest first. Each box shows its whole text (the page scrolls, not the box) and has
buttons to go to that session's AI summary or to edit the session. The notes are read-only here;
the session form is the one place they are edited.

The boxes are built when the tab is shown, not each time something changes behind it: a hundred
long notes are a hundred text boxes.
"""

from __future__ import annotations

from tkinter import ttk

from . import sessions
from .compat import ui_font
from .full_text import FullText
from .scroll_body import ScrollBody
from .window_fit import wrap_label

GAP = 10        # between two boxes
SHOWN = ("id", "meeting_at", "subject", "title", "notes", "notes_rich")     # what a box is made from


class NotesTab(ttk.Frame):
    """``rows()``: the selected student's sessions, newest first (database rows), or [];
    ``is_shown()``: whether this tab is the one on top; ``go_to_summary(id)`` and
    ``edit_session(id)``: what the two buttons do; ``on_change(title)``: runs after each
    ``reload`` with the tab's title (with how many sessions have notes)."""

    def __init__(self, master, rows, is_shown, go_to_summary, edit_session,
                 on_change=lambda title: None, **kw):
        super().__init__(master, **kw)
        self.rows, self.is_shown = rows, is_shown
        self.go_to_summary, self.edit_session, self.on_change = go_to_summary, edit_session, on_change
        # One way only: the page's width sets each text's height, the texts set the page's length.
        self.page = ScrollBody(self, own_height=True)
        self.page.pack(fill="both", expand=True)
        self.entries: list = []         # the sessions with notes, as of the last reload
        self.line = ""                  # what is said above them
        self._looks: list = []          # what the boxes show, to tell when they need building again
        self._stale = False             # the boxes are not those of ``entries``

    def reload(self) -> None:
        """Take the notes from the data again; the boxes follow now if this tab is shown, else when it is."""
        rows = list(self.rows())
        entries, left_out = sessions.with_notes(rows)
        line = sessions.notes_line(len(rows), left_out)
        self.on_change(sessions.notes_title(len(entries)))
        looks = [tuple(e[k] for k in SHOWN) for e in entries]
        if (looks, line) == (self._looks, self.line):
            return                      # nothing to show differently (a list was only reloaded)
        self.entries, self.line, self._looks = entries, line, looks
        self._stale = True
        if self.is_shown():
            self.shown()

    def shown(self) -> None:
        """This tab came to the top: build the boxes if they are out of date."""
        if not self._stale:
            return
        self._stale = False
        inner = self.page.inner
        for child in inner.winfo_children():
            child.destroy()
        if self.line:
            note = ttk.Label(inner, text=self.line, style="Sub.TLabel")
            note.pack(fill="x", pady=(0, GAP))
            wrap_label(note)
        for session in self.entries:
            self._box(inner, session)

    def _box(self, inner, session) -> None:
        box = ttk.Frame(inner, relief="solid", borderwidth=1, padding=8)
        box.pack(fill="x", pady=(0, GAP))
        heading = ttk.Label(box, text=sessions.title_line(session), font=ui_font(10, "bold"))
        heading.pack(fill="x", pady=(0, 4))
        wrap_label(heading)
        text = FullText(box)
        text.pack(fill="x")
        text.set_runs(sessions.notes_runs(session))
        buttons = ttk.Frame(box)
        buttons.pack(fill="x", pady=(6, 0))
        sid = session["id"]
        ttk.Button(buttons, text="Go to AI summary",
                   command=lambda: self.go_to_summary(sid)).pack(side="left")
        ttk.Button(buttons, text="Edit session",
                   command=lambda: self.edit_session(sid)).pack(side="left", padx=(6, 0))
