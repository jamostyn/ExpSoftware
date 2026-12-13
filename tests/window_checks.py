"""Checks that a window, at its smallest size, hides and overlaps nothing.

Used by test_shown_windows.py on windows that are really on screen, on GitHub's machines only.
A hidden window can't be measured: on Windows and newer Macs it is never laid out and reports
1x1 or an old size.
"""

from __future__ import annotations

import time
import tkinter as tk
from tkinter import ttk

from student_organizer.window_fit import REFIT_DELAY_MS, SCREEN_MARGIN, clamp_panes, refit_now

# A table's columns can be wider than the table (it scrolls sideways), so its asked-for
# width is not something it must be given.
SCROLLS = (ttk.Treeview,)
SMALL_LAPTOP = (1280, 720)      # the smallest screen every window must fit (the app's own rule)

LAYOUT_LIMIT_S = 5              # a window that is still changing after this long never settles
QUIET_S = 4 * REFIT_DELAY_MS / 1000     # no change for this long: the delayed measuring is done too
DONT_WAIT = 2                   # Tcl's TCL_DONT_WAIT: handle one waiting event, or return at once


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


def settle(win) -> bool:
    """Handle events until the window is on screen and nothing in it has changed size for a
    moment. False if that has not happened in LAYOUT_LIMIT_S: the window never appeared, or
    its parts keep resizing each other. One event at a time, because ``update()`` itself never
    comes back from parts that set each other off."""
    if not hasattr(win, "_size_changes"):
        win._size_changes = 0

        def changed(_event):            # every widget's size change also reaches its window
            win._size_changes += 1
        win.bind("<Configure>", changed, add="+")
    end = time.monotonic() + LAYOUT_LIMIT_S
    seen, quiet_since = -1, time.monotonic()
    while time.monotonic() < end:
        worked = win.tk.dooneevent(DONT_WAIT)
        now = time.monotonic()
        if win._size_changes != seen or not win.winfo_viewable():
            seen, quiet_since = win._size_changes, now
        elif now - quiet_since >= QUIET_S:
            return True
        if not worked:
            time.sleep(0.005)
    return False


def placed(widget) -> bool:
    return widget.winfo_manager() in ("pack", "grid", "place")


def showing(widget, win) -> bool:
    """False for anything inside a part that is put away on purpose (not packed or gridded, like
    the Earlier notes of a student who has none) or on a notebook page that is not on top. A
    control squeezed out of sight still counts as showing: that is what the checks look for."""
    node = widget
    while node is not win:
        parent = node.master
        if not node.winfo_manager():
            return False
        if isinstance(parent, ttk.Notebook) and parent.select() != str(node):
            return False
        node = parent
    return True


def squeeze_to_smallest(win) -> bool:
    """Make the window its smallest size, as dragging its corner would. Returns whether it
    settled (see ``settle``)."""
    for _ in range(4):          # narrower means wrapped labels get taller, so the smallest size can grow
        refit_now(win)
        smallest = win.wm_minsize()
        win.geometry(f"{smallest[0]}x{smallest[1]}")
        if not settle(win):
            return False
        if win.wm_minsize() == smallest:
            break
    return True


def problems(win, label: str = "") -> list[str]:
    """What is wrong with the window as it is now (empty list: nothing hidden or overlapping)."""
    found = []
    minw, minh = win.wm_minsize()
    if (win.winfo_width(), win.winfo_height()) != (minw, minh):
        found.append(f"{label}: the window reports {win.winfo_width()}x{win.winfo_height()}, "
                     f"not its smallest size {minw}x{minh}")
        return found
    for widget in descendants(win):
        if not placed(widget) or not showing(widget, win):
            continue
        name = f"{label}: {widget.winfo_class()} {widget}"
        master = widget.master
        width, height = widget.winfo_width(), widget.winfo_height()
        if not widget.winfo_ismapped():
            found.append(f"{name} has no room and is not shown")
            continue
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
                and k.winfo_ismapped()]
        for i, a in enumerate(kids):
            for b in kids[i + 1:]:
                across = min(a.winfo_x() + a.winfo_width(), b.winfo_x() + b.winfo_width()) \
                    - max(a.winfo_x(), b.winfo_x())
                down = min(a.winfo_y() + a.winfo_height(), b.winfo_y() + b.winfo_height()) \
                    - max(a.winfo_y(), b.winfo_y())
                if across > 0 and down > 0:
                    found.append(f"{label}: {a.winfo_class()} {a} overlaps {b.winfo_class()} {b}")
    return found


