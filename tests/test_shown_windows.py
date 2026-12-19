"""Every window at its smallest size, really on screen: nothing hidden, cut off or overlapping.

These windows are SHOWN, so this file runs only on GitHub's machines. Anywhere else (the owner's
computer) it skips before any window exists. A hidden window can't be measured (window_checks.py).
"""

import importlib.util
import tkinter as tk
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from student_organizer import app as appm
from student_organizer import exchange, exchange_window, importing, merge, merge_data, sessions, todos
from student_organizer.shared_parts import rich_text
from student_organizer.datepicker import CalendarPopup
from student_organizer.email_templates import TemplatesDialog
from student_organizer.email_update import UpdateWindow
from student_organizer.name_lists import NameListDialog
from student_organizer.practice import CompletionDialog, ProblemLibrary
from student_organizer.settings_dialog import SettingsDialog
from student_organizer.widgets import FormDialog
from student_organizer.window_fit import refit_now, screen_limit
from tests import window_checks as wc
from tests.app_case import AppCase
from tests.helpers import ON_GITHUB

# The buttons that finish or leave a window: never inside a part that scrolls.
MAIN_BUTTONS = ("Save", "Cancel", "Close", "Done", "Write update", "OK", "Import", "Same student", "Use the other")
LONG_NAME = "Made-up " + "Longnamed " * 14
LONG_TITLE = "a made-up session title that goes on and on " * 4
LONG_NOTE = ("A made-up note that goes on for several lines, with a verylongwordthatcannotbebrokenanywhere"
             "atallandkeepsgoing. " * 6 + "\n\n" + "A second paragraph of the same made-up note. " * 8)
