"""A vertical scrolling area for a form or list that can be taller than the screen.

It asks for little height (``ASK_HEIGHT``) and a window that holds one opens at the content's
height through ``extra_size`` (window_fit.comfortable), so the window can always be made small
enough for the screen and the content scrolls. Buttons that must stay visible are put OUTSIDE
it. Put the content in ``inner``. The mouse wheel scrolls it, and a box that gets the keyboard
focus is scrolled into view. No other file draws a scrolling canvas.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .compat import wheel_units

ASK_HEIGHT = 200         # what the area asks for, so a window with it can be small
LINE_PIXELS = 20         # one wheel step
# Things that scroll by themselves keep the wheel while the pointer is over them.
OWN_WHEEL = ("Text", "Treeview", "Listbox", "TCombobox", "Canvas")


class ScrollBody(ttk.Frame):
    def __init__(self, master, ask_height: int = ASK_HEIGHT):
        super().__init__(master)
        self.ask_height = ask_height
        style = ttk.Style(self)
        self.canvas = tk.Canvas(self, highlightthickness=0, height=ask_height,
                                yscrollincrement=LINE_PIXELS,
                                background=style.lookup("TFrame", "background") or "#f0f0f0")
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.inner = ttk.Frame(self.canvas)
        self._item = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.bar.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.inner.bind("<Configure>", self._content_changed)
        self.canvas.bind("<Configure>", self._canvas_changed)
        window = self.winfo_toplevel()
        window.bind("<MouseWheel>", self._wheel, add="+")
        window.bind("<FocusIn>", self._focus_in, add="+")

    def extra_size(self) -> tuple[int, int]:
        """Pixels (wide, tall) wanted beyond what this asks for: all of the content's height."""
        return 0, max(0, self.inner.winfo_reqheight() - self.ask_height)

    def _content_changed(self, _event=None) -> None:
        self.canvas.configure(width=self.inner.winfo_reqwidth(),
                              scrollregion=(0, 0, self.inner.winfo_reqwidth(),
                                            self.inner.winfo_reqheight()))

    def _canvas_changed(self, event) -> None:
        """The content fills the area when the area is bigger than it (so boxes that stretch do)."""
        self.canvas.itemconfigure(self._item, width=max(event.width, self.inner.winfo_reqwidth()),
                                  height=max(event.height, self.inner.winfo_reqheight()))

    def _inside(self, widget) -> bool:
        return str(widget).startswith(str(self.inner))

    def _wheel(self, event) -> None:
        under = self.winfo_containing(event.x_root, event.y_root)
        if under is None or not (under is self.canvas or self._inside(under)):
            return
        if under.winfo_class() in OWN_WHEEL and under is not self.canvas:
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
