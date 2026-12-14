"""A read-only panel showing one session of a student: its AI summary and the tutor's own notes,
with their formatting, selectable and copyable. Buttons step to the earlier or later session.

It sits beside what is being written (Write update, the parent message form) and never changes
it: switching sessions here touches nothing else. ``on_show(session_id)`` runs after each switch,
so the list the sessions are chosen from can mark the one shown.
"""

from __future__ import annotations

from tkinter import ttk

from . import sessions
from .compat import ui_font
from .rich_box import RichText
from .window_fit import MIN_TEXT_COLS, wrap_label

NO_SESSIONS = "No sessions to read yet."     # none logged, or only upcoming ones


class SessionPanel(ttk.Frame):
    """``rows``: the student's sessions (database rows, any order); ``first``: the id shown at
    first (default: the newest)."""

    def __init__(self, master, rows, first: int | None = None, on_show=lambda session_id: None):
        super().__init__(master, padding=(8, 0, 0, 0))
        self.on_show = on_show
        self.rows = {r["id"]: r for r in rows}
        # Oldest first, so "Previous" means earlier; the date text sorts the same as the time.
        self.order = [r["id"] for r in sorted(rows, key=lambda r: r["meeting_at"] or "")]
        self.shown: int | None = None

        # The stepping row is packed first, so a short window squeezes the texts, not the buttons.
        # "Session 3 of 12" has its own line above it: between the buttons it made the row wider
        # than the texts, and the panel too wide to fit beside the writing on a small Mac screen.
        bar = ttk.Frame(self)
        bar.pack(side="bottom", fill="x", pady=(2, 0))
        self.previous = ttk.Button(bar, text="← Previous", command=lambda: self.step(-1))
        self.previous.pack(side="left")
        self.next = ttk.Button(bar, text="Next →", command=lambda: self.step(+1))
        self.next.pack(side="right")
        self.where = ttk.Label(self, style="Sub.TLabel", anchor="center")
        self.where.pack(side="bottom", fill="x", pady=(6, 0))
        wrap_label(self.where)

        self.heading = ttk.Label(self, font=ui_font(10, "bold"))
        self.heading.pack(fill="x")
        wrap_label(self.heading)
        ttk.Label(self, text="AI summary", style="Sub.TLabel").pack(anchor="w", pady=(6, 2))
        self.summary = RichText(self, height=3, width=MIN_TEXT_COLS, readonly=True)
        self.summary.pack(fill="both", expand=True)
        ttk.Label(self, text="My notes", style="Sub.TLabel").pack(anchor="w", pady=(6, 2))
        self.notes = RichText(self, height=3, width=MIN_TEXT_COLS, readonly=True)
        self.notes.pack(fill="both", expand=True)

        if first is None and self.order:
            first = self.order[-1]
        self.show(first)

    def show(self, session_id: int | None) -> None:
        """Show this session (nothing changes when it isn't one of the student's)."""
        if session_id not in self.rows:
            if not self.rows:
                self.heading.configure(text=NO_SESSIONS)
                self._buttons()
            return
        session = self.rows[session_id]
        self.shown = session_id
        self.heading.configure(text=sessions.title_line(session))
        self.summary.set_runs(sessions.summary_runs(session))
        self.notes.set_runs(sessions.notes_runs(session) or [(sessions.NO_NOTES, ())])
        self._buttons()
        self.on_show(session_id)

    def step(self, delta: int) -> None:
        target = sessions.neighbour(self.order, self.shown, delta)
        if target is not None:
            self.show(target)

    def _buttons(self) -> None:
        for button, delta in ((self.previous, -1), (self.next, +1)):
            button.state(["!disabled" if sessions.neighbour(self.order, self.shown, delta) is not None
                          else "disabled"])
        if self.shown in self.order:
            self.where.configure(text=f"Session {self.order.index(self.shown) + 1} of {len(self.order)}")
        else:
            self.where.configure(text="")