DRAG = 120                          # pixels a window is widened and a divider is moved
ROOM_TO_SPARE = 40                  # pixels the main window must stay under the screen's width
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
        self.assertTrue(wc.settle(self.app), f"the main window did not come up and settle: {wc.why(self.app)}")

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
            return [f"{label}: never settles at its smallest size {win.wm_minsize()}; "
                    f"{wc.why(win)}"]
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
        self.add_long_notes(sid, 6)
        app._reload_todos()
        for page in (app.students_page, app.todo_tab):
            app.main_tabs.select(page)
            for tab in (app.tabs.tabs() if page is app.students_page else [None]):
                if tab:
                    app.tabs.select(tab)
                found += self.check_smallest(
                    app, f"{app.main_tabs.tab(page, 'text')}/{tab and app.tabs.tab(tab, 'text')}")
        self.finish(found)

    def test_the_main_window_has_room_to_spare_with_three_digit_counts(self):
        """Catches: the student's row of tabs growing (a longer title, another tab, wider padding)
        until a big count in a title makes the window wider than a small Mac screen."""
        app = self.app
        app._show_tab(app.overview_tab)
        before = {tab: app.tabs.tab(tab, "text") for tab in (app.notes_tab, app.student_todos)}
        late = [todos.Todo("x", self.sid, "", None, todos.MINE, n, False, "2020-01-01" if n <= 100 else "")
                for n in range(1, 126)]
        app._set_title(app.tabs, app.notes_tab, sessions.notes_title(125))
        app._set_title(app.tabs, app.student_todos, todos.tab_title("To-do", late, date.today()))
        try:
            self.assertTrue(wc.squeeze_to_smallest(app), wc.why(app))
            spare = screen_limit(app)[0] - app.winfo_reqwidth()     # not capped, unlike the minsize
            self.assertGreaterEqual(spare, ROOM_TO_SPARE, wc.what_sets_the_width(app.tabs))
            self.finish(wc.problems(app, "three-digit counts"))
        finally:
            for tab, title in before.items():
                app._set_title(app.tabs, tab, title)

    def add_long_notes(self, sid, count):
        """``count`` sessions with long notes (some formatted), a long title, and one with none."""
        runs = rich_text.dump([("A bold start, ", ("font:::b",)), (LONG_NOTE, ())])
        for n in range(count):
            self.db.add_meeting(sid, meeting_at=f"2026-01-{n % 28 + 1:02d} {n // 28 + 8:02d}:00",
                                title=LONG_TITLE, subject="Subject A",
                                notes="A bold start, " + LONG_NOTE, notes_rich=runs)
        self.db.add_meeting(sid, meeting_at="2026-02-01 08:00", title="No notes here")
        self.app._after_change()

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
            "message form with the session panel": lambda: self.open_windows(app._edit_message),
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
            "export done": lambda: self.open_windows(lambda: exchange_window.Ask(
                app, "Export data", LONG_NOTE, ["Show in folder", "OK"], "OK"), exchange_window.Ask),
            "undo last import": lambda: self.open_windows(lambda: exchange_window.Ask(
                app, "Undo last import", LONG_NOTE, ["Undo import and everything since", "Cancel"], "Cancel"),
                exchange_window.Ask),
            "import": self.import_window,
            "differences, a text": lambda: self.differences(False),
            "differences, a student": lambda: self.differences(True),
            "library": lambda: [ProblemLibrary(app, db)],
            "templates": lambda: [TemplatesDialog(app, db)],
            "write update, step 1": lambda: [UpdateWindow(app, db, self.sid)],
            "write update, step 2": self.finished_update,
        }
        if importlib.util.find_spec(appm.DEV_PART):   # dev mode's Settings has one more section
            openers["settings, dev mode"] = lambda: self.open_windows(self.dev_settings, SettingsDialog)
        for label, opener in openers.items():
            opened = opener()
            self.assertEqual(len(opened), 1, f"{label} did not open")
            self.addCleanup(self.close, opened[0])
            found += self.check_smallest(opened[0], label)
            self.close(opened[0])
        self.finish(found)

    def dev_settings(self):
        from student_organizer.dev_only import table_format
        with mock.patch.object(SettingsDialog, "extra_sections", [table_format.add_section]):
            SettingsDialog(self.app, lambda: self.tmp, lambda: None, lambda: None, "16:30", lambda t: None)

    def import_window(self):
        rec = merge_data.Rec("students", "x", row={"name": LONG_NAME})
        report = merge.Report(added=[rec] * 150, deleted=[(rec, [rec] * 150)] * 40)
        prepared = importing.Prepared(self.tmp, None, exchange.Exported("x", LONG_NAME, "2026-12-13T10:00:00Z", None, {}),
                                      report, importing.Places(self.tmp, {}))
        return self.open_windows(lambda: exchange_window.ImportWindow(self.app, prepared, importing.preview(prepared)),
                                 exchange_window.ImportWindow)

    def differences(self, student):
        item = importing.Difference("x", LONG_TITLE, "Primary parent / counselor", LONG_NOTE, LONG_NOTE,
                                    (LONG_NAME, "2026-12-13T10:00:00Z"), (LONG_NAME, "2026-12-13T10:00:00Z"), student)
        with mock.patch.object(importing, "open_questions", return_value=[item] * 125):
            return self.open_windows(lambda: exchange_window.DifferencesWindow(self.app), exchange_window.DifferencesWindow)

    def finished_update(self):
        win = UpdateWindow(self.app, self.db, self.sid)
        for child in win.body.winfo_children():
            child.destroy()
        win._result("a@example.com", "", [("made-up email text", ())], Path("Made-up update.pdf"))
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

    def test_the_notes_tab_with_a_hundred_long_notes_settles_and_shows_every_note_whole(self):
        """Catches: a freeze (a hundred notes measured one by one took 43 s), a note missing or cut
        off, text or buttons wider than the page, the page not scrolling to its end, or the tab
        taking noticeably long to appear. The seconds are left on GitHub, passed or not."""
        import time
        app, found = self.app, []
        sid = self.db.add_student(name="Made-up Notes Student")
        self.addCleanup(self.back_to_first_student, sid)
        app._show_student(sid)
        self.add_long_notes(sid, 100)
        started = time.monotonic()
        app._show_tab(app.notes_tab)
        settled, shown = wc.settle(app), time.monotonic() - started
        text, buttons = app.notes_tab.page.text, app.notes_tab.buttons
        text.tk.call(text, "sync")                  # the heights Tk otherwise works out when idle
        whole = time.monotonic() - started
        resizing = time.monotonic()
        found += wc.sizes_that_never_settle(app, "Notes tab", RESIZE_STEP, RESIZE_STEPS)
        resizing = (time.monotonic() - resizing) / (2 * RESIZE_STEPS)
        wc.leave_timing(f"Notes tab, 100 long notes: shown in {shown:.1f} s, all heights known in "
                        f"{whole:.1f} s, {resizing:.1f} s for each new window size")
        self.assertTrue(settled, f"the Notes tab never settled: {wc.why(app)}")
        self.assertLess(whole, 20, "the Notes tab took far too long")
        self.assertEqual(app.tabs.tab(app.notes_tab, "text"), "Notes (100)")
        found += self.check_smallest(app, "Notes tab, smallest")
        self.assertEqual(len(buttons), 100)
        self.assertEqual(text.get("1.0", "end").count("A bold start, " + LONG_NOTE), 100)
        if text.xview() != (0.0, 1.0):
            found.append(f"the notes are wider than the page: {text.xview()}")
        for where, sid in (("first", list(buttons)[0]), ("last", list(buttons)[-1])):
            text.see(str(buttons[sid][0]))
            if not wc.settle(app):
                found.append(f"Notes tab: never settles at the {where} box; {wc.why(app)}")
            for button in buttons[sid]:
                if not button.winfo_ismapped() or button.winfo_x() < 0 or (
                        button.winfo_x() + button.winfo_width() > text.winfo_width()):
                    found.append(f"{button.cget('text')} of the {where} box can't be scrolled into view whole")
        text.tk.call(text, "sync")
        text.yview_moveto(1)
        if text.dlineinfo("end-2c") is None:
            found.append("the Notes page does not scroll to the end of the last note")
        # the field: at the end of the page, whole in view and inside the page's width, and only it takes typing
        field = app.notes_tab.page.text
        field.see("fieldstart")
        box = field.bbox("fieldstart")
        if box is None or box[0] < 0 or box[0] + box[2] > field.winfo_width():
            found.append(f"the field at the bottom of the Notes page is not inside the page: {box}")
        if field.get("fieldstart", "end-1c").strip():
            found.append("the field is not empty and at the end of the page")
        self.finish(found)

    def test_the_notes_page_opens_at_the_bottom_in_the_field_and_fits_a_1280_pixel_screen(self):
        """Catches: the page opening at the top, the cursor not in the field, or the field cut off or
        overlapping the chunks above it at the width of a 1280 px screen."""
        app = self.app
        sid = self.db.add_student(name="Made-up Notes Student")
        self.addCleanup(self.back_to_first_student, sid)
        app._show_student(sid)
        self.add_long_notes(sid, 12)
        app._show_tab(app.notes_tab)
        self.assertTrue(wc.settle(app))
        text = app.notes_tab.page.text
        app.update()
        wc.settle(app)
        self.assertGreater(text.yview()[1], 0.99, "the Notes page did not open at the bottom")
        self.assertTrue(text.compare("insert", ">=", "fieldstart"), "the cursor is not in the field")
        self.assertEqual(app.focus_lastfor(), text)      # focus_get is None when the runner has no system focus
        app.geometry(f"1280x{min(app.winfo_screenheight() - 80, 800)}")
        self.assertTrue(wc.settle(app))
        text.yview_moveto(1)
        head = text.bbox("headstart")
        start = text.bbox("fieldstart")
        found = []
        if head is None or start is None or start[1] <= head[1]:
            found.append(f"the field's head line and the field overlap or are out of view: {head} {start}")
        if text.xview() != (0.0, 1.0):
            found.append(f"the Notes page is wider than its window at 1280 px: {text.xview()}")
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
