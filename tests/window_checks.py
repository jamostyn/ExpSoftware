"""Checks that a window, at its smallest size, hides and overlaps nothing.

Used by the window tests (hidden windows, never shown). A hidden window still lays out its
contents when ``update_idletasks`` runs, so the sizes read here are the ones a person would see.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from student_organizer.window_fit import refit_now

# A table's columns can be wider than the table (it scrolls sideways), so its asked-for
# width is not something it must be given.
SCROLLS = (ttk.Treeview,)


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def placed(widget) -> bool:
    return widget.winfo_manager() in ("pack", "grid", "place")


def showing(widget, win) -> bool:
    """False for anything on a notebook page that is not the one on top (it is not laid out)."""
    node = widget
    while node is not win:
        parent = node.master
        if isinstance(parent, ttk.Notebook) and parent.select() != str(node):
            return False
        node = parent
    return True


def squeeze_to_smallest(win) -> tuple[int, int]:
    """Make the window its smallest size and lay it out again; returns that size."""
    for _ in range(3):          # wrapped labels change height when the width changes
        refit_now(win)
    w, h = win.wm_minsize()
    win.geometry(f"{w}x{h}")
    for _ in range(3):
        refit_now(win)
    return win.wm_minsize()


def problems(win, label: str = "") -> list[str]:
    """What is wrong with the window as it is now (empty list: nothing hidden or overlapping)."""
    found = []
    win.update_idletasks()
    minw, minh = win.wm_minsize()
    if (win.winfo_width(), win.winfo_height()) != (minw, minh):
        found.append(f"{label}: the window reports {win.winfo_width()}x{win.winfo_height()}, "
                     f"not its smallest size {minw}x{minh} (a hidden window must report real sizes)")
        return found
    for widget in descendants(win):
        if not placed(widget) or not showing(widget, win):
            continue
        name = f"{label}: {widget.winfo_class()} {widget}"
        master = widget.master
        width, height = widget.winfo_width(), widget.winfo_height()
        if (widget.winfo_x() < 0 or widget.winfo_y() < 0
                or widget.winfo_x() + width > master.winfo_width()
                or widget.winfo_y() + height > master.winfo_height()):
            found.append(f"{name} sticks out of its parent")
        if not isinstance(widget, SCROLLS) and (
                width < widget.winfo_reqwidth() or height < widget.winfo_reqheight()):
            found.append(f"{name} is {width}x{height}, cut off from the "
                         f"{widget.winfo_reqwidth()}x{widget.winfo_reqheight()} it needs")
    for parent in (win, *descendants(win)):
        kids = [k for k in parent.winfo_children() if placed(k) and showing(k, win)
                and k.winfo_width() > 1 and k.winfo_height() > 1]
        for i, a in enumerate(kids):
            for b in kids[i + 1:]:
                across = min(a.winfo_x() + a.winfo_width(), b.winfo_x() + b.winfo_width()) \
                    - max(a.winfo_x(), b.winfo_x())
                down = min(a.winfo_y() + a.winfo_height(), b.winfo_y() + b.winfo_height()) \
                    - max(a.winfo_y(), b.winfo_y())
                if across > 0 and down > 0:
                    found.append(f"{label}: {a.winfo_class()} {a} overlaps {b.winfo_class()} {b}")
    return found


def panes(win):
    return [w for w in descendants(win) if isinstance(w, ttk.PanedWindow)]


def drag_dividers_to_both_ends(win, label: str = "") -> list[str]:
    """Drag every divider fully one way, then fully the other, and check no pane ends up
    smaller than what its content needs (what dragging does, then the window's own limit)."""
    found = []
    for paned in panes(win):
        if not showing(paned, win):
            continue
        horizontal = str(paned.cget("orient")) == "horizontal"
        total = paned.winfo_width() if horizontal else paned.winfo_height()
        for target in (0, total):
            for i in range(len(paned.panes()) - 1):
                paned.sashpos(i, target)
            for clamp in win._pane_clamps:
                clamp()
            win.update_idletasks()
            for name in paned.panes():
                pane = paned.nametowidget(name)
                size = pane.winfo_width() if horizontal else pane.winfo_height()
                need = pane.winfo_reqwidth() if horizontal else pane.winfo_reqheight()
                if size < need:
                    found.append(f"{label}: a pane of {paned} is {size}, needs {need}, with "
                                 f"the divider dragged to {target}")
    return found


LINE_CHARS = 150        # one finding, cut to this many characters
FINDINGS_SHOWN = 20     # a failing run lists this many; the count above them is the whole number


def report(found: list[str]) -> str:
    """The findings as one short message: the total first, then one finding per line (cut)."""
    lines = [f"{len(found)} problem(s) found"]
    lines += [(f if len(f) <= LINE_CHARS else f[:LINE_CHARS - 3] + "...")
              for f in found[:FINDINGS_SHOWN]]
    if len(found) > FINDINGS_SHOWN:
        lines.append(f"... and {len(found) - FINDINGS_SHOWN} more")
    return "\n".join(lines)
