"""The main window, built but never shown.

Rules: the window is hidden straight after it is created, the
start-up prompt is switched off, and nothing calls update()/mainloop(). Forms are opened
from the hidden window with wait_window() replaced by a script that fills them in,
so they stay hidden and never wait for a person. If this computer has no usable Tk, these tests are skipped.
"""

import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from student_organizer import app as appm
from student_organizer import todos
from student_organizer.contact_roles import ROLE_COUNSELOR, ROLE_PRIMARY
from student_organizer.contacts import SELF
from student_organizer.practice import CompletionDialog
from student_organizer.shared_parts import rich_text
from student_organizer.widgets import FormDialog, form_keys
from tests.app_case import AppCase
from tests.helpers import INDIA, LOS_ANGELES, NEW_YORK, computer_in
from tests.window_checks import descendants

REAL_STARTUP = appm.App._startup        # AppCase replaces it
TIMERS, DONT_WAIT = 8, 2                # Tcl's TCL_TIMER_EVENTS and TCL_DONT_WAIT


class StartingTheApp(unittest.TestCase):
    def test_the_window_is_shown_once_it_is_built(self):
        """Catches: the app starting with no window at all. App() stays hidden (so tests can
        build it unseen), and only main() shows it."""
        with mock.patch.object(appm, "App") as app, mock.patch.object(appm, "enable_dpi_awareness"):
            appm.main([])
        self.assertEqual([c[0] for c in app.mock_calls], ["", "().deiconify", "().mainloop"])


