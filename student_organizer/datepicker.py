"""Choosing a date from a pop-up calendar, with the time typed next to it and AM/PM picked."""

from __future__ import annotations

import calendar
import tkinter as tk
from datetime import date, datetime, timedelta
from tkinter import ttk

from .compat import ACCENT, MUTED, TEXT_BG, TEXT_FG, ui_font
from .todos import parse_due
from .times import DATE_FMT, DATETIME_FMT, format_time, normalize_time, now_str, stated_half
from .widgets import center_on
from .window_fit import wrap_label

WEEKS = calendar.Calendar(firstweekday=calendar.SUNDAY)
DAY_NAMES = ("Su", "Mo", "Tu", "We", "Th", "Fr", "Sa")


class CalendarPopup(tk.Toplevel):
    """One month at a time. After it closes, ``result`` is the date clicked, or None."""

    def __init__(self, parent, selected: date):
        super().__init__(parent)
        self.result: date | None = None
        self.selected = selected
        self.title("Choose a date")
        self.transient(parent)
        self.resizable(False, False)

        top = ttk.Frame(self, padding=(10, 10, 10, 4))
        top.pack(fill="x")
        ttk.Button(top, text="‹", width=3, command=lambda: self.move_month(-1)).pack(side="left")
        ttk.Button(top, text="›", width=3, command=lambda: self.move_month(1)).pack(side="right")
        self.heading = ttk.Label(top, anchor="center", font=ui_font(11, "bold"))
        self.heading.pack(side="left", fill="x", expand=True)

        self.grid_frame = ttk.Frame(self, padding=(10, 0))
        self.grid_frame.pack()
        for col, name in enumerate(DAY_NAMES):
            ttk.Label(self.grid_frame, text=name, foreground=MUTED).grid(row=0, column=col)
        self.days: dict[date, tk.Label] = {}

        bottom = ttk.Frame(self, padding=10)
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Today", command=lambda: self.choose(date.today())).pack(side="left")
        ttk.Button(bottom, text="Cancel", command=self.destroy).pack(side="right")

        for key, days in (("Left", -1), ("Right", 1), ("Up", -7), ("Down", 7)):
            self.bind(f"<{key}>", lambda e, d=days: self.select(self.selected + timedelta(days=d)))
        self.bind("<Return>", lambda e: self.choose(self.selected))
        self.bind("<Escape>", lambda e: self.destroy())
        self.show_month(selected.year, selected.month)
        center_on(self, parent)
        self.grab_set()
        self.focus_set()
        self.wait_window(self)

    def show_month(self, year: int, month: int) -> None:
        self.year, self.month = year, month
        self.heading.configure(text=f"{calendar.month_name[month]} {year}")
        for label in self.days.values():
            label.destroy()
        self.days = {}
        for row, week in enumerate(WEEKS.monthdatescalendar(year, month), start=1):
            for col, day in enumerate(week):
                if day.month == month:
                    self.days[day] = self._day_label(day, row, col)

    def _day_label(self, day: date, row: int, col: int) -> tk.Label:
        chosen = day == self.selected
        style = ("bold",) if chosen or day == date.today() else ()
        label = tk.Label(self.grid_frame, text=str(day.day), width=4, pady=5,
                         font=ui_font(10, *style), background=ACCENT if chosen else TEXT_BG,
                         foreground=TEXT_BG if chosen else TEXT_FG)
        label.grid(row=row, column=col, padx=1, pady=1, sticky="nsew")
        label.bind("<Button-1>", lambda e: self.choose(day))
        return label

    def move_month(self, step: int) -> None:
        months = self.year * 12 + (self.month - 1) + step
        self.show_month(months // 12, months % 12 + 1)

    def select(self, day: date) -> None:
        """Highlight a day (arrow keys) without choosing it yet."""
        self.selected = day
        self.show_month(day.year, day.month)

    def choose(self, day: date) -> None:
        self.result = day
        self.destroy()


class DateTimeField(ttk.Frame):
    """The date (from the calendar only), the time (typed) and AM or PM.

    ``get()`` returns 'YYYY-MM-DD AM|PM ' plus the time exactly as typed. What was typed
    is never changed; whoever saves it checks it with ``times.normalize_datetime``.
    Typing a time that settles the matter ('4:30 pm', '16:30') moves the AM/PM choice.
    """

    def __init__(self, master):
        super().__init__(master)
        self.date = date.today()
        self.date_button = ttk.Button(self, command=self.open_calendar, width=20)
        self.date_button.pack(side="left")
        ttk.Label(self, text="at").pack(side="left", padx=6)
        self.time_var = tk.StringVar()
        self.time_entry = ttk.Entry(self, textvariable=self.time_var, width=10)
        self.time_entry.pack(side="left")
        self.half_var = tk.StringVar(value="PM")
        self.half_buttons = {}
        for half in ("AM", "PM"):
            button = ttk.Radiobutton(self, text=half, value=half, variable=self.half_var,
                                     command=self._update_hint)
            button.pack(side="left", padx=(6, 0))
            self.half_buttons[half] = button
        self.hint = ttk.Label(self, foreground=MUTED)
        self.hint.pack(side="left", padx=(8, 0))
        self.time_var.trace_add("write", lambda *_: self._time_typed())

    def set(self, value: str | None) -> None:
        """value: a stored date and time ('YYYY-MM-DD HH:MM'); blank means now."""
        when = datetime.strptime(value or now_str(), DATETIME_FMT)
        self._set_date(when.date())
        typed, half = format_time(when)
        self.half_var.set(half)
        self.time_var.set(typed)

    def get(self) -> str:
        return f"{self.date.isoformat()} {self.half_var.get()} {self.time_var.get()}"

    def focus_set(self) -> None:
        self.time_entry.focus_set()

    def _set_date(self, day: date) -> None:
        self.date = day
        self.date_button.configure(text=f"{day:%a, %b} {day.day}, {day.year}  ▾")

    def open_calendar(self) -> None:
        form = self.winfo_toplevel()
        chosen = CalendarPopup(form, self.date).result
        form.grab_set()  # the calendar took the grab; take it back
        if chosen:
            self._set_date(chosen)

    def _time_typed(self) -> None:
        half = stated_half(self.time_var.get())
        if half:
            self.half_var.set(half)
        self._update_hint()

    def _update_hint(self) -> None:
        try:
            normalize_time(self.time_var.get(), self.half_var.get())
            self.hint.configure(text="")
        except ValueError:
            self.hint.configure(text="doesn't match AM/PM" if stated_half(self.time_var.get())
                                else "e.g. 4:30")


class DueField(ttk.Frame):
    """An optional date (no time): typed, or picked from the calendar; *Clear* empties it.

    ``set(value)`` takes a stored 'YYYY-MM-DD' (or empty); ``get()`` returns what is typed,
    untouched. Whoever saves it reads it with ``todos.parse_due``, which says what is wrong."""

    EXAMPLE = "For example 2026-12-31 or 12/31/2026. Empty: no deadline."

    def __init__(self, master):
        super().__init__(master)
        self.var = tk.StringVar()
        self.entry = ttk.Entry(self, textvariable=self.var, width=14)
        self.entry.grid(row=0, column=0, sticky="w")
        ttk.Button(self, text="Calendar…", command=self.open_calendar).grid(
            row=0, column=1, padx=(6, 0))
        ttk.Button(self, text="Clear", command=lambda: self.var.set("")).grid(
            row=0, column=2, padx=(4, 0))
        note = ttk.Label(self, text=self.EXAMPLE, foreground=MUTED)
        note.grid(row=1, column=0, columnspan=3, sticky="we", pady=(2, 0))
        wrap_label(note)

    def set(self, value: str | None) -> None:
        self.var.set(value or "")

    def get(self) -> str:
        return self.var.get()

    def focus_set(self) -> None:
        self.entry.focus_set()

    def open_calendar(self) -> None:
        form = self.winfo_toplevel()
        start = date.today()
        try:      # open on the typed date when there is one (either typed form)
            start = datetime.strptime(parse_due(self.var.get()), DATE_FMT).date()
        except ValueError:
            pass
        chosen = CalendarPopup(form, start).result
        form.grab_set()  # the calendar took the grab; take it back
        if chosen:
            self.var.set(chosen.isoformat())
