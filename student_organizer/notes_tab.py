"""The Notes tab of a student: ONE scrolling page with everything written about the student, oldest
first. A chunk is either a session (its AI summary and the tutor's notes) or something the tutor typed
between sessions; each has a dated heading, and a session's has buttons to go to its AI summary
or to edit it. At the very bottom is the typing field: the one place on the page that can be edited,
saved by itself as the tutor types. When the next session is recorded, what was typed there becomes its
own chunk above that session (note_chunks.py) and the field is empty again.

The whole tab is ONE text area; a chunk is a shaded stretch of its text, with the two buttons set in
the text. Nothing here measures a height: the text area lays out what is in view and works out the
rest by itself. (One text area per note had each to measure itself at every new width: a hundred
long notes froze the window for 43 seconds on a Mac.) Only the field takes typing: every other edit is
refused by a small Tcl wrapper around the text area's own command (``_guard``).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import note_chunks, note_taking, sessions
from .compat import HEADING_BG, MOD_KEY, MUTED, TEXT_BG, TEXT_BG_READONLY, TEXT_FG, ui_font
from .rich_box import RichText
from .shared_parts import rich_text
from .window_fit import MIN_TEXT_ROWS

INSIDE = 10         # between a box's edge and its text, at both sides
ABOVE_BELOW = 5     # above and below a box's heading and its row of buttons
FIELD_LINES = 4     # the field is at least this many lines tall (blank lines under what is typed, never saved)
SAVE_MS = 300       # typing is saved this long after it stops
# What a session chunk is made from (a change in any of it makes the page again).
SHOWN = ("id", "meeting_at", "subject", "title", "ai_summary", "ai_summary_rich", "notes", "notes_rich")
TYPED_SHOWN = ("id", "written_at", "text", "text_rich", "placed_at")
# The kinds of line (names of text tags; a note's own formatting goes on top of them).
LINE, GAP, HEADING, BUTTONS, SUB, NOTE, FIELD, FIELD_HEAD = (
    "notes line", "notes gap", "notes heading", "notes buttons", "notes sub", "notes box", "notes field",
    "notes field head")


def _runs(plain, stored) -> list[tuple[str, tuple]]:
    return rich_text.load(stored, plain) or [(plain or "", ())]


def page_lines(chunks, line: str) -> list[tuple]:
    """What the page is made of above the field, in order: ``(kind, runs)`` for a stretch of text (it
    ends with a line break), or ``(BUTTONS, session id)`` for a session's row of buttons, right under
    its heading (at the end of a long note they would be out of sight). ``chunks``: the
    ``note_chunks.page_order`` list."""
    page = [(LINE, [(line + "\n", ())])] if line else []
    for n, (kind, row) in enumerate(chunks):
        if n or line:
            page.append((GAP, [("\n", ())]))
        if kind == note_chunks.TYPED:
            page += [(HEADING, [(note_chunks.typed_title(row) + "\n", ())]),
                     (NOTE, [*_runs(row["text"], row["text_rich"]), ("\n", ())])]
            continue
        page += [(HEADING, [(sessions.title_line(row) + "\n", ())]), (BUTTONS, row["id"])]
        if (row["ai_summary"] or "").strip():
            page += [(SUB, [("AI summary\n", ())]),
                     (NOTE, [*sessions.summary_runs(row), ("\n", ())])]
        if sessions.has_notes(row):
            page += [(SUB, [("My notes\n", ())]), (NOTE, [*sessions.notes_runs(row), ("\n", ())])]
    return page


def tag_looks(colour: str, more: dict) -> dict:
    """The options of one box's tag: the shared ones, then ``more`` (which may replace them,
    e.g. the sub-heading's own foreground; passing a name twice to Tk is a TypeError)."""
    return {"background": colour, "lmargincolor": colour, "rmargincolor": colour,
            "lmargin1": INSIDE, "lmargin2": INSIDE, "rmargin": INSIDE, "foreground": TEXT_FG, **more}


def line_to_show(top: int, before: dict[int, int], after: dict[int, int]) -> int:
    """The line to put at the top after the page was made again, so it stays where it was: the same
    place in the same box. ``before`` / ``after``: session id -> the line its box starts on.
    The first line when that box is gone (or it is another student's page)."""
    above = [sid for sid, start in before.items() if start <= top]
    if not above:
        return 1
    box = max(above, key=before.get)
    return after[box] + top - before[box] if box in after else 1


def cursor_in_field(text) -> int | None:
    """How many characters the cursor is past the start of the field, or None when it is above it.
    (``count`` gives None, not 0, at the very start, so the text between is measured instead.)"""
    if not text.compare("insert", ">=", "fieldstart"):
        return None
    return len(text.get("fieldstart", "insert"))


