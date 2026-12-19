"""Window-test support: the patterns that GitHub runs have already proven, in one place.

Standard library only; tkinter is imported only when a window is really made. Every window test
uses these and nothing of its own (the workspace's testing rules): no own roots, no sleeps,
no single-shot size reads.

- ``window_tests_on`` / ``needs_windows`` / ``skip_unless_window_tests``: the WS_WINDOW_TESTS gate.
  Window tests run only where a project's CI sets WS_WINDOW_TESTS=1, never in the agent sandbox
  and never on a person's screen.
- ``new_root``, ``root_context``, ``WindowCase``: a Tk root made once (per test, per block, or per
  test class), shown correctly when asked (Tk 9 on a Mac drops the events Tk sends itself to a
  never-shown widget and reports a never-shown window as 1x1), then destroyed and garbage-collected
  ON THE MAIN THREAD. A destroyed root left in a reference cycle is otherwise freed by whichever
  thread runs the collector next; if that is a worker, Tcl aborts the whole run ("async handler
  deleted by the wrong thread": exit 134 on a Mac, exit 3 on Windows).
- ``collect_before_thread_start``: the same guard for threads the app starts itself (Tutoring
  tests/__init__.py): once tkinter is loaded, every thread start first collects on the main thread.
- ``pump``: handle waiting events one at a time (``update()`` itself never returned once on Tk 8.6).
- ``wait_until``: pump until a condition holds; returns the condition's last value, at once when it
  holds. No fixed sleeps: a passing test waits only as long as the window needs.
- ``wait_for_size``: ask for a size, wait until the window has it, ask again (3 tries; a Mac window
  shown a moment before can keep its opening size). Accepts the runner's
  screen cap and the window's own smallest size; returns the size it got, so tests assert properties
  ("fits", "doesn't overlap"), never exact pixels.
- ``join_threads``: let threads end (pumping, so a thread waiting on the window can finish) before
  the root they use is destroyed.
"""
from __future__ import annotations

import contextlib
import gc
import os
import sys
import threading
import time
import unittest

GATE = "WS_WINDOW_TESTS"
SKIP_REASON = "window test: set WS_WINDOW_TESTS=1 (a project's GitHub CI; never in the sandbox)"
DONT_WAIT = 2           # Tcl's TCL_DONT_WAIT: handle one waiting event (idle work included), or return at once
SIZE_TRIES = 3          # times a size is asked for before the window is left as it is
SIZE_WAIT_S = 2.0       # per try: longest wait for the window to reach the asked size
QUIET_S = 0.25          # a size that has not changed for this long, and is acceptable, is final
IDLE_PAUSE_S = 0.002    # when no event is waiting: give the window system a moment (not a fixed wait)


# -- the gate --------------------------------------------------------------------------------------
def window_tests_on(environ=None) -> bool:
    """True where window tests may run: WS_WINDOW_TESTS=1 and not the agent sandbox."""
    env = os.environ if environ is None else environ
    return env.get(GATE) == "1" and not env.get("SANDBOX_RUNTIME")


def skip_unless_window_tests() -> None:
    """Inside a test or setUp: skip it unless window tests are on here."""
    if not window_tests_on():
        raise unittest.SkipTest(SKIP_REASON)


def needs_windows(thing):
    """Decorator for a window test class or method (same gate)."""
    return unittest.skipUnless(window_tests_on(), SKIP_REASON)(thing)


# -- freeing Tk objects on the main thread ---------------------------------------------------------
def collect_on_main() -> int:
    """Collect garbage now if this is the main thread (Tk objects must be freed there). -> objects freed."""
    if threading.current_thread() is threading.main_thread():
        return gc.collect()
    return 0


_GUARD = {}


def collect_before_thread_start() -> None:
    """From now on, once tkinter is loaded, every thread started from the main thread first collects on
    the main thread, so leftover Tk objects are never freed by the new thread. Safe to call twice."""
    if _GUARD:
        return
    start = threading.Thread.start

    def start_after_collecting(thread):
        if "tkinter" in sys.modules:
            collect_on_main()
        return start(thread)

    _GUARD["start"] = start
    threading.Thread.start = start_after_collecting


def stop_collecting_before_thread_start() -> None:
    """Undo ``collect_before_thread_start`` (for tests of this module)."""
    if _GUARD:
        threading.Thread.start = _GUARD.pop("start")


# -- roots -----------------------------------------------------------------------------------------
def _tkinter():
    import tkinter
    return tkinter


HANG_S = 120            # no window test takes this long; one that does has hung


def disarm_hang_watch() -> None:
    import faulthandler
    faulthandler.cancel_dump_traceback_later()


def arm_hang_watch(seconds: float = HANG_S) -> None:
    """Stop the run with every thread's stack if this test is still going after `seconds` (Autobattler
    helpers.hidden_root): a hung window test otherwise runs to the CI job's limit and names nothing.
    Re-armed at every root and every WindowCase test."""
    import faulthandler
    faulthandler.dump_traceback_later(seconds, exit=True)


def _make_root(shown):
    arm_hang_watch()
    collect_before_thread_start()           # backstop for references a test keeps (self.app, self.root)
    tk = _tkinter()
    collect_on_main()                       # leftovers of earlier tests go now, on this thread
    try:
        root = tk.Tk()
    except tk.TclError as err:
        raise unittest.SkipTest(f"Tk cannot start here: {err}") from None
    if shown:
        show(root)
    else:
        root.withdraw()
    return root


def show(win) -> None:
    """Put a window on screen, see-through, and wait until it is mapped and laid out. Only where window
    tests are on (a CI runner): never on a person's screen."""
    skip_unless_window_tests()
    try:
        win.attributes("-alpha", 0.0)
    except Exception:          # some window systems refuse see-through: shown plainly then (still CI only)
        pass
    win.deiconify()
    wait_until(win, lambda: win.winfo_ismapped() and win.winfo_width() > 1, timeout=5.0)