def too_big_for_a_laptop(win, label: str = "") -> list[str]:
    """Whether the smallest size leaves no room for the title bar and menu bar or taskbar on a
    SMALL_LAPTOP screen (the test machine's own screen may be bigger)."""
    most = tuple(side - margin for side, margin in zip(SMALL_LAPTOP, SCREEN_MARGIN))
    width, height = win.wm_minsize()
    if width <= most[0] and height <= most[1]:
        return []
    return [f"{label}: its smallest size {width}x{height} is over the {most[0]}x{most[1]} a "
            f"{SMALL_LAPTOP[0]}x{SMALL_LAPTOP[1]} screen has room for"]


def buttons_that_scroll_away(win, label: str, names) -> list[str]:
    """Buttons with these texts that sit inside a scrolling area, where they can be out of sight."""
    found = []
    for widget in descendants(win):
        if widget.winfo_class() == "TButton" and widget.cget("text") in names:
            node = widget
            while node is not win:
                node = node.master
                if isinstance(node, tk.Canvas):
                    found.append(f"{label}: the {widget.cget('text')} button scrolls out of sight")
                    break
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
            clamp_panes(win)
            if not settle(win):
                found.append(f"{label}: never settles with the divider dragged to {target}")
                return found
            for name in paned.panes():
                pane = paned.nametowidget(name)
                size = pane.winfo_width() if horizontal else pane.winfo_height()
                need = pane.winfo_reqwidth() if horizontal else pane.winfo_reqheight()
                if size < need:
                    found.append(f"{label}: a pane of {paned} is {size}, needs {need}, with "
                                 f"the divider dragged to {target}")
    return found


def sizes_that_never_settle(win, label: str, step: int, steps: int) -> list[str]:
    """Resize the window from its smallest size, ``step`` pixels wider and taller at a time, and
    back. Every size must settle: parts that keep resizing each other freeze the app, often only
    at the few widths where a text wraps or a scrollbar appears."""
    width, height = win.wm_minsize()
    for i in (*range(steps), *reversed(range(steps))):
        win.geometry(f"{width + i * step}x{height + i * step}")
        if not settle(win):
            return [f"{label}: never settles at about {width + i * step}x{height + i * step}"]
    return []


LINE_CHARS = 150        # one finding, cut to this many characters
FINDINGS_SHOWN = 20     # a failing run lists this many; the count above them is the whole number


def causes_first(found: list[str]) -> list[str]:
    """Each different finding once, likely causes first: those that name no widget (a window's
    size), then the innermost widgets, then everything that holds one of them (a part that is too
    wide makes all the parts around it too wide, on every tab). A finding seen on several tabs is
    named for the first, with how many more."""
    seen: dict[str, list[str]] = {}
    for f in found:
        label, _, what = f.partition(": ")
        seen.setdefault(what, []).append(label)

    def widgets(what):
        return [w for w in what.split() if w.startswith(".!")]
    named = {w for what in seen for w in widgets(what)}

    def rank(what):
        mine = widgets(what)
        holds = any(other.startswith(w + ".") for w in mine for other in named)
        return (0 if not mine else 2 if holds else 1), -max([w.count(".") for w in mine], default=0)
    return [f"{labels[0]}{f' (+{len(labels) - 1} more)' if len(labels) > 1 else ''}: {what}"
            for what, labels in sorted(seen.items(), key=lambda item: rank(item[0]))]


def report(found: list[str]) -> str:
    """The findings as one short message: the total, then one different finding per line (cut),
    likely causes first, so a long list can't push one out of sight."""
    different = causes_first(found)
    lines = [f"{len(found)} problem(s) found, {len(different)} different, likely causes first"]
    lines += [(f if len(f) <= LINE_CHARS else f[:LINE_CHARS - 3] + "...")
              for f in different[:FINDINGS_SHOWN]]
    if len(different) > FINDINGS_SHOWN:
        lines.append(f"... and {len(different) - FINDINGS_SHOWN} more")
    return "\n".join(lines)
