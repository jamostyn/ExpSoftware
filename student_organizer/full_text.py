"""A read-only text that is as tall as its whole text, so it never scrolls inside: the page it sits
on scrolls instead (the Notes tab). It keeps formatting, and the text can be selected and copied.

Its height follows its width and nothing else follows its height, so a window can't set it off
again: the height is worked out only when the box gets a new width, and changing the height
leaves the width alone (the box fills the width its parent gives and asks for little itself).
"""

from __future__ import annotations

import math
import tkinter as tk
from tkinter import font as tkfont

from .compat import TEXT_BG_READONLY, TEXT_FG, ui_font
from .rich_box import tag_options
from .window_fit import MIN_TEXT_COLS


class FullText(tk.Text):
    def __init__(self, master, **kw):
        super().__init__(master, height=1, width=MIN_TEXT_COLS, wrap="word", relief="flat",
                         borderwidth=0, highlightthickness=0, padx=6, pady=4, font=ui_font(10),
                         background=TEXT_BG_READONLY, foreground=TEXT_FG, **kw)
        self._made: set[str] = set()
        self._width = 0                 # the width the height was last worked out for
        self.page_wheel = True          # the mouse wheel scrolls the page (scroll_body.ScrollBody)
        self.configure(state="disabled")
        self.bind("<Configure>", self._resized)
        self.bind("<Button-1>", lambda e: self.focus_set(), add="+")   # a disabled box takes no focus alone,
        # and Copy goes to the box that has it

    def set_runs(self, runs) -> None:
        """Show these (text, tags) pieces (richtext.py) instead of what is there."""
        self.configure(state="normal")
        self.delete("1.0", "end")
        for text, tags in runs:
            for tag in tags:
                if tag not in self._made:
                    self.tag_configure(tag, **tag_options(tag))
                    self._made.add(tag)
            self.insert("end", text, tuple(tags) if tags else "")
        self.tag_raise("sel")
        self.configure(state="disabled")
        self.fit_height()

    def _resized(self, event) -> None:
        if event.width != self._width:
            self._width = event.width
            self.fit_height()

    def fit_height(self) -> None:
        """As many lines as the whole text takes at the width it has now (never fewer)."""
        if self._width <= 1:                    # not laid out yet; the first width does it
            return
        try:
            pixels = self.count("1.0", "end", "update", "ypixels")
        except tk.TclError:
            pixels = self.count("1.0", "end", "ypixels")
        if isinstance(pixels, tuple):
            pixels = pixels[0] if pixels else 0
        line = tkfont.Font(root=self, font=self.cget("font")).metrics("linespace")
        lines = max(1, math.ceil(int(pixels or 0) / max(1, line)))
        if int(self.cget("height")) != lines:
            self.configure(height=lines)
