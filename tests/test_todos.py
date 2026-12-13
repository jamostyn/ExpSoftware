"""The missing-contact flag and the to-do list (made-up data only)."""

import unittest
from datetime import date, datetime

from student_organizer import todos
from student_organizer.contact_roles import ROLE_COUNSELOR, ROLE_PRIMARY
from student_organizer.contacts import missing_contacts
from tests.helpers import TempFolderCase

NOW = datetime(2026, 12, 10, 12, 0)
PARENT = {"relationship": "Mother", "name": "Pat", "email": "pat@example.com", "phone": "",
          "role": ROLE_PRIMARY}
COUNSELOR = {"relationship": "School counselor", "name": "Sam", "email": "", "phone": "555-0100",
             "role": ROLE_COUNSELOR}


class MissingContacts(unittest.TestCase):
    def test_needs_a_reachable_primary_parent_and_counselor(self):
        """Catches: a student flagged although both are there; a contact with no email or
        phone counting; a second parent or a contact typed under Other contacts counting as the
        primary parent; or the relationship wording (it is free text) mattering."""
        self.assertEqual(missing_contacts([PARENT, COUNSELOR]), [])
        self.assertEqual(missing_contacts([]), ["a parent contact", "a counselor contact"])
        self.assertEqual(missing_contacts([PARENT]), ["a counselor contact"])
        self.assertEqual(missing_contacts([COUNSELOR]), ["a parent contact"])
        unreachable = dict(PARENT, email="", phone=" ")
        self.assertEqual(missing_contacts([unreachable, COUNSELOR]), ["a parent contact"])
        other = [dict(PARENT, relationship="STEPFATHER"), dict(COUNSELOR, relationship="Tutor")]
        self.assertEqual(missing_contacts(other), [])
        self.assertEqual(missing_contacts([dict(PARENT, role=""), COUNSELOR]),
                         ["a parent contact"])

    def test_each_mark_clears_only_its_own_check(self):
        """Catches: a mark also hiding the other missing contact, being ignored, or the two
        marks together not clearing everything (both are one rule, not two copies)."""
        no_parent, no_counselor = {ROLE_PRIMARY}, {ROLE_COUNSELOR}
        both = no_parent | no_counselor
        PARENT_ASK, COUNSELOR_ASK = "a parent contact", "a counselor contact"
        for contacts_, absent, want in (
                ([], (), [PARENT_ASK, COUNSELOR_ASK]),
                ([], no_counselor, [PARENT_ASK]),
                ([], no_parent, [COUNSELOR_ASK]),
                ([], both, []),
                ([PARENT], no_counselor, []),
                ([PARENT], no_parent, [COUNSELOR_ASK]),
                ([COUNSELOR], no_parent, []),
                ([COUNSELOR], no_counselor, [PARENT_ASK]),
                ([PARENT, COUNSELOR], both, [])):
            with self.subTest(have=[c["role"] for c in contacts_], absent=sorted(absent)):
                self.assertEqual(missing_contacts(contacts_, absent), want)


