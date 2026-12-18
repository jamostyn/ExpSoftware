"""Shared test helpers. Everything here uses made-up data in throwaway folders."""

from __future__ import annotations

import contextlib
import ctypes
import gc
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Claude's agent sandbox sets SANDBOX_RUNTIME. There Tk cannot start (a failed start makes macOS
# show a "Python quit unexpectedly" window on the owner's screen) and real macOS apps
# (osascript) are blocked, so tests that need either skip themselves. They run on the owner's Mac.
IN_SANDBOX = bool(os.environ.get("SANDBOX_RUNTIME"))
# GitHub's test machines set CI=true. Tests that drive other Mac apps (osascript, Terminal) skip there
# too; the run summary lists them as "Mac only" (.github/workflows/tests.yml).
IN_CI = os.environ.get("CI", "").lower() == "true"
# Only GitHub's machines set this one. Real windows may be shown there and nowhere else.
ON_GITHUB = bool(os.environ.get("GITHUB_ACTIONS")) and not IN_SANDBOX
needs_real_mac_apps = unittest.skipIf(
    IN_SANDBOX or IN_CI, "Mac only: drives other Mac apps (osascript); not in the sandbox or on GitHub")
# The sandbox also stops git from making a repository (its hooks folder is protected) and stops
# a program from opening a pseudo-terminal.
needs_real_machine = unittest.skipIf(IN_SANDBOX, "git init / terminals are blocked in the sandbox")
# A test over 2 s is marked @slow. Affected runs set SKIP_SLOW=1 (tools/affected_tests.py prints it) and skip them; the
# full run and GitHub run them all. @quick_stand_in marks the small sample that stands in for a slow test in affected runs only.
SKIP_SLOW = bool(os.environ.get("SKIP_SLOW"))
slow = unittest.skipIf(SKIP_SLOW, "slow: runs in the full run and on GitHub")
quick_stand_in = unittest.skipUnless(SKIP_SLOW, "only in affected runs: the full run does the slow test it stands in for")


def new_tk_root():
    """A Tk root for a window test, or skips the test ("needs window") when none can be made."""
    import tkinter as tk
    if IN_SANDBOX:
        raise unittest.SkipTest("needs window")
    # Leftover window objects from earlier tests are freed by whichever thread happens to trigger
    # Python's garbage collector. If that is a background thread (the update button's), Tcl aborts
    # the whole run on Windows ("async handler deleted by the wrong thread", exit code 3). Free them
    # here, on the main thread, before this test can start any thread.
    gc.collect()
    try:
        return tk.Tk()
    except tk.TclError as exc:
        raise unittest.SkipTest(f"Tk is not usable here: {exc}") from None


class QuickDisk:
    """For tests of what is in the data: nothing waits until the disk has really written (seconds per test on GitHub's
    Windows machines; only a power cut could show the difference, and no test makes one). Put it first."""

    def setUp(self):
        super().setUp()
        real = sqlite3.connect

        def connect(*args, **kwargs):
            conn = real(*args, **kwargs)
            try:
                conn.execute("PRAGMA synchronous = OFF")
            except sqlite3.Error:
                pass
            return conn
        calls = [(sqlite3, "connect", connect), (os, "fsync", lambda fd: None)]
        if sys.platform == "darwin":
            import fcntl
            calls.append((fcntl, "fcntl", lambda *args: 0))     # (compat.save_to_disk)
        for target, name, instead in calls:
            patch = mock.patch.object(target, name, instead)
            patch.start()
            self.addCleanup(patch.stop)


class TempFolderCase(unittest.TestCase):
    """Gives each test its own empty folder at ``self.tmp``."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="so-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def open_db(self, folder: Path | None = None):
        from student_organizer.db import Database
        db = Database(folder or self.tmp / "data")
        self.addCleanup(db.close)
        return db


# Made-up computer locations, in the one spelling Windows and Macs both understand.
NEW_YORK, LOS_ANGELES, INDIA = "EST5EDT", "PST8PDT", "IST-5:30"


@contextlib.contextmanager
def computer_in(zone: str):
    """Pretend this computer's time zone is ``zone`` (affects this test run only)."""
    from student_organizer.compat import refresh_timezone
    before = os.environ.get("TZ")
    os.environ["TZ"] = zone
    refresh_timezone()
    if sys.platform == "win32":
        # Windows keeps the size of the summer shift from the computer's real zone, which
        # is 0 on a computer set to UTC (GitHub's). A faked zone needs the usual hour.
        shift = ctypes.cdll.ucrtbase.__getattr__("__dstbias")
        shift.restype = ctypes.POINTER(ctypes.c_long)
        shift()[0] = -3600
    try:
        yield
    finally:
        if before is None:
            del os.environ["TZ"]
        else:
            os.environ["TZ"] = before
        refresh_timezone()


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def all_tables(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}


def write_outline(path: Path) -> Path:
    """A made-up outline sheet with a score column that must never be imported."""
    path.write_text(
        "MATH,Score\n"
        "Linear Equations,\n"
        "Easy 1,91\n"
        "Medium 1,82\n"
        "Hard 1,\n"
        "READING,\n"
        "Main Idea,\n"
        "Easy 1,73\n"
        "Easy 2,\n",
        encoding="utf-8")
    return path
