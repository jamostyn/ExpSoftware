"""A scrolling area for a form, page or list that can be bigger than the room it has.

It asks for little height (``ASK_HEIGHT``) and a window that holds one opens at the content's
height through ``extra_size`` (window_fit.comfortable), so the window can always be made small
enough for the screen and the content scrolls. Buttons that must stay visible are put OUTSIDE
it. Put the content in ``inner``. The mouse wheel scrolls it, and a box that gets the keyboard
focus is scrolled into view. No other file draws a scrolling canvas.

All its sizes are worked out in one place (``arrange``) from the size the window gives the whole
area and from what the content asks for. Neither changes when a scrollbar appears or the content is
resized, so the area can never set itself off again (bar appears, less room, bar goes, ...).
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .compat import wheel_units
from .window_fit import add_scroll_area, screen_limit

ASK_HEIGHT = 200         # what the area asks for, so a window with it can be small
LINE_PIXELS = 20         # one wheel step
BESIDE_ROOM = 80         # pixels kept for what sits beside the area (its bar, the window's padding)
# Things that scroll by themselves keep the wheel while the pointer is over them (unless they
# say ``page_wheel``: they never scroll, so the wheel moves the page).
OWN_WHEEL = ("Text", "Treeview", "Listbox", "TCombobox", "Canvas")


def arrange(area: tuple[int, int], need: tuple[int, int], down_bar: int,
            side_bar: int) -> tuple[int, int, bool]:
    """(content width, content height, whether the sideways bar shows) for an area of this size
    whose content needs ``need``; ``down_bar`` / ``side_bar``: the two bars' thickness. The bar
    on the right always has its place. The content fills the room when there is more than it needs."""
    room_w, room_h = area[0] - down_bar, area[1]
    if room_w <= 1:             # not laid out yet
        return need[0], need[1], False
    sideways = need[0] > room_w
    if sideways:
        room_h -= side_bar
    return max(room_w, need[0]), max(room_h, need[1]), sideways


class ScrollBody(ttk.Frame):
    """``ask_width`` (optional): the most width to ask for; wider content scrolls sideways. Without
    it the area asks for all its content's width, as far as the screen allows.
    ``own_height=True``: the content is always exactly as tall as it asks to be (Tk follows it at
    once), instead of being given a height here that also fills the room. For a page of parts whose
    height depends on their width (the Notes tab): given too little height at first, parts at the
    end would have no place, so no width, and would find their height only a few per pass."""

    def __init__(self, master, ask_height: int = ASK_HEIGHT, ask_width: int | None = None,
                 own_height: bool = False):
        super().__init__(master)
        self.ask_height, self.ask_width, self.own_height = ask_height, ask_width, own_height
        style = ttk.Style(self)
        self.canvas = tk.Canvas(self, highlightthickness=0, height=ask_height,
                                yscrollincrement=LINE_PIXELS,
                                background=style.lookup("TFrame", "background") or "#f0f0f0")
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.side_bar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self.bar.set, xscrollcommand=self.side_bar.set)
        self.inner = ttk.Frame(self.canvas)
        self._item = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self._laid_out = None       # what the last _lay_out worked from and decided
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.bind("<Configure>", self._lay_out)
        self.inner.bind("<Configure>", self._lay_out)
        window = self.winfo_toplevel()
        add_scroll_area(window, self._lay_out)
        window.bind("<MouseWheel>", self._wheel, add="+")
        window.bind("<FocusIn>", self._focus_in, add="+")

    def _asked_width(self) -> int:
        most = self.ask_width or screen_limit(self.winfo_toplevel())[0] - BESIDE_ROOM
        return min(self.inner.winfo_reqwidth(), most)

    def extra_size(self) -> tuple[int, int]:
        """Pixels (wide, tall) wanted beyond what this asks for: the rest of the content."""
        return (max(0, self.inner.winfo_reqwidth() - self._asked_width()),
                max(0, self.inner.winfo_reqheight() - self.ask_height))

    def _lay_out(self, _event=None) -> None:
        """Size the content and show or hide the sideways bar. Nothing is done when the area and
        what the content needs are as they were."""
        if not self.winfo_exists():     # part of a window's earlier step
            return
        need = self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()
        width, height, sideways = arrange((self.winfo_width(), self.winfo_height()), need,
                                          self.bar.winfo_reqwidth(), self.side_bar.winfo_reqheight())
        asked = self._asked_width()
        if self._laid_out == (asked, width, height, sideways):
            return
        self._laid_out = asked, width, height, sideways
        self.canvas.configure(width=asked, scrollregion=(0, 0, width, height))
        # Height 0 is Tk's way to say "the height the content asks for".
        self.canvas.itemconfigure(self._item, width=width, height=0 if self.own_height else height)
        if sideways:
            self.side_bar.grid(row=1, column=0, sticky="we")
        else:
            self.side_bar.grid_remove()

    def _inside(self, widget) -> bool:
        return str(widget).startswith(str(self.inner))

    def _wheel(self, event) -> None:
        under = self.winfo_containing(event.x_root, event.y_root)
        if under is None or not (under is self.canvas or self._inside(under)):
            return
        if (under.winfo_class() in OWN_WHEEL and under is not self.canvas
                and not getattr(under, "page_wheel", False)):    # a text as tall as its text (full_text.py)
            return
        self.canvas.yview_scroll(wheel_units(event), "units")

    def _focus_in(self, event) -> None:
        if self._inside(event.widget):
            self.reveal(event.widget)

    def reveal(self, widget) -> None:
        """Scroll so the widget is fully in view (as far as the area allows)."""
        try:
            top = widget.winfo_rooty() - self.inner.winfo_rooty()
            bottom = top + widget.winfo_height()
            total = max(1, self.inner.winfo_height())
            seen_top = self.canvas.canvasy(0)
            seen_bottom = seen_top + self.canvas.winfo_height()
            if top < seen_top:
                self.canvas.yview_moveto(top / total)
            elif bottom > seen_bottom:
                self.canvas.yview_moveto((bottom - self.canvas.winfo_height()) / total)
        except tk.TclError:
            pass
