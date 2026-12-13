"""Window sizes measured from what is inside the window (one home for every window).

A window can never be made so small that a control is hidden, cut off or overlapped:
- ``fit(win)`` sets the window's smallest size from its content (what the content asks for),
  never larger than the screen, and again whenever ``refit`` is called after content changed.
- ``limit_panes(paned)`` stops a divider being dragged past what a pane's content needs.
- ``wrap_label(label)`` lets a label of any length wrap to the room it has instead of
  pushing the window wider.
Scrolling parts (tables, text boxes) ask for only a few rows, so the content decides the
smallest size, not how many rows could be shown.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from .compat import IS_WIN

# Room kept off the screen's width and height for the window frame and title bar, and (where
# the system does not say what is usable) the taskbar / Dock and menu bar.
FRAME_ROOM = (20, 50)
SCREEN_MARGIN = (40, 100)
REFIT_DELAY_MS = 30         # content often changes several times at once; measure once after
MIN_WRAP = 60               # a wrapping label never wraps narrower than this many pixels
SASH_ROOM = 10              # at least the thickness of one divider (about 5, but each system draws its own)
MIN_TABLE_WIDTH = 160        # what a table asks for sideways; it scrolls when columns need more
MIN_TEXT_COLS = 20          # what a text box asks for (width, in characters) ...
MIN_TEXT_ROWS = 3           # ... and (height, in lines); it scrolls
SIDE_PANEL_WANTS = 380      # width a window opens with for a read-only side panel (more room, when it fits)
FLOOR = 200                 # a window is never limited to less than this, whatever the screen says


def monitor_work_area(widget: tk.Misc):
    """(left, top, right, bottom) of the usable area of the monitor the widget's
    window is on (Windows only; None elsewhere or on failure)."""
    if not IS_WIN:
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                        ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
        hwnd = int(widget.winfo_toplevel().wm_frame(), 16)
        hmon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            return None
        r = info.rcWork
        return r.left, r.top, r.right, r.bottom
    except Exception:
        return None


def screen_limit(win: tk.Misc) -> tuple[int, int]:
    """The largest size a window may ask for on this screen."""
    area = monitor_work_area(win)
    if area:
        width, height = area[2] - area[0] - FRAME_ROOM[0], area[3] - area[1] - FRAME_ROOM[1]
    else:
        width = win.winfo_screenwidth() - SCREEN_MARGIN[0]
        height = win.winfo_screenheight() - SCREEN_MARGIN[1]
    return max(FLOOR, width), max(FLOOR, height)


def smallest_size(win: tk.Misc) -> tuple[int, int]:
    """What the window's content needs, capped to the screen."""
    win.update_idletasks()
    _wrap_to_width(win)         # a wrapped label's height depends on the width it was given
    win.update_idletasks()
    for lay_out in getattr(win, "_scroll_areas", ()):
        lay_out()               # its content may now be taller or wider
    win.update_idletasks()
    _ask_for_panes(win)
    max_w, max_h = screen_limit(win)
    return min(win.winfo_reqwidth(), max_w), min(win.winfo_reqheight(), max_h)


def add_scroll_area(win: tk.Misc, lay_out) -> None:
    """``lay_out()`` (scroll_body.py) runs each time this window is measured. A scrolling area's
    content has a size set by the area, so the area is not told when the content needs more."""
    win._scroll_areas = [*getattr(win, "_scroll_areas", ()), lay_out]


def ask_small(frame: ttk.Frame, width: int, height: int) -> None:
    """Make a frame whose children are placed with ``grid`` ask for only this much room,
    whatever is inside it (a frame holding a table or a scrolling list), so a window can
    be smaller than the contents' natural size."""
    frame.grid_propagate(False)
    frame.configure(width=width, height=height)


def comfortable(win: tk.Misc) -> tuple[int, int]:
    """The size a new window opens at: its smallest size plus the room its text boxes
    are wanted to have (each ``extra_size()`` method found inside it)."""
    w, h = smallest_size(win)
    extra_w, extra_h = 0, 0
    todo = list(win.winfo_children())
    while todo:
        child = todo.pop()
        todo.extend(child.winfo_children())
        if hasattr(child, "extra_size"):
            more = child.extra_size()
            extra_w, extra_h = max(extra_w, more[0]), extra_h + more[1]
    max_w, max_h = screen_limit(win)
    return min(w + extra_w, max_w), min(h + extra_h, max_h)


def fit(win: tk.Wm, size: tuple[int, int] | None = None) -> tuple[int, int]:
    """Set the smallest size from the content; returns the size the window now has or
    would open at. ``size`` (optional) is the wanted opening size, raised to the smallest
    size and capped to the screen. After content changes, call ``refit``."""
    w, h = smallest_size(win)
    win.minsize(w, h)
    win._fit_size = (w, h)          # also marks the window as built, for ``refit``
    if not size:
        return w, h
    max_w, max_h = screen_limit(win)
    opening = (min(max(size[0], w), max_w), min(max(size[1], h), max_h))
    win.geometry(f"{opening[0]}x{opening[1]}")
    return opening


def refit_now(win: tk.Wm) -> None:
    """Measure again right now: the smallest size, every divider, and growing the window if
    its content now needs more room than it has."""
    w, h = smallest_size(win)
    win.minsize(w, h)
    win._fit_size = (w, h)
    clamp_panes(win)            # a pane's content may now need more room
    if win.winfo_width() > 1 and (win.winfo_width() < w or win.winfo_height() < h):
        win.geometry(f"{max(win.winfo_width(), w)}x{max(win.winfo_height(), h)}")


