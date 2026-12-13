"""Every window at its smallest size, really on screen: nothing hidden, cut off or overlapping.

These windows are SHOWN, so this file runs only on GitHub's machines. Anywhere else (the owner's
computer) it skips before any window exists. A hidden window can't be measured (window_checks.py).
"""

import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from student_organizer import app as appm
from student_organizer import todos
from student_organizer.datepicker import CalendarPopup
from student_organizer.email_templates import TemplatesDialog
from student_organizer.email_update import UpdateWindow
from student_organizer.name_lists import NameListDialog
from student_organizer.practice import CompletionDialog, ProblemLibrary
from student_organizer.settings_dialog import SettingsDialog
from student_organizer.widgets import FormDialog
from student_organizer.window_fit import refit_now
from tests import window_checks as wc
from tests.app_case import AppCase
from tests.helpers import ON_GITHUB

# The buttons that finish or leave a window: never inside a part that scrolls.
MAIN_BUTTONS = ("Save", "Cancel", "Close", "Done", "Write update")
LONG_NAME = "Made-up " + "Longnamed " * 14
LONG_TITLE = "a made-up session title that goes on and on " * 4
DRAG = 120                          # pixels a window is widened and a divider is moved
RESIZE_STEP, RESIZE_STEPS = 37, 8   # an odd step, so many different widths are tried


