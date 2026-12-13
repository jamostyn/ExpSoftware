"""The phone boxes: a small country code (digits, shown after a '+') and the number, which
shows (555) 123-4567 as it is typed. The formatting and cursor rules are plain functions in
phone_format.py; this file only wires them to two entry boxes.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import phone_format as pf
from .compat import MUTED
from .window_fit import wrap_label

COUNTRY_BOX_WIDTH, NUMBER_BOX_WIDTH = 4, 16     # characters (a country code is at most three digits)


class Phone(str):
    """A phone as stored, with ``error``: why it can't be saved ('' when it can)."""
    error = ""


class PhoneBox(ttk.Frame):
    """``set(stored text)`` shows it; ``get()`` gives the text to store. The text is the original,
    byte for byte, unless a box was changed. A stored value that is not clearly a country code and
    ten digits is shown as 'Saved as: ...' under empty boxes and kept unless a number is typed."""

    def __init__(self, master):
        super().__init__(master)
        self.country, self.number = tk.StringVar(), tk.StringVar()
        self._loaded, self._boxes_at_load, self._busy = "", ("", ""), False
        ttk.Label(self, text="+").grid(row=0, column=0)
        self.country_entry = ttk.Entry(self, textvariable=self.country, width=COUNTRY_BOX_WIDTH)
        self.country_entry.grid(row=0, column=1)
        self.number_entry = ttk.Entry(self, textvariable=self.number, width=NUMBER_BOX_WIDTH)
        self.number_entry.grid(row=0, column=2, padx=(4, 0))
        self.note = ttk.Label(self, foreground=MUTED)      # always placed, so the layout never jumps
        self.note.grid(row=1, column=0, columnspan=3, sticky="we")
        wrap_label(self.note)
        self.country.trace_add("write", self._country_typed)
        self.number.trace_add("write", self._number_typed)
        for entry in (self.country_entry, self.number_entry):
            entry.bind("<<Paste>>", self._paste)
        self._last_number = ""

    # -- typing --------------------------------------------------------------------------
    def _country_typed(self, *_):
        if not self._busy:
            self._write(self.country, pf.limit_country(self.country.get()))

    def _number_typed(self, *_):
        if self._busy:
            return
        new = self.number.get()
        shown, at = pf.edit(self._last_number, new, self.number_entry.index("insert"))
        self._last_number = shown
        if shown != new:
            self._write(self.number, shown)
            self.number_entry.icursor(at)

    def _write(self, var: tk.StringVar, text: str) -> None:
        if var.get() != text:
            self._busy = True
            try:
                var.set(text)
            finally:
                self._busy = False

    def _paste(self, _event=None):
        try:
            text = self.clipboard_get()
        except tk.TclError:
            return "break"
        country, number = pf.split_pasted(text)
        if country:
            self._write(self.country, pf.limit_country(country))
        shown = pf.format_number(number)
        self._write(self.number, shown)
        self._last_number = shown
        self.number_entry.icursor("end")
        return "break"

    # -- value ---------------------------------------------------------------------------
    def _boxes(self) -> tuple[str, str]:
        return pf.limit_country(self.country.get()) or pf.DEFAULT_COUNTRY, pf.digits(self.number.get())

    def set(self, value) -> None:
        text = value or ""
        self._loaded = text
        parsed = pf.parse_stored(text)
        country, number = parsed if parsed else (pf.DEFAULT_COUNTRY, "")
        self._write(self.country, country)
        shown = pf.format_number(number)
        self._write(self.number, shown)
        self._last_number = shown
        self._boxes_at_load = self._boxes()
        self.note.configure(text="" if parsed or not text.strip() else
                            f"Saved as: {text.strip()}  (kept unless you type a new number)")

    def get(self) -> Phone:
        if self._boxes() == self._boxes_at_load:
            return Phone(self._loaded)              # untouched: exactly what was stored
        country, number = self._boxes()
        message = pf.problem(country, number)
        result = Phone("" if message or not number else pf.format_stored(country, number))
        result.error = message
        return result

    def focus_set(self) -> None:
        self.number_entry.focus_set()
