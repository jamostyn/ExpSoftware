"""The Notes tab of a student: the tutor's own notes of every session that has some, one box per
session, newest first. Each box shows its whole text (the page scrolls, not the box) and has
buttons to go to that session's AI summary or to edit the session. The notes are read-only here;
the session form is the one place they are edited.

The whole tab is ONE text area; a box is a shaded stretch of its text, with the two buttons set in
the text. Nothing here measures a height: the text area lays out what is in view and works out the
rest by itself. (One text area per note had each to measure itself at every new width: a hundred
long notes froze the window for 43 seconds on a Mac.)
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import sessions
from .compat import HEADING_BG, MUTED, TEXT_BG_READONLY, TEXT_FG, ui_font, wheel_units
from .rich_box import RichText
from .window_fit import MIN_TEXT_ROWS

INSIDE = 10         # between a box's edge and its text, at both sides
ABOVE_BELOW = 5     # above and below a box's heading and its row of buttons
SHOWN = ("id", "meeting_at", "subject", "title", "notes", "notes_rich")     # what a box is made from
# The kinds of line (names of text tags; a note's own formatting goes on top of them).
LINE, GAP, HEADING, BUTTONS, NOTE = ("notes line", "notes gap", "notes heading", "notes buttons",
                                     "notes box")


def page_lines(entries, line: str) -> list[tuple]:
    """What the page is made of, in order: ``(kind, runs)`` for a stretch of text (it ends with a
    line break), or ``(BUTTONS, session id)`` for a box's row of buttons. The buttons are right
    under the heading: at the end of a long note they would be out of sight."""
    page = [(LINE, [(line + "\n", ())])] if line else []
    for n, session in enumerate(entries):
        if n or line:
            page.append((GAP, [("\n", ())]))
        page += [(HEADING, [(sessions.title_line(session) + "\n", ())]),
                 (BUTTONS, session["id"]),
                 (NOTE, [*sessions.notes_runs(session), ("\n", ())])]
    return page


def line_to_show(top: int, before: dict[int, int], after: dict[int, int]) -> int:
    """The line to put at the top after the page was made again, so it stays where it was: the same
    place in the same box. ``before`` / ``after``: session id -> the line its box starts on.
    The first line when that box is gone (or it is another student's page)."""
    above = [sid for sid, start in before.items() if start <= top]
    if not above:
        return 1
    box = max(above, key=before.get)
    return after[box] + top - before[box] if box in after else 1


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
        self.page = RichText(self, height=MIN_TEXT_ROWS, readonly=True)
        self.page.pack(fill="both", expand=True)
        self._style_page()
        self.buttons: dict[int, tuple] = {}     # session id -> (Go to AI summary, Edit session)
        self._starts: dict[int, int] = {}       # session id -> the line its box starts on
        self.entries: list = []         # the sessions with notes, as of the last reload
        self.line = ""                  # what is said above them
        self._looks: list = []          # what the boxes show, to tell when they need building again
        self._stale = False             # the boxes are not those of ``entries``

    def _style_page(self) -> None:
        text = self.page.text
        # The window's own colour shows between the boxes.
        around = ttk.Style(self).lookup("TFrame", "background") or "#f0f0f0"
        text.configure(undo=False, borderwidth=0, highlightthickness=0, background=around, cursor="arrow")
        text.tag_configure(LINE, foreground=MUTED)
        text.tag_configure(GAP, font=ui_font(10))       # a whole line in the window's colour
        inside = {"lmargin1": INSIDE, "lmargin2": INSIDE, "rmargin": INSIDE, "foreground": TEXT_FG}
        for tag, colour, more in (
                (HEADING, HEADING_BG, {"font": ui_font(10, "bold"), "spacing1": ABOVE_BELOW,
                                       "spacing3": ABOVE_BELOW}),
                (NOTE, TEXT_BG_READONLY, {}),
                (BUTTONS, TEXT_BG_READONLY, {"spacing1": ABOVE_BELOW, "spacing3": ABOVE_BELOW})):
            text.tag_configure(tag, background=colour, lmargincolor=colour, rmargincolor=colour,
                               **inside, **more)
        # A read-only box takes no keyboard focus on a click, and Copy goes to the box that has it.
        text.bind("<Button-1>", lambda e: text.focus_set(), add="+")
        # Tab goes on to the buttons (in a text it would otherwise type a tab).
        text.bind("<Tab>", lambda e: (text.tk_focusNext().focus_set(), "break")[1])
        text.bind("<Shift-Tab>", lambda e: (text.tk_focusPrev().focus_set(), "break")[1])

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
        """This tab came to the top: make the page again if it is out of date."""
        if not self._stale:
            return
        self._stale = False
        text = self.page.text
        top, before = self._line_of("@0,0"), self._starts
        for button in (b for pair in self.buttons.values() for b in pair):
            button.destroy()
        text.configure(state="normal")
        text.delete("1.0", "end")
        self.buttons, self._starts = {}, {}
        for kind, what in page_lines(self.entries, self.line):
            if kind == BUTTONS:
                self._starts[what] = self._line_of("end-1c") - 1        # its heading is one line
                self._add_buttons(what)
            else:
                self.page.insert_runs("end", [(piece, (kind, *tags)) for piece, tags in what])
        text.configure(state="disabled")
        text.yview(f"{line_to_show(top, before, self._starts)}.0")

    def _line_of(self, index: str) -> int:
        return int(self.page.text.index(index).split(".")[0])

    def _add_buttons(self, sid: int) -> None:
        text = self.page.text
        row = text.index("end-1c")
        made = []
        for label, command in (("Go to AI summary", self.go_to_summary), ("Edit session", self.edit_session)):
            button = ttk.Button(text, text=label, cursor="arrow", command=lambda c=command: c(sid))
            # The wheel keeps scrolling the page when the pointer comes over a button.
            button.bind("<MouseWheel>", lambda e: text.yview_scroll(wheel_units(e), "units"))
            # Reached with the Tab key while out of sight: scroll to it.
            button.bind("<FocusIn>", lambda e, b=button: text.see(str(b)))
            text.window_create("end", window=button, padx=3)
            made.append(button)
        text.insert("end", "\n")
        text.tag_add(BUTTONS, row, "end-1c")
        self.buttons[sid] = tuple(made)