def destroy_quietly(widget) -> None:
    try:
        widget.destroy()
    except Exception:          # already destroyed by the test
        pass


def end_collect() -> None:
    """Runs after the root's destroy, once nothing of ours holds the root: frees it on this thread."""
    collect_on_main()
    disarm_hang_watch()


def new_root(case: unittest.TestCase, shown: bool = False):
    """A Tk root for one test, ended after it: destroyed, then collected on the main thread (two
    cleanups, so the collection runs when the destroy call no longer holds the root; 924d787c). Skips
    the test when window tests are off or Tk cannot start. shown=True: on screen, see-through."""
    skip_unless_window_tests()
    root = _make_root(shown)
    case.addCleanup(end_collect)            # cleanups run last-in first-out: this one runs last
    case.addCleanup(destroy_quietly, root)
    return root


@contextlib.contextmanager
def root_context(shown: bool = False):
    """``with root_context() as root:`` for a block: destroyed at its end, collected on the main thread.
    The ``as`` name still holds the root afterwards; the thread-start guard frees it before any thread."""
    skip_unless_window_tests()
    holder = [_make_root(shown)]
    try:
        yield holder[0]
    finally:
        destroy_quietly(holder.pop())
        end_collect()


class WindowCase(unittest.TestCase):
    """Base class: one root per test class (``self.root``), made in setUpClass and ended in
    tearDownClass. Set ``SHOWN = True`` for a shown root. Each test's own windows: ``self.toplevel()``."""
    SHOWN = False
    root = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        skip_unless_window_tests()
        cls.root = _make_root(cls.SHOWN)

    @classmethod
    def tearDownClass(cls):
        if cls.root is not None:
            destroy_quietly(cls.root)
            cls.root = None
            end_collect()
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        arm_hang_watch()

    def tearDown(self):
        disarm_hang_watch()
        super().tearDown()

    def toplevel(self, shown: bool = False):
        """A window for this test only, destroyed after it."""
        top = _tkinter().Toplevel(self.root)
        self.addCleanup(destroy_quietly, top)
        if shown:
            show(top)
        else:
            top.withdraw()
        return top


# -- running the window ----------------------------------------------------------------------------
def pump(widget, n: int = 50) -> int:
    """Handle up to n waiting events, one at a time; stops early when none is waiting. -> events handled."""
    done = 0
    for _ in range(n):
        if not widget.tk.dooneevent(DONT_WAIT):
            break
        done += 1
    return done


def wait_until(widget, predicate, timeout: float = 5.0, clock=time.monotonic):
    """Handle events until predicate() is true or timeout seconds pass. Returns predicate()'s last
    value: true at once when it holds, else the last (falsy) value, for the failure message."""
    end = clock() + timeout
    value = predicate()
    while not value and clock() < end:
        if not pump(widget):
            time.sleep(IDLE_PAUSE_S)
        value = predicate()
    return value


def size_of(win) -> tuple[int, int]:
    return win.winfo_width(), win.winfo_height()


def wanted_size(win, width: int, height: int) -> tuple[int, int]:
    """What the window can really have when asked for width x height: at least its smallest size."""
    least = win.wm_minsize()
    return max(width, least[0]), max(height, least[1])


def acceptable(got, wanted, screen) -> bool:
    """The asked size, or, in a direction where the ask does not fit the screen, anything up to the screen."""
    return all(g == w or (w > s and 1 < g <= s) for g, w, s in zip(got, wanted, screen))


def _viewable(win) -> bool:
    """A window not on screen has no real size (1x1 or an old one): never accept it as capped."""
    viewable = getattr(win, "winfo_viewable", None)
    return bool(viewable()) if viewable else True


def wait_for_size(win, width: int, height: int, tries: int = SIZE_TRIES, per_try: float = SIZE_WAIT_S,
                  note=None, clock=time.monotonic):
    """Ask for width x height (as dragging the corner would) and wait until the window has it: up to
    ``tries`` asks. Accepts the window's own smallest size and the runner's screen cap. Returns the
    size the window has at the end; assert properties of it (fits, doesn't overlap), not pixels.
    ``note(text)`` hears about each try that had to ask again (default: a line on stderr)."""
    note = note or (lambda text: print(text, file=sys.stderr, flush=True))
    screen = (win.winfo_screenwidth(), win.winfo_screenheight())
    got = size_of(win)
    for attempt in range(tries):
        win.geometry(f"{width}x{height}")
        end = clock() + per_try
        last, quiet_since = None, clock()
        while clock() < end:
            if not pump(win):
                time.sleep(IDLE_PAUSE_S)
            got, now = size_of(win), clock()
            if got != last:
                last, quiet_since = got, now
            wanted = wanted_size(win, width, height)
            if got == wanted or (acceptable(got, wanted, screen) and now - quiet_since >= QUIET_S
                                 and _viewable(win)):
                return got
        if attempt + 1 < tries:
            note(f"Window size: {got[0]}x{got[1]} after asking for {width}x{height} (try {attempt + 1} of {tries})")
    return got


def join_threads(threads, timeout: float = 10.0, widget=None, clock=time.monotonic) -> list:
    """Wait for the threads to end (pumping the window meanwhile, if given, so a thread waiting on it can
    finish). Call before destroying the root they use. -> the threads still running (empty = all ended)."""
    end = clock() + timeout
    threads = list(threads)
    for thread in threads:
        while thread.is_alive() and clock() < end:
            if widget is None or not pump(widget):
                thread.join(0.01)
    return [t for t in threads if t.is_alive()]