class HiddenApp(AppCase):
    @classmethod
    def setUpClass(cls):
        # Whatever the app does, its window can't come up on the owner's screen here.
        shown = mock.patch.object(appm.App, "deiconify")
        cls.shown = shown.start()
        cls.addClassCleanup(shown.stop)
        super().setUpClass()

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
        """Catches: a change that makes the tests pop a window onto the owner's screen, such as
        App() showing itself on a timer: on some Macs opening a form sets timers off."""
        for _ in range(50):
            self.app.tk.dooneevent(TIMERS | DONT_WAIT)
        self.shown.assert_not_called()
        self.assertEqual(self.app.winfo_viewable(), 0)

    def test_tabs_group_like_with_like(self):
        """Catches: the To-do list (all students) going back into the row of tabs that
        belong to one student, or those tabs changing with the selection. The row for the
        chosen student is Overview / Sessions / Notes / Parent messages / Practice / To-do; the row above it
        is Students / All to-dos, and choosing another student leaves that row as it was."""
        app = self.app
        names = lambda nb: [nb.tab(i, "text").split(" (")[0] for i in range(nb.index("end"))]
        mine = ["Overview", "Sessions", "Notes", "Parent messages", "Practice", "To-do"]
        self.assertEqual(names(app.tabs), mine)
        self.assertEqual(names(app.main_tabs), ["Students", "All to-dos"])
        before = [app.main_tabs.tab(i, "text") for i in range(app.main_tabs.index("end"))]
        other = self.db.add_student(name="Made-up Cy")
        try:
            app._show_student(other)
            self.assertEqual([app.main_tabs.tab(i, "text") for i in
                              range(app.main_tabs.index("end"))][0], before[0])
            self.assertEqual(names(app.tabs), mine)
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
                         ["New student…", "Add to-do (any student)…", "Subject list…", "Tag list…",
                          "Problem library…", "Email templates…"])
        self.assertEqual(labels(menus["Selected student"]),
                         ["Edit student…", "Log session…", "Log parent message…",
                          "Take session notes…", "Write update…", "Add to-do…", "Log assignment completion…",
                          "Delete student…"])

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
        self.assertEqual(info["contacts"], "Pat (Mother)  ·  pat@example.com\n"    # primary parent first
                                           f"Annie ({SELF})  ·  ana@example.com")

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
            try:
                pending.pop(0)(form)
            finally:        # a form left open keeps the grab, and later tests fail for no reason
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
        before = {r["id"] for r in self.db.list_students(include_inactive=True)}
        try:
            self.run_forms(self.app._add_student, new_student, add_mother, add_self, cancel)
            sid = self.app.student_id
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
            for r in self.db.list_students(include_inactive=True):
                if r["id"] not in before:
                    self.db.delete_student(r["id"])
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
        folder, the update not remembered, or it not logged under Parent messages; the update's
        formatting lost on the way into the email, its record and the log, or Copy email
        putting only plain text on the clipboard."""
        from student_organizer import email_update
        self.db.set_templates([{"name": "Long", "text": "Unused [My update]"},
                               {"name": "Short", "text": "Hi [Recipients],\n\nNews about [Preferred name] "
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
            win.update_box.set_runs([("Made-up ", ()), ("progress", ("font:::b",)), (" words.", ())])
            win.write()
            self.assertEqual((win.to_var.get(), win.cc_var.get()), ("pat@example.com", ""))
            email = win.email_box.get()
            self.assertEqual(email, "Hi Pat,\n\nNews about Annie (Nov 15 (Subject A)).\n\n"
                                    "Made-up progress words.\n\nBye")
            self.assertEqual(win.pdf_path.parent, self.tmp / "data" / "updates" / "Made-up Ana")
            self.assertTrue(win.pdf_path.read_bytes().startswith(b"%PDF"))
            rows = self.db.list_updates(self.sid)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["pdf_file"], f"updates/Made-up Ana/{win.pdf_path.name}")
            logged = [m for m in self.db.list_messages(self.sid) if m["id"] not in messages_before]
            self.assertEqual([(m["recipient"], m["cc"], m["body"]) for m in logged],
                             [("Pat", "", email)])
            runs = win.email_box.get_runs()
            self.assertIn(("progress", ("font:::b",)), runs)
            self.assertEqual(rich_text.load(rows[0]["body_rich"], rows[0]["body"]), runs)
            self.assertEqual(rich_text.load(logged[0]["body_rich"], logged[0]["body"]), runs)
            with mock.patch.object(email_update, "write_clipboard") as put:
                win.copy_email()
            self.assertEqual(put.call_args.args[1], email)
            self.assertIn("progress", put.call_args.kwargs["html"])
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
            self.assertEqual(win.word_var.get(), "Everyone")
            win.word_var.set("All")
            win.save()
            self.assertEqual(self.db.get_several_word(), "All")
            self.assertEqual(self.db.get_templates(), [
                {"name": "First", "text": "one, edited", "text_rich": ""},
                {"name": "Second", "text": "Hi [Last name]", "text_rich": ""}])
        finally:
            if win.winfo_exists():
                win.destroy()
            self.db.set_templates([])
            self.db.set_several_word("")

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

    def test_the_marks_clear_the_flag_the_header_note_and_the_to_do_in_every_combination(self):
        """Catches: a mark ('No parent' or 'No counselor') clearing only some of the three signs
        (the warning in the student list, the 'Missing' note in the header, the automatic
        to-do), hiding the other contact's missing sign too, or both marks together still
        flagging something."""
        app = self.app
        old = [dict(c) for c in self.db.list_contacts(self.sid)]
        self.db.set_student_contacts(self.sid, [])          # neither contact is on file
        try:
            for no_parent in (0, 1):
                for no_counselor in (0, 1):
                    with self.subTest(no_parent=no_parent, no_counselor=no_counselor):
                        self.db.update_student(self.sid, no_parent=no_parent,
                                              no_counselor=no_counselor)
                        app._after_change()
                        missing = ([] if no_parent else ["a parent contact"]) + (
                            [] if no_counselor else ["a counselor contact"])
                        self.assertEqual(app.students.tree.set(str(self.sid), "flag"),
                                         "⚠" if missing else "")
                        note = app.subheader.cget("text")
                        if missing:
                            self.assertIn("Missing " + " and ".join(missing), note)
                        else:
                            self.assertNotIn("Missing", note)
                        asked = [t.text for t in todos.automatic(self.db)
                                 if t.student_id == self.sid and t.text.startswith("Add a")]
                        self.assertEqual(asked, [f"Add {' and '.join(missing)}"] if missing else [])
        finally:
            self.db.update_student(self.sid, no_parent=0, no_counselor=0)
            self.db.set_student_contacts(self.sid, old)
            app._after_change()

    def test_ticking_a_no_box_greys_the_boxes_and_keeps_what_was_typed(self):
        """Catches: ticking 'No parent' or 'No counselor' erasing the details typed (or the saved
        ones), saving the student losing them, or unticking not bringing the boxes back."""
        for section, mark, role, relationship in (
                ("primary_parent", "no_parent", ROLE_PRIMARY, "Mother"),
                ("counselor", "no_counselor", ROLE_COUNSELOR, "School counselor")):
            old = [dict(c) for c in self.db.list_contacts(self.sid)]

            def tick(form):
                box = form._widgets[section][1]
                box.set({"relationship": relationship, "name": "Ann", "email": "ann@example.com",
                         "phone": "555-0102"})
                box.none_var.set(True)
                box._sync()
                self.assertTrue(box.phone.number_entry.instate(["disabled"]))
                self.assertTrue(all(e.instate(["disabled"]) for e in box._entries))
                self.assertEqual(box.get()["name"], "Ann")          # still there while greyed
                self.assertTrue(box.get()[mark])
                form._ok()

            def untick(form):
                box = form._widgets[section][1]
                self.assertTrue(box.none_var.get())
                self.assertEqual(box.get()["name"], "Ann")
                box.none_var.set(False)
                box._sync()
                self.assertTrue(box.phone.number_entry.instate(["!disabled"]))
                self.assertTrue(all(e.instate(["!disabled"]) for e in box._entries))
                form._ok()
            with self.subTest(section):
                try:
                    self.run_forms(self.app._edit_student, tick)
                    kept = [(c["relationship"], c["name"], c["role"])
                            for c in self.db.list_contacts(self.sid)]
                    self.assertIn((relationship, "Ann", role), kept)
                    self.assertEqual(self.db.get_student(self.sid)[mark], 1)
                    self.run_forms(self.app._edit_student, untick)
                    self.assertEqual(self.db.get_student(self.sid)[mark], 0)
                finally:
                    self.db.update_student(self.sid, no_parent=0, no_counselor=0)
                    self.db.set_student_contacts(self.sid, old)
                    self.app._after_change()

    def test_with_no_parent_ticked_nobody_starts_in_to_but_the_parent_can_be_chosen(self):
        """Catches: details left in the greyed Primary parent boxes starting in To of Write
        update, the parent then being impossible to choose, or the log-message form offering
        the greyed parent as its default recipient."""
        from student_organizer import email_update
        old = [dict(c) for c in self.db.list_contacts(self.sid)]
        self.db.set_student_contacts(self.sid, [*old, {"relationship": "Father", "name": "Lee",
                                                       "email": "lee@example.com", "role": ""}])
        self.db.update_student(self.sid, no_parent=1)
        win = email_update.UpdateWindow(self.app, self.db, self.sid)
        try:
            self.assertEqual(win.recipients().to, [])
            for contact, var in win.contact_choices:
                if contact["role"] == ROLE_PRIMARY:
                    var.set("to")                                # chosen by hand
            self.assertEqual([c["name"] for c in win.recipients().to], ["Pat"])
            self.assertEqual(self.app._message_fields()[1][0], "Lee")
        finally:
            win.destroy()
            self.db.update_student(self.sid, no_parent=0)
            self.db.set_student_contacts(self.sid, old)
            self.app._after_change()

    def test_primary_parent_and_counselor_boxes_save_with_their_marks(self):
        """Catches: the Primary parent or Counselor box not saving, the marks lost when the
        student is saved again for another reason, a half phone number being saved, or an old
        phone note being cut when only the name changed or impossible to remove."""
        def fill(form):
            form._widgets["primary_parent"][1].set({"relationship": "Stepmother", "name": "Joy",
                                                    "email": "joy@example.com",
                                                    "phone": "call after 5"})
            box = form._widgets["counselor"][1]
            box.set({"name": "Ann", "email": "ann@example.com"})
            box.phone.number.set("5551234567")
            form._ok()
        try:
            self.run_forms(self.app._edit_student, fill)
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

            def remove_note(form):
                primary = form._widgets["primary_parent"][1].phone
                self.assertEqual(primary.remove_button.winfo_manager(), "grid")
                self.assertEqual(form._widgets["counselor"][1].phone.remove_button.winfo_manager(), "")
                primary.remove_button.invoke()
                form._ok()
            self.run_forms(self.app._edit_student, remove_note)
            again = {c["role"]: c for c in self.db.list_contacts(self.sid)}
            self.assertEqual(again[ROLE_PRIMARY]["phone"], "")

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
            win._result("pat@example.com", "", [("text", ())], Path("Made-up.pdf"))
            labels = [w for w in descendants(win.body) if w.winfo_class() == "TLabel"
                      and w.cget("text") == "Nobody is CC'd"]
            self.assertEqual(len(labels), 1)
            self.assertNotEqual(str(labels[0].cget("foreground")), email_update.PROBLEM)
            copies = [w for w in descendants(win.body) if w.winfo_class() == "TButton"
                      and w.cget("text") == "Copy"]
            self.assertEqual([c.instate(["disabled"]) for c in copies], [False, True])    # To, CC
        finally:
            win.destroy()

    def _todo_case(self):
        """Ana (selected) and Ben, with nothing hand-added; undone by the caller's cleanup."""
        app = self.app
        other = self.db.add_student(name="Made-up Ben")
        self.addCleanup(self._todo_cleanup, other)
        app._after_change()
        return app, other

    def _todo_cleanup(self, other):
        app = self.app
        for t in self.db.list_todos(include_done=True):
            self.db.delete_todo(t["id"])
        self.db.delete_student(other)
        for tab in (app.todo_tab, app.student_todos):
            tab.today = date.today
        app.student_id = self.sid
        app._load_students()
        app._after_change()
        app.main_tabs.select(app.students_page)
        app.tabs.select(app.overview_tab)

    def _row(self, tab, text):
        return next(i for i, t in tab.items.items() if t.text == text)

    def test_student_to_do_tab_and_all_to_dos_are_one_list_seen_twice(self):
        """Catches: a to-do added, edited, ticked or deleted in one list not showing in the other
        at once, the student's tab showing another student's or a nobody's to-do, the student's
        form asking who it is about (or saving it about someone else), and the tab titles not
        following."""
        app, other = self._todo_case()
        mine, everyone = app.student_todos, app.todo_tab
        self.assertEqual([c for c in mine.tree["columns"]], ["what", "due", "kind"])
        self.assertIn("student", everyone.tree["columns"])

        def fill(text, due=""):
            def go(form):
                self.assertNotIn("student", form._widgets)         # about this student, no question
                form._widgets["text"][1].set(text)
                form._widgets["due"][1].set(due)
                form._ok()
            return go
        self.run_forms(mine.add, fill("Print sheet", "12/31/2026"))
        self.db.add_todo("Ben's", other)
        self.db.add_todo("Nobody's")
        app._reload_todos()
        text = lambda tab: [t.text for t in tab.items.values() if t.kind == "Mine"]
        self.assertEqual(text(mine), ["Print sheet"])
        self.assertEqual(sorted(text(everyone)), ["Ben's", "Nobody's", "Print sheet"])
        saved = next(t for t in self.db.list_todos() if t["text"] == "Print sheet")
        self.assertEqual((saved["student_id"], saved["due"]), (self.sid, "2026-12-31"))
        self.assertEqual(app.tabs.tab(mine, "text"),
                         todos.tab_title("To-do", list(mine.items.values()), date.today()))
        self.assertEqual(app.main_tabs.tab(everyone, "text"),
                         todos.tab_title("All to-dos", list(everyone.items.values()), date.today()))

        # edit in All to-dos: the student's tab follows at once
        everyone.tree.selection_set(self._row(everyone, "Print sheet"))
        self.run_forms(everyone.edit, lambda f: (f._widgets["text"][1].set("Print the sheet"), f._ok()))
        self.assertEqual(text(mine), ["Print the sheet"])
        # tick it off on the student's tab: gone from both
        mine.tree.selection_set(self._row(mine, "Print the sheet"))
        mine.toggle_done()
        self.assertEqual(text(mine), [])
        self.assertNotIn("Print the sheet", text(everyone))
        # show done in All to-dos, delete there: gone from the student's tab when shown too
        everyone.show_done.set(True)
        mine.show_done.set(True)
        app._reload_todos()
        self.assertEqual(text(mine), ["Print the sheet"])
        everyone.tree.selection_set(self._row(everyone, "Print the sheet"))
        with mock.patch("student_organizer.todo_tab.confirm", return_value=True):
            everyone.delete()
        self.assertEqual(text(mine), [])
        everyone.show_done.set(False)
        mine.show_done.set(False)

    def test_student_tab_follows_the_selected_student(self):
        """Catches: the student's To-do tab keeping the previous student's list after another
        student is chosen, or showing everything when no student is selected."""
        app, other = self._todo_case()
        self.db.add_todo("Ana's", self.sid)
        self.db.add_todo("Ben's", other)
        app._show_student(other)
        self.assertEqual({t.student_id for t in app.student_todos.items.values()}, {other})
        app._show_student(self.sid)
        self.assertEqual({t.student_id for t in app.student_todos.items.values()}, {self.sid})
        self.assertIn("Ana's", [t.text for t in app.student_todos.items.values()])

    def test_making_a_student_inactive_updates_all_to_dos_at_once(self):
        """Catches: All to-dos (or its title) keeping an inactive student's to-do until something
        else redoes it, or editing a to-do on the inactive student's own tab losing the student."""
        app, other = self._todo_case()
        self.addCleanup(app.show_inactive.set, False)
        tid = self.db.add_todo("Ben's", other)
        app.show_inactive.set(True)
        app._show_student(other)
        app.todo_tab.reload()
        listed = lambda: "Ben's" in [t.text for t in app.todo_tab.items.values()]

        def set_active(on):
            def go(form):
                form._widgets["active"][1].set(on)
                form._ok()
            self.run_forms(app._edit_student, go)
        self.assertTrue(listed())
        set_active(False)
        self.assertFalse(listed())
        self.assertEqual(app.main_tabs.tab(app.todo_tab, "text"), todos.tab_title(
            "All to-dos", list(app.todo_tab.items.values()), date.today()))
        mine = app.student_todos
        mine.tree.selection_set(self._row(mine, "Ben's"))
        self.run_forms(mine.edit, lambda f: f._ok())
        self.assertEqual([t["student_id"] for t in self.db.list_todos() if t["id"] == tid], [other])
        set_active(True)
        self.assertTrue(listed())

    def test_to_do_menu_entries_open_the_right_list_and_form(self):
        """Catches: Selected student > Add to-do… saving about nobody or about the wrong
        student, or All students > Add to-do (any student)… not asking who it is about."""
        app, other = self._todo_case()

        def about_nobody(form):
            self.assertIn("student", form._widgets)
            form._widgets["text"][1].set("From the menu")
            form._widgets["student"][1].set("(none)")
            form._ok()
        self.run_forms(app._add_any_todo, about_nobody)
        self.assertEqual(app.main_tabs.select(), str(app.todo_tab))
        app.main_tabs.select(app.students_page)

        def just_text(form):
            self.assertNotIn("student", form._widgets)
            form._widgets["text"][1].set("For Ana")
            form._ok()
        self.run_forms(app._add_student_todo, just_text)
        self.assertEqual(app.tabs.select(), str(app.student_todos))
        got = {t["text"]: t["student_id"] for t in self.db.list_todos()}
        self.assertEqual(got, {"From the menu": None, "For Ana": self.sid})

    def test_deadlines_show_in_words_sort_and_turn_overdue_at_midnight(self):
        """Catches: overdue or due-today shown by colour only, the soonest deadline not first,
        the overdue count missing from the tab title, the list not following the computer's date
        after midnight, and a ticked-off to-do still counted overdue."""
        app, other = self._todo_case()
        tab = app.student_todos
        self.db.add_todo("later", self.sid, "2026-12-20")
        self.db.add_todo("soon", self.sid, "2026-12-14")
        self.db.add_todo("no date", self.sid)
        finished = self.db.add_todo("finished", self.sid, "2026-12-01")
        self.db.set_todo_done(finished, True)
        day = {"now": date(2026, 12, 13)}
        for t in (app.todo_tab, tab):
            t.today = lambda: day["now"]
        tab.reload()
        mine = lambda: [(t.text, tab.tree.set(i, "due")) for i, t in tab.items.items()
                        if t.kind == "Mine"]
        self.assertEqual(mine(), [("soon", "Dec 14"), ("later", "Dec 20"), ("no date", "")])
        self.assertEqual(tuple(tab.tree.item(self._row(tab, "soon"), "tags")), ())
        day["now"] = date(2026, 12, 14)              # midnight passes with the app open
        app._show_tab(tab)
        app._todos_maybe_shown()                     # the list is shown again
        self.assertEqual(mine()[0], ("soon", "Today"))
        day["now"] = date(2026, 12, 15)
        tab.reload()
        self.assertEqual(mine()[0], ("soon", "Overdue · Dec 14"))
        self.assertEqual(tuple(tab.tree.item(self._row(tab, "soon"), "tags")), ("overdue",))
        self.assertTrue(app.tabs.tab(tab, "text").endswith(", 1 overdue)"), app.tabs.tab(tab, "text"))
        tab.show_done.set(True)
        tab.reload()
        self.assertEqual(tuple(tab.tree.item(self._row(tab, "finished"), "tags")), ("done",))
        self.assertEqual(tab.tree.set(self._row(tab, "finished"), "due"), "Dec 1")
        tab.show_done.set(False)

    def test_a_date_that_is_not_a_date_is_refused_and_a_deadline_can_be_cleared(self):
        """Catches: an impossible date being saved (or silently dropped), the form closing on it
        with no message, and a deadline that can't be removed again."""
        app, other = self._todo_case()
        tab = app.student_todos
        with mock.patch("student_organizer.widgets.messagebox.showerror") as shown:
            def bad(form):
                form._widgets["text"][1].set("Dated wrongly")
                form._widgets["due"][1].set("2026-02-30")
                form._ok()
                self.assertTrue(form.winfo_exists())         # still open, for the person to fix
                form._widgets["due"][1].set("12/31/2026")
                form._ok()
            self.run_forms(tab.add, bad)
        self.assertEqual(shown.call_count, 1)
        self.assertIn("not a date", shown.call_args[0][1])
        self.assertEqual([t["due"] for t in self.db.list_todos()], ["2026-12-31"])
        tab.tree.selection_set(self._row(tab, "Dated wrongly"))
        self.run_forms(tab.edit, lambda f: (f._widgets["due"][1].set(""), f._ok()))
        self.assertEqual([t["due"] for t in self.db.list_todos()], [""])

    def test_two_students_with_one_name_are_told_apart_in_the_to_do_form(self):
        """Catches: a to-do about the first of two same-named students being saved against the
        second (the form once looked the student up by name)."""
        app, other = self._todo_case()
        twin = self.db.add_student(name="Made-up Ben")
        self.addCleanup(self.db.delete_student, twin)
        app._after_change()
        labels = todos.student_labels([(s["id"], appm._display_name(s))
                                       for s in self.db.list_students()])
        first = next(label for label, sid in labels if sid == other)
        second = next(label for label, sid in labels if sid == twin)
        self.assertNotEqual(first, second)
        for want, label in ((other, first), (twin, second)):
            def pick(form, label=label):
                form._widgets["text"][1].set(f"for {label}")
                form._widgets["student"][1].set(label)
                form._ok()
            self.run_forms(app.todo_tab.add, pick)
            saved = next(t for t in self.db.list_todos() if t["text"] == f"for {label}")
            self.assertEqual(saved["student_id"], want)

    def test_todo_tab_lists_and_opens_where_the_work_is(self):
        """Catches: automatic to-dos not reaching the tab (or its count); opening an
        update to-do not landing on that student's Parent messages tab; or a hand-added
        to-do not being saved."""
        app = self.app
        other = self.db.add_student(name="Made-up Ben")
        yesterday = datetime.now() - timedelta(days=1)
        self.db.add_meeting(other, meeting_at=f"{yesterday:%Y-%m-%d %H:%M}", ai_summary="done")
        try:
            app._after_change()
            tab = app.todo_tab
            rows = {(t.student, t.text) for t in tab.items.values()}
            self.assertIn(("Made-up Ben", "Send an update (1 session, nothing sent yet)"), rows)
            self.assertIn(("Made-up Ben", "Add a parent contact and a counselor contact"), rows)
            self.assertEqual(app.main_tabs.tab(app.todo_tab, "text"),
                             f"All to-dos ({len(tab.items)})")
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
        date and time that were already there; the notes' formatting not saved, or lost when the
        completion is edited."""
        pid = self.pids[4]

        def log(form):
            form.when._set_date(date(2026, 12, 24))
            self.refuse_bad_times(form, form.when, "practice")
            form.when.time_var.set("16:30")
            form.notes.set_runs([("Made-up ", ()), ("note", ("font:::b",))])
            form._ok()

        def saved():
            return [(a["attempted_at"], rich_text.load(a["notes_rich"], a["notes"]))
                    for a in self.db.list_attempts_for_problem(self.sid, pid)]
        noted = [("Made-up ", ()), ("note", ("font:::b",))]
        try:
            self.run_forms(lambda: self.app._record_completion(pid), log, kind=CompletionDialog)
            self.assertEqual(saved(), [("2026-12-24 16:30", noted)])
            self.app.checklist.selection_set(f"p{pid}")
            self.app._load_history()
            attempt = self.db.list_attempts_for_problem(self.sid, pid)[0]["id"]
            self.app.attempts.select(attempt)
            self.run_forms(self.app._edit_attempt, lambda form: form._ok(), kind=CompletionDialog)
            self.assertEqual(saved(), [("2026-12-24 16:30", noted)])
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
        try:
            self.run_forms(self.app._edit_student, shows)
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

    def test_older_data_is_converted_only_after_a_yes(self):
        """Catches: data converted without the person being told to close the app elsewhere first;
        "Cancel" converting anyway or asking for another folder; or a refused conversion being
        reported as a folder that can't be found."""
        from student_organizer import convert
        from tests import old_folders
        folder = old_folders.make(self.tmp / "older data", "13")
        before = (folder / "organizer.db").read_bytes()
        self.addCleanup(setattr, self.app, "_kept_out", False)
        with mock.patch.object(appm, "messagebox") as box:
            box.askokcancel.return_value = False
            self.assertFalse(self.app._open_db(folder))
            self.assertIn("close the app everywhere", box.askokcancel.call_args.args[1])
            self.assertTrue(self.app._kept_out)
            box.askokcancel.return_value = True
            self.app._kept_out = False
            with mock.patch.object(convert, "_swap", side_effect=OSError("made up")):
                self.assertFalse(self.app._open_db(folder))
            self.assertIn("exactly as it was", box.showwarning.call_args.args[1])
            self.assertTrue(self.app._kept_out)
        self.assertEqual((folder / "organizer.db").read_bytes(), before)
        self.assertEqual(self.app.db.data_dir, self.tmp / "data")

    def test_an_unfinished_save_is_asked_about_and_reported(self):
        """Catches: Cancel opening the data anyway, Yes and No swapped, or what was done (and where the
        copy is) never shown."""
        from student_organizer import unfinished
        self.addCleanup(setattr, self.app, "_kept_out", False)
        for answer, choice in ((None, None), (True, unfinished.REPAIR), (False, unfinished.LEAVE_OUT)):
            self.app._kept_out = False
            with self.subTest(answer=answer), mock.patch.object(appm, "messagebox") as box, mock.patch.object(
                    appm, "settle_unfinished", side_effect=[unfinished.Unsettled("asked"), "it is in X"]) as settle:
                box.askyesnocancel.return_value = answer
                self.assertEqual(self.app._settle_unfinished(self.tmp), answer is not None)
                self.assertEqual(self.app._kept_out, answer is None)
                if answer is None:
                    settle.assert_called_once()
                else:
                    self.assertEqual(settle.call_args.args, (self.tmp, choice))
                    self.assertEqual(box.showinfo.call_args.args[1], "it is in X")

    def test_data_open_elsewhere_warns_first(self):
        """Catches: opening data that another computer has open without a word, or 'No'
        opening it anyway (or closing the app instead of leaving it open to choose); or 'Yes' making
        a new empty database where only the other computer's note has arrived so far."""
        other, only_note = self.tmp / "shared", self.tmp / "only the note"
        appm.Database(other).close()
        only_note.mkdir()
        self.elsewhere(other)
        self.elsewhere(only_note)
        with mock.patch.object(appm, "messagebox") as box:
            box.askyesno.return_value = True
            self.assertFalse(self.app._open_db(only_note))
            self.assertIn("There is no student data", box.showwarning.call_args.args[1])
            self.assertEqual([p.name for p in only_note.iterdir()], [appm.in_use.NOTE])
            self.app._kept_out = False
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
        try:
            self.run_forms(self.app._edit_student, tick)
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

