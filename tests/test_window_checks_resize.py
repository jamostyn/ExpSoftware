"""resize_to and the thread-start guard of this suite, without a screen (a stand-in window), so they are
checked in every run. The real windows are test_shown_windows.py's and the shared self-tests'."""

import functools
import threading
import unittest
from unittest import mock

from tests import window_checks as wc
from workspace_shared import tk_test_support as tts


class StandIn:
    """A window that keeps its opening size on the first ask, like a Mac window shown a moment before (GitHub, 984x628)."""

    def __init__(self):
        self.size = (984, 628)
        self.asks = []
        self.tk = mock.Mock(dooneevent=mock.Mock(return_value=0))

    def geometry(self, text):
        self.asks.append(text)
        if len(self.asks) > 1:
            self.size = tuple(int(n) for n in text.split("x"))

    def title(self):
        return "Stand-in"

    def wm_minsize(self):
        return (100, 100)

    def winfo_width(self):
        return self.size[0]

    def winfo_height(self):
        return self.size[1]

    def winfo_screenwidth(self):
        return 1024

    def winfo_screenheight(self):
        return 768

    def winfo_viewable(self):
        return 1


class Resize(unittest.TestCase):
    def test_a_size_ignored_the_first_time_is_asked_for_again(self):
        """Catches: resize_to reading the size once right after asking (a Mac window on GitHub kept 984x628
        when 597x436 was asked), so a test measured a window that was not at the size it claimed."""
        win = StandIn()
        quick = functools.partial(wc.wait_for_size, per_try=0.05)        # the stand-in never changes by itself
        with mock.patch.object(wc, "settle", return_value=True), mock.patch.object(wc, "leave_timing"), \
                mock.patch.object(wc, "wait_for_size", quick):
            self.assertTrue(wc.resize_to(win, 597, 436))
        self.assertEqual(win.size, (597, 436))
        self.assertEqual(win.asks, ["597x436", "597x436"])


class ThreadStartGuard(unittest.TestCase):
    def test_a_thread_starts_only_after_leftover_windows_are_freed_on_the_main_thread(self):
        """Catches: the guard no longer installed, so a worker thread frees a destroyed Tk root and Tcl aborts
        the whole run (exit 134 on a Mac, 3 on Windows)."""
        import tkinter  # noqa: F401  (the guard acts once Tk is loaded)
        with mock.patch.object(tts, "collect_on_main") as collected:
            worker = threading.Thread(target=lambda: None)
            worker.start()
            worker.join()
        collected.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
