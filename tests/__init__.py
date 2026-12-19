"""Test suite for the Student Organizer.

Run from the project folder:

    python3 -m unittest discover -s tests -t .

IMPORTANT: this file runs before any test imports the app. It points the
per-user settings folder at a throwaway folder, so the tests can never read or
change the owner's real settings.json (which names the real student data
folder). Do not import ``student_organizer`` above these lines.
"""

import atexit
import faulthandler
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

# Inside the workspace (the project sits in <workspace>/projects/<name>) every temporary file of
# a test run goes to <workspace>/.scratch/tutoring-tests/ (workspace rule, 2026-12-11), never the
# system temp folder. Anywhere else (GitHub's test machines, a plain copy) the system temp is used.
_WORKSPACE = Path(__file__).resolve().parent.parent.parent.parent
if (_WORKSPACE / "LOCK.md").is_file():
    _SCRATCH = _WORKSPACE / ".scratch" / "tutoring-tests"
    _SCRATCH.mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = str(_SCRATCH)

_FAKE_HOME = tempfile.mkdtemp(prefix="student-organizer-tests-")
atexit.register(shutil.rmtree, _FAKE_HOME, ignore_errors=True)

# Every variable compat.config_dir() can consult, on any system.
for _var in ("HOME", "USERPROFILE", "APPDATA", "XDG_CONFIG_HOME"):
    os.environ[_var] = _FAKE_HOME

FAKE_HOME = _FAKE_HOME

# A window test that gets stuck would otherwise hang silently. After 2 minutes in one test,
# print where it is stuck, and stop (exit code 1). The time starts again at every test: GitHub's
# slow Windows machines can need 2 minutes for the whole suite without anything being stuck.
# A crash that kills Python outright (Windows reports it as exit code 3) also prints where it was.
STUCK_AFTER_S = 120
faulthandler.enable()
faulthandler.dump_traceback_later(STUCK_AFTER_S, exit=True)   # covers the imports
atexit.register(faulthandler.cancel_dump_traceback_later)
_run_test = unittest.TestCase.run


def _run_with_fresh_time(test, result=None):
    faulthandler.dump_traceback_later(STUCK_AFTER_S, exit=True)
    started = time.monotonic()
    try:
        return _run_test(test, result)
    finally:
        took = time.monotonic() - started
        if os.environ.get("GITHUB_ACTIONS") and took >= .5:     # tools/failed_tests.py lists the slowest
            print(f"\ntook {took:.1f} s: {test.id()}", flush=True)


unittest.TestCase.run = _run_with_fresh_time

# Tk window objects left by earlier tests are freed by whichever thread happens to run Python's
# garbage collector. If that is a background thread (the clipboard's Mac writer, the update
# button's check, a converter pool), Tcl aborts the whole run: "async handler deleted by the wrong
# thread", exit code 3 on Windows (dev-tests, R50s) and 134 on a Mac (R135 probe, after the real
# clipboard test). So once Tk is loaded, every thread start first frees them on the main thread.
import gc  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402

_start_thread = threading.Thread.start


def _start_after_freeing_windows(thread):
    if "tkinter" in sys.modules and threading.current_thread() is threading.main_thread():
        gc.collect()
    return _start_thread(thread)


threading.Thread.start = _start_after_freeing_windows

# A real message box or file picker would appear on the owner's screen and wait for a
# click (it doesn't care that the main window is hidden). Make any test that would show
# one fail instead. Tests that expect a dialog replace it with a stand-in first.
import tkinter.commondialog as _commondialog  # noqa: E402  (no app code: still safe here)


def _no_real_dialogs(dialog, **_options):
    raise AssertionError(f"a real {type(dialog).__name__} dialog would have appeared on screen")


_commondialog.Dialog.show = _no_real_dialogs