class Automatic(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Made-up Ana")
        self.db.set_student_contacts(self.sid, [PARENT, COUNSELOR])

    def texts(self, now=NOW):
        return [(t.student, t.text, t.go) for t in todos.automatic(self.db, now)]

    def test_update_due_two_weeks_after_the_last_message(self):
        """Catches: no to-do for a student met but never messaged; one appearing before two weeks
        have passed (or not once they have); the wrong number of sessions; or it not opening the
        messages tab."""
        self.met("2026-11-26 16:00")
        self.assertEqual(self.texts(), [("Made-up Ana", "Send an update (1 session, nothing sent yet)",
                                         todos.GO_MESSAGES)])
        self.met("2026-12-01 16:00")
        self.met("2026-12-08 16:00")
        self.db.add_message(self.sid, sent_at="2026-11-27 12:00", body="x")    # 13 days ago
        self.assertEqual(self.texts(), [])
        self.assertEqual(self.texts(datetime(2026, 12, 11, 12, 0)),          # 14 days later
                         [("Made-up Ana", "Send an update (2 sessions, last sent Nov 27)",
                           todos.GO_MESSAGES)])

    def met(self, when, sid=None):
        return self.db.add_meeting(sid or self.sid, meeting_at=when, ai_summary="done")

    def test_no_update_to_do_without_a_recent_session_that_needs_one(self):
        """Catches: a to-do for a student never met, only booked ahead, or last met over 30 days
        ago (an update on that is no use any more)."""
        self.assertEqual(self.texts(), [])                                   # never met
        self.met("2026-12-11 16:00")
        self.met("")
        self.assertEqual(self.texts(), [])                                   # only upcoming, no date
        self.met("2026-11-10 11:59")
        self.assertEqual(self.texts(), [])                                   # 30 days and a minute
        self.met("2026-11-10 12:00")
        self.assertEqual([t[1] for t in self.texts()], ["Send an update (1 session, nothing sent yet)"])

    def test_sessions_already_covered_do_not_ask_for_an_update(self):
        """Catches: asking again about a session in a saved update or held before the latest
        message or update, an update that wasn't logged as a message not counting, or another
        student's update covering this one's sessions."""
        early, late = self.met("2026-11-12 16:00"), self.met("2026-11-25 16:00")
        self.db.add_message(self.sid, sent_at="2026-11-20 12:00", body="x")
        ask = lambda: [t[1] for t in self.texts()]
        self.assertEqual(ask(), ["Send an update (1 session, last sent Nov 20)"])   # not the early one
        update = self.db.add_update(self.sid, "x", "pat@example.com", [early, late], "")
        self.db.conn.execute("UPDATE updates SET created_at = '2026-11-21 12:00' WHERE id = ?", (update,))
        self.assertEqual(ask(), [])                                          # covered by its id
        self.db.conn.execute("UPDATE updates SET meeting_ids = ''")
        self.assertEqual(ask(), ["Send an update (1 session, last sent Nov 21)"])
        self.db.conn.execute("UPDATE updates SET created_at = '2026-11-26 09:00'")
        self.assertEqual(ask(), [])                                          # held before it
        other = self.db.add_student(name="Made-up Ben")
        self.db.conn.execute("UPDATE updates SET student_id = ?", (other,))
        self.assertEqual(ask()[0], "Send an update (1 session, last sent Nov 20)")

    def test_the_list_asks_the_database_no_more_for_more_sessions(self):
        """Catches: a query for every session, which makes the list slow with many of them."""
        def queries():
            seen = []
            self.db.conn.set_trace_callback(seen.append)
            todos.automatic(self.db, NOW)
            self.db.conn.set_trace_callback(None)
            return len(seen)
        self.met("2026-12-01 16:00")
        one = queries()
        for day in range(1, 10):
            self.met(f"2026-12-0{day} 10:00")
        self.assertEqual(queries(), one)

    def test_missing_contacts_and_overdue_summaries_are_to_dos(self):
        """Catches: the contact flag and the 'Needs AI summary' flag not reaching the list,
        or a to-do that opens the wrong place or the wrong session."""
        self.db.add_message(self.sid, sent_at="2026-12-09 12:00", body="x")
        self.db.set_student_contacts(self.sid, [PARENT])
        mid = self.db.add_meeting(self.sid, meeting_at="2026-12-08 16:00", duration_min=60)
        self.db.add_meeting(self.sid, meeting_at="2026-12-07 16:00", ai_summary="done")
        got = todos.automatic(self.db, NOW)
        self.assertEqual([(t.text, t.go, t.item_id) for t in got],
                         [("Add a counselor contact", todos.GO_STUDENT, None),
                          ("Add the AI summary for the Dec 8 session", todos.GO_SESSION, mid)])
        self.db.update_student(self.sid, no_counselor=1)      # ticked: the counselor to-do goes
        self.assertEqual([t.text for t in todos.automatic(self.db, NOW)],
                         ["Add the AI summary for the Dec 8 session"])

    def test_each_mark_clears_its_own_to_do_and_both_clear_all(self):
        """Catches: the 'No parent' mark not reaching the automatic to-do, or hiding the
        counselor's to-do too."""
        self.db.add_message(self.sid, sent_at="2026-12-09 12:00", body="x")
        self.db.set_student_contacts(self.sid, [])
        def asks():
            return [t.text for t in todos.automatic(self.db, NOW)]
        self.assertEqual(asks(), ["Add a parent contact and a counselor contact"])
        self.db.update_student(self.sid, no_parent=1)
        self.assertEqual(asks(), ["Add a counselor contact"])
        self.db.update_student(self.sid, no_counselor=1)
        self.assertEqual(asks(), [])
        self.db.update_student(self.sid, no_parent=0)
        self.assertEqual(asks(), ["Add a parent contact"])

    def test_inactive_students_get_no_automatic_to_dos(self):
        """Catches: to-dos nagging about students the tutor no longer works with."""
        self.db.update_student(self.sid, active=0)
        self.assertEqual(self.texts(), [])


class ByHand(TempFolderCase):
    def test_add_tick_off_edit_and_delete(self):
        """Catches: a ticked-off to-do still listed as to do (or lost entirely), an edit not
        saved, a to-do not linked to its student, or deleting a student leaving its to-dos."""
        db = self.open_db()
        sid = db.add_student(name="Made-up Ana")
        a = db.add_todo("  Print the practice sheet ", sid)
        b = db.add_todo("Buy whiteboard pens")
        listed = todos.by_hand(db)
        self.assertEqual([(t.text, t.student, t.go, t.kind) for t in listed],
                         [("Print the practice sheet", "Made-up Ana", todos.GO_OVERVIEW, todos.MINE),
                          ("Buy whiteboard pens", "", None, todos.MINE)])
        db.set_todo_done(b, True)
        self.assertEqual([t.item_id for t in todos.by_hand(db)], [a])
        self.assertEqual([(t.item_id, t.done) for t in todos.by_hand(db, include_done=True)],
                         [(a, False), (b, True)])
        db.update_todo(b, "Buy pens", None, "")
        db.set_todo_done(b, False)
        self.assertEqual([t.text for t in todos.by_hand(db)], ["Print the practice sheet", "Buy pens"])
        db.delete_todo(b)
        db.delete_student(sid)
        self.assertEqual(todos.by_hand(db, include_done=True), [])


TODAY = date(2026, 12, 13)


class Deadlines(unittest.TestCase):
    def test_typed_dates_are_read_cleared_or_refused(self):
        """Catches: a typed date stored in a form that sorts wrongly, an empty box becoming a
        date, and an impossible date (Feb 30, month 13, two-digit year, words) being accepted."""
        for typed, stored in (("2026-12-31", "2026-12-31"), (" 12/31/2026 ", "2026-12-31"),
                              ("1/5/2027", "2027-01-05"), ("", ""), ("   ", ""), (None, "")):
            self.assertEqual(todos.parse_due(typed), stored, typed)
        for bad in ("2026-02-30", "13/1/2026", "12/31/26", "tomorrow", "2026-12-31 10:00", "0"):
            with self.assertRaises(ValueError, msg=bad) as caught:
                todos.parse_due(bad)
            self.assertIn("calendar", str(caught.exception))      # says what to do instead

    def test_state_and_label_use_words_not_just_colour(self):
        """Catches: today counted as overdue (or as later), a ticked-off to-do still shown as
        overdue, the year missing for another year's date, or a bad stored value showing."""
        s = lambda due: todos.due_state(due, TODAY)
        self.assertEqual([s("2026-12-12"), s("2026-12-13"), s("2026-12-14"), s(""), s("junk"), s(None)],
                         [todos.OVERDUE, todos.TODAY, todos.LATER, "", "", ""])
        label = lambda due, done=False: todos.due_label(due, TODAY, done)
        self.assertEqual([label("2026-12-10"), label("2026-12-13"), label("2026-12-20"),
                          label("2027-01-02"), label(""), label("junk")],
                         ["Overdue · Dec 10", "Today", "Dec 20", "Jan 2, 2027", "", ""])
        self.assertEqual([label("2026-12-10", True), label("2026-12-13", True)], ["Dec 10", "Dec 13"])

    def test_the_date_follows_the_day_it_is_asked_on(self):
        """Catches: the state being remembered instead of worked out from the date given, so a
        to-do due on the 13th stays 'Today' (or 'later') after midnight."""
        due = "2026-12-13"
        self.assertEqual([todos.due_state(due, date(2026, 12, d)) for d in (12, 13, 14)],
                         [todos.LATER, todos.TODAY, todos.OVERDUE])
        self.assertEqual(todos.due_label(due, date(2026, 12, 14)), "Overdue · Dec 13")


class Listing(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.ana = self.db.add_student(name="Made-up Ana")
        self.ben = self.db.add_student(name="Made-up Ben")
        for sid in (self.ana, self.ben):          # nothing automatic but the update to-do
            self.db.add_message(sid, sent_at="2026-12-12 12:00", body="x")
            self.db.set_student_contacts(sid, [
                dict(PARENT), dict(COUNSELOR)])
        self.now = datetime(2026, 12, 13, 12, 0)

    def texts(self, **kw):
        return [t.text for t in todos.everything(self.db, now=self.now, **kw)]

    def test_soonest_deadline_first_then_undated_then_automatic_and_done_last(self):
        """Catches: an undated to-do ahead of a dated one, the order following when it was
        added, an overdue one not first, automatic to-dos mixed in with dated ones, or a
        ticked-off to-do (shown on request) above one still to do."""
        add = self.db.add_todo
        add("later", self.ana, "2026-12-20")
        add("none, mine", self.ben)
        add("overdue", None, "2026-12-01")
        add("today", self.ben, "2026-12-13")
        done = add("done and early", self.ana, "2026-11-01")
        self.db.set_todo_done(done, True)
        cy = self.db.add_student(name="Made-up Cy")               # gets the automatic ones
        self.db.add_meeting(cy, meeting_at="2026-12-10 16:00")
        got = todos.everything(self.db, True, self.now)
        self.assertEqual([t.text for t in got][:4], ["overdue", "today", "later", "none, mine"])
        self.assertTrue(all(t.kind == todos.AUTOMATIC and t.due == "" for t in got[4:-1]))
        self.assertGreater(len(got), 6)
        self.assertEqual(got[-1].text, "done and early")
        self.assertNotIn("done and early", self.texts())           # hidden unless asked for

    def test_automatic_to_dos_never_get_a_deadline(self):
        """Catches: an invented deadline on a to-do worked out from the data."""
        self.db.add_student(name="Made-up Cy")
        auto = [t for t in todos.everything(self.db, now=self.now) if t.kind == todos.AUTOMATIC]
        self.assertTrue(auto)
        self.assertEqual({t.due for t in auto}, {""})

    def test_one_students_list_holds_only_their_own_to_dos(self):
        """Catches: another student's or a nobody's to-do in a student's list, their automatic
        to-dos missing from it, or the filter changing the order."""
        self.db.add_todo("Ana later", self.ana, "2026-12-20")
        self.db.add_todo("Ana soon", self.ana, "2026-12-14")
        self.db.add_todo("Ben's", self.ben, "2026-12-01")
        self.db.add_todo("Nobody's", None, "2026-12-02")
        self.db.set_student_contacts(self.ana, [])
        self.assertEqual(self.texts(student_id=self.ana),
                         ["Ana soon", "Ana later", "Add a parent contact and a counselor contact"])
        self.assertEqual(self.texts(student_id=self.ben), ["Ben's"])
        self.assertEqual(self.texts()[:4], ["Ben's", "Nobody's", "Ana soon", "Ana later"])

    def test_all_to_dos_leaves_out_inactive_students_until_they_are_active_again(self):
        """Catches: an inactive student's to-do (done or not) listed or counted in All to-dos, a
        nobody's to-do going with it, their own tab losing it, the stored to-do being changed, or
        an inactive student offered when a to-do is added (it would vanish at once)."""
        add = self.db.add_todo
        add("Ana's", self.ana, "2026-12-01")
        self.db.set_todo_done(add("Ana's done", self.ana), True)
        add("Ben's", self.ben)
        add("Nobody's")
        stored = [tuple(t) for t in self.db.list_todos(include_done=True)]
        before = self.texts(include_done=True)
        self.db.update_student(self.ana, active=0)
        self.assertEqual(self.texts(include_done=True), ["Ben's", "Nobody's"])
        self.assertEqual(todos.tab_title("All to-dos", todos.everything(self.db, now=self.now), TODAY),
                         "All to-dos (2)")
        self.assertEqual(self.texts(include_done=True, student_id=self.ana), ["Ana's", "Ana's done"])
        self.assertEqual(todos.student_choices(self.db), [(self.ben, "Made-up Ben")])
        self.assertEqual([tuple(t) for t in self.db.list_todos(include_done=True)], stored)
        self.db.update_student(self.ana, active=1)
        self.assertEqual(self.texts(include_done=True), before)

    def test_counts_and_title_say_how_many_and_how_many_are_late(self):
        """Catches: a done or undated to-do counted as overdue, today counted as overdue, the
        title losing the count, or showing '0 overdue'."""
        add = self.db.add_todo
        add("a", self.ana, "2026-12-12")
        add("b", self.ana, "2026-12-13")
        add("c", self.ana, "2026-12-01")
        add("d", self.ana)
        gone = add("e", self.ana, "2026-11-01")
        self.db.set_todo_done(gone, True)
        items = todos.everything(self.db, True, self.now, student_id=self.ana)
        self.assertEqual(todos.counts(items, TODAY), (4, 2))
        self.assertEqual(todos.tab_title("To-do", items, TODAY), "To-do (4, 2 overdue)")
        self.assertEqual(todos.tab_title("To-do", items, date(2026, 12, 1)), "To-do (4)")
        self.assertEqual(todos.tab_title("To-do", [], TODAY), "To-do")
        self.assertEqual(todos.counts(items, date(2026, 12, 14)), (4, 3))   # after midnight

    def test_a_deadline_is_saved_changed_and_cleared(self):
        """Catches: a deadline lost on edit, an edit that doesn't clear it, an unreadable stored
        value showing as a date, and an old to-do (no deadline) gaining one."""
        tid = self.db.add_todo("x", self.ana, "2026-12-20")
        self.assertEqual(todos.by_hand(self.db)[0].due, "2026-12-20")
        self.db.update_todo(tid, "x", self.ana, "2026-12-21")
        self.assertEqual(todos.by_hand(self.db)[0].due, "2026-12-21")
        self.db.update_todo(tid, "x", self.ana, "")
        self.assertEqual(todos.by_hand(self.db)[0].due, "")
        for bad in ("12/31/2026", "2026-02-30", "soon"):          # only parse_due reads typed forms
            with self.assertRaises(ValueError, msg=bad):
                self.db.update_todo(tid, "x", self.ana, bad)
            with self.assertRaises(ValueError, msg=bad):
                self.db.add_todo("y", self.ana, bad)
        self.assertEqual(len(self.db.list_todos()), 1)
        self.db.conn.execute("UPDATE todos SET due = 'garbage' WHERE id = ?", (tid,))
        self.assertEqual(todos.by_hand(self.db)[0].due, "")
        self.db.conn.execute("UPDATE todos SET due = NULL WHERE id = ?", (tid,))
        self.assertEqual(todos.by_hand(self.db)[0].due, "")


class SameNames(unittest.TestCase):
    def test_students_who_share_a_name_get_labels_that_differ(self):
        """Catches: two students called the same mapping to one id (the second one's), so a
        to-do about the first is saved against the second."""
        got = todos.student_labels([(1, "Sam Lee"), (2, "Ana"), (3, "Sam Lee"), (4, "Sam Lee")])
        self.assertEqual(got, [("Sam Lee (1)", 1), ("Ana", 2), ("Sam Lee (2)", 3),
                               ("Sam Lee (3)", 4)])
        self.assertEqual(len({label for label, _ in got}), 4)
        self.assertEqual(dict(todos.student_labels([(7, "Pat")])), {"Pat": 7})


if __name__ == "__main__":
    unittest.main()
