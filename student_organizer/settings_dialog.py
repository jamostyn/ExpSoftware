"""The Settings window."""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from .compat import FILE_MANAGER
from .times import format_time, normalize_time
from .widgets import center_on
from .window_fit import refit

WRAP = 440  # pixels: long folder paths wrap instead of widening the window


class SettingsDialog(tk.Toplevel):
    """``folder()``: the data folder now; ``change()``: let the user pick another;
    ``show()``: open it in Finder / File Explorer. ``meeting_time`` ('HH:MM') is the time a
    new meeting starts at; ``save_meeting_time`` stores a changed one on closing.

    ``extra_sections``: functions (dialog) -> None that each add one more section (a widget packed into
    the dialog) after the built-in ones. Released copies have none; dev mode's features add theirs
    (student_organizer/dev_only)."""

    extra_sections: list = []

    def __init__(self, parent, folder, change, show, meeting_time, save_meeting_time):
        super().__init__(parent)
        self.title("Settings")
        self.transient(parent)
        self.resizable(False, False)
        self._folder, self._change = folder, change

        box = ttk.LabelFrame(self, text="Student data folder", padding=12)
        box.pack(fill="x", padx=12, pady=12)
        ttk.Label(box, text="Everything about your students is kept in this folder, on this "
                  "computer. To carry on on another computer, use File > Export data here and "
                  "File > Import data there.",
                  wraplength=WRAP, style="Sub.TLabel").pack(anchor="w")
        self.path = ttk.Label(box, wraplength=WRAP)
        self.path.pack(anchor="w", pady=(10, 8))
        buttons = ttk.Frame(box)
        buttons.pack(anchor="w")
        ttk.Button(buttons, text="Change…", command=self.change).pack(side="left")
        self.show_button = ttk.Button(buttons, text=f"Show in {FILE_MANAGER}", command=show)
        self.show_button.pack(side="left", padx=(6, 0))

        meetings = ttk.LabelFrame(self, text="New sessions", padding=12)
        meetings.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Label(meetings, text="Start time:").pack(side="left")
        typed, half = format_time(datetime.strptime(meeting_time, "%H:%M"))
        self._meeting_time, self._save_meeting_time = meeting_time, save_meeting_time
        self.time_var, self.half_var = tk.StringVar(value=typed), tk.StringVar(value=half)
        ttk.Entry(meetings, textvariable=self.time_var, width=7).pack(side="left", padx=(6, 4))
        ttk.Combobox(meetings, textvariable=self.half_var, values=["AM", "PM"], width=4,
                     state="readonly").pack(side="left")

        for add_section in self.extra_sections:
            add_section(self)

        ttk.Button(self, text="Close", command=self.close).pack(anchor="e", padx=12,
                                                                pady=(0, 12))
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Escape>", lambda e: self.close())
        self._show_folder()
        center_on(self, parent)
        self.grab_set()
        self.wait_window(self)

    def close(self) -> None:
        """Save the meeting time if it changed; stay open if it can't be read."""
        try:
            hhmm = normalize_time(self.time_var.get(), self.half_var.get())
        except ValueError as exc:
            messagebox.showerror("Settings", str(exc), parent=self)
            return
        if hhmm != self._meeting_time:
            self._save_meeting_time(hhmm)
        self.destroy()

    def change(self) -> None:
        self._change()
        self._show_folder()

    def _show_folder(self) -> None:
        folder = self._folder()
        self.path.configure(text=str(folder) if folder else "None chosen")
        self.show_button.state(["!disabled"] if folder else ["disabled"])
        refit(self)             # a longer path wraps onto more lines
