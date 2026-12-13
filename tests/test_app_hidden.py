"""The main window, built but never shown.

Rules: the window is hidden straight after it is created, the
start-up prompt is switched off, and nothing calls update()/mainloop(). Forms are opened
from the hidden window with wait_window() replaced by a script that fills them in,
so they stay hidden and never wait for a person. If this computer has no usable Tk, these tests are skipped.
"""

import shutil
import tempfile
import tkinter as tk
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from student_organizer import app as appm
from student_organizer import todos
from student_organizer.contact_roles import ROLE_COUNSELOR, ROLE_PRIMARY
from student_organizer.contacts import SELF
from student_organizer.datepicker import CalendarPopup
from student_organizer.email_templates import TemplatesDialog
from student_organizer.email_update import UpdateWindow
from student_organizer.practice import CompletionDialog, ProblemLibrary
from student_organizer.widgets import FormDialog, form_keys
from tests import window_checks as wc
from tests.helpers import IN_SANDBOX, INDIA,LOS_ANGELES, NEW_YORK, computer_in, write_outline


REAL_STARTUP = appm.App._startup        # setUpClass replaces it


class HiddenApp(unittest.TestCase):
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
        cls.app.withdraw()
        cls.tmp = Path(tempfile.mkdtemp(prefix="so-app-test-"))
        assert cls.app._open_db(cls.tmp / "data")
        db = cls.db = cls.app.db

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

    def setUp(self):
        self.app.show_var.set("All")
        self.app._load_practice()

    def shown_assignments(self):
        tree = self.app.checklist
        return sorted(int(i[1:]) for i in self.app._all_tree_items()
                      if i.startswith("p") and i[1:].isdigit())

    def row(self, pid):
        tree = self.app.checklist
        return tree.item(f"p{pid}", "values"), tree.item(f"p{pid}", "tags")

    # -- the window itself ---------------------------------------------------
    def test_window_stays_hidden(self):
        """Catches: a change that makes the tests pop a window onto the owner's screen."""
        self.assertEqual(self.app.winfo_viewable(), 0)

    def test_tabs_group_like_with_like(self):
        """Catches: the To-do list (all students) going back into the row of tabs that
        belong to one student, or those tabs changing with the selection. The row for the
        chosen student is Overview / Sessions / Parent messages / Practice; the row above it
        is Students / To-do, and choosing another student leaves that row as it was."""
        app = self.app
        names = lambda nb: [nb.tab(i, "text").split(" (")[0] for i in range(nb.index("end"))]
        self.assertEqual(names(app.tabs), ["Overview", "Sessions", "Parent messages", "Practice"])
        self.assertEqual(names(app.main_tabs), ["Students", "To-do"])
        before = [app.main_tabs.tab(i, "text") for i in range(app.main_tabs.index("end"))]
        other = self.db.add_student(name="Made-up Cy")
        try:
            app._show_student(other)
            self.assertEqual([app.main_tabs.tab(i, "text") for i in
                              range(app.main_tabs.index("end"))][0], before[0])
            self.assertEqual(names(app.tabs), ["Overview", "Sessions", "Parent messages",
                                               "Practice"])
        finally:
            self.db.delete_student(other)
            app.student_id = self.sid
            app._load_students()

    def test_menus_group_like_with_like(self):
        """Catches: a menu mixing what covers every student with what is done to the chosen
        one (the subject and tag lists, problem library and email templates once sat under
        Student; the Practice menu held only the library)."""
        menubar = self.app.nametowidget(self.app.cget("menu"))
        menus = {menubar.entrycget(i, "label"): menubar.nametowidget(menubar.entrycget(i, "menu"))
                 for i in range(menubar.index("end") + 1)}
        labels = lambda m: [m.entrycget(i, "label") for i in range(m.index("end") + 1)
                            if m.type(i) == "command"]
        self.assertEqual(list(menus), ["File", "All students", "Selected student", "Help"])
        self.assertEqual(labels(menus["All students"]),
                         ["New student…", "Subject list…", "Tag list…", "Problem library…",
                          "Email templates…"])
        self.assertEqual(labels(menus["Selected student"]),
                         ["Edit student…", "Log session…", "Log parent message…",
                          "Write update…", "Log assignment completion…", "Delete student…"])

    # -- no window is small enough to hide or overlap anything ------------------
    def open_windows(self, action, kind=FormDialog):
        """The windows of this kind that action() opens, left open (their wait is skipped)."""
        seen = []
        with mock.patch.object(kind, "wait_window", lambda win, _w=None: seen.append(win)):
            action()
        return seen

    def check_smallest(self, win, label):
        """Squeeze a window to its smallest size and return what is hidden or overlapping."""
        wc.squeeze_to_smallest(win)
        return wc.problems(win, label) + wc.drag_dividers_to_both_ends(win, label)

    def test_main_window_hides_and_overlaps_nothing_at_its_smallest_size(self):
        """Catches: a short or narrow window hiding a button (the Edit button under the student
        list used to be pushed out), or a divider dragged to either end hiding a pane's controls.
        Every tab of the student's row and both pages above it are checked, with a very long
        student name (the header wraps instead of widening the window)."""
        app, found = self.app, []
        long_name = "Made-up " + "Longnamed " * 14
        sid = self.db.add_student(name=long_name.strip())
        try:
            app._show_student(sid)
            app.todo_tab.reload()
            for page in (app.students_page, app.todo_tab):
                app.main_tabs.select(page)
                tabs = list(app.tabs.tabs()) if page is app.students_page else [None]
                for tab in tabs:
                    if tab:
                        app.tabs.select(tab)
                    label = f"{app.main_tabs.tab(page, 'text')}/{tab and app.tabs.tab(tab, 'text')}"
                    found += self.check_smallest(app, label)
        finally:
            self.db.delete_student(sid)
            app.student_id = self.sid
            app._load_students()
            app.main_tabs.select(app.students_page)
            app.tabs.select(app.overview_tab)
        if found:
            self.fail(wc.report(found))
        self.assertLessEqual(app.wm_minsize()[0], app.winfo_screenwidth())
        self.assertLessEqual(app.wm_minsize()[1], app.winfo_screenheight())

    def test_every_dialog_hides_and_overlaps_nothing_at_its_smallest_size(self):
        """Catches: any dialog or pop-up window that can be made small enough to hide or overlap
        a control (forms, lists, completion, library, write update, templates, settings,
        calendar), or whose smallest size is bigger than the screen."""
        app, db, found = self.app, self.db, []
        problem = db.list_problems(self.set_id)[0]
        windows = {}
        windows["student form"] = self.open_windows(app._add_student)
        windows["session form"] = self.open_windows(app._add_meeting)
        windows["message form"] = self.open_windows(app._add_message)
        windows["tag list"] = self.open_windows(lambda: app._edit_list("tag"),
                                                appm.NameListDialog)
        windows["completion"] = self.open_windows(
            lambda: CompletionDialog(app, db, problem), CompletionDialog)
        windows["settings"] = self.open_windows(
            lambda: appm.SettingsDialog(app, lambda: self.tmp, lambda: None, lambda: None,
                                        "16:30", lambda t: None), appm.SettingsDialog)
        windows["calendar"] = self.open_windows(
            lambda: CalendarPopup(app, date(2027, 1, 1)),
            CalendarPopup)
        windows["library"] = [ProblemLibrary(app, db)]
        windows["templates"] = [TemplatesDialog(app, db)]
        update = UpdateWindow(app, db, self.sid)
        windows["write update, step 1"] = [update]
        try:
            for label, opened in windows.items():
                self.assertTrue(opened, f"{label} did not open")
                for win in opened:
                    found += self.check_smallest(win, label)
            for child in update.body.winfo_children():
                child.destroy()
            update._result("a@example.com", "", "made-up email text", Path("Made-up update.pdf"))
            found += self.check_smallest(update, "write update, step 2")
            for win in (w for opened in windows.values() for w in opened):
                self.assertLessEqual(win.wm_minsize()[0], win.winfo_screenwidth())
                self.assertLessEqual(win.wm_minsize()[1], win.winfo_screenheight())
        finally:
            for opened in windows.values():
                for win in opened:
                    if win.winfo_exists():
                        win.destroy()
        if found:
            self.fail(wc.report(found))

    def test_message_form_matches_what_the_database_saves(self):
        """Catches: a box added to the parent-message form that is silently never saved."""
        fields, _people = self.app._message_fields()
        self.assertEqual(form_keys(fields), set(self.db.MESSAGE_FIELDS))

    def test_student_form_adds_only_subjects_tags_and_contacts(self):
        """Catches: the student form gaining a box the save code does not handle, or
        the removed School / Parent / Notes boxes coming back."""
        keys = [f["key"] for f in self.app._student_fields()]
        self.assertEqual(set(keys) - set(self.db.STUDENT_FIELDS),
                         {"subjects", "tags", "contacts", "email", "primary_parent", "counselor"})
        self.assertEqual(keys[-1], "active")

    # -- header and overview -------------------------------------------------
    def test_student_list_and_header(self):
        """Catches: the student list or header showing the wrong student details."""
        tree = self.app.students.tree
        self.assertEqual(tree.item(str(self.sid), "values")[0], "Made-up Ana (Annie)")
        self.assertEqual(tree.item(str(self.sid), "values")[2], "2026-11-15")
        self.assertEqual(self.app.header.cget("text"), "Made-up Ana (Annie)")
        self.assertIn("Subject A", self.app.subheader.cget("text"))

    def test_overview_numbers(self):
        """Catches: the Overview tab showing the wrong totals (90 minutes is 1.5
        hours; 4+3 right out of 5+4 asked is 78%)."""
        stats = {k: v.cget("text") for k, v in self.app.stat_labels.items()}
        self.assertEqual(stats, {"meetings": "1", "hours": "1.5", "messages": "1",
                                 "attempts": "3", "accuracy": "78%"})
        info = {k: v.get() for k, v in self.app.info_vars.items()}
        self.assertEqual(info["up_next"], "Homework: Linear Equations › Hard 1")
        self.assertEqual(info["grad"], "Class of 2028")
        self.assertEqual(info["contacts"], f"Annie ({SELF})  ·  ana@example.com\n"
                                           "Pat (Mother)  ·  pat@example.com")

    def test_message_goes_to_a_parent_before_the_student(self):
        """Catches: 'Log parent message' defaulting to the student, or the To box
        losing a contact's name or email."""
        _fields, people = self.app._message_fields()
        self.assertEqual(people, ["Pat", "pat@example.com", "Annie", "ana@example.com"])

    def test_old_notes_show_only_for_students_who_have_some(self):
        """Catches: notes typed before the box was removed becoming unreachable, or an
        empty notes panel staying on the Overview tab."""
        self.assertEqual(self.app.old_notes_frame.winfo_manager(), "")
        self.db.conn.execute("UPDATE students SET notes = 'old note' WHERE id = ?", (self.sid,))
        try:
            self.app._refresh_overview()
            self.assertEqual(self.app.old_notes_frame.winfo_manager(), "pack")
            self.assertEqual(self.app.overview_notes.get(), "old note")
        finally:
            self.db.conn.execute("UPDATE students SET notes = '' WHERE id = ?", (self.sid,))
            self.app._refresh_overview()
        self.assertEqual(self.app.old_notes_frame.winfo_manager(), "")

    # -- the student form, filled in by a script -----------------------------
    def run_forms(self, action, *scripts, kind=FormDialog):
        """Run action(); each form it opens, in order, is handed to the next script."""
        pending = list(scripts)
        viewable, states = [], []

        def fill(form, _window=None):
            viewable.append(form.winfo_viewable())
            states.append((form.title(), form.wm_state(), form.winfo_viewable(),
                           form.winfo_toplevel().master.winfo_viewable()
                           if form.winfo_toplevel().master else None))
            pending.pop(0)(form)
            if form.winfo_exists():
                form.destroy()
        with mock.patch.object(kind, "wait_window", fill):
            action()
        self.assertEqual(pending, [], "a form never opened")
        self.assertEqual(set(viewable), {0}, "a form appeared on screen; (title, wm state, viewable, "
                         f"its parent window viewable) of each form: {states}")

    @staticmethod
    def type_in(form, **values):
        for key, value in values.items():
            form._widgets[key][1].set(value)

    def test_add_then_edit_a_student_with_contacts(self):
        """Catches: contacts or the preferred name typed on the student form not being
        saved, and Edit / Remove changing the wrong contact."""
        def add_mother(form):
            self.type_in(form, relationship="Mother", name="Mo", email="mo@example.com")
            form._ok()

        def add_self(form):
            self.type_in(form, relationship=SELF, phone="555-0101")
            form._ok()

        def cancel(form):
            self.type_in(form, relationship="Father", name="Never Saved")

        def new_student(form):
            self.type_in(form, first_name="Made-up", last_name="Robert", preferred_name="Bobby")
            add = form._widgets["contacts"][1]["buttons"]["add"]
            for _ in range(3):
                add.invoke()
            form._ok()

        # Forms open in this order: student, then the three contact forms inside it.
        self.run_forms(self.app._add_student, new_student, add_mother, add_self, cancel)
        sid = self.app.student_id
        try:
            self.assertNotEqual(sid, self.sid)
            self.assertEqual(self.db.get_student(sid)["preferred_name"], "Bobby")
            self.assertEqual([tuple(c)[2:] for c in self.db.list_contacts(sid)],
                             [("Mother", "Mo", "mo@example.com", "", ""),
                              (SELF, "", "", "555-0101", "")])

            def edit_student(form):
                box = form._widgets["contacts"][1]["box"]
                buttons = form._widgets["contacts"][1]["buttons"]
                box.selection_clear(0, "end")
                box.selection_set(1)
                buttons["edit"].invoke()
                box.selection_clear(0, "end")
                box.selection_set(0)
                buttons["remove"].invoke()
                form._ok()

            def change_phone(form):
                self.assertEqual(form.values()["phone"], "555-0101")
                self.type_in(form, phone="555-0199")
                form._ok()
            self.run_forms(self.app._edit_student, edit_student, change_phone)
            self.assertEqual([tuple(c)[2:] for c in self.db.list_contacts(sid)],
                             [(SELF, "", "", "555-0199", "")])
        finally:
            if sid != self.sid:
                self.db.delete_student(sid)
            self.app.student_id = self.sid
            self.app._load_students()

    # -- practice checklist --------------------------------------------------
    def test_checklist_groups_and_progress(self):
        """Catches: the 'x/y done' and average-score figures on sections and topics."""
        tree = self.app.checklist
        sections = {tree.item(i, "text"): tree.item(i, "values")
                    for i in tree.get_children("")}
        self.assertEqual(sections["Math"][1], "2/3 done")
        self.assertEqual(sections["Math"][5], "78%")      # average of 80% and 75%
        self.assertEqual(sections["Reading"][1], "1/2 done")
        self.assertEqual(sections["Reading"][5], "")      # done, but no score to average

    def test_eighty_percent_is_good_and_below_is_needs_work(self):
        """Catches: the 80% line being changed in one place only (row colour and
        the 'Needs work' filter each have their own copy in app.py)."""
        p1, p2, _p3, p4, _p5 = self.pids
        self.assertEqual(self.row(p1)[1], ("good",))        # exactly 80%
        self.assertEqual(self.row(p2)[1], ("needswork",))   # 75%
        self.assertEqual(self.row(p4)[1], ("good",))        # done without a score
        self.app.show_var.set("Needs work (<80%)")
        self.app._load_practice()
        self.assertEqual(self.shown_assignments(), [p2])

    def test_row_wording(self):
        """Catches: wrong status, place or result text on a checklist row."""
        p1, p2, p3, _p4, _p5 = self.pids
        self.assertEqual(self.row(p1)[0],
                         ("", "✓ Done", "2026-11-15", "In session", "4/5 · 1 reviewed", "80%"))
        self.assertEqual(self.row(p2)[0],
                         ("", "✓ Done", "2026-11-15", "Homework", "3/4 · 1 missed", "75%"))
        self.assertEqual(self.row(p3), (("HW #1", "—", "", "", "", ""), ("planned",)))

    def test_show_filters(self):
        """Catches: a 'Show' filter listing the wrong assignments."""
        p1, p2, p3, p4, p5 = self.pids
        expected = {"All": [p1, p2, p3, p4, p5], "Not done yet": [p3, p5],
                    "Done": [p1, p2, p4], "Planned": [p3]}
        for show, pids in expected.items():
            with self.subTest(show=show):
                self.app.show_var.set(show)
                self.app._load_practice()
                self.assertEqual(self.shown_assignments(), sorted(pids))

    def test_up_next_panel(self):
        """Catches: Up next showing the wrong counts or items."""
        tree = self.app.up_next
        heads = [tree.item(h, "text") for h in tree.get_children("")]
        self.assertEqual(heads, ["Next session (0)", "Homework (1)"])
        homework = tree.get_children("hHomework")
        self.assertEqual([tree.item(i, "text") for i in homework],
                         ["1. Linear Equations › Hard 1"])

    def test_meeting_with_a_bad_time_is_not_saved_until_fixed(self):
        """Catches: a badly typed time being saved, the form closing and losing what was
        typed, or the typed time being changed for the user."""
        before = {m["id"] for m in self.db.list_meetings(self.sid)}

        def log(form):
            field = form._widgets["meeting_at"][1]
            field._set_date(date(2026, 12, 24))
            self.refuse_bad_times(form, field, "widgets")
            field.time_var.set("4:30")
            field.half_buttons["PM"].invoke()
            form._ok()

        def resave(form):
            form._ok()
        try:
            self.run_forms(self.app._add_meeting, log)
            new = [m for m in self.db.list_meetings(self.sid) if m["id"] not in before]
            self.assertEqual([m["meeting_at"] for m in new], ["2026-12-24 16:30"])
            self.app.meetings.select(new[0]["id"])
            self.run_forms(self.app._edit_meeting, resave)
            self.assertEqual(self.db.get_meeting(new[0]["id"])["meeting_at"], "2026-12-24 16:30")
        finally:
            for m in self.db.list_meetings(self.sid):
                if m["id"] not in before:
                    self.db.delete_meeting(m["id"])
            self.app._load_meetings()
            self.app._after_change()

    def test_meeting_summary_keeps_its_formatting(self):
        """Catches: formatting pasted into the AI summary not being saved, not coming
        back when the meeting is edited, or not shown in the meeting preview."""
        before = {m["id"] for m in self.db.list_meetings(self.sid)}
        runs = [("Goals", ("font:Arial:14:b",)), ("\nplain line", ())]

        def log(form):
            form._widgets["title"][1].set("Formatted")
            form._widgets["ai_summary"][1].set_runs(runs)
            form._ok()

        def check(form):
            self.assertEqual(form._widgets["ai_summary"][1].get_runs(), runs)
            form._ok()
        try:
            self.run_forms(self.app._add_meeting, log)
            new = [m for m in self.db.list_meetings(self.sid) if m["id"] not in before]
            m = self.db.get_meeting(new[0]["id"])
            self.assertEqual(m["ai_summary"], "Goals\nplain line")
            self.assertTrue(m["ai_summary_rich"])
            self.app.meetings.select(m["id"])
            self.app._preview_meeting()
            self.assertEqual(self.app.meeting_preview.get_runs(), runs)
            self.run_forms(self.app._edit_meeting, check)
            self.assertEqual(self.db.get_meeting(m["id"])["ai_summary_rich"], m["ai_summary_rich"])
        finally:
            for m in self.db.list_meetings(self.sid):
                if m["id"] not in before:
                    self.db.delete_meeting(m["id"])
            self.app._load_meetings()
            self.app._after_change()

    def test_sessions_tab_flags_upcoming_and_missing_summaries(self):
        """Catches: the Status or Subject column missing, or the wrong flag shown."""
        soon = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
        future = self.db.add_meeting(self.sid, meeting_at=soon, title="Planned")
        past = self.db.add_meeting(self.sid, meeting_at="2026-01-05 16:00", title="Old",
                                   subject="Subject A")
        try:
            self.app._load_meetings()
            status = {i: self.app.meetings.tree.set(str(i), "status") for i in (future, past)}
            self.assertEqual(status, {future: "Upcoming", past: "Needs AI summary"})
            self.assertEqual(self.app.meetings.tree.set(str(past), "subject"), "Subject A")
        finally:
            self.db.delete_meeting(future)
            self.db.delete_meeting(past)
            self.app._load_meetings()

    def test_write_update_makes_the_email_pdf_and_record(self):
        """Catches: the wrong sessions or contacts ticked to start with, the template's
        name and update not filled in, the PDF not saved in the student's updates
        folder, the update not remembered, or it not logged under Parent messages."""
        from student_organizer import email_update
        self.db.set_templates([{"name": "Long", "text": "Unused [My update]"},
                               {"name": "Short", "text": "Hi,\n\nNews about [Preferred name] "
                                                         "([Sessions]).\n\n[My update]\n\nBye"}])
        messages_before = {m["id"] for m in self.db.list_messages(self.sid)}
        win = email_update.UpdateWindow(self.app, self.db, self.sid)
        try:
            self.assertFalse(win.winfo_viewable())
            ticked = [s["title"] for s in win.chosen_sessions()]
            self.assertEqual(ticked, ["Algebra"])            # no update yet: every past one
            self.assertEqual([c["name"] for c in win.recipients().to], ["Pat"])    # not self
            self.assertEqual(win.recipients().cc, [])
            self.assertEqual(list(win.template_combo["values"]), ["Long", "Short"])
            win.template_var.set("Short")
            win.update_box.set("Made-up progress words.")
            win.write()
            self.assertEqual((win.to_var.get(), win.cc_var.get()), ("pat@example.com", ""))
            email = win.email_box.get()
            self.assertEqual(email, "Hi,\n\nNews about Annie (Nov 15 (Subject A)).\n\n"
                                    "Made-up progress words.\n\nBye")
            self.assertEqual(win.pdf_path.parent, self.tmp / "data" / "updates" / "Made-up Ana")
            self.assertTrue(win.pdf_path.read_bytes().startswith(b"%PDF"))
            rows = self.db.list_updates(self.sid)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["pdf_file"], f"updates/Made-up Ana/{win.pdf_path.name}")
            logged = [m for m in self.db.list_messages(self.sid) if m["id"] not in messages_before]
            self.assertEqual([(m["recipient"], m["cc"], m["body"]) for m in logged],
                             [("Pat", "", email)])
            self.assertEqual((rows[0]["recipients"], rows[0]["cc"]), ("pat@example.com", ""))
            with mock.patch.object(win, "clipboard_append") as put, \
                    mock.patch.object(win, "clipboard_clear"):
                win.copy(win.to_var.get())
            put.assert_called_once_with("pat@example.com")
            again = email_update.UpdateWindow(self.app, self.db, self.sid)
            self.assertEqual(again.chosen_sessions(), [])    # nothing new since this update
            again.destroy()
        finally:
            win.destroy()
            self.db.conn.execute("DELETE FROM updates")
            self.db.set_templates([])
            for m in self.db.list_messages(self.sid):
                if m["id"] not in messages_before:
                    self.db.delete_message(m["id"])
            self.db.conn.commit()
            self.app._load_messages()
            self.app._after_change()

    def test_write_update_refuses_without_words_or_sessions(self):
        """Catches: an empty update or one with no sessions being written."""
        from student_organizer import email_update
        win = email_update.UpdateWindow(self.app, self.db, self.sid)
        try:
            with mock.patch.object(email_update.messagebox, "showwarning") as warn:
                win.write()                                   # no words
                win.update_box.set("Words")
                for var in win.session_vars.values():
                    var.set(False)
                win.write()                                   # no sessions
            self.assertEqual(warn.call_count, 2)
            self.assertEqual(self.db.list_updates(self.sid), [])
        finally:
            win.destroy()

    def test_templates_window_adds_names_and_inserts_slots(self):
        """Catches: a new template or its edits not saved, a slot button inserting the
        wrong text, edits lost when switching templates, or two templates allowed the
        same name."""
        from student_organizer import email_templates
        self.db.set_templates([{"name": "First", "text": "one"}])
        win = email_templates.TemplatesDialog(self.app, self.db)
        try:
            win.new()
            win.name_var.set("Second")
            win.box.set("Hi ")
            win.box.text.mark_set("insert", "end-1c")
            win.insert("Last name")
            win._show(0)                       # switch away and back: edits are kept
            win.box.set("one, edited")
            win.name_var.set("Second")         # same name as the other one
            with mock.patch.object(email_templates.messagebox, "showwarning") as warn:
                win.save()
            warn.assert_called_once()
            win.name_var.set("First")
            win.save()
            self.assertEqual(self.db.get_templates(), [
                {"name": "First", "text": "one, edited"},
                {"name": "Second", "text": "Hi [Last name]"}])
        finally:
            if win.winfo_exists():
                win.destroy()
            self.db.set_templates([])

    def test_student_missing_a_counselor_is_flagged_until_one_is_added(self):
        """Catches: the ⚠ column or the header line not showing a missing contact, or
        staying after the contact is added."""
        app = self.app
        self.assertEqual(app.students.tree.set(str(self.sid), "flag"), "⚠")
        self.assertIn("Missing a counselor contact", app.subheader.cget("text"))
        old = [dict(c) for c in self.db.list_contacts(self.sid)]
        try:
            self.db.set_student_contacts(self.sid, old + [
                {"relationship": "Counselor", "name": "Sam", "email": "sam@example.com",
                 "role": ROLE_COUNSELOR}])
            app._after_change()
            self.assertEqual(app.students.tree.set(str(self.sid), "flag"), "")
            self.assertNotIn("Missing", app.subheader.cget("text"))
        finally:
            self.db.set_student_contacts(self.sid, old)
            app._after_change()

    def test_no_counselor_mark_clears_the_flag_the_header_note_and_the_to_do(self):
        """Catches: the 'No counselor' mark clearing only some of the three signs (the warning in
        the student list, the 'Missing' note in the header, the automatic to-do), or hiding a
        missing parent too."""
        app = self.app
        app.todo_tab.reload()
        before = [t.text for t in todos.automatic(self.db) if t.student_id == self.sid]
        self.assertIn("Add a counselor contact", before)
        self.db.update_student(self.sid, no_counselor=1)
        try:
            app._after_change()
            self.assertEqual(app.students.tree.set(str(self.sid), "flag"), "")
            self.assertNotIn("Missing", app.subheader.cget("text"))
            self.assertNotIn("Add a counselor contact",
                             [t.text for t in todos.automatic(self.db) if t.student_id == self.sid])
        finally:
            self.db.update_student(self.sid, no_counselor=0)
            app._after_change()

    def test_ticking_no_counselor_greys_the_boxes_and_keeps_what_was_typed(self):
        """Catches: ticking 'No counselor' erasing the counselor details typed (or the saved
        ones), or saving the student losing them; unticking not bringing the boxes back."""
        def tick(form):
            box = form._widgets["counselor"][1]
            box.set({"relationship": "School counselor", "name": "Ann", "email": "ann@example.com",
                     "phone": "555-0102"})
            box.none_var.set(True)
            box._sync()
            self.assertEqual(str(box.phone.number_entry.cget("state")), "disabled")
            self.assertEqual(box.get()["name"], "Ann")          # still there while greyed
            form._ok()
        self.run_forms(self.app._edit_student, tick)
        try:
            kept = [(c["relationship"], c["name"], c["role"]) for c in self.db.list_contacts(self.sid)]
            self.assertIn(("School counselor", "Ann", ROLE_COUNSELOR), kept)
            self.assertEqual(self.db.get_student(self.sid)["no_counselor"], 1)

            def untick(form):
                box = form._widgets["counselor"][1]
                self.assertTrue(box.none_var.get())
                self.assertEqual(box.get()["name"], "Ann")
                box.none_var.set(False)
                box._sync()
                self.assertEqual(str(box.phone.number_entry.cget("state")), "normal")
                form._ok()
            self.run_forms(self.app._edit_student, untick)
            self.assertEqual(self.db.get_student(self.sid)["no_counselor"], 0)
        finally:
            self.db.update_student(self.sid, no_counselor=0)
            self.db.set_student_contacts(self.sid, [c for c in
                                                    map(dict, self.db.list_contacts(self.sid))
                                                    if c["role"] != ROLE_COUNSELOR])
            self.app._after_change()

    def test_primary_parent_and_counselor_boxes_save_with_their_marks(self):
        """Catches: the Primary parent or Counselor box not saving, the marks lost when the
        student is saved again for another reason, a half phone number being saved, or an old
        phone note being cut when only the name changed."""
        def fill(form):
            form._widgets["primary_parent"][1].set({"relationship": "Stepmother", "name": "Joy",
                                                    "email": "joy@example.com",
                                                    "phone": "call after 5"})
            box = form._widgets["counselor"][1]
            box.set({"name": "Ann", "email": "ann@example.com"})
            box.phone.number.set("5551234567")
            form._ok()
        self.run_forms(self.app._edit_student, fill)
        try:
            rows = {c["role"]: c for c in self.db.list_contacts(self.sid)}
            self.assertEqual((rows[ROLE_PRIMARY]["relationship"], rows[ROLE_PRIMARY]["phone"]),
                             ("Stepmother", "call after 5"))
            self.assertEqual((rows[ROLE_COUNSELOR]["relationship"], rows[ROLE_COUNSELOR]["phone"]),
                             ("Counselor", "+1 (555) 123-4567"))

            def rename(form):
                self.type_in(form, preferred_name="Annie")
                form._ok()
            self.run_forms(self.app._edit_student, rename)           # an unrelated save
            again = {c["role"]: c for c in self.db.list_contacts(self.sid)}
            self.assertEqual(again[ROLE_PRIMARY]["phone"], "call after 5")
            self.assertEqual(again[ROLE_COUNSELOR]["phone"], "+1 (555) 123-4567")

            def half_number(form):
                form._widgets["counselor"][1].phone.number.set("555")
                form._ok()
                self.assertTrue(form.winfo_exists())               # refused: stays open
            with mock.patch("student_organizer.widgets.messagebox.showerror") as err:
                self.run_forms(self.app._edit_student, half_number)
            self.assertIn("10 digits", err.call_args[0][1])
        finally:
            self.db.set_student_contacts(self.sid, [
                {"relationship": SELF, "email": "ana@example.com"},
                {"relationship": "Mother", "name": "Pat", "email": "pat@example.com",
                 "role": ROLE_PRIMARY}])
            self.app._after_change()

    def test_student_form_scrolls_and_keeps_save_and_cancel_in_view(self):
        """Catches: the taller student form being cut off on a small screen: its smallest size
        must fit a 1280x720 screen with the Save and Cancel buttons fully inside the window."""
        form = self.open_windows(self.app._add_student)[0]
        try:
            wc.squeeze_to_smallest(form)
            width, height = form.wm_minsize()
            self.assertLessEqual((width, height), (1280, 720))
            buttons = [w for w in wc.descendants(form) if isinstance(w, tk.Misc) and
                       w.winfo_class() == "TButton" and w.cget("text") in ("Save", "Cancel")]
            self.assertEqual(len(buttons), 2)
            for b in buttons:
                self.assertLessEqual(b.winfo_rooty() + b.winfo_height(),
                                     form.winfo_rooty() + form.winfo_height())
            if wc.problems(form, "student form"):
                self.fail(wc.report(wc.problems(form, "student form")))
        finally:
            form.destroy()

    def test_write_update_puts_people_in_to_or_cc_and_keeps_them_apart(self):
        """Catches: a CC person landing in To (or the stored update and the parent-message log
        mixing them), a CC list with nobody in To not warning, an empty CC looking like an error
        (its Copy button must be off), or Copy giving the wrong address line."""
        from student_organizer import email_update
        win = email_update.UpdateWindow(self.app, self.db, self.sid)
        messages_before = {m["id"] for m in self.db.list_messages(self.sid)}
        try:
            by_name = {c["name"] or c["relationship"]: v for c, v in win.contact_choices}
            self.assertEqual(by_name["Pat"].get(), "to")
            self.assertEqual(by_name[SELF].get(), "none")
            by_name["Pat"].set("none")
            by_name[SELF].set("cc")
            win._update_note()
            self.assertIn("Nobody is in To", win.recipient_note.cget("text"))   # a warning, not a stop
            by_name["Pat"].set("to")
            win._update_note()
            self.assertEqual(win.recipient_note.cget("text"), "")
            by_name[SELF].set("cc")
            win.update_box.set("Words.")
            win.write()
            self.assertEqual((win.to_var.get(), win.cc_var.get()),
                             ("pat@example.com", "ana@example.com"))
            copied = []
            with mock.patch.object(win, "clipboard_append", copied.append), \
                    mock.patch.object(win, "clipboard_clear"):
                win.copy(win.cc_var.get())
            self.assertEqual(copied, ["ana@example.com"])
            row = self.db.list_updates(self.sid)[0]
            self.assertEqual((row["recipients"], row["cc"]), ("pat@example.com", "ana@example.com"))
            logged = [m for m in self.db.list_messages(self.sid) if m["id"] not in messages_before]
            self.assertEqual([(m["recipient"], m["cc"]) for m in logged], [("Pat", "Made-up Ana")])
        finally:
            win.destroy()
            self.db.conn.execute("DELETE FROM updates")
            for m in self.db.list_messages(self.sid):
                if m["id"] not in messages_before:
                    self.db.delete_message(m["id"])
            self.db.conn.commit()
            self.app._load_messages()
            self.app._after_change()

    def test_an_empty_cc_looks_empty_not_wrong(self):
        """Catches: an empty CC drawn as an error (red text) or its Copy button still working."""
        from student_organizer import email_update
        win = email_update.UpdateWindow(self.app, self.db, self.sid)
        try:
            win._result("pat@example.com", "", "text", Path("Made-up.pdf"))
            labels = [w for w in wc.descendants(win.body) if w.winfo_class() == "TLabel"
                      and w.cget("text") == "Nobody is CC'd"]
            self.assertEqual(len(labels), 1)
            self.assertNotEqual(str(labels[0].cget("foreground")), email_update.PROBLEM)
            copies = [w for w in wc.descendants(win.body) if w.winfo_class() == "TButton"
                      and w.cget("text") == "Copy"]
            self.assertEqual(sorted(str(c.cget("state")) for c in copies), ["disabled", "normal"])
        finally:
            win.destroy()

    def test_todo_tab_lists_and_opens_where_the_work_is(self):
        """Catches: automatic to-dos not reaching the tab (or its count); opening an
        update to-do not landing on that student's Parent messages tab; or a hand-added
        to-do not being saved."""
        app = self.app
        other = self.db.add_student(name="Made-up Ben")
        try:
            app._after_change()
            tab = app.todo_tab
            rows = {(t.student, t.text) for t in tab.items.values()}
            self.assertIn(("Made-up Ben", "Send an update (nothing sent yet)"), rows)
            self.assertIn(("Made-up Ben", "Add a parent contact and a counselor contact"), rows)
            self.assertEqual(app.main_tabs.tab(app.todo_tab, "text"), f"To-do ({len(tab.items)})")
            iid = next(i for i, t in tab.items.items()
                       if t.student == "Made-up Ben" and t.go == "messages")
            tab.tree.selection_set(iid)
            tab.open_selected()
            self.assertEqual((app.student_id, app.main_tabs.select(), app.tabs.select()),
                             (other, str(app.students_page), str(app.messages_tab)))

            def fill(form):
                form._widgets["text"][1].set("Print the practice sheet")
                form._ok()
            self.run_forms(tab.add, fill)
            mine = [t for t in tab.items.values() if t.kind == "Mine"]
            self.assertEqual([(t.text, t.student_id) for t in mine],
                             [("Print the practice sheet", other)])   # about the selected student
        finally:
            for t in self.db.list_todos(include_done=True):
                self.db.delete_todo(t["id"])
            self.db.delete_student(other)
            app.student_id = self.sid
            app._load_students()
            app._after_change()
            app.main_tabs.select(app.students_page)
            app.tabs.select(app.overview_tab)

    def test_session_subject_is_automatic_with_one_and_chosen_with_several(self):
        """Catches: a one-subject student's session not getting that subject; a session
        saved with no subject when the student has several; or an edited session
        losing a subject the student no longer takes."""
        before = {m["id"] for m in self.db.list_meetings(self.sid)}
        seen = {}

        def log_one(form):
            seen["one"] = form._widgets["subject"][1].get()
            form._ok()

        def log_two(form):
            self.assertEqual(form._widgets["subject"][1].get(), "")
            with mock.patch("student_organizer.widgets.messagebox") as box:
                form._ok()                             # no subject chosen: refused
            box.showerror.assert_called_once()
            self.assertTrue(form.winfo_exists())
            form._widgets["subject"][1].set("Subject B")
            form._ok()

        def edit_later(form):
            seen["offered"] = list(self.combo_of(form, "subject")["values"])
            seen["kept"] = form._widgets["subject"][1].get()
            form._ok()
        self.db.add_subject("Subject B")
        try:
            self.run_forms(self.app._add_meeting, log_one)
            self.assertEqual(seen["one"], "Subject A")
            self.db.set_student_subjects(self.sid, ["Subject A", "Subject B"])
            self.run_forms(self.app._add_meeting, log_two)
            new = {m["subject"] for m in self.db.list_meetings(self.sid) if m["id"] not in before}
            self.assertEqual(new, {"Subject A", "Subject B"})
            # Subject B unticked: its session keeps it, and editing still offers it.
            self.db.set_student_subjects(self.sid, ["Subject A"])
            b = next(m for m in self.db.list_meetings(self.sid) if m["subject"] == "Subject B")
            self.app._load_meetings()
            self.app.meetings.select(b["id"])
            self.run_forms(self.app._edit_meeting, edit_later)
            self.assertEqual((seen["kept"], seen["offered"]), ("Subject B", ["Subject A", "Subject B"]))
            self.assertEqual(self.db.get_meeting(b["id"])["subject"], "Subject B")
        finally:
            for m in self.db.list_meetings(self.sid):
                if m["id"] not in before:
                    self.db.delete_meeting(m["id"])
            self.db.set_student_subjects(self.sid, ["Subject A"])
            self.db.delete_name("subject", next(r["id"] for r in self.db.list_subjects()
                                                if r["name"] == "Subject B"))
            self.app._load_meetings()
            self.app._after_change()

    @staticmethod
    def combo_of(form, key):
        """The combobox widget showing a form's ``key``."""
        var = form._widgets[key][1]
        return next(w for w in form.winfo_children()[0].winfo_children()
                    if w.winfo_class() == "TCombobox" and str(w.cget("textvariable")) == str(var))

    def refuse_bad_times(self, form, field, errors_from):
        """Bad times must be refused with the form open and the text untouched."""
        for bad in ("4:3", "half four", ""):
            field.time_var.set(bad)
            with mock.patch(f"student_organizer.{errors_from}.messagebox.showerror") as error:
                form._ok()
            error.assert_called_once()
            self.assertTrue(form.winfo_exists())
            self.assertEqual(field.time_entry.get(), bad)

    def test_message_date_and_time(self):
        """Catches: parent messages saving a bad time, or the wrong date and time."""
        before = {m["id"] for m in self.db.list_messages(self.sid)}

        def log(form):
            field = form._widgets["sent_at"][1]
            field._set_date(date(2026, 12, 24))
            self.refuse_bad_times(form, field, "widgets")
            field.time_var.set("9am")
            form._ok()
        try:
            self.run_forms(self.app._add_message, log)
            self.assertEqual([m["sent_at"] for m in self.db.list_messages(self.sid)
                              if m["id"] not in before], ["2026-12-24 09:00"])
        finally:
            for m in self.db.list_messages(self.sid):
                if m["id"] not in before:
                    self.db.delete_message(m["id"])
            self.app._load_messages()
            self.app._after_change()

    def test_completion_date_and_time(self):
        """Catches: completed assignments saving a bad time, or an edit moving the
        date and time that were already there."""
        pid = self.pids[4]

        def log(form):
            form.when._set_date(date(2026, 12, 24))
            self.refuse_bad_times(form, form.when, "practice")
            form.when.time_var.set("16:30")
            form._ok()

        def saved():
            return [a["attempted_at"] for a in self.db.list_attempts_for_problem(self.sid, pid)]
        try:
            self.run_forms(lambda: self.app._record_completion(pid), log, kind=CompletionDialog)
            self.assertEqual(saved(), ["2026-12-24 16:30"])
            self.app.checklist.selection_set(f"p{pid}")
            self.app._load_history()
            attempt = self.db.list_attempts_for_problem(self.sid, pid)[0]["id"]
            self.app.attempts.select(attempt)
            self.run_forms(self.app._edit_attempt, lambda form: form._ok(), kind=CompletionDialog)
            self.assertEqual(saved(), ["2026-12-24 16:30"])
        finally:
            for a in self.db.list_attempts_for_problem(self.sid, pid):
                self.db.delete_attempt(a["id"])
            self.app.checklist.selection_set(())
            self.app._load_practice()
            self.app._refresh_overview()

    # -- time zones ----------------------------------------------------------
    def meeting_row(self):
        tree = self.app.meetings.tree
        return tree.item(tree.get_children("")[0], "values")[:2]

    def test_times_on_screen_follow_the_computer(self):
        """Catches: times staying in the old zone after travelling, the status bar naming
        the wrong zone, or the student's own time changing when only the user moved."""
        with computer_in(NEW_YORK):
            mid = self.db.add_meeting(self.sid, meeting_at="2026-12-30 16:30")
            self.db.update_student(self.sid, time_zone="America/Chicago")
            try:
                self.app._follow_timezone()
                self.app._load_students()
                self.assertEqual(self.meeting_row(), ("2026-12-30 16:30", "2026-12-30 15:30"))
                self.assertIn("US Central, 1 hour behind you",
                              self.app.info_vars["their_time"].get())
                with computer_in(LOS_ANGELES):
                    self.app._follow_timezone()
                    self.assertEqual(self.meeting_row(), ("2026-12-30 13:30", "2026-12-30 15:30"))
                    self.assertIn(appm.times.describe_my_zone(), self.app.status.cget("text"))
                    self.assertIn("2 hours ahead of you", self.app.info_vars["their_time"].get())
                with computer_in(INDIA):
                    self.app._follow_timezone()
                    self.assertEqual(self.meeting_row(), ("2026-12-31 03:00", "2026-12-30 15:30"))
                    self.assertIn("UTC+5:30", self.app.status.cget("text"))
            finally:
                self.db.delete_meeting(mid)
                self.db.update_student(self.sid, time_zone="")
        self.app._follow_timezone()
        self.app._load_students()
        self.assertEqual(self.meeting_row()[1], "")       # no zone set: nothing shown

    def test_first_last_name_and_email_are_saved_and_shown_again(self):
        """Catches: the name boxes not showing, not saving, or not rebuilding the whole name
        the list and titles use; the Email box not showing the student's own contact or not
        saving back to it; a changed box and a changed contact disagreeing silently."""
        def shows(form):
            vals = form.values()
            self.assertEqual((vals["first_name"], vals["last_name"], vals["email"]),
                             ("Made-up", "Ana", "ana@example.com"))
            self.type_in(form, first_name="Made-up Anna", last_name="Example",
                         email="new@example.com")
            form._ok()
        self.run_forms(self.app._edit_student, shows)
        try:
            row = self.db.get_student(self.sid)
            self.assertEqual((row["name"], row["first_name"], row["last_name"]),
                             ("Made-up Anna Example", "Made-up Anna", "Example"))
            self.assertEqual([c["email"] for c in self.db.list_contacts(self.sid)],
                             ["pat@example.com", "new@example.com"])    # same contact, no duplicate
            self.assertEqual(self.app.header.cget("text"), "Made-up Anna Example (Annie)")

            def bad_email(form):
                self.type_in(form, email="not an email")
                form._ok()
                self.assertTrue(form.winfo_exists())      # refused: the form stays open
            with mock.patch("student_organizer.widgets.messagebox.showerror"):
                self.run_forms(self.app._edit_student, bad_email)

            def both_changed(form):
                self.type_in(form, email="box@example.com")
                form._widgets["contacts"][1]["items"][0]["email"] = "list@example.com"
                form._ok()
                self.assertTrue(form.winfo_exists())
            with mock.patch("student_organizer.widgets.messagebox.showerror") as err:
                self.run_forms(self.app._edit_student, both_changed)
            self.assertIn("different", err.call_args[0][1])
            self.assertEqual([c["email"] for c in self.db.list_contacts(self.sid)],
                             ["pat@example.com", "new@example.com"])
        finally:
            self.db.update_student(self.sid, first_name="Made-up", last_name="Ana")
            self.db.set_student_contacts(self.sid, [
                {"relationship": SELF, "email": "ana@example.com"},
                {"relationship": "Mother", "name": "Pat", "email": "pat@example.com",
                 "role": ROLE_PRIMARY}])
            self.app._load_students()

    def test_student_time_zone_is_saved_and_shown_again(self):
        """Catches: the time zone chosen on the student form being lost, or Edit showing
        (and then saving) something else."""
        def choose(form):
            self.assertEqual(form.values()["time_zone"], "")
            self.type_in(form, time_zone="US Pacific")
            form._ok()

        def resave(form):
            self.assertEqual(form.values()["time_zone"], "US Pacific")
            form._ok()
        try:
            for script in (choose, resave):
                self.run_forms(self.app._edit_student, script)
                self.assertEqual(self.db.get_student(self.sid)["time_zone"],
                                 "America/Los_Angeles")
        finally:
            self.db.update_student(self.sid, time_zone="")
            self.app._load_students()

    def test_zone_change_waits_for_an_open_form(self):
        """Catches: the zone switching under a half-filled form, which would save the typed
        time as a different moment."""
        with computer_in(NEW_YORK):
            self.app._follow_timezone()

            def travel(form):
                with mock.patch.object(appm, "refresh_timezone") as refresh:
                    self.app._follow_timezone()
                refresh.assert_not_called()
            self.run_forms(self.app._add_meeting, travel)
        self.app._follow_timezone()

    def test_clock_starts_with_the_app_and_keeps_going(self):
        """Catches: the zone being checked only once, or never."""
        with mock.patch.object(self.app, "after") as after, \
                mock.patch.object(appm.config, "get_data_dir", return_value=self.tmp), \
                mock.patch.object(self.app, "_open_db", return_value=True):
            REAL_STARTUP(self.app)
            after.assert_called_once_with(appm.CLOCK_MS, self.app._tick)
            after.reset_mock()
            with mock.patch.object(self.app, "_follow_timezone") as follow, \
                    mock.patch.object(self.app, "_watch_in_use") as watch:
                self.app._tick()
            follow.assert_called_once_with()
            watch.assert_called_once_with()
            after.assert_called_once_with(appm.CLOCK_MS, self.app._tick)

    def test_each_check_asks_the_computer_and_moves_the_students_clock(self):
        """Catches: Python's remembered zone never being refreshed, or the student's clock
        standing still while the user's zone stays the same."""
        self.app._follow_timezone()
        with mock.patch.object(appm, "refresh_timezone") as refresh, \
                mock.patch.object(appm.times, "describe_zone_now", return_value="a minute later"):
            self.app._follow_timezone()
        refresh.assert_called_once_with()
        self.assertEqual(self.app.info_vars["their_time"].get(), "a minute later")
        self.app._follow_timezone()

    # -- updates ---------------------------------------------------------------
    def test_data_from_a_newer_version_keeps_the_app_open_to_update(self):
        """Catches: the computer that hasn't been updated yet closing itself (no way to reach
        the update button), or asking for another data folder."""
        self.assertIsNotNone(self.app.update_button)
        refuse = mock.patch.object(appm, "Database", side_effect=appm.NewerData("Update first"))
        with refuse, mock.patch.object(appm, "messagebox") as box, \
                mock.patch.object(appm.config, "get_data_dir", return_value=self.tmp), \
                mock.patch.object(self.app, "after"), \
                mock.patch.object(self.app, "destroy") as destroy, \
                mock.patch.object(self.app, "_choose_folder") as choose:
            REAL_STARTUP(self.app)
        self.assertEqual(box.showwarning.call_args.args[1], "Update first")
        choose.assert_not_called()
        destroy.assert_not_called()
        self.app._kept_out = False

    def test_restart_closes_the_data_first(self):
        """Catches: the new copy opening the data while the old one still has it, or the
        old window staying open."""
        steps = mock.Mock()
        with mock.patch.object(self.app, "db", steps.db), \
                mock.patch.object(appm.in_use, "release", steps.release), \
                mock.patch.object(appm.updates, "start_again", steps.start_again), \
                mock.patch.object(self.app, "destroy", steps.destroy):
            self.app._restart()
        self.assertEqual([c[0] for c in steps.mock_calls],
                         ["release", "db.close", "start_again", "destroy"])

    def test_update_button_keeps_its_place_in_a_small_window(self):
        """Catches: the bottom bar (or the button in it) being packed after something big,
        which pushes it out of sight when the window is small."""
        bar = self.app.update_button.master
        self.assertIs(self.app.pack_slaves()[0], bar)
        self.assertIs(bar.pack_slaves()[0], self.app.update_button)

    # -- in use on another computer, and Settings --------------------------------
    def back_home(self):
        """Reopen the shared made-up data and select its student again, for the tests after."""
        self.app.db = None   # the open copy may already be closed
        self.assertTrue(self.app._open_db(self.tmp / "data"))
        self.db = type(self).db = self.app.db
        self.app.student_id = self.sid
        self.app._load_students()

    def elsewhere(self, folder, computer="Other-PC"):
        """Make it look as if another computer opened ``folder``."""
        with mock.patch.object(appm.in_use, "this_computer", return_value=computer):
            appm.in_use.claim(folder)

    def test_our_note_comes_and_goes_with_the_data(self):
        """Catches: no note left while the data is open, or a note left behind on closing
        (which would warn the other computer for nothing)."""
        folder = self.tmp / "data"
        self.assertEqual(appm.in_use.read(folder)["computer"], appm.in_use.this_computer())
        token = self.app._lock
        other = self.tmp / "other"
        try:
            self.assertTrue(self.app._open_db(other))
            self.assertIsNone(appm.in_use.read(folder))       # let go of the old folder
            self.assertIsNotNone(appm.in_use.read(other))
        finally:
            self.back_home()
        self.assertNotEqual(self.app._lock, token)

    def test_data_open_elsewhere_warns_first(self):
        """Catches: opening data that another computer has open without a word, or 'No'
        opening it anyway (or closing the app instead of leaving it open to choose)."""
        other = self.tmp / "shared"
        other.mkdir()
        self.elsewhere(other)
        with mock.patch.object(appm, "messagebox") as box:
            box.askyesno.return_value = False
            self.assertFalse(self.app._open_db(other))
            self.assertIn("Other-PC since", box.askyesno.call_args.args[1])
            self.assertEqual(self.app.db.data_dir, self.tmp / "data")
            self.assertTrue(self.app._kept_out)
            with mock.patch.object(appm.config, "get_data_dir", return_value=other), \
                    mock.patch.object(self.app, "after"), \
                    mock.patch.object(self.app, "destroy") as destroy, \
                    mock.patch.object(self.app, "_choose_folder") as choose:
                REAL_STARTUP(self.app)
            destroy.assert_not_called()
            choose.assert_not_called()
            box.askyesno.return_value = True
            try:
                self.assertTrue(self.app._open_db(other))
                self.assertEqual(appm.in_use.read(other)["computer"], appm.in_use.this_computer())
            finally:
                self.back_home()

    def test_being_opened_elsewhere_meanwhile_is_reported_once(self):
        """Catches: no warning when the other computer opens the data while it's open here,
        a warning every minute, or our closing removing the other computer's note."""
        folder = self.tmp / "data"
        with mock.patch.object(appm, "messagebox") as box:
            self.app._watch_in_use()
            box.showwarning.assert_not_called()
            self.elsewhere(folder)
            self.app._watch_in_use()
            self.app._watch_in_use()
        self.assertEqual(box.showwarning.call_count, 1)
        self.assertIn("Other-PC", box.showwarning.call_args.args[1])
        self.app._let_go()
        self.assertEqual(appm.in_use.read(folder)["computer"], "Other-PC")
        (folder / appm.in_use.NOTE).unlink()
        self.back_home()

    def test_settings_shows_and_changes_the_data_folder(self):
        """Catches: Settings showing the wrong folder, or still showing the old one after
        Change."""
        other = self.tmp / "settings-other"
        seen = []

        def look(dialog):
            seen.append(dialog.path.cget("text"))
            with mock.patch.object(appm.filedialog, "askdirectory", return_value=str(other)), \
                    mock.patch.object(appm.config, "set_data_dir"):
                dialog.change()
            seen.append(dialog.path.cget("text"))
        try:
            self.run_forms(self.app._open_settings, look, kind=appm.SettingsDialog)
        finally:
            self.back_home()
        self.assertEqual(seen, [str(self.tmp / "data"), str(other)])

    def test_settings_can_be_found(self):
        """Catches: the Settings item missing from the File menu, or (on a Mac) from the app
        menu and Cmd+comma."""
        file_menu = self.app.nametowidget(self.app.cget("menu")).winfo_children()[0]
        labels = [file_menu.entrycget(i, "label") for i in range(file_menu.index("end") + 1)
                  if file_menu.type(i) == "command"]
        self.assertIn("Settings…", labels)
        if appm.IS_MAC:
            self.assertTrue(self.app.tk.call("info", "commands", "::tk::mac::ShowPreferences"))

    # -- tags -------------------------------------------------------------------
    def test_tags_from_the_form_are_saved_shown_and_filtered(self):
        """Catches: tags ticked on the student form not being saved, not shown on the
        Overview, or the tag box under the search bar not narrowing the list."""
        def tick(form):
            form._widgets["tags"][1]["vars"]["Before Software"].set(True)
            form._ok()
        def leave_alone(form):
            self.assertTrue(form._widgets["tags"][1]["vars"]["Before Software"].get())
            form._ok()
        self.run_forms(self.app._edit_student, tick)
        try:
            self.run_forms(self.app._edit_student, leave_alone)  # editing keeps the tag
            self.assertEqual(self.db.get_student_tags(self.sid), ["Before Software"])
            self.assertIn("Before Software", self.app.subheader.cget("text"))
            self.assertEqual(self.app.info_vars["tags"].get(), "Before Software")
            other = self.db.add_student(name="Made-up Untagged", active=1)
            self.app.tag_filter.set("Before Software")
            self.app._load_students()
            self.assertEqual(self.app.students.tree.get_children(), (str(self.sid),))
            self.assertIn("Before Software", self.app.tag_combo.cget("values"))
            self.db.delete_student(other)
        finally:
            self.db.set_student_tags(self.sid, [])
            self.app.tag_filter.set(appm.ALL_TAGS)
            self.app.student_id = self.sid
            self.app._load_students()

    def test_all_students_menu_opens_the_tag_list(self):
        """Catches: All students → Tag list… missing, or opening the subject list."""
        menubar = self.app.nametowidget(self.app.cget("menu"))
        student = next(m for m in menubar.winfo_children()
                       if any(m.type(i) == "command" and m.entrycget(i, "label") == "Tag list…"
                              for i in range(m.index("end") + 1)))
        labels = {student.entrycget(i, "label"): i for i in range(student.index("end") + 1)
                  if student.type(i) == "command"}
        with mock.patch.object(self.app, "_edit_list") as edit:
            student.invoke(labels["Tag list…"])
            student.invoke(labels["Subject list…"])
        self.assertEqual([c.args for c in edit.call_args_list], [("tag",), ("subject",)])

    def test_tag_list_editor_works_on_tags_not_subjects(self):
        """Catches: All students → Tag list… opening (or changing) the subject list."""
        def add(dialog):
            self.assertEqual(dialog.title(), "Tag list")
            self.assertEqual(dialog.listbox.get(0, "end"), ("Before Software",))
            with mock.patch("student_organizer.name_lists.simpledialog.askstring",
                            return_value="Made-up Tag"):
                dialog._add()
        before = self.db.subject_names()
        self.run_forms(lambda: self.app._edit_list("tag"), add, kind=appm.NameListDialog)
        try:
            self.assertIn("Made-up Tag", self.db.names("tag"))
            self.assertEqual(self.db.subject_names(), before)
        finally:
            for r in self.db.list_names("tag"):
                if r["name"] == "Made-up Tag":
                    self.db.delete_name("tag", r["id"])

    # -- default meeting time ----------------------------------------------------
    def test_new_meeting_starts_at_the_chosen_time_today(self):
        """Catches: a new meeting starting at the current minute instead of the time
        chosen in Settings."""
        seen = []

        def look(form):
            seen.append(appm.normalize_datetime(form._widgets["meeting_at"][1].get()))
        with mock.patch.object(appm.config, "get_meeting_time", return_value="18:15"):
            self.run_forms(self.app._add_meeting, look)
        self.assertEqual(seen, [f"{datetime.now():%Y-%m-%d} 18:15"])

    def test_settings_saves_the_meeting_time_on_closing(self):
        """Catches: Settings showing the wrong start time, saving one it can't read (or
        closing and losing it), or not saving a changed one (also when closed with the
        window's own close button)."""
        saved = []

        def change(dialog):
            self.assertEqual((dialog.time_var.get(), dialog.half_var.get()), ("5:00", "PM"))
            dialog.time_var.set("not a time")
            with mock.patch("student_organizer.settings_dialog.messagebox") as box:
                dialog.close()
            box.showerror.assert_called_once()
            self.assertTrue(dialog.winfo_exists())
            dialog.time_var.set("6:30")
            dialog.tk.eval(dialog.protocol("WM_DELETE_WINDOW"))  # the window's close button
            self.assertFalse(dialog.winfo_exists())

        def unchanged(dialog):
            dialog.close()
        with mock.patch.object(appm.config, "get_meeting_time", return_value="17:00"), \
                mock.patch.object(appm.config, "set_meeting_time", saved.append):
            self.run_forms(self.app._open_settings, change, kind=appm.SettingsDialog)
            self.run_forms(self.app._open_settings, unchanged, kind=appm.SettingsDialog)
        self.assertEqual(saved, ["18:30"])

