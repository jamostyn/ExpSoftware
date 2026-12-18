"""The note-taking window: the notes of one session being written (saved by themselves) beside the
student's other sessions, which can be searched and read. It is not modal: the main window stays
usable, and it grabs nothing. What it decides without a window is in note_taking.py."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import note_taking, sessions
from .compat import MOD_KEY, ui_font
from .rich_box import RichText, toolbar
from .session_panel import SessionPanel
from .widgets import Table, center_on
from .window_fit import limit_panes, monitor_work_area, refit, wrap_label

LIST_ROWS = 5       # rows the list of other sessions asks for (it scrolls)


class NotesWindow(tk.Toplevel):
    """``db``: the open data; ``session_id``: the session whose notes are written;
    ``on_saved()``: runs after each save, so the main window shows the new notes."""

    def __init__(self, parent, db, session_id: int, on_saved=lambda: None):
        super().__init__(parent)
        self.db, self.session_id, self.on_saved = db, session_id, on_saved
        session = db.get_meeting(session_id)
        self.student_id = session["student_id"]
        student = db.get_student(self.student_id)
        self.title(f"Notes — {student['name']}")
        self.transient(parent)      # stays above the main window, which still takes clicks
        self._timer = None

        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Left: this session's notes.
        mine = ttk.Frame(paned, padding=(12, 12, 4, 12))
        paned.add(mine, weight=3)
        bottom = ttk.Frame(mine)
        bottom.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(bottom, text="Close", command=self.close).pack(side="right")
        self.status = ttk.Label(bottom, style="Sub.TLabel")
        self.status.pack(side="left")
        heading = ttk.Label(mine, text=sessions.title_line(session), font=ui_font(10, "bold"))
        heading.pack(fill="x")
        wrap_label(heading)
        self.editor = RichText(mine, height=16, width=50)
        toolbar(mine, self.editor, paste=True).pack(side="bottom", anchor="w", pady=(4, 0))
        self.editor.pack(fill="both", expand=True, pady=(4, 0))
        self.editor.set_stored(session["notes"], session["notes_rich"])
        self.autosave = note_taking.Autosave(self._read, self._save, first=self._read())

        # Right: the other sessions, searchable, and the one chosen, read-only.
        others = ttk.Frame(paned, padding=(4, 12, 12, 12))
        paned.add(others, weight=2)
        self.query = tk.StringVar()
        ttk.Label(others, text="Other sessions", font=ui_font(10, "bold")).pack(anchor="w")
        ttk.Entry(others, textvariable=self.query).pack(fill="x", pady=(2, 0))
        self.count = ttk.Label(others, style="Sub.TLabel")
        self.count.pack(fill="x")
        wrap_label(self.count)
        self.rows = note_taking.past_sessions(db.list_meetings(self.student_id), session_id)
        self.table = Table(others, [("when", "Date", 110), ("subject", "Subject", 80),
                                    ("title", "Title / focus", 120), ("notes", "Notes", 50)],
                           height=LIST_ROWS, stretch_col="title")
        self.table.pack(fill="x", pady=(2, 6))
        self.panel = SessionPanel(others, self.rows, on_show=self._shown)
        self.panel.pack(fill="both", expand=True)
        self.panel.configure(padding=0)
        self.table.bind_select(self._picked)
        self.query.trace_add("write", lambda *_: self._fill())
        self._fill()
        self.table.select(self.panel.shown)
        limit_panes(paned)

        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind(f"<{MOD_KEY}-w>", lambda e: self.close())
        center_on(self, parent)
        self._place_beside(parent)
        self.editor.text.focus_set()
        self._tick()

    def _place_beside(self, parent) -> None:
        """At the right of the main window when the screen has room, else at the screen's right edge."""
        top = parent.winfo_toplevel()
        area = monitor_work_area(top) or (0, 0, self.winfo_screenwidth(), self.winfo_screenheight())
        x, y = note_taking.beside(top.winfo_rootx(), top.winfo_rooty(), top.winfo_width(),
                                  self.winfo_reqwidth() if not self.winfo_width() > 1 else self.winfo_width(),
                                  area)
        self.geometry(f"+{x}+{y}")

    # -- saving ---------------------------------------------------------------------
    def _read(self) -> tuple[str, str]:
        return self.editor.get().strip(), self.editor.stored()

    def _save(self, plain: str, formatted: str) -> None:
        if self.db.get_meeting(self.session_id) is None:        # deleted meanwhile
            self.status.configure(text="This session no longer exists.")
            return
        self.db.update_meeting(self.session_id, notes=plain, notes_rich=formatted)
        self.status.configure(text="Saved")
        self.on_saved()

    def _tick(self) -> None:
        """Looks for typing every ``AUTOSAVE_MS``; saves only when the notes changed."""
        try:
            self.autosave.flush()
        except Exception as exc:        # a failed save is shown, never lost silently
            self.status.configure(text=f"Not saved: {exc}")
        self._timer = self.after(note_taking.AUTOSAVE_MS, self._tick)

    def close(self) -> None:
        """Save what is typed, then close."""
        if self._timer:
            self.after_cancel(self._timer)
            self._timer = None
        try:
            self.autosave.flush()
        finally:
            self.destroy()

    # -- the other sessions ---------------------------------------------------------
    def _fill(self) -> None:
        shown = note_taking.past_sessions(self.db.list_meetings(self.student_id), self.session_id,
                                          self.query.get())
        self.table.load([(s["id"], note_taking.list_values(s)) for s in shown])
        self.count.configure(text=note_taking.count_line(len(shown), len(self.rows), self.query.get()))
        refit(self)

    def _picked(self) -> None:
        self.autosave.flush()           # looking at another session never loses what was typed
        chosen = self.table.selected_id()
        if chosen is not None and chosen != self.panel.shown:
            self.panel.show(chosen)

    def _shown(self, session_id: int) -> None:
        """The panel moved (its own buttons too): the list follows."""
        self.autosave.flush()
        if self.table.selected_id() != session_id:
            self.table.select(session_id)
