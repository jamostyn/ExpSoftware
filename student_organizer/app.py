"""Main window."""

from __future__ import annotations

import importlib
import importlib.util
import sqlite3
import sys
import tkinter as tk
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__, config, exchange, exchange_window, importing, in_use, sessions, times, todos, updates
from .compat import (ACCENT, FILE_MANAGER, IS_MAC, IS_WIN, MOD_KEY, MOD_LABEL, MUTED,
                     RIGHT_CLICK_EVENTS, TAB_TITLE_PADDING, TABBED_AREA_PADDING, TEXT_FG,
                     enable_dpi_awareness, open_path, refresh_timezone, resource_path,
                     set_window_icon, ui_font)
from .contact_roles import absent_roles
from .contacts import describe_contact, describe_missing, missing_contacts, recipients
from .email_templates import TemplatesDialog
from .todo_tab import TodoTab
from .email_update import UpdateWindow
from .navigation import BackForward
from . import note_chunks
from .notes_tab import NotesTab
from .notes_window import NotesWindow
from .places import Place
from .places import exists as place_exists
from .datepicker import DateTimeField
from .session_form import MEETING_FIELDS, subject_choices, validate_meeting
from .convert import NotConverted, reason
from .db import Database, NewerData, must_convert, settle_unfinished
from .practice import CompletionDialog, ProblemLibrary, assignment_label, result_text, score_of
from .settings_dialog import SettingsDialog
from .school import format_grad, year_label
from .student_form import STUDENT_FIELDS, contact_fields, form_values, validate_student
from .name_lists import NameListDialog
from .times import DATETIME_FMT, normalize_datetime, now_str
from .unfinished import LEAVE_OUT, REPAIR, Unsettled
from .update_button import CHECK, UpdateButton
from .rich_box import RichText
from .scroll_body import ScrollBody
from .shared_parts import scroll
from .session_panel import SessionPanel
from .widgets import (MIN_TABLE_WIDTH, FormDialog, ScrolledText, Table, confirm, first_line,
                      rows_height)
from .window_fit import ask_small, fit, limit_panes, place_divider, refit, wrap_label

APP_TITLE = config.DISPLAY_NAME

# How often to check whether the computer's time zone changed, and to move on the clock
# showing the student's time. A minute, because that clock shows minutes.
CLOCK_MS = 60_000
ALL_TAGS = "All tags"  # the tag filter's 'no filter' choice

CHANNELS = ["Email", "Text", "Phone call", "Voicemail", "In person", "Other"]


def _display_name(student) -> str:
    """'Robert Smith (Bobby)', or just the name when there's no preferred one."""
    preferred = student["preferred_name"]
    return f"{student['name']} ({preferred})" if preferred else student["name"]


def _validate_message(v: dict) -> dict:
    v["sent_at"] = normalize_datetime(v["sent_at"])
    return v


def _pretty_date(value: str | None) -> str:
    if not value:
        return "—"
    try:
        dt = datetime.strptime(value, DATETIME_FMT)
    except ValueError:
        return value
    days = (datetime.now().date() - dt.date()).days
    when = dt.strftime("%a %b %d, %Y %I:%M %p").replace(" 0", " ")
    if days == 0:
        rel = "today"
    elif days == 1:
        rel = "yesterday"
    elif days > 1:
        rel = f"{days} days ago"
    elif days == -1:
        rel = "tomorrow"
    else:
        rel = f"in {-days} days"
    return f"{when}  ({rel})"