class NotesTab(ttk.Frame):
    """``rows()``: the selected student's sessions, newest first (database rows), or [];
    ``typed()``: the student's typed notes, the open draft too (it first closes what is due);
    ``save_typed(student_id, plain, formatted)``: stores the field's text and gives back the day the
    draft began; ``student_id()``: the selected student; ``is_shown()``: whether this tab is the one on top;
    ``go_to_summary(id)`` and ``edit_session(id)``: what the two buttons do; ``on_change(title)``: runs
    after each ``reload`` with the tab's title (with how many chunks there are)."""

    def __init__(self, master, rows, typed, save_typed, student_id, is_shown, go_to_summary, edit_session,
                 on_change=lambda title: None, **kw):
        super().__init__(master, **kw)
        self.rows, self.typed, self.save_typed, self.student_id = rows, typed, save_typed, student_id
        self.is_shown, self.go_to_summary, self.edit_session = is_shown, go_to_summary, edit_session
        self.on_change = on_change
        self.page = RichText(self, height=MIN_TEXT_ROWS)
        self.page.pack(fill="both", expand=True)
        self._style_page()
        self._guard()
        self.buttons: dict[int, tuple] = {}     # session id -> (Go to AI summary, Edit session)
        self._starts: dict[int, int] = {}       # session id -> the line its box starts on
        self.chunks: list = []          # what the page shows above the field, as of the last reload
        self.line = ""                  # what is said above them
        self.draft = None               # the open draft the field shows (a row), or None
        self._looks: tuple = ()         # what the page shows, to tell when it needs building again
        self._stale = False             # the page is not that of ``chunks``
        self._field_sid: int | None = None      # the student the field's text belongs to
        self._placed_for: int | None = None     # the student whose page was last put at the bottom
        self._autosave = note_taking.Autosave(self._read_field, self._store, first=("", ""))
        self._timer = None
        self._bottom_until = False
        self.status = ""
        text = self.page.text
        text.bind("<<Modified>>", self._modified)
        text.bind("<FocusOut>", lambda e: self.flush(), add="+")
        text.bind("<Configure>", self._configured, add="+")
        self.bind("<Unmap>", lambda e: self.flush(), add="+")

    # -- looks --------------------------------------------------------------------
    def _style_page(self) -> None:
        text = self.page.text
        # The window's own colour shows between the boxes.
        around = ttk.Style(self).lookup("TFrame", "background") or "#f0f0f0"
        text.configure(borderwidth=0, highlightthickness=0, background=around, cursor="xterm")
        text.tag_configure(LINE, foreground=MUTED)
        text.tag_configure(GAP, font=ui_font(10))       # a whole line in the window's colour
        for tag, colour, more in (
                (HEADING, HEADING_BG, {"font": ui_font(10, "bold"), "spacing1": ABOVE_BELOW,
                                       "spacing3": ABOVE_BELOW}),
                (SUB, TEXT_BG_READONLY, {"font": ui_font(9, "bold"), "foreground": MUTED, "spacing1": ABOVE_BELOW}),
                (NOTE, TEXT_BG_READONLY, {}),
                (BUTTONS, TEXT_BG_READONLY, {"spacing1": ABOVE_BELOW, "spacing3": ABOVE_BELOW}),
                (FIELD, TEXT_BG, {})):
            text.tag_configure(tag, **tag_looks(colour, more))
        text.tag_configure(FIELD_HEAD, font=ui_font(9, "bold"), foreground=MUTED, spacing1=ABOVE_BELOW)
        text.tag_raise(FIELD_HEAD, FIELD)
        # A click puts the keyboard here, and Copy goes to the box that has it.
        text.bind("<Button-1>", lambda e: text.focus_set(), add="+")
        # Tab goes on to the buttons (in a text it would otherwise type a tab).
        text.bind("<Tab>", lambda e: (text.tk_focusNext().focus_set(), "break")[1])
        text.bind("<Shift-Tab>", lambda e: (text.tk_focusPrev().focus_set(), "break")[1])
        # B / I / U are the formatting of the field only; no toolbar here, so no shortcuts either.
        for key in "biu":
            text.bind(f"<{MOD_KEY}-{key}>", lambda e: "break")
        text.bind("<Key>", self._typed_in_a_chunk, add="+")

    def _typed_in_a_chunk(self, event):
        """A printable key pressed while the cursor sits in a chunk types into the field instead:
        it never looks like nothing happened. Commands (Cmd/Ctrl + key) are left alone."""
        text = self.page.text
        command = 0x8 if MOD_KEY == "Command" else 0x4
        if (not event.char or not event.char.isprintable() or event.state & command
                or "fieldstart" not in text.mark_names()):
            return None
        if text.compare("insert", "<", "fieldstart"):
            text.mark_set("insert", "end-1c")
            text.see("insert")
        return None

    def _guard(self) -> None:
        """Only the field takes edits: a Tcl wrapper around the text area's command refuses any insert,
        delete or replace that starts before the mark ``fieldstart`` (a delete that reaches into the
        field is cut down to it). Tcl, not Python, for the reason in RichText._wrap_insert. Open
        (``_gate(True)``) while the page is being made."""
        widget, real = str(self.page.text), self.page._real
        self.tk.call("rename", widget, widget + "_in")
        self.tk.eval(f"""
set ::fieldgate({widget}) 1
proc {widget} {{args}} {{
  if {{!$::fieldgate({widget})}} {{
    switch -- [lindex $args 0] {{
      insert - replace {{
        if {{[{real} compare [lindex $args 1] < fieldstart]}} {{ return }}
      }}
      delete {{
        set a [{real} index [lindex $args 1]]
        if {{[llength $args] > 2}} {{ set b [{real} index [lindex $args 2]] }} else {{ set b [{real} index "$a + 1 chars"] }}
        set f [{real} index fieldstart]
        if {{[{real} compare $b <= $f]}} {{ return }}
        if {{[{real} compare $a < $f]}} {{ set a $f }}
        return [{widget}_in delete $a $b]
      }}
    }}
  }}
  return [{widget}_in {{*}}$args]
}}""")
        self.page.text.bind("<Destroy>", lambda e: self.tk.eval(f"catch {{rename {widget}_in {{}}}}"), add="+")

    def _gate(self, open_: bool) -> None:
        self.tk.eval(f"set ::fieldgate({self.page.text}) {int(open_)}")

    # -- taking the data ------------------------------------------------------------
    def reload(self) -> None:
        """Take the notes from the data again; the page follows now if this tab is shown, else when it is."""
        self.flush()                    # typing belongs to the student it was typed for, saved first
        sid = self.student_id()
        rows = list(self.rows())
        notes = list(self.typed()) if sid is not None else []
        draft = note_chunks.field_draft(notes)
        chunks = note_chunks.page_order(notes, rows, draft)
        recorded = len([s for s in sessions.started(rows) if note_chunks.has_content(s)])
        left_out = len(sessions.started(rows)) - recorded
        line = note_chunks.top_line(len(rows), left_out)
        self.on_change(sessions.notes_title(len(chunks)))
        looks = (sid, line, tuple(tuple(c[1][k] for k in (SHOWN if c[0] == note_chunks.SESSION else TYPED_SHOWN))
                                  for c in chunks))
        self.draft = draft
        if looks == self._looks:
            return                      # nothing to show differently (a list was only reloaded)
        self.chunks, self.line, self._looks = chunks, line, looks
        self._stale = True
        if self.is_shown():
            self._build()

    # -- making the page ------------------------------------------------------------
    def shown(self) -> None:
        """This tab came to the top: make the page again if it is out of date, and put the keyboard in the field."""
        if self._stale:
            self._build()
        self.page.text.focus_set()

    def _build(self) -> None:
        self._stale = False
        text = self.page.text
        sid = self.student_id()
        same = sid == self._field_sid and "fieldstart" in text.mark_names()
        top, before = self._line_of("@0,0"), self._starts
        at_bottom = text.yview()[1] >= 0.999
        offset = cursor_in_field(text) if same else None
        for button in (b for pair in self.buttons.values() for b in pair):
            button.destroy()
        self._gate(True)
        text.delete("1.0", "end")
        self.buttons, self._starts = {}, {}
        for kind, what in page_lines(self.chunks, self.line):
            if kind == BUTTONS:
                self._starts[what] = self._line_of("end-1c") - 1        # its heading is one line
                self._add_buttons(what)
            else:
                self.page.insert_runs("end", [(piece, (kind, *tags)) for piece, tags in what])
        self._make_field()
        text.edit_reset()
        text.edit_modified(False)
        self._field_sid = sid
        self._autosave = note_taking.Autosave(self._read_field, self._store, first=self._read_field())
        self._gate(False)
        if sid is not None and (sid != self._placed_for or at_bottom):
            self._placed_for = sid
            self._to_bottom()
        else:
            text.yview(f"{line_to_show(top, before, self._starts)}.0")
        if offset is not None:
            text.mark_set("insert", f"fieldstart + {offset} chars")

    def _make_field(self) -> None:
        """The head line and the field: white, the head is not editable (before ``fieldstart``)."""
        text = self.page.text
        if self.chunks or self.line:
            self.page.insert_runs("end", [("\n", (GAP,))])
        text.mark_set("headstart", "end-1c")
        text.mark_gravity("headstart", "left")
        self.page.insert_runs("end", [(self._head_text() + "\n", (FIELD_HEAD,))])
        text.mark_set("fieldstart", "end-1c")
        text.mark_gravity("fieldstart", "left")
        runs = _runs(self.draft["text"], self.draft["text_rich"]) if self.draft is not None else []
        lines = sum(t.count("\n") for t, _ in runs)
        self.page.insert_runs("end", [*runs, ("\n" * max(0, FIELD_LINES - 1 - lines), ())])
        text.tag_add(FIELD, "headstart", "end")
        text.mark_set("insert", "fieldstart")

    def _head_text(self, written_at: str | None = None) -> str:
        if self.status:
            return self.status
        written_at = written_at or (self.draft["written_at"] if self.draft is not None
                                    and (self.draft["text"] or "").strip() else None)
        return note_chunks.field_title(written_at)

    def _set_head(self, written_at: str | None = None) -> None:
        """Say again, in place, what the line above the field says (no page is made again)."""
        text = self.page.text
        if "fieldstart" not in text.mark_names():
            return
        new = self._head_text(written_at)
        if text.get("headstart", "fieldstart -1c") == new:
            return
        self._gate(True)
        try:
            text.delete("headstart", "fieldstart -1c")
            text.insert("headstart", new, (FIELD_HEAD, FIELD))
        finally:
            self._gate(False)

    def _to_bottom(self) -> None:
        """Show the end of the page with the keyboard in the field. Lines are laid out later than they are
        inserted, so one request stops short: it is repeated when the page is next idle and when the
        text area is next given a size, for a moment."""
        text = self.page.text
        text.mark_set("insert", "fieldstart")
        self._bottom_until = True
        self.after(500, lambda: setattr(self, "_bottom_until", False))
        self._scroll_end()
        self.after_idle(self._scroll_end)

    def _scroll_end(self) -> None:
        text = self.page.text
        text.update_idletasks()
        text.yview_moveto(1.0)

    def _configured(self, _event=None) -> None:
        if self._bottom_until:
            self._scroll_end()

    def _line_of(self, index: str) -> int:
        return int(self.page.text.index(index).split(".")[0])

    def _add_buttons(self, sid: int) -> None:
        text = self.page.text
        row = text.index("end-1c")
        made = []
        for label, command in (("Go to AI summary", self.go_to_summary), ("Edit session", self.edit_session)):
            button = ttk.Button(text, text=label, cursor="arrow", command=lambda c=command: c(sid))
            # The wheel and trackpad keep scrolling the page over a button: the button sits inside the
            # page's text, which is a scroll area (widgets.ScrolledText), and the innermost area wins.
            # Reached with the Tab key while out of sight: scroll to it.
            button.bind("<FocusIn>", lambda e, b=button: text.see(str(b)))
            text.window_create("end", window=button, padx=3)
            made.append(button)
        text.insert("end", "\n")
        text.tag_add(BUTTONS, row, "end-1c")
        self.buttons[sid] = tuple(made)

    # -- the field: saving what is typed ----------------------------------------------
    def _read_field(self) -> tuple[str, str]:
        """(plain, formatted) of what is in the field, without the blank lines kept under it."""
        text = self.page.text
        if "fieldstart" not in text.mark_names():
            return ("", "")
        runs = rich_text.strip(self.page.get_runs("fieldstart", "end-1c"))
        return "".join(t for t, _ in runs), rich_text.dump(runs)

    def _store(self, plain: str, formatted: str) -> None:
        sid = self._field_sid
        if sid is None:
            return
        written = self.save_typed(sid, plain, formatted)
        self.status = ""
        self._set_head(written)

    def _modified(self, _event=None) -> None:
        text = self.page.text
        if not text.edit_modified():
            return
        text.edit_modified(False)
        if self._timer:
            self.after_cancel(self._timer)
        self._timer = self.after(SAVE_MS, self.flush)

    def flush(self) -> None:
        """Save the field now if it changed (also on leaving the tab, another student and quitting). A
        failed save is said in the line above the field, never lost silently."""
        if self._timer:
            self.after_cancel(self._timer)
            self._timer = None
        try:
            self._autosave.flush()
        except Exception as exc:
            self.status = f"Not saved: {exc}"
            self._set_head()