def refit(win: tk.Wm) -> None:
    """Measure again soon, after content changed (a longer name, a new tab, a rebuilt list).
    Many calls in a row measure once. Does nothing until ``fit`` has run for this window."""
    if getattr(win, "_refit_pending", None) or getattr(win, "_fit_size", None) is None:
        return

    def run():
        win._refit_pending = None
        try:
            refit_now(win)
        except tk.TclError:     # the window was closed meanwhile
            pass

    try:
        win._refit_pending = win.after(REFIT_DELAY_MS, run)
    except tk.TclError:
        pass


def wrap_label(label: ttk.Label | tk.Label, margin: int = 0) -> None:
    """Let this label wrap to the width it is given. It asks for almost no width itself, so
    a long text never makes the window wider; it gets taller instead (put the label where it
    can stretch sideways: ``fill="x"`` or ``sticky="we"``). ``margin``: pixels of the label's
    width that are padding, not text. Its wrapping is redone by ``refit_now``, which also
    runs when the label changes size."""
    label.configure(width=1)
    window = label.winfo_toplevel()
    window._wrapped = [*getattr(window, "_wrapped", ()), (label, margin)]
    label.bind("<Configure>", lambda e: refit(window), add="+")


def _wrap_to_width(window: tk.Wm) -> None:
    alive = [(label, margin) for label, margin in getattr(window, "_wrapped", ())
             if label.winfo_exists()]
    window._wrapped = alive         # labels of a rebuilt or closed part are dropped
    for label, margin in alive:
        width = label.winfo_width()
        want = max(MIN_WRAP, width - margin)
        if width > 1 and int(str(label.cget("wraplength")) or 0) != want:
            label.configure(wraplength=want)


def pane_minimum(paned: ttk.PanedWindow, pane: tk.Misc) -> int:
    """What one pane's content needs along the divider's direction."""
    pane.update_idletasks()
    return pane.winfo_reqwidth() if str(paned.cget("orient")) == "horizontal" \
        else pane.winfo_reqheight()


def paned_need(along: list[int], across: list[int]) -> tuple[int, int]:
    """What a divided area needs along its divider's direction, and across it, given what each
    pane's content needs each way."""
    return sum(along) + (len(along) - 1) * SASH_ROOM, max(across)


def _ask_for_panes(win: tk.Misc) -> None:
    """Make every divided area ask for what its panes' contents need. Left alone, ttk asks for
    the sizes the panes have now once a divider has been moved, so the window's smallest size
    would become the size it happened to have. Innermost first: an outer one holds inner ones."""
    alive = [p for p in getattr(win, "_paned", ()) if p.winfo_exists()]
    for paned in sorted(alive, key=lambda p: -str(p).count(".")):
        panes = [paned.nametowidget(p) for p in paned.panes()]
        widths = [p.winfo_reqwidth() for p in panes]
        heights = [p.winfo_reqheight() for p in panes]
        if str(paned.cget("orient")) == "horizontal":
            width, height = paned_need(widths, heights)
        else:
            height, width = paned_need(heights, widths)
        if getattr(paned, "_asked", None) != (width, height):
            paned._asked = width, height
            paned.configure(width=width, height=height)
            win.update_idletasks()


def place_divider(paned: ttk.PanedWindow, index: int, position: int) -> None:
    """Put a divider at ``position`` pixels when the window is first laid out (a pane that asks
    for little would otherwise open as small as its content allows). Dividers stay draggable."""
    done = []

    def first(_event=None):
        horizontal = str(paned.cget("orient")) == "horizontal"
        if done or (paned.winfo_width() if horizontal else paned.winfo_height()) <= 1:
            return
        done.append(True)
        paned.after_idle(lambda: paned.sashpos(index, position))

    paned.bind("<Configure>", first, add="+")


def sash_limits(needs: list[int], total: int) -> list[tuple[int, int]]:
    """For each divider, the (lowest, highest) place it may be, given how much room each pane's
    content needs and the space the panes share. Not enough room for everything: the earlier
    panes keep what they need."""
    count = len(needs)
    limits = []
    for i in range(count - 1):
        low = sum(needs[:i + 1]) + i * SASH_ROOM
        high = total - sum(needs[i + 1:]) - (count - 1 - i) * SASH_ROOM
        limits.append((low, max(low, high)))
    return limits


def clamp_panes(win: tk.Misc) -> None:
    """Put every divider of this window back inside its limits."""
    for clamp in getattr(win, "_pane_clamps", ()):
        clamp()


def limit_panes(paned: ttk.PanedWindow) -> None:
    """No divider can be dragged so far that a pane is smaller than its content needs, and the
    window's smallest size counts what the panes need. Call it once all panes are added."""

    def clamp(_event=None):
        try:
            panes = [paned.nametowidget(p) for p in paned.panes()]
            horizontal = str(paned.cget("orient")) == "horizontal"
            total = paned.winfo_width() if horizontal else paned.winfo_height()
            if total <= 1 or len(panes) < 2:
                return
            limits = sash_limits([pane_minimum(paned, p) for p in panes], total)
            for i, (low, high) in enumerate(limits):
                at = paned.sashpos(i)
                if not low <= at <= high:
                    paned.sashpos(i, min(max(at, low), high))
        except tk.TclError:
            pass

    window = paned.winfo_toplevel()
    window._paned = [*getattr(window, "_paned", ()), paned]
    window._pane_clamps = [*getattr(window, "_pane_clamps", ()), clamp]
    paned.bind("<Configure>", lambda e: paned.after_idle(clamp), add="+")
    paned.bind("<B1-Motion>", lambda e: paned.after_idle(clamp), add="+")
    paned.bind("<ButtonRelease-1>", lambda e: paned.after_idle(clamp), add="+")