OPENING_SIZE = (1200, 760)
STAT_CAPTION_WRAP = 90      # pixels: the Overview's number captions wrap ("assignments logged")
SHORT_TABLE_ROWS = 4        # rows a table asks for; it scrolls, so a window can be short
PRACTICE_TABLE_ROWS = 1     # the Practice tab has two tables above each other, under two rows of buttons (the Back and Forward row above the pages took one row's height)
HISTORY_ROWS = 1            # the history under the checklist; its two lines of buttons need about as much
TAB_PADDING = (12, 6)       # around a student tab's content: sides, top and bottom (a small screen is short)
LONG_NAME = 40              # characters; a longer name gets a smaller heading instead of several big lines
LEFT_PANE_WIDTH = 380       # opening width of the student list; it can be dragged narrower


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.withdraw()     # stays hidden until main() shows it (tests build it and never do)
        self.title(APP_TITLE)
        set_window_icon(self, resource_path("assets"))
        self._style()
        self.db: Database | None = None
        self.student_id: int | None = None
        self._notes_windows: dict[int, NotesWindow] = {}     # session id -> its note-taking window
        self._zone_shown = times.my_zone()
        self._kept_out = False  # data found but not opened (too new, or in use elsewhere)
        self._lock = ""  # token of our in-use note in the data folder
        self._told_taken_over = False
        self.update_backend = updates.current()  # None: running from source, nothing to follow
        self.update_button: UpdateButton | None = None
        self._pinned_session: int | None = None   # the session a jump showed (see _here)

        self._build_menu()
        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._quit)
        if IS_MAC:  # Cmd+Q / the app menu's Quit should close the database cleanly too
            try:
                self.createcommand("tk::mac::Quit", self._quit)
                self.createcommand("tk::mac::ShowPreferences", self._open_settings)  # Cmd+,
            except tk.TclError:
                pass
        # The smallest size comes from the content (window_fit); 1200x760 is only how big it opens.
        fit(self, size=OPENING_SIZE)
        self.after(50, self._startup)

    # -- setup ----------------------------------------------------------
    def _style(self):
        style = ttk.Style(self)
        if IS_WIN and "vista" in style.theme_names():
            style.theme_use("vista")
        from tkinter import font as tkfont
        if IS_WIN:  # macOS/Linux keep their own system UI font and size
            for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
                try:
                    tkfont.nametofont(name).configure(family="Segoe UI", size=10)
                except tk.TclError:
                    pass
        style.configure("Treeview", rowheight=26)
        style.configure("Treeview.Heading", font=ui_font(10, "bold"))
        style.configure("Header.TLabel", font=ui_font(16, "bold"))
        style.configure("LongHeader.TLabel", font=ui_font(10, "bold"))
        style.configure("Sub.TLabel", foreground=MUTED)
        style.configure("Stat.TLabel", font=ui_font(18, "bold"), foreground=ACCENT)
        style.configure("StatCap.TLabel", foreground=MUTED)
        style.configure("TNotebook.Tab", padding=TAB_TITLE_PADDING)
        if TABBED_AREA_PADDING:
            style.configure("TNotebook", padding=TABBED_AREA_PADDING)

    def _build_menu(self):
        menubar = tk.Menu(self, tearoff=False)
        # One menu per kind of thing: File (the app), All students (things that cover every
        # student), Selected student (things done to the student chosen in the list).
        filem = tk.Menu(menubar, tearoff=False)
        filem.add_command(label="Settings…", command=self._open_settings)
        filem.add_command(label="Change data folder…", command=self._choose_folder)
        filem.add_command(label=f"Open data folder in {FILE_MANAGER}", command=self._open_folder)
        filem.add_separator()
        filem.add_command(label="Export data…", command=lambda: self._exchange(exchange_window.export_data, alone=False))
        filem.add_command(label="Import data…", command=lambda: self._exchange(exchange_window.import_data))
        filem.add_separator()
        self._file_menu, self._differences_at = filem, filem.index("end") + 1
        filem.add_command(label="", command=lambda: self._exchange(exchange_window.DifferencesWindow))
        filem.add_command(label="", command=lambda: self._exchange(exchange_window.undo_import))
        self.count_differences()
        filem.add_separator()
        filem.add_command(label="Exit", command=self._quit)
        menubar.add_cascade(label="File", menu=filem)

        allm = tk.Menu(menubar, tearoff=False)
        allm.add_command(label="New student…", command=self._add_student,
                         accelerator=f"{MOD_LABEL}+N")
        allm.add_command(label="Add to-do (any student)…", command=self._add_any_todo)
        allm.add_separator()
        allm.add_command(label="Subject list…", command=lambda: self._edit_list("subject"))
        allm.add_command(label="Tag list…", command=lambda: self._edit_list("tag"))
        allm.add_command(label="Problem library…", command=self._open_library)
        allm.add_command(label="Email templates…", command=self._edit_templates)
        menubar.add_cascade(label="All students", menu=allm)

        studentm = tk.Menu(menubar, tearoff=False)
        studentm.add_command(label="Edit student…", command=self._edit_student)
        studentm.add_separator()
        studentm.add_command(label="Log session…", command=lambda: self._add_meeting(),
                             accelerator=f"{MOD_LABEL}+M")
        studentm.add_command(label="Log parent message…", command=lambda: self._add_message(),
                             accelerator=f"{MOD_LABEL}+P")
        studentm.add_command(label="Take session notes…", command=lambda: self._take_notes())
        studentm.add_command(label="Write update…", command=lambda: self._write_update())
        studentm.add_command(label="Add to-do…", command=self._add_student_todo)
        studentm.add_command(label="Log assignment completion…",
                             command=lambda: (self._show_tab(self.practice_tab),
                                              self._log_completion()))
        studentm.add_separator()
        studentm.add_command(label="Delete student…", command=self._delete_student)
        menubar.add_cascade(label="Selected student", menu=studentm)

        helpm = tk.Menu(menubar, tearoff=False)
        if self.update_backend:
            helpm.add_command(label=f"{CHECK}…", command=lambda: self.update_button.clicked())
            self._help_menu = helpm
        helpm.add_command(label="About", command=self._about)
        menubar.add_cascade(label="Help", menu=helpm)
        self.config(menu=menubar)

        self.bind_all(f"<{MOD_KEY}-n>", lambda e: self._add_student())
        self.bind_all(f"<{MOD_KEY}-m>", lambda e: self._add_meeting())
        self.bind_all(f"<{MOD_KEY}-p>", lambda e: self._add_message())

    def _build_layout(self):
        # The bottom bar goes first: in a small window, what is packed last gets squeezed out.
        bottom = ttk.Frame(self)
        bottom.pack(fill="x", side="bottom")
        if self.update_backend:
            self.update_button = UpdateButton(bottom, self._restart, self.update_backend,
                                              self._update_busy)
            self.update_button.pack(side="right", padx=4, pady=2)
        self.status = ttk.Label(bottom, text="", relief="sunken", anchor="w", padding=(8, 2))
        self.status.pack(side="left", fill="x", expand=True)
        wrap_label(self.status, margin=16)   # its own padding is 8 on each side

        # Back and Forward, top left, above both pages (navigation.py; what a place is: places.py).
        self.nav = BackForward(self, self._here, self._show_place, self._place_exists)
        self.nav.bar.pack(fill="x", side="top", padx=6, pady=(2, 0))
        self.nav.bind_keys(self)

        # Two pages, both about every student: the Students page (the list, and the tabs of the
        # student chosen in it) and the All to-dos list. Choosing a student never changes this row.
        self.main_tabs = ttk.Notebook(self)
        self.main_tabs.pack(fill="both", expand=True)
        self.students_page = ttk.Frame(self.main_tabs)
        self.main_tabs.add(self.students_page, text="Students")
        paned = ttk.PanedWindow(self.students_page, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Left: student list
        left = ttk.Frame(paned, padding=(10, 4, 4, 4))
        ttk.Label(left, text="Students", font=ui_font(12, "bold")).pack(anchor="w")
        # The buttons are packed before the list, so a short window shortens the list, not the buttons.
        bar = ttk.Frame(left)
        bar.pack(fill="x", side="bottom", pady=(6, 0))
        ttk.Button(bar, text="+ New student", command=self._add_student).pack(side="left")
        ttk.Button(bar, text="Edit", command=self._edit_student).pack(side="left", padx=4)
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._load_students())
        search = ttk.Entry(left, textvariable=self.search_var)
        search.pack(fill="x", pady=(4, 2))
        self.subject_filter = tk.StringVar(value="All subjects")
        self.subject_combo = ttk.Combobox(left, textvariable=self.subject_filter,
                                          state="readonly", values=["All subjects"])
        self.subject_combo.pack(fill="x", pady=(2, 2))
        self.subject_combo.bind("<<ComboboxSelected>>", lambda e: self._load_students())
        self.tag_filter = tk.StringVar(value=ALL_TAGS)
        self.tag_combo = ttk.Combobox(left, textvariable=self.tag_filter,
                                      state="readonly", values=[ALL_TAGS])
        self.tag_combo.pack(fill="x", pady=(0, 2))
        self.tag_combo.bind("<<ComboboxSelected>>", lambda e: self._load_students())
        self.show_inactive = tk.BooleanVar(value=False)
        ttk.Checkbutton(left, text="Show inactive students", variable=self.show_inactive,
                        command=self._load_students).pack(anchor="w", pady=(0, 4))
        self.students = Table(left, [("name", "Name", 135), ("year", "Year", 75),
                                     ("last", "Last session", 95), ("flag", "⚠", 28)],
                              height=SHORT_TABLE_ROWS, stretch_col="name")
        self.students.pack(fill="both", expand=True)
        self.students.bind_select(self._on_student_select)
        self.students.bind_activate(self._edit_student)
        paned.add(left, weight=0)

        # Right: the chosen student's tabs
        right = ttk.Frame(paned, padding=(4, 4, 10, 4))
        head = ttk.Frame(right)
        head.pack(fill="x")
        self.header = ttk.Label(head, text="", style="Header.TLabel")
        self.header.pack(fill="x")
        wrap_label(self.header)
        self.subheader = ttk.Label(head, text="", style="Sub.TLabel")
        self.subheader.pack(fill="x")
        wrap_label(self.subheader)

        self.tabs = ttk.Notebook(right)
        self.tabs.pack(fill="both", expand=True, pady=(4, 0))
        self._build_overview_tab()
        self._build_meetings_tab()
        self._build_notes_tab()
        self._build_messages_tab()
        self._build_practice_tab()
        self._build_student_todo_tab()
        paned.add(right, weight=1)
        limit_panes(paned)
        place_divider(paned, 0, LEFT_PANE_WIDTH)
        self._build_todo_tab()

    def _set_title(self, notebook, tab, title: str) -> None:
        """A tab's title with its count. A longer one can widen the row of tabs, so measure again."""
        if notebook.tab(tab, "text") != title:
            notebook.tab(tab, text=title)
            refit(self)

    def _build_overview_tab(self):
        # It scrolls: it is all text (no buttons), as long as the student's contacts and tags make it.
        self.overview_tab = ttk.Frame(self.tabs, padding=TAB_PADDING)
        self.tabs.add(self.overview_tab, text="Overview")
        page = ScrollBody(self.overview_tab)
        page.pack(fill="both", expand=True)
        tab = page.inner
        stats = ttk.Frame(tab)
        stats.pack(fill="x")
        self.stat_labels = {}
        for i, (key, cap) in enumerate([("meetings", "sessions"), ("hours", "hours tutored"),
                                        ("messages", "parent messages"),
                                        ("attempts", "assignments logged"),
                                        ("accuracy", "accuracy")]):
            box = ttk.Frame(stats, padding=(0, 0, 14, 0))
            box.grid(row=0, column=i, sticky="nw")
            lbl = ttk.Label(box, text="—", style="Stat.TLabel")
            lbl.pack(anchor="w")
            ttk.Label(box, text=cap, style="StatCap.TLabel", wraplength=STAT_CAPTION_WRAP).pack(
                anchor="w")
            self.stat_labels[key] = lbl

        info = ttk.Frame(tab, padding=(0, 16, 0, 0))
        info.pack(fill="x")
        self.info_vars = {}
        for r, (key, label) in enumerate([("last_meeting", "Last session"),
                                          ("last_message", "Last parent message"),
                                          ("up_next", "Up next"),
                                          ("their_time", "Their time now"),
                                          ("subjects", "Subjects"),
                                          ("tags", "Tags"),
                                          ("year", "Year"), ("grad", "Graduation"),
                                          ("contacts", "Contacts")]):
            ttk.Label(info, text=label + ":", font=ui_font(10, "bold")).grid(
                row=r, column=0, sticky="nw", padx=(0, 12), pady=2)
            var = tk.StringVar()
            value = ttk.Label(info, textvariable=var)
            value.grid(row=r, column=1, sticky="we", pady=2)
            wrap_label(value)       # a long list of contacts wraps instead of widening the window
            self.info_vars[key] = var
        info.columnconfigure(1, weight=1)

        # Notes typed before the Notes box left the student form. Shown only for
        # students who have some (see _show_old_notes), so nothing is lost.
        self.old_notes_frame = ttk.Frame(tab)
        ttk.Label(self.old_notes_frame, text="Earlier notes", font=ui_font(10, "bold")).pack(
            anchor="w", pady=(16, 2))
        self.overview_notes = ScrolledText(self.old_notes_frame, height=6, readonly=True)
        self.overview_notes.pack(fill="both", expand=True)

        self.summary_label = ttk.Label(tab, text="Latest session summary",
                                       font=ui_font(10, "bold"))
        self.summary_label.pack(anchor="w", pady=(12, 2))
        self.overview_summary = RichText(tab, height=8, readonly=True)
        self.overview_summary.pack(fill="both", expand=True)

    def _build_list_tab(self, title, columns, stretch, add, edit, delete, preview_label,
                        extra=()):
        tab = ttk.Frame(self.tabs, padding=TAB_PADDING)
        self.tabs.add(tab, text=title)
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 6))
        ttk.Button(bar, text=f"+ {add[0]}", command=add[1]).pack(side="left")
        ttk.Button(bar, text="Edit", command=edit).pack(side="left", padx=4)
        ttk.Button(bar, text="Delete", command=delete).pack(side="left")
        for label, command in extra:            # e.g. Write update on the Sessions tab
            ttk.Button(bar, text=label, command=command).pack(side="left", padx=(2 if IS_MAC else 12, 0))   # a Mac button's frame is the gap
        paned = ttk.PanedWindow(tab, orient="vertical")
        paned.pack(fill="both", expand=True)
        table = Table(paned, columns, height=SHORT_TABLE_ROWS, stretch_col=stretch)
        paned.add(table, weight=1)
        holder = ttk.Frame(paned)
        ttk.Label(holder, text=preview_label, font=ui_font(10, "bold")).pack(
            anchor="w", pady=(6, 2))
        preview = RichText(holder, height=10, readonly=True)
        preview.pack(fill="both", expand=True)
        paned.add(holder, weight=2)
        table.bind_activate(edit)
        limit_panes(paned)
        return table, preview, tab

    def _build_meetings_tab(self):
        self.meetings, self.meeting_preview, self.sessions_tab = self._build_list_tab(
            "Sessions",
            [("when", "Date / time", 150), ("theirs", "Student's time", 130),
             ("len", "Minutes", 70), ("status", "Status", 130), ("subject", "Subject", 120),
             ("title", "Title / focus", 180), ("summary", "Summary", 280)],
            "summary", ("Log session", self._add_meeting), self._edit_meeting,
            self._delete_meeting, "AI summary & notes",
            extra=[("Take notes…", lambda: self._take_notes()),
                   ("Write update…", lambda: self._write_update())])
        self.meetings.bind_select(self._preview_meeting)

    def _build_notes_tab(self):
        self.notes_tab = NotesTab(
            self.tabs, rows=lambda: (self.db.list_meetings(self.student_id)
                                     if self.db and self.student_id is not None else []),
            typed=self._typed_notes, save_typed=self._save_typed_note, student_id=lambda: self.student_id,
            is_shown=self._notes_on_top, go_to_summary=self._show_session,
            edit_session=lambda sid: self._edit_meeting(sid),
            on_change=lambda title: self._set_title(self.tabs, self.notes_tab, title), padding=TAB_PADDING)
        self.tabs.add(self.notes_tab, text="Notes")

    def _typed_notes(self):
        """The student's typed notes; any open draft whose next session was recorded closes first."""
        if not (self.db and self.student_id is not None):
            return []
        self.db.settle_student_notes(self.student_id)
        return self.db.list_student_notes(self.student_id)

    def _save_typed_note(self, student_id: int, plain: str, formatted: str):
        """Save the Notes page's field; gives back the day the draft began (shown, in this zone)."""
        self.db.save_typed_note(student_id, plain, formatted)
        draft = note_chunks.field_draft(self.db.list_student_notes(student_id))
        return draft["written_at"] if draft is not None and plain else None

    def _notes_on_top(self) -> bool:
        return (self.main_tabs.select() == str(self.students_page)
                and self.tabs.select() == str(self.notes_tab))

    def _build_messages_tab(self):
        self.messages, self.message_preview, self.messages_tab = self._build_list_tab(
            "Parent messages",
            [("when", "Sent", 150), ("channel", "Via", 90), ("to", "To", 160),
             ("subject", "Subject", 380)],
            "subject", ("Log parent message", self._add_message), self._edit_message,
            self._delete_message, "Message")
        self.messages.bind_select(self._preview_message)

    def _todo_tab(self, parent, name, student_id, set_title):
        """One view of the one stored to-do list: every student's (All to-dos page) or only the
        selected student's (their To-do tab). Any change in one reloads both."""
        return TodoTab(
            parent, db_of=lambda: self.db,
            load_todos=lambda done, sid: todos.everything(self.db, done, name_of=_display_name,
                                                          student_id=sid),
            students=lambda: todos.student_choices(self.db, _display_name),
            current_student=lambda: self.student_id, on_open=self._open_todo,
            on_change=set_title, student_id=student_id, name=name, after_edit=self._reload_todos)

    def _build_todo_tab(self):
        self.todo_tab = self._todo_tab(
            self.main_tabs, "All to-dos", None,
            lambda title: self._set_title(self.main_tabs, self.todo_tab, title))
        self.main_tabs.add(self.todo_tab, text="All to-dos")
        # A to-do can turn overdue at midnight with the app open, so a list is redone each time
        # it is shown (either page, or the student's own tab).
        self.main_tabs.bind("<<NotebookTabChanged>>", self._todos_maybe_shown, add="+")
        self.tabs.bind("<<NotebookTabChanged>>", self._todos_maybe_shown, add="+")
        # A new tab or page is a new place for Back, and the Notes boxes are built when shown.
        for notebook in (self.main_tabs, self.tabs):
            notebook.bind("<<NotebookTabChanged>>", self._tab_changed, add="+")

    def _build_student_todo_tab(self):
        self.student_todos = self._todo_tab(
            self.tabs, "To-do", lambda: self.student_id,
            lambda title: self._set_title(self.tabs, self.student_todos, title))
        self.tabs.add(self.student_todos, text="To-do")

    def _reload_todos(self):
        """Both lists (and their titles) from the stored to-dos."""
        self.todo_tab.reload()
        self.student_todos.reload()

    def _todos_maybe_shown(self, _event=None):
        if self.db is None:
            return
        page = self.main_tabs.select()
        if page == str(self.todo_tab) or (page == str(self.students_page)
                                          and self.tabs.select() == str(self.student_todos)):
            self._reload_todos()

    def _add_student_todo(self):
        if self._require_student():
            self._show_tab(self.student_todos)
            self.student_todos.add()

    def _tab_changed(self, _event=None) -> None:
        if self.db is None:
            return
        if self._notes_on_top():
            self.notes_tab.shown()
        self.nav.visit()

    def _add_any_todo(self):
        if self.db:
            self.main_tabs.select(self.todo_tab)
            self.nav.visit()
            self.todo_tab.add()

    def _show_tab(self, tab) -> None:
        """Show one of the selected student's tabs (and the Students page that holds them)."""
        self.main_tabs.select(self.students_page)
        self.tabs.select(tab)
        self.nav.visit()

    def _show_student(self, sid: int) -> None:
        """Select a student, clearing the list's filters if they hide them."""
        if not self.students.tree.exists(str(sid)):
            self.search_var.set("")
            self.subject_filter.set("All subjects")
            self.tag_filter.set(ALL_TAGS)
            if not self.db.get_student(sid)["active"]:
                self.show_inactive.set(True)
        self.student_id = sid
        self._load_students()

    def _open_todo(self, todo) -> None:
        """Go where a to-do can be done (a step Back can return from)."""
        if todo.student_id is None:
            return
        self._show_student(todo.student_id)
        if todo.go == todos.GO_MESSAGES:
            self._show_tab(self.messages_tab)
        elif todo.go == todos.GO_SESSION:
            self._show_session(todo.item_id)
        elif todo.go == todos.GO_STUDENT:
            self._show_tab(self.overview_tab)
            self._edit_student()
        else:
            self._show_tab(self.overview_tab)

    # -- Back and Forward --------------------------------------------------------
    def _here(self) -> Place | None:
        """Where the person is: the page, the student, the student's tab, and the session a jump
        showed while it is still the one selected on the Sessions tab. None: nowhere to record.
        Tab events arrive late, so this must give the same place until the person moves."""
        if self.db is None or self.student_id is None:
            return None
        page, tab = str(self.main_tabs.select()), str(self.tabs.select())
        on_sessions = page == str(self.students_page) and tab == str(self.sessions_tab)
        session = (self._pinned_session
                   if on_sessions and self.meetings.selected_id() == self._pinned_session else None)
        return Place(page, self.student_id, tab, session)

    def _place_exists(self, place: Place) -> bool:
        return self.db is not None and place_exists(place, self.db)

    def _show_place(self, place: Place) -> None:
        if not self._place_exists(place):
            return
        if place.student_id != self.student_id:
            self._show_student(place.student_id)
        self.main_tabs.select(place.page)
        self.tabs.select(place.tab)
        self._pinned_session = place.session_id
        if place.session_id is not None:
            self.meetings.select(place.session_id)
            self._preview_meeting()

    def _show_session(self, session_id: int) -> None:
        """Open a session on the Sessions tab, its AI summary in view (the Notes tab's Go to AI
        summary, and a to-do about a session)."""
        session = self.db.get_meeting(session_id)
        if session is None:
            return
        if session["student_id"] != self.student_id:
            self._show_student(session["student_id"])
        self.meetings.select(session_id)
        self._preview_meeting()
        self.meeting_preview.text.yview_moveto(0)       # the summary comes first
        self._pinned_session = session_id
        self._show_tab(self.sessions_tab)               # records the place

    def _build_practice_tab(self):
        tab = self.practice_tab = ttk.Frame(self.tabs, padding=TAB_PADDING)
        self.tabs.add(tab, text="Practice")
        bar = ttk.Frame(tab)
        bar.pack(fill="x", pady=(0, 4))
        ttk.Label(bar, text="Curriculum:").pack(side="left")
        self.curr_var = tk.StringVar()
        self.curr_combo = ttk.Combobox(bar, textvariable=self.curr_var, state="readonly", width=22)
        self.curr_combo.pack(side="left", padx=(4, 12))
        self.curr_combo.bind("<<ComboboxSelected>>", lambda e: self._curriculum_changed())
        ttk.Label(bar, text="Show:").pack(side="left")
        self.show_var = tk.StringVar(value="All")
        show = ttk.Combobox(bar, textvariable=self.show_var, state="readonly", width=16,
                            values=["All", "Not done yet", "Done", "Needs work (<80%)", "Planned"])
        show.pack(side="left", padx=4)
        show.bind("<<ComboboxSelected>>", lambda e: self._load_practice())

        # Two lines: in one, the buttons would be wider than a small screen on a Mac. Remove from
        # plan is under the first button for the selected assignment; the view's are at the end, over
        # all the other columns (over one alone, they would widen the first line too).
        actions = ttk.Frame(tab)
        actions.pack(fill="x", pady=(0, 4))
        ttk.Label(actions, text="Selected assignment:").grid(row=0, column=0, padx=(0, 6))
        for column, (text, command) in enumerate((
                ("+ Log completion", self._log_completion),
                ("+ Next session", lambda: self._plan_selected("Session")),
                ("+ Homework", lambda: self._plan_selected("Homework"))), start=1):
            ttk.Button(actions, text=text, command=command).grid(row=0, column=column, sticky="w",
                                                                 padx=(0, 4))
        ttk.Button(actions, text="Remove from plan", command=self._unplan_selected).grid(
            row=1, column=1, sticky="w", padx=(0, 4), pady=(4, 0))
        view = ttk.Frame(actions)
        view.grid(row=1, column=2, columnspan=3, sticky="e", pady=(4, 0))
        ttk.Button(view, text="Expand all", command=lambda: self._expand_all(True)).pack(side="left")
        ttk.Button(view, text="Collapse all", command=lambda: self._expand_all(False)).pack(
            side="left", padx=(4, 0))
        actions.columnconfigure(4, weight=1)

        # The checklist with the history under it, and Up next beside both (so the page is no
        # taller than a small screen).
        split = ttk.PanedWindow(tab, orient="horizontal")
        split.pack(fill="both", expand=True)
        paned = ttk.PanedWindow(split, orient="vertical")
        holder = ttk.Frame(paned)
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        ask_small(holder, MIN_TABLE_WIDTH, rows_height(holder, PRACTICE_TABLE_ROWS))
        cols = [("plan", "Planned", 95), ("status", "Status", 90), ("date", "Completed", 100), ("where", "Where", 90),
                ("result", "Result", 170), ("score", "Score", 70)]
        tree = ttk.Treeview(holder, columns=[c[0] for c in cols], show="tree headings",
                            selectmode="browse")
        tree.heading("#0", text="Assignment")
        tree.column("#0", width=300, stretch=True)
        for key, head, width in cols:
            tree.heading(key, text=head)
            tree.column(key, width=width, stretch=False, anchor="w")
        vsb = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        scroll.add(tree)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        tree.tag_configure("section", font=ui_font(11, "bold"), background="#e8eef6",
                           foreground=TEXT_FG)
        tree.tag_configure("group", font=ui_font(10, "bold"))
        tree.tag_configure("good", background="#e6f4ea", foreground=TEXT_FG)
        tree.tag_configure("needswork", background="#fdeee0", foreground=TEXT_FG)
        tree.bind("<<TreeviewSelect>>", lambda e: self._load_history())
        tree.bind("<Double-1>", self._checklist_double_click)
        tree.bind("<Return>", lambda e: self._log_completion())
        for event in RIGHT_CLICK_EVENTS:
            tree.bind(event, self._checklist_menu)
        tree.tag_configure("planned", foreground=ACCENT)
        self.checklist = tree
        self._group_iids: dict = {}
        paned.add(holder, weight=3)

        self.check_menu = tk.Menu(self, tearoff=False)
        self.check_menu.add_command(label="Log completion…", command=self._log_completion)
        self.check_menu.add_separator()
        self.check_menu.add_command(label="Add to next session",
                                    command=lambda: self._plan_selected("Session"))
        self.check_menu.add_command(label="Assign as homework",
                                    command=lambda: self._plan_selected("Homework"))
        self.check_menu.add_command(label="Remove from plan", command=self._unplan_selected)

        hist = ttk.Frame(paned)
        self.hist_label = ttk.Label(hist, text="", font=ui_font(10, "bold"))
        self.hist_label.pack(fill="x", pady=(4, 2))
        wrap_label(self.hist_label)
        btns = ttk.Frame(hist)      # beside the table, so a short window keeps both
        btns.pack(side="right", anchor="n", padx=(6, 0))
        ttk.Button(btns, text="+ Log completion", command=self._log_completion).pack(
            fill="x", pady=(0, 2))
        for text, command in (("Edit", self._edit_attempt), ("Delete", self._delete_attempt)):
            ttk.Button(btns, text=text, command=command).pack(
                side="left", fill="x", expand=True)
        self.attempts = Table(hist, [("when", "Completed", 140), ("where", "Where", 90),
                                     ("result", "Result", 170), ("score", "Score", 70),
                                     ("notes", "Notes", 300)], height=HISTORY_ROWS,
                              stretch_col="notes")
        self.attempts.pack(side="left", fill="both", expand=True)
        self.attempts.bind_activate(self._edit_attempt)
        paned.add(hist, weight=1)
        limit_panes(paned)
        split.add(paned, weight=3)
        split.add(self._build_up_next(split), weight=1)
        limit_panes(split)

    def _build_up_next(self, master):
        frame = ttk.Frame(master, padding=(8, 0, 0, 0))
        top = ttk.Frame(frame)      # the arrows share the title's line: the panel can be narrow and short
        top.pack(fill="x")
        ttk.Label(top, text="Up next", font=ui_font(11, "bold")).pack(side="left")
        ttk.Button(top, text="↓", width=3, command=lambda: self._move_plan(1)).pack(side="right")
        ttk.Button(top, text="↑", width=3, command=lambda: self._move_plan(-1)).pack(
            side="right", padx=4)
        hint = ttk.Label(frame, text="Double-click to log it as done.", style="Sub.TLabel")
        hint.pack(fill="x")
        wrap_label(hint)
        btns = ttk.Frame(frame)     # packed before the list, so a short window shortens the list
        btns.pack(fill="x", side="bottom")
        ttk.Button(btns, text="Remove", command=self._remove_plan).pack(side="left")
        ttk.Button(btns, text="Done…", command=self._log_from_plan).pack(side="right", padx=(4, 0))
        holder = ttk.Frame(frame)
        holder.pack(fill="both", expand=True, pady=4)
        holder.columnconfigure(0, weight=1)
        holder.rowconfigure(0, weight=1)
        ask_small(holder, MIN_TABLE_WIDTH, rows_height(holder, PRACTICE_TABLE_ROWS))
        tree = ttk.Treeview(holder, columns=("added",), show="tree headings",
                            selectmode="browse")
        tree.heading("#0", text="Assignment")
        tree.heading("added", text="Added")
        tree.column("#0", width=220, stretch=True)
        tree.column("added", width=70, stretch=False)
        vsb = ttk.Scrollbar(holder, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        scroll.add(tree)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        tree.tag_configure("head", font=ui_font(10, "bold"), background="#e8eef6",
                           foreground=TEXT_FG)
        tree.bind("<Double-1>", self._up_next_double_click)
        tree.bind("<<TreeviewSelect>>", lambda e: self._up_next_selected())
        self.up_next = tree
        return frame

    # -- data folder ----------------------------------------------------
    def _tick(self):
        """Every minute: follow the computer's time zone, and move the student's clock on."""
        self._follow_timezone()
        self._watch_in_use()
        self.after(CLOCK_MS, self._tick)

    def _follow_timezone(self):
        if self.tk.call("grab", "current"):
            return  # a form is open: what's typed in it belongs to the zone it opened in
        refresh_timezone()
        if self.db and times.my_zone() != self._zone_shown:
            self._show_status()
            self._load_students()  # reloads every time on screen
        elif self.db and self.student_id is not None:
            self._show_their_time(self.db.get_student(self.student_id))

    def _show_status(self):
        self._zone_shown = times.my_zone()
        self.status.configure(text=f"Data folder: {self.db.data_dir}      "
                                   f"Your time zone: {times.describe_my_zone()}")

    def _show_their_time(self, student):
        self.info_vars["their_time"].set(times.describe_zone_now(student["time_zone"])
                                         or "— (no time zone set)")

    def _startup(self):
        self.after(CLOCK_MS, self._tick)
        folder = config.get_data_dir()
        if folder and folder.is_dir() and self._open_db(folder):
            self._startup_done()
            return
        if self._kept_out:
            return  # stay open without data: Settings or the update button can sort it out
        if folder:
            messagebox.showwarning(
                APP_TITLE, f"The data folder\n\n{folder}\n\ncan't be found (is the drive "
                "connected?). Please choose where your student data lives.", parent=self)
        else:
            messagebox.showinfo(
                APP_TITLE, "Welcome! Choose the folder where your student data should be "
                "kept.\n\nIf you already have data, pick the folder that contains "
                "organizer.db. Otherwise pick (or create) an empty folder.", parent=self)
        if not self._choose_folder() and not self._kept_out:
            self.destroy()
        elif self.db:
            self._startup_done()

    def _startup_done(self):
        """Data is open: say how the last update went (once), then look for a new version."""
        note = getattr(self.update_backend, "take_note", lambda: None)()
        if note:
            messagebox.showinfo(APP_TITLE, note, parent=self)
        if self.update_button:
            self.update_button.auto_check()

    def _update_busy(self, label):
        """While an update check or install runs: grey out the Help entry, say so in the status bar."""
        self._help_menu.entryconfigure(0, state="disabled" if label else "normal")
        if label == "Updating…":
            self.status.configure(text="Updating… the app will close and open again by itself.")
        elif label is None:
            self._show_status() if self.db else self.status.configure(text="")

    def _choose_folder(self) -> bool:
        path = filedialog.askdirectory(parent=self, title="Choose your student data folder",
                                       mustexist=False)
        if not path:
            return self.db is not None
        if self._open_db(Path(path)):
            config.set_data_dir(Path(path))
            return True
        return self.db is not None

    def _open_db(self, folder: Path) -> bool:
        other = in_use.other_computer(folder)
        if other and not messagebox.askyesno(
                APP_TITLE, f"This data is open on {in_use.describe(other)}.\n\nIf the app is "
                "open there, close it first. Otherwise changes made on one computer can be lost.\n\n"
                "If this is a copy of that computer's folder, or that computer is off, or the app "
                "closed unexpectedly, it is safe to open it here.\n\nOpen it anyway?",
                icon="warning", parent=self):
            self._kept_out = True
            return False
        try:
            if not self._settle_unfinished(folder):
                return False
            if must_convert(folder) and not self._agree_to_convert(folder):
                return False
            new_db = Database(folder)
        except (NewerData, NotConverted) as exc:
            self._kept_out = True
            messagebox.showwarning(APP_TITLE, str(exc), parent=self)
            return False
        except Exception as exc:
            messagebox.showerror(APP_TITLE, f"Couldn't open data in {folder}:\n\n{reason(exc)}",
                                 parent=self)
            return False
        self._close_notes_windows()
        self._let_go()
        exchange.clean_up(folder)   # (what an export or import left behind if the app was stopped)
        self.db = new_db
        self._lock = in_use.claim(folder)
        self._told_taken_over = False
        self._kept_out = False
        self.student_id = None
        self._show_status()
        self._load_students()
        self.todo_tab.reload()      # (the student's own tab is redone by _load_students)
        self.nav.reset()            # places in the old data folder mean nothing here
        self.count_differences()
        return True

    def _settle_unfinished(self, folder: Path) -> bool:
        """Deal with an unfinished save beside the data, and say what was done. False: open nothing."""
        try:
            done = settle_unfinished(folder)
        except Unsettled as exc:
            answer = messagebox.askyesnocancel(
                APP_TITLE, f"{exc}\n\nHow should the data be opened?\n\n"
                "Yes: the app or this computer stopped while saving here. Repair the data with it.\n"
                "No: the folder was copied, or used on another computer, since. Leave the unfinished save "
                "out and use the data as it is.\nCancel: open nothing for now.",
                icon="warning", parent=self)
            if answer is None:
                self._kept_out = True
                return False
            done = settle_unfinished(folder, REPAIR if answer else LEAVE_OUT)
        if done:
            messagebox.showinfo(APP_TITLE, done, parent=self)
        return True

    def _agree_to_convert(self, folder: Path) -> bool:
        """Data from an older version is about to be converted: the one moment to let other copies
        of the app finish. The app can't see them for certain."""
        if self.db and self.db.data_dir.resolve() == Path(folder).resolve():
            # Our own open file would be in the way of putting the converted one in its place.
            messagebox.showwarning(
                APP_TITLE, "This data was changed by an older version of the app while it was open "
                "here. Close the app and open it again.", parent=self)
            return False
        if messagebox.askokcancel(
                APP_TITLE, "Your data is from an older version of the app and will be converted for "
                "this one. A checked copy of it as it is now stays in the backups folder, and if "
                "anything doesn't match, nothing is changed.\n\nFirst close the app everywhere "
                "else it has this folder open. Afterwards, older versions of the app can't open this "
                "data: if you copy the folder to another computer, update the app there too.\n\n"
                "Convert it now?", parent=self):
            return True
        self._kept_out = True
        return False

    def _open_folder(self):
        if self.db:
            open_path(self.db.data_dir)

    # -- students ---------------------------------------------------------
    def _load_students(self):
        if not self.db:
            return
        chosen = {}
        for kind, combo, var, everyone in (
                ("subject", self.subject_combo, self.subject_filter, "All subjects"),
                ("tag", self.tag_combo, self.tag_filter, ALL_TAGS)):
            names = self.db.names(kind)
            combo.configure(values=[everyone] + names)
            chosen[kind] = var.get() if var.get() in names else ""
            if not chosen[kind]:
                var.set(everyone)
        rows = self.db.list_students(self.show_inactive.get(), self.search_var.get().strip(),
                                     chosen["subject"], chosen["tag"])
        last = self.db.last_meetings()
        contacts = self.db.contacts_by_student()
        self.students.load([(r["id"], (_display_name(r) + ("" if r["active"] else "  (inactive)"),
                                       year_label(r["grad_date"], short=True),
                                       (last.get(r["id"]) or "")[:10],
                                       # ⚠: missing a parent or counselor contact
                                       "⚠" if missing_contacts(contacts.get(r["id"], []),
                                                                absent_roles(r)) else ""))
                            for r in rows])
        if self.student_id is not None and self.students.tree.exists(str(self.student_id)):
            self.students.select(self.student_id)
        elif rows:
            # Set before selecting: the list's own select event then finds nothing to change, so a
            # reload (typing in the search box) never counts as a step for Back.
            self.student_id = rows[0]["id"]
            self.students.select(self.student_id)
        else:
            self.student_id = None
        self._refresh_student()
        self.nav.refresh()

    def _on_student_select(self):
        """The person chose a student in the list (a step for Back)."""
        sid = self.students.selected_id()
        if sid != self.student_id:
            self.student_id = sid
            self._refresh_student()
            self.nav.visit()

    def _require_student(self) -> bool:
        if not self.db:
            return False
        if self.student_id is None:
            messagebox.showinfo(APP_TITLE, "Select a student first (or add one).", parent=self)
            return False
        return True

    def _add_student(self):
        if not self.db:
            return
        dlg = FormDialog(self, "New student", self._student_fields(),
                         initial={"active": True}, validate=validate_student, scroll=True)
        if dlg.result:
            self.student_id = self.db.add_student(**dlg.result)
            self._save_student_lists(dlg.result)
            self.search_var.set("")
            self.subject_filter.set("All subjects")
            self.tag_filter.set(ALL_TAGS)
            self._load_students()
            self.todo_tab.reload()

    def _edit_student(self):
        if not self._require_student():
            return
        row = self.db.get_student(self.student_id)
        initial = form_values(row, self.db)
        dlg = FormDialog(self, f"Edit {row['name']}", self._student_fields(), initial=initial,
                         validate=lambda v: validate_student(v, initial["email"]), scroll=True)
        if dlg.result:
            self.db.update_student(self.student_id, **dlg.result)
            self._save_student_lists(dlg.result)
            if not dlg.result["active"] and not self.show_inactive.get():
                self.student_id = None
            self._load_students()
            self.todo_tab.reload()      # an inactive student's to-dos leave All to-dos

    def _save_student_lists(self, values: dict):
        """Save the parts of the student form that live in their own tables."""
        self.db.set_student_subjects(self.student_id, values["subjects"])
        self.db.set_student_tags(self.student_id, values["tags"])
        self.db.set_student_contacts(self.student_id, values["contacts"])

    def _student_fields(self) -> list[dict]:
        lists = [{"key": key, "label": label, "kind": "checklist",
                  "options": self.db.names(kind),
                  "manage": lambda parent, kind=kind: self._manage_list(parent, kind),
                  "manage_label": "Edit list…"}
                 for kind, key, label in (("subject", "subjects", "Subjects"),
                                          ("tag", "tags", "Tags"))]
        *fields, active = STUDENT_FIELDS  # 'Active student' stays last
        return [*fields, *lists, *contact_fields(), active]

    def _manage_list(self, parent, kind):
        dlg = NameListDialog(parent, self.db, kind)
        return self.db.names(kind), dlg.renames

    def _edit_list(self, kind):
        if not self.db:
            return
        dlg = NameListDialog(self, self.db, kind)
        if dlg.changed:
            self._load_students()

    def _delete_student(self):
        if not self._require_student():
            return
        row = self.db.get_student(self.student_id)
        if not confirm(self, "Delete student",
                       f"Permanently delete {row['name']} and ALL of their contacts, sessions, "
                       "parent messages and practice history?\n\nTip: to just hide a student, edit "
                       "them and untick 'Active student' instead."
                       + ("\n\nAfter an import the app could not tell whether this is the same student as another "
                          "one. If so, don't delete it: choose File > Differences to look at, then Same student."
                          if importing.maybe_the_same(self.db.conn, self.student_id) else "")):
            return
        self._close_notes_windows()
        self.db.delete_student(self.student_id)
        self.student_id = None
        self._load_students()
        self.todo_tab.reload()

    def _refresh_student(self):
        has = self.db is not None and self.student_id is not None
        if not has:
            self.header.configure(text="No student selected" if self.db else "", style="Header.TLabel")
            self.subheader.configure(text="Add a student with “+ New student”." if self.db else "")
            for t in (self.meetings, self.messages, self.attempts):
                t.load([])
            self.checklist.delete(*self.checklist.get_children())
            self.up_next.delete(*self.up_next.get_children())
            for p in (self.meeting_preview, self.message_preview, self.overview_summary):
                p.set("")
            self._show_old_notes("")
            for v in self.info_vars.values():
                v.set("")
            for lbl in self.stat_labels.values():
                lbl.configure(text="—")
            self.student_todos.reload()
            self.notes_tab.reload()
            return
        s = self.db.get_student(self.student_id)
        name = _display_name(s)
        self.header.configure(text=name, style="LongHeader.TLabel" if len(name) > LONG_NAME
                              else "Header.TLabel")
        bits = [year_label(s["grad_date"]),
                ", ".join(self.db.get_student_subjects(self.student_id)),
                ", ".join(self.db.get_student_tags(self.student_id)),
                "" if s["active"] else "inactive"]
        missing = missing_contacts(self.db.list_contacts(self.student_id), absent_roles(s))
        if missing:
            bits.append(f"⚠ Missing {describe_missing(missing)}")
        self.subheader.configure(text="  ·  ".join(b for b in bits if b))
        self._refresh_overview(s)
        self._load_meetings()
        self._load_messages()
        self._load_practice()
        self.student_todos.reload()
        self.notes_tab.reload()

    def _refresh_overview(self, s=None):
        s = s or self.db.get_student(self.student_id)
        st = self.db.student_stats(self.student_id)
        self.stat_labels["meetings"].configure(text=str(st["meeting_count"]))
        self.stat_labels["hours"].configure(text=f"{(st['total_minutes'] or 0) / 60:.1f}")
        self.stat_labels["messages"].configure(text=str(st["message_count"]))
        self.stat_labels["attempts"].configure(text=str(st["attempt_count"]))
        self.stat_labels["accuracy"].configure(
            text="—" if st["accuracy"] is None else f"{st['accuracy']:.0%}")
        self.info_vars["last_meeting"].set(_pretty_date(st["last_meeting"]))
        self.info_vars["last_message"].set(_pretty_date(st["last_message"]))
        self._show_their_time(s)
        plan = self.db.list_plan(self.student_id)
        parts = []
        for kind, word in (("Session", "next session"), ("Homework", "homework")):
            items = [i for i in plan if i["kind"] == kind]
            if items:
                first = " › ".join(b for b in (items[0]["topic"], items[0]["number"]) if b)
                more = f" +{len(items) - 1} more" if len(items) > 1 else ""
                parts.append(f"{word.capitalize()}: {first}{more}")
        self.info_vars["up_next"].set("     ".join(parts) or "Nothing planned")
        self.info_vars["subjects"].set(
            ", ".join(self.db.get_student_subjects(self.student_id)) or "—")
        self.info_vars["tags"].set(", ".join(self.db.get_student_tags(self.student_id)) or "—")
        self.info_vars["year"].set(year_label(s["grad_date"]) or "— (add a graduation date)")
        self.info_vars["grad"].set(format_grad(s["grad_date"]) or "—")
        self.info_vars["contacts"].set("\n".join(
            describe_contact(c, s["preferred_name"] or s["name"])
            for c in self.db.list_contacts(self.student_id)) or "—")
        self._show_old_notes(s["notes"])
        meetings = self.db.list_meetings(self.student_id)
        if meetings:
            m = meetings[0]
            heading = [(f"{m['meeting_at']} — {m['title']}\n\n", ())]
            if m["ai_summary"]:
                self.overview_summary.set_stored(m["ai_summary"], m["ai_summary_rich"], heading)
            else:
                self.overview_summary.set_runs([*heading, ("(no summary yet)", ())])
        else:
            self.overview_summary.set("No sessions logged yet.")

    def _show_old_notes(self, text: str | None):
        self.overview_notes.set(text)
        if text:
            self.old_notes_frame.pack(fill="both", expand=True, before=self.summary_label)
        else:
            self.old_notes_frame.pack_forget()

    def _after_change(self):
        """Refresh everything that might show counts or dates after an edit."""
        self._refresh_overview()
        self._load_students()       # also redoes the selected student's own To-do tab
        self.todo_tab.reload()

    # -- meetings ---------------------------------------------------------
    def _load_meetings(self):
        rows = self.db.list_meetings(self.student_id)
        zone = self.db.get_student(self.student_id)["time_zone"]
        self.meetings.load([(m["id"], (m["meeting_at"], times.in_zone(m["meeting_at"], zone),
                                       m["duration_min"], sessions.status(m), m["subject"],
                                       m["title"],
                                       first_line(m["ai_summary"], 120)))
                            for m in rows])
        if self.meetings.selected_id() is None and rows:
            self.meetings.select(rows[0]["id"])
        self._preview_meeting()

    def _preview_meeting(self):
        mid = self.meetings.selected_id()
        if mid is None:
            self.meeting_preview.set("")
            return
        m = self.db.get_meeting(mid)
        runs = sessions.summary_runs(m, how_to_add="double-click the session to add one")
        notes = sessions.notes_runs(m)
        if notes:
            runs += [("\n\n— My notes —\n", sessions.BOLD), *notes]
        self.meeting_preview.set_runs(runs)

    def _add_meeting(self):
        if not self._require_student():
            return
        fields, choices = self._meeting_fields()
        dlg = FormDialog(self, "Log session", fields,
                         initial={"meeting_at": times.today_at(config.get_meeting_time()),
                                  "duration_min": 60,
                                  # one subject: it's that one; several: the tutor chooses
                                  "subject": choices[0] if len(choices) == 1 else ""},
                         validate=lambda v: validate_meeting(v, choices))
        if dlg.result:
            mid = self.db.add_meeting(self.student_id, **dlg.result)
            self._show_tab(self.sessions_tab)
            self._load_meetings()
            self.meetings.select(mid)
            self._after_change()

    def _edit_meeting(self, mid=None):
        """Edit a session: the given one (from the Notes tab) or the one selected."""
        mid = mid or self.meetings.selected_id()
        if mid is None:
            return
        if self._raise_notes_window(mid):       # its notes are being written: one editor at a time
            return
        initial = dict(self.db.get_meeting(mid))
        fields, choices = self._meeting_fields(initial["subject"] or "")
        if not initial["subject"] and len(choices) == 1:
            initial["subject"] = choices[0]
        dlg = FormDialog(self, "Edit session", fields, initial=initial,
                         validate=lambda v: validate_meeting(v, choices))
        if dlg.result:
            self.db.update_meeting(mid, **dlg.result)
            self._load_meetings()
            self._after_change()

    # -- taking notes (notes_window.py) -----------------------------------
    def _take_notes(self, mid=None):
        """Open the note-taking window for the selected session (or ``mid``): not modal, so this
        window stays usable."""
        if not self._require_student():
            return
        mid = mid or self.meetings.selected_id()
        if mid is None:
            messagebox.showinfo(APP_TITLE, "Select a session on the Sessions tab first.", parent=self)
            return
        if self._raise_notes_window(mid):
            return
        win = NotesWindow(self, self.db, mid, on_saved=self._notes_saved)
        self._notes_windows[mid] = win
        win.bind("<Destroy>", lambda e, mid=mid, win=win: self._notes_windows.pop(mid, None)
                 if e.widget is win else None, add="+")

    def _raise_notes_window(self, mid) -> bool:
        win = self._notes_windows.get(mid)
        if win is None or not win.winfo_exists():
            return False
        win.lift()
        win.editor.text.focus_set()
        return True

    def _close_notes_windows(self, mid=None) -> None:
        """Close (saving) the note-taking windows: all, or one session's. Closing all also saves the
        Notes page's field (quitting, restarting, other data, a student deleted)."""
        if mid is None and self.db is not None:
            self.notes_tab.flush()
        for key, win in list(self._notes_windows.items()):
            if (mid is None or key == mid) and win.winfo_exists():
                win.close()

    def _notes_saved(self) -> None:
        self._load_meetings()
        self.notes_tab.reload()

    def _meeting_fields(self, session_subject: str = ""):
        """The session form for this student, and the subjects it offers."""
        choices = subject_choices(self.db.get_student_subjects(self.student_id), session_subject)
        fields = [dict(f, options=choices) if f["key"] == "subject" else f
                  for f in MEETING_FIELDS]
        return fields, choices

    def _write_update(self):
        if self._require_student():
            UpdateWindow(self, self.db, self.student_id,
                         on_done=lambda: (self._load_messages(), self._after_change()))

    def _edit_templates(self):
        if self.db:
            TemplatesDialog(self, self.db)

    def _delete_meeting(self):
        mid = self.meetings.selected_id()
        if mid is None:
            return
        m = self.db.get_meeting(mid)
        if confirm(self, "Delete session", f"Delete the session on {m['meeting_at']}?"):
            self._close_notes_windows(mid)
            self.db.delete_meeting(mid)
            self._load_meetings()
            self._after_change()

    # -- messages ---------------------------------------------------------
    def _message_fields(self):
        s = self.db.get_student(self.student_id)
        people = recipients(self.db.list_contacts(self.student_id),
                            s["preferred_name"] or s["name"], absent_roles(s))
        return [
            {"key": "sent_at", "label": "Sent", "kind": "custom", "make": DateTimeField},
            {"key": "channel", "label": "Sent via", "kind": "combo", "options": CHANNELS},
            {"key": "recipient", "label": "To", "kind": "combo", "options": people},
            {"key": "cc", "label": "CC (optional)", "kind": "combo", "options": people},
            {"key": "subject", "label": "Subject"},
            {"key": "body", "label": "Message", "kind": "text", "height": 14, "paste": True,
             "rich": True,
             "weight": 3},
        ], people

    def _load_messages(self):
        rows = self.db.list_messages(self.student_id)
        self.messages.load([(m["id"], (m["sent_at"], m["channel"], m["recipient"],
                                       m["subject"] or first_line(m["body"], 100)))
                            for m in rows])
        if self.messages.selected_id() is None and rows:
            self.messages.select(rows[0]["id"])
        self._preview_message()

    def _preview_message(self):
        mid = self.messages.selected_id()
        if mid is None:
            self.message_preview.set("")
            return
        m = self.db.get_message(mid)
        header = f"To: {m['recipient']}" + (f"   ·   CC: {m['cc']}" if m["cc"] else "")
        header += f"   ·   Via: {m['channel']}   ·   Sent: {m['sent_at']}"
        if m["subject"]:
            header += f"\nSubject: {m['subject']}"
        self.message_preview.set_stored(m["body"], m["body_rich"], [(f"{header}\n\n", ())])

    def _add_message(self):
        if not self._require_student():
            return
        fields, people = self._message_fields()
        dlg = FormDialog(self, "Log parent message", fields,
                         initial={"sent_at": now_str(), "channel": "Email",
                                  "recipient": people[0] if people else ""},
                         validate=_validate_message)
        if dlg.result:
            mid = self.db.add_message(self.student_id, **dlg.result)
            self._show_tab(self.messages_tab)
            self._load_messages()
            self.messages.select(mid)
            self._after_change()

    def _edit_message(self):
        mid = self.messages.selected_id()
        if mid is None:
            return
        fields, _ = self._message_fields()
        rows = sessions.started(self.db.list_meetings(self.student_id))     # as in Write update
        dlg = FormDialog(self, "Edit parent message", fields,
                         initial=dict(self.db.get_message(mid)), validate=_validate_message,
                         # an update is written from the sessions: any of them can be read beside it
                         side=(lambda master: SessionPanel(master, rows)) if rows else None)
        if dlg.result:
            self.db.update_message(mid, **dlg.result)
            self._load_messages()
            self._after_change()

    def _delete_message(self):
        mid = self.messages.selected_id()
        if mid is None:
            return
        if confirm(self, "Delete message", "Delete this parent message from the log?"):
            self.db.delete_message(mid)
            self._load_messages()
            self._after_change()

    # -- practice ---------------------------------------------------------
    def _all_tree_items(self, parent=""):
        for iid in self.checklist.get_children(parent):
            yield iid
            yield from self._all_tree_items(iid)

    def _expand_all(self, open_: bool):
        for iid in self._all_tree_items():
            if self.checklist.get_children(iid):
                self.checklist.item(iid, open=open_)

    def _group_iid(self, key) -> str:
        if key not in self._group_iids:
            self._group_iids[key] = f"g{len(self._group_iids)}"
        return self._group_iids[key]

    def _curriculum_changed(self):
        settings = config.load()
        settings["practice_set"] = self.curr_var.get()
        config.save(settings)
        self._load_practice()

    def _current_set(self):
        sets = self.db.list_problem_sets()
        names = [s["name"] for s in sets]
        self.curr_combo.configure(values=names)
        if self.curr_var.get() not in names:
            saved = config.load().get("practice_set")
            self.curr_var.set(saved if saved in names else (names[0] if names else ""))
        return next((s for s in sets if s["name"] == self.curr_var.get()), None)

    def _load_practice(self):
        tree = self.checklist
        first_load = not self._group_iids
        opened = {i for i in self._all_tree_items() if tree.item(i, "open")}
        selected = tree.selection()
        tree.delete(*tree.get_children())
        set_row = self._current_set()
        if set_row is None:
            tree.insert("", "end", text="No curriculum yet. Click 'Problem library…' and "
                                        "upload your assignment list.")
            self._load_history()
            return
        if self.student_id is None:
            self._load_history()
            self._load_up_next()
            return

        problems = self.db.list_problems(set_row["id"])
        latest = self.db.latest_attempts_in_set(self.student_id, set_row["id"])
        counts = self.db.attempt_counts_in_set(self.student_id, set_row["id"])
        planned = self.db.open_plan_by_problem(self.student_id)
        show = self.show_var.get()
        stats: dict = {}   # group key -> [total, done, score_sum, scored]
        groups: dict = {}  # group key -> iid

        for p in problems:
            a = latest.get(p["id"])
            sc = score_of(a) if a else None
            sec_key = ("s", p["section"])
            top_key = ("t", p["section"], p["topic"])
            for key in (sec_key, top_key):
                st = stats.setdefault(key, [0, 0, 0.0, 0])
                st[0] += 1
                if a:
                    st[1] += 1
                    if sc is not None:
                        st[2] += sc
                        st[3] += 1
            if show == "Not done yet" and a:
                continue
            if show == "Done" and not a:
                continue
            if show.startswith("Needs") and (sc is None or sc >= 0.8):
                continue
            if show == "Planned" and p["id"] not in planned:
                continue
            if sec_key not in groups:
                groups[sec_key] = tree.insert("", "end", iid=self._group_iid(sec_key),
                                              text=p["section"] or "(no section)",
                                              tags=("section",))
            if top_key not in groups:
                groups[top_key] = tree.insert(groups[sec_key], "end",
                                              iid=self._group_iid(top_key),
                                              text=p["topic"] or "(no topic)", tags=("group",))
            label = p["number"] or first_line(p["prompt"], 50) or f"Problem {p['id']}"
            if a:
                n = counts.get(p["id"], 1)
                values = (planned.get(p["id"], ""),
                          "✓ Done" + (f" ×{n}" if n > 1 else ""), a["attempted_at"][:10],
                          "In session" if a["context"] == "Session" else "Homework",
                          result_text(a), "" if sc is None else f"{sc:.0%}")
                tags = ("good",) if sc is None or sc >= 0.8 else ("needswork",)
            else:
                values = (planned.get(p["id"], ""), "—", "", "", "", "")
                tags = ("planned",) if p["id"] in planned else ()
            tree.insert(groups[top_key], "end", iid=f"p{p['id']}", text=label,
                        values=values, tags=tags)

        for key, iid in groups.items():
            total, done, ssum, scored = stats[key]
            tree.item(iid, values=("", f"{done}/{total} done", "", "", "",
                                   f"{ssum / scored:.0%}" if scored else ""))
            if show != "All":
                tree.item(iid, open=True)
            elif first_load:
                tree.item(iid, open=(key[0] == "s"))
            else:
                tree.item(iid, open=iid in opened)
        if not groups:
            tree.insert("", "end", text="Nothing matches this filter.")
        if selected and tree.exists(selected[0]):
            tree.selection_set(selected[0])
            tree.see(selected[0])
        self._load_history()
        self._load_up_next()

    def _selected_problem_id(self):
        sel = self.checklist.selection()
        if sel and sel[0].startswith("p") and sel[0][1:].isdigit():
            return int(sel[0][1:])
        return None

    def _get_problem(self, pid):
        return self.db.conn.execute("SELECT * FROM problems WHERE id = ?", (pid,)).fetchone()

    def _load_history(self):
        pid = self._selected_problem_id()
        if pid is None or self.student_id is None:
            self.attempts.load([])
            self.hist_label.configure(text="Select an assignment to see its history")
            return
        self.hist_label.configure(text=f"History: {assignment_label(self._get_problem(pid))}")
        out = []
        for a in self.db.list_attempts_for_problem(self.student_id, pid):
            sc = score_of(a)
            out.append((a["id"], (a["attempted_at"],
                                  "In session" if a["context"] == "Session" else "Homework",
                                  result_text(a), "" if sc is None else f"{sc:.0%}",
                                  first_line(a["notes"], 80))))
        self.attempts.load(out)

    def _checklist_double_click(self, event):
        row = self.checklist.identify_row(event.y)
        if row.startswith("p") and row[1:].isdigit():
            self.checklist.selection_set(row)
            self._log_completion()

    def _log_completion(self):
        if not self._require_student():
            return
        if not self.db.list_problem_sets():
            if messagebox.askyesno(APP_TITLE, "There's no assignment list yet. Open the "
                                   "Problem Library to upload one?", parent=self):
                self._open_library()
            return
        pid = self._selected_problem_id()
        if pid is None:
            messagebox.showinfo(APP_TITLE, "Select an assignment in the Practice list first "
                                "(expand a topic to see its assignments).", parent=self)
            return
        self._record_completion(pid)

    def _record_completion(self, pid: int, default_context: str | None = None):
        if default_context is None:
            kinds = [i["kind"] for i in self.db.list_plan(self.student_id)
                     if i["problem_id"] == pid]
            default_context = kinds[0] if kinds else None
        dlg = CompletionDialog(self, self.db, self._get_problem(pid),
                               default_context=default_context)
        if dlg.result:
            aid = self.db.add_attempt(self.student_id, problem_id=pid, **dlg.result)
            self.db.complete_plan_items(self.student_id, pid, aid)
            self._load_practice()
            self._refresh_overview()

    def _edit_attempt(self):
        aid = self.attempts.selected_id()
        if aid is None:
            return
        a = self.db.get_attempt(aid)
        dlg = CompletionDialog(self, self.db, self._get_problem(a["problem_id"]),
                               initial=dict(a))
        if dlg.result:
            self.db.update_attempt(aid, **dlg.result)
            self._load_practice()
            self._refresh_overview()

    def _delete_attempt(self):
        aid = self.attempts.selected_id()
        if aid is None:
            return
        if confirm(self, "Delete completion", "Delete this entry from the history?"):
            self.db.delete_attempt(aid)
            self._load_practice()
            self._refresh_overview()

    # -- planning -----------------------------------------------------------
    def _load_up_next(self):
        tree = self.up_next
        selected = tree.selection()
        tree.delete(*tree.get_children())
        if self.db is None or self.student_id is None:
            return
        items = self.db.list_plan(self.student_id)
        heads = {}
        for kind, title in (("Session", "Next session"), ("Homework", "Homework")):
            n = sum(1 for i in items if i["kind"] == kind)
            heads[kind] = tree.insert("", "end", iid=f"h{kind}", text=f"{title} ({n})",
                                      open=True, tags=("head",))
        counters = {"Session": 0, "Homework": 0}
        for i in items:
            counters[i["kind"]] += 1
            label = " › ".join(b for b in (i["topic"], i["number"]) if b)
            tree.insert(heads[i["kind"]], "end", iid=f"q{i['id']}",
                        text=f"{counters[i['kind']]}. {label}",
                        values=(datetime.strptime(i["created_at"], DATETIME_FMT)
                                .strftime("%b %d").replace(" 0", " "),))
        if selected and tree.exists(selected[0]):
            tree.selection_set(selected[0])

    def _selected_plan_item(self):
        sel = self.up_next.selection()
        if sel and sel[0].startswith("q"):
            return self.db.get_plan_item(int(sel[0][1:]))
        return None

    def _up_next_selected(self):
        """Highlight the matching row in the checklist so its history shows below."""
        item = self._selected_plan_item()
        if item is None:
            return
        iid = f"p{item['problem_id']}"
        if not self.checklist.exists(iid) and self.show_var.get() != "All":
            self.show_var.set("All")
            self._load_practice()
        if self.checklist.exists(iid):
            parent = self.checklist.parent(iid)
            while parent:
                self.checklist.item(parent, open=True)
                parent = self.checklist.parent(parent)
            self.checklist.selection_set(iid)
            self.checklist.see(iid)

    def _plan_selected(self, kind: str):
        if not self._require_student():
            return
        pid = self._selected_problem_id()
        if pid is None:
            messagebox.showinfo(APP_TITLE, "Select an assignment in the list first "
                                "(expand a topic to see its assignments).", parent=self)
            return
        self.db.add_plan_item(self.student_id, pid, kind)
        self._load_practice()
        self._refresh_overview()

    def _unplan_selected(self):
        pid = self._selected_problem_id()
        if pid is None or self.student_id is None:
            return
        self.db.remove_plan_for_problem(self.student_id, pid)
        self._load_practice()
        self._refresh_overview()

    def _move_plan(self, delta: int):
        item = self._selected_plan_item()
        if item:
            self.db.move_plan_item(item["id"], delta)
            self._load_practice()

    def _remove_plan(self):
        item = self._selected_plan_item()
        if item:
            self.db.remove_plan_item(item["id"])
            self._load_practice()
            self._refresh_overview()

    def _log_from_plan(self):
        item = self._selected_plan_item()
        if item is None:
            messagebox.showinfo(APP_TITLE, "Select an item in Up next first.", parent=self)
            return
        self._record_completion(item["problem_id"], default_context=item["kind"])

    def _up_next_double_click(self, event):
        row = self.up_next.identify_row(event.y)
        if row.startswith("q"):
            self.up_next.selection_set(row)
            self._log_from_plan()

    def _checklist_menu(self, event):
        row = self.checklist.identify_row(event.y)
        if not (row.startswith("p") and row[1:].isdigit()):
            return
        self.checklist.selection_set(row)
        try:
            self.check_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.check_menu.grab_release()

    def _open_library(self):
        if not self.db:
            return
        ProblemLibrary(self, self.db, on_change=self._library_changed)

    def _library_changed(self):
        if self.student_id is not None:
            self._load_practice()
            self._refresh_overview()

    # -- misc -------------------------------------------------------------
    def _about(self):
        folder = self.db.data_dir if self.db else "(none)"
        messagebox.showinfo("About", f"{APP_TITLE}\nVersion {__version__}\n"
                            + (self.update_backend.describe() + "\n" if self.update_backend else "") + "\n"
                            f"Data folder:\n{folder}", parent=self)

    def _let_go(self):
        """Close the data and take our in-use note away."""
        if self.db:
            in_use.release(self.db.data_dir, self._lock)
            self.db.close()
        self._lock = ""

    # -- carrying data between computers (exchange_window.py) ----------------
    def _exchange(self, action, alone: bool = True):
        """One of the File menu's export and import commands. ``alone``: it may replace the data, so no
        other window may still be using it."""
        if not self.db:
            return
        others = [w for w in self.winfo_children() if isinstance(w, tk.Toplevel) and w.winfo_exists()]
        if alone and others:
            messagebox.showinfo(APP_TITLE, "Close the other windows of the app first.", parent=self)
            return
        action(self)
        self.count_differences()

    def count_differences(self):
        """The menu says how much is left to look at, and which import can be undone."""
        left, last = 0, None
        if self.db:
            left, last = importing.count_open(self.db.conn), importing.last_import(self.db.conn, self.db.data_dir)
        day = exchange_window.local_time(last.at).split(", ")[0] if last else ""
        for at, label, on in ((0, f"Differences to look at ({left})…" if left else "Differences to look at…", left),
                              (1, f"Undo last import ({day})…" if last else "Undo last import…", last)):
            self._file_menu.entryconfigure(self._differences_at + at, label=label, state="normal" if on else "disabled")

    @contextmanager
    def busy(self):
        self.configure(cursor="watch")
        self.update_idletasks()
        try:
            yield
        finally:
            self.configure(cursor="")

    def data_changed(self):
        """Anything may be different: show everything again."""
        self._load_students()
        self.todo_tab.reload()
        self.nav.reset()

    def replace_data(self, title: str, work, parent=None):
        """Close the data, let ``work(folder)`` put other data in its place, open it again. -> what it
        returned; None (and the person is told) if it failed, with the data as it was."""
        folder, sid = self.db.data_dir, self.student_id
        done = failed = None
        with self.busy():
            self._let_go()
            self.db = None
            try:
                done = work(folder)
            except (NotConverted, OSError, sqlite3.Error) as exc:
                failed = reason(exc)
        opened = self._open_db(folder)
        if done:
            self.db.hold(done.holder) if opened else done.holder.close()
        if opened and sid is not None and self.db.get_student(sid):
            self.student_id = sid
            self._load_students()
        if failed:
            messagebox.showwarning(title, failed, parent=parent or self)
        return done

    def _watch_in_use(self):
        """Say so, once, if another computer has opened our data since we did."""
        if (self.db and self._lock and not self._told_taken_over
                and not in_use.still_ours(self.db.data_dir, self._lock)):
            self._told_taken_over = True
            note = in_use.read(self.db.data_dir)
            messagebox.showwarning(
                APP_TITLE, f"Your data has also been opened on {in_use.describe(note)}.\n\n"
                "To avoid losing changes, close the app on one of the two computers.", parent=self)

    def _open_settings(self):
        SettingsDialog(self, folder=lambda: self.db.data_dir if self.db else None,
                       change=self._choose_folder, show=self._open_folder,
                       meeting_time=config.get_meeting_time(),
                       save_meeting_time=config.set_meeting_time)

    def _quit(self):
        self._close_notes_windows()
        self._let_go()
        self.destroy()

    def _restart(self):
        self._close_notes_windows()
        self._let_go()  # before the new copy opens the same data
        try:
            self.update_backend.start_again()
        except OSError as exc:
            messagebox.showwarning(APP_TITLE, "The update is in place, but the app couldn't "
                                   f"restart itself. Open it again yourself.\n\n{exc}", parent=self)
        self.destroy()


DEV_PART = "student_organizer.dev_only"   # experimental features: left out of every released copy


def add_dev_features(app) -> bool:
    """Dev mode: the dev-only part adds its features to the app. A copy without that part (released)
    says so and runs as released. True when the features were added."""
    if importlib.util.find_spec(DEV_PART) is None:
        print("This copy has no dev features (a released copy): running as released.", file=sys.stderr)
        return False
    importlib.import_module(DEV_PART).install(app)
    return True


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--self-test"]:        # headless: no window, for the build and the updater
        from . import selftest
        sys.exit(selftest.run(argv[1:]))
    if argv[:1] == ["--apply-update"]:     # the helper that swaps in a downloaded version
        from . import release_install
        sys.exit(release_install.helper_main(argv[1:]))
    enable_dpi_awareness()
    app = App()
    if "--dev" in argv:     # dev mode: also the experimental features (dev_only, never in a released copy)
        add_dev_features(app)
    app.deiconify()         # built and measured: show it
    app.mainloop()