@unittest.skipUnless(ON_GITHUB, "GitHub only: shows real windows")
class ShownWindows(AppCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.app.deiconify()         # what app.main() does

    def setUp(self):
        # An error in a resize handler is only printed by Tk; here it fails the test.
        self.errors = []
        catch = mock.patch.object(self.app, "report_callback_exception",
                                  lambda kind, exc, trace: self.errors.append(repr(exc)))
        catch.start()
        self.addCleanup(catch.stop)
        self.assertTrue(wc.settle(self.app), "the main window did not come up and settle")

    def finish(self, found):
        found = [*found, *(f"error in a handler: {e}" for e in self.errors)]
        if found:
            self.fail(wc.report(found))

    def open_windows(self, action, kind=FormDialog):
        """The windows of this kind that action() opens, left open (their wait is skipped)."""
        seen = []
        with mock.patch.object(kind, "wait_window", lambda win, _w=None: seen.append(win)):
            action()
        return seen

    def close(self, win):
        if win.winfo_exists():
            win.destroy()

    def check_smallest(self, win, label):
        """Squeeze a window to its smallest size and return what is hidden or overlapping."""
        if not wc.squeeze_to_smallest(win):
            return [f"{label}: never settles at its smallest size {win.wm_minsize()}"]
        return (wc.problems(win, label) + wc.too_big_for_a_laptop(win, label)
                + wc.buttons_that_scroll_away(win, label, MAIN_BUTTONS)
                + wc.drag_dividers_to_both_ends(win, label))

    def test_main_window_hides_and_overlaps_nothing_at_its_smallest_size(self):
        """Catches: a short or narrow window hiding a button (the Edit button under the student
        list used to be pushed out), a divider dragged to either end hiding a pane's controls,
        or a smallest size bigger than a small laptop's screen. Every tab of the student's row
        and both pages above it are checked, with a very long student name."""
        app, found = self.app, []
        sid = self.db.add_student(name=LONG_NAME.strip())
        self.addCleanup(self.back_to_first_student, sid)
        app._show_student(sid)
        # Long to-dos, one overdue and one due today, so the Due column and the tab titles are at
        # their longest ("To-do (5, 2 overdue)"), in both lists.
        self.db.add_todo(LONG_TITLE, sid, "2020-01-01")
        self.db.add_todo(LONG_TITLE, sid, date.today().isoformat())
        self.db.add_todo(LONG_TITLE, sid, "2099-12-31")
        self.db.add_todo(LONG_TITLE)
        app._reload_todos()
        for page in (app.students_page, app.todo_tab):
            app.main_tabs.select(page)
            for tab in (app.tabs.tabs() if page is app.students_page else [None]):
                if tab:
                    app.tabs.select(tab)
                found += self.check_smallest(
                    app, f"{app.main_tabs.tab(page, 'text')}/{tab and app.tabs.tab(tab, 'text')}")
        self.finish(found)

    def back_to_first_student(self, sid):
        self.db.delete_student(sid)
        for t in self.db.list_todos(include_done=True):
            self.db.delete_todo(t["id"])
        self.app.student_id = self.sid
        self.app._load_students()
        self.app._show_tab(self.app.overview_tab)

    def test_every_dialog_hides_and_overlaps_nothing_at_its_smallest_size(self):
        """Catches: any dialog or pop-up window that can be made small enough to hide or overlap
        a control, whose Save and Cancel can scroll out of sight, or whose smallest size is
        bigger than a small laptop's screen."""
        app, db, found = self.app, self.db, []
        problem = db.list_problems(self.set_id)[0]
        # Saved data that once made windows too wide or tall: a long title, an odd phone.
        long_session = db.add_meeting(self.sid, meeting_at="2026-11-20 16:30", title=LONG_TITLE)
        self.addCleanup(db.delete_meeting, long_session)
        contacts = [dict(c) for c in db.list_contacts(self.sid)]
        self.addCleanup(db.set_student_contacts, self.sid, contacts)
        db.set_student_contacts(self.sid, [dict(c, phone="call after 5, or try the office first")
                                           for c in contacts])
        openers = {
            "new student": lambda: self.open_windows(app._add_student),
            "edit student": lambda: self.open_windows(app._edit_student),
            "contact form": lambda: self.open_windows(
                lambda: appm.contact_fields()[2]["edit"](app, dict(contacts[0], phone="ask"))),
            "session form": lambda: self.open_windows(app._add_meeting),
            "message form": lambda: self.open_windows(app._add_message),
            "to-do form, all students": lambda: self.open_windows(app.todo_tab.add),
            "to-do form, one student": lambda: self.open_windows(app.student_todos.add),
            "to-do form, filled in": lambda: self.open_windows(
                lambda: app.todo_tab._form("Edit to-do", todos.Todo(
                    LONG_TITLE, self.sid, "x", None, todos.MINE, 1, False, "2026-12-31"))),
            "tag list": lambda: self.open_windows(lambda: app._edit_list("tag"), NameListDialog),
            "completion": lambda: self.open_windows(
                lambda: CompletionDialog(app, db, problem), CompletionDialog),
            "settings": lambda: self.open_windows(
                lambda: SettingsDialog(app, lambda: self.tmp, lambda: None, lambda: None, "16:30",
                                       lambda t: None), SettingsDialog),
            "calendar": lambda: self.open_windows(
                lambda: CalendarPopup(app, date(2027, 1, 1)), CalendarPopup),
            "library": lambda: [ProblemLibrary(app, db)],
            "templates": lambda: [TemplatesDialog(app, db)],
            "write update, step 1": lambda: [UpdateWindow(app, db, self.sid)],
            "write update, step 2": self.finished_update,
        }
        for label, opener in openers.items():
            opened = opener()
            self.assertEqual(len(opened), 1, f"{label} did not open")
            self.addCleanup(self.close, opened[0])
            found += self.check_smallest(opened[0], label)
            self.close(opened[0])
        self.finish(found)

    def finished_update(self):
        win = UpdateWindow(self.app, self.db, self.sid)
        for child in win.body.winfo_children():
            child.destroy()
        win._result("a@example.com", "", "made-up email text", Path("Made-up update.pdf"))
        return [win]

    def test_resizing_never_sets_a_window_off(self):
        """Catches: a freeze. Parts whose resize handlers change each other's size go round for
        ever (a scrollbar appears, so there is less room, so a text wraps, so the scrollbar goes
        ...), often at a few widths only. Windows with a scrolling area or wrapping texts are
        resized in steps, and must come to rest at each."""
        app, found = self.app, []
        for tab in (app.overview_tab, app.practice_tab):
            app._show_tab(tab)
            wc.squeeze_to_smallest(app)
            found += wc.sizes_that_never_settle(app, app.tabs.tab(tab, "text"), RESIZE_STEP,
                                                RESIZE_STEPS)
        for label, opener in (("student form", lambda: self.open_windows(app._edit_student)),
                              ("write update", lambda: [UpdateWindow(app, self.db, self.sid)])):
            win = opener()[0]
            self.addCleanup(self.close, win)
            wc.squeeze_to_smallest(win)
            found += wc.sizes_that_never_settle(win, label, RESIZE_STEP, RESIZE_STEPS)
            self.close(win)
        self.finish(found)

    def test_moving_a_divider_leaves_the_smallest_size_alone(self):
        """Catches: the window refusing to be made smaller after a divider was dragged (ttk then
        asks for the sizes the panes have, not what their contents need)."""
        app = self.app
        app._show_tab(app.practice_tab)
        self.assertTrue(wc.squeeze_to_smallest(app))
        width, height = app.wm_minsize()
        app.geometry(f"{width + DRAG}x{height}")
        self.assertTrue(wc.settle(app))
        outer = next(p for p in wc.panes(app) if p.master is app.students_page)
        outer.sashpos(0, outer.sashpos(0) + DRAG // 2)
        self.assertTrue(wc.settle(app))
        refit_now(app)
        self.assertEqual(app.wm_minsize()[0], width)
        self.finish([])


if __name__ == "__main__":
    unittest.main()
