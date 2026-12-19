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


LOOP_RETURNS = 5        # a part that went back to a size it had before this often is in a loop


class SizeChanges:
    """What changed size while a window was waited for, to tell a loop (parts that keep going
    back to sizes they had before: a freeze) from slow work (sizes only move on). No window code."""

    def __init__(self):
        self.total = 0          # changes of size or place
        self.rounds = 0         # times changes came again after everything waiting was done
        self._idle = False
        self._parts: dict[str, dict] = {}

    def note(self, name: str, size: tuple[int, int]) -> None:
        self.total += 1
        if self._idle:
            self.rounds += 1
            self._idle = False
        part = self._parts.setdefault(name, {"sizes": [], "returns": 0, "changes": 0})
        if part["sizes"] and part["sizes"][-1] == size:
            return                      # only moved
        part["changes"] += 1
        part["returns"] += size in part["sizes"]
        part["sizes"].append(size)

    def idle(self) -> None:
        """Nothing is waiting to be done just now."""
        self._idle = True

    def summary(self, seconds: float) -> str:
        """Short, the verdict first: a long finding is cut at the end (``report``)."""
        if not self._parts:
            return f"nothing changed size in {seconds:.1f} s (the window never appeared?)"
        name, part = max(self._parts.items(), key=lambda p: (p[1]["returns"], p[1]["changes"]))
        verdict = "LOOP" if part["returns"] >= LOOP_RETURNS else "SLOW, no loop seen"
        where = "/".join(name.replace("!", "").split(".")[-3:])     # enough to find it by
        last = ", ".join(f"{w}x{h}" for w, h in part["sizes"][-3:])
        return (f"{verdict}: {self.total} changes in {len(self._parts)} parts, {self.rounds} rounds, "
                f"{seconds:.1f} s; most {where}: {part['changes']} sizes, {part['returns']} "
                f"had before, last {last}")


def settle(win) -> bool:
    """Handle events until the window is on screen and nothing in it has changed size for a
    moment. False if that has not happened in LAYOUT_LIMIT_S: the window never appeared, its parts
    keep resizing each other, or the work is slow (``why(win)`` says which). One event at a time,
    because ``update()`` itself never comes back from parts that set each other off."""
    if not hasattr(win, "_size_changes"):
        win.bind("<Configure>", lambda e: win._size_changes.note(      # every part's change also
            str(e.widget), (e.width, e.height)), add="+")              # reaches its window
    changes = win._size_changes = SizeChanges()
    started = time.monotonic()
    end = started + LAYOUT_LIMIT_S
    seen, quiet_since = -1, started
    while time.monotonic() < end:
        worked = win.tk.dooneevent(DONT_WAIT)
        now = time.monotonic()
        if changes.total != seen or not win.winfo_viewable():
            seen, quiet_since = changes.total, now
        elif now - quiet_since >= QUIET_S:
            return True
        if not worked:
            changes.idle()
            time.sleep(0.005)
    win._why = changes.summary(time.monotonic() - started)
    return False


def why(win) -> str:
    """What the last ``settle`` that gave up on this window saw."""
    return getattr(win, "_why", "")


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


SIZE_TRIES = 3     # times a size is asked for before the window is left as it is, for problems()


def resize_to(win, width: int, height: int) -> bool:
    """Ask for this size, as dragging the corner would, and wait until the window has it and has
    settled. ``settle`` alone only waits for a quiet moment: on a Mac, a window shown a moment
    before can finish appearing after the request and keep the size it opened with (once on
    GitHub's Mac: the session form stayed 984x628, asked for 597x436). The size is asked for again then, and
    a note on GitHub's page of the run names the window. A window that keeps refusing (its own
    code changing its size back) is left as it is, and ``problems`` reports it. Returns whether
    it settled."""
    for attempt in range(SIZE_TRIES):
        win.geometry(f"{width}x{height}")
        if not settle(win):
            return False
        # a wrapped label that got taller may have raised the smallest size meanwhile
        wanted = tuple(max(asked, least) for asked, least in zip((width, height), win.wm_minsize()))
        if (win.winfo_width(), win.winfo_height()) == wanted:
            return True
        leave_timing(f"Window size: '{win.title()}' was {win.winfo_width()}x{win.winfo_height()} "
                     f"after asking for {wanted[0]}x{wanted[1]} (try {attempt + 1} of {SIZE_TRIES})")
    return True


def squeeze_to_smallest(win) -> bool:
    """Make the window its smallest size, as dragging its corner would. Returns whether it
    settled (see ``settle``)."""
    for _ in range(4):          # narrower means wrapped labels get taller, so the smallest size can grow
        refit_now(win)
        smallest = win.wm_minsize()
        if not resize_to(win, *smallest):
            return False
        if win.wm_minsize() == smallest:
            break
    return True


def what_sets_the_width(notebook) -> str:
    """A notebook asks for the wider of its row of titles and its widest page; name both."""
    titles = " | ".join(notebook.tab(t, "text") for t in notebook.tabs())
    need, page = max((notebook.nametowidget(t).winfo_reqwidth(), notebook.tab(t, "text"))
                     for t in notebook.tabs())
    return f"widest page {page} ({need}), else it is the titles: {titles}"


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
            if isinstance(widget, ttk.Notebook) and width < widget.winfo_reqwidth():
                found.append(f"{label}: {what_sets_the_width(widget)}")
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
                found.append(f"{label}: never settles with the divider dragged to {target}; {why(win)}")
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
            return [f"{label}: never settles at about {width + i * step}x{height + i * step}; {why(win)}"]
    return []


def leave_timing(text: str) -> None:
    """Leave a measured time on GitHub's page of this run, whether the test passes or not
    (tools/ci_status.py prints it). On a line of its own: the test's name is on the one before."""
    print(f"\n::notice title=Timing::{text}", flush=True)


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
