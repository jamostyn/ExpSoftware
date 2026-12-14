"""The main window and made-up data shared by the window tests. No tests here.

test_app_hidden.py keeps the window hidden; test_shown_windows.py shows it, on GitHub only.
"""

import shutil
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from student_organizer import app as appm
from student_organizer.contact_roles import ROLE_PRIMARY
from student_organizer.contacts import SELF
from tests.helpers import IN_SANDBOX, write_outline


class AppCase(unittest.TestCase):
    """The main window with one made-up student, shared by every test of a class."""

    @classmethod
    def setUpClass(cls):
        # The start-up prompt runs on a timer. On some Macs (Tk 8.6 with Python 3.10)
        # merely opening a form sets the timer off, and the prompt waits for a click.
        startup = mock.patch.object(appm.App, "_startup", lambda self: None)
        startup.start()
        cls.addClassCleanup(startup.stop)
        if IN_SANDBOX:
            raise unittest.SkipTest("needs window")
        try:
            with mock.patch.object(appm.updates, "is_dev_copy", return_value=True):
                cls.app = appm.App()
        except tk.TclError as exc:
            raise unittest.SkipTest(f"Tk is not usable here: {exc}") from None
        cls.tmp = Path(tempfile.mkdtemp(prefix="so-app-test-"))
        assert cls.app._open_db(cls.tmp / "data")
        db = cls.db = cls.app.db
        db.conn.execute("PRAGMA synchronous = OFF")     # (see helpers.QuickDisk)

        cls.sid = db.add_student(name="Made-up Ana", preferred_name="Annie",
                                 grad_date="2028", active=1)
        db.add_subject("Subject A")
        db.set_student_subjects(cls.sid, ["Subject A"])
        db.set_student_contacts(cls.sid, [
            {"relationship": SELF, "email": "ana@example.com"},
            {"relationship": "Mother", "name": "Pat", "email": "pat@example.com",
             "role": ROLE_PRIMARY}])
        db.add_meeting(cls.sid, meeting_at="2026-11-15 16:30", duration_min=90,
                       title="Algebra", ai_summary="made-up summary", subject="Subject A")
        db.add_message(cls.sid, sent_at="2026-11-16 10:00", recipient="Pat",
                       channel="Email", subject="Update", body="made-up message")

        from student_organizer import importers
        rows, _ = importers.parse_problem_file(write_outline(cls.tmp / "outline.csv"))
        cls.set_id = db.add_problem_set("Made-up Set")
        db.add_problems_bulk(cls.set_id, rows)
        cls.pids = [p["id"] for p in db.list_problems(cls.set_id)]
        p1, p2, p3, p4, _p5 = cls.pids
        # p1: exactly 80% (4 of 5)   p2: 75% (3 of 4)   p3: planned   p4: done, no count
        db.add_attempt(cls.sid, problem_id=p1, attempted_at="2026-11-15 16:30",
                       context="Session", num_questions=5, num_missed=1)
        db.add_attempt(cls.sid, problem_id=p2, attempted_at="2026-11-15 16:30",
                       context="Homework", num_questions=4, num_missed=1)
        db.add_plan_item(cls.sid, p3, "Homework")
        db.add_attempt(cls.sid, problem_id=p4, attempted_at="2026-11-15 16:30")

        cls.app.student_id = cls.sid
        cls.app._load_students()

    @classmethod
    def tearDownClass(cls):
        cls.app._quit()
        shutil.rmtree(cls.tmp, ignore_errors=True)
