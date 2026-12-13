"""The missing-contact flag and the to-do list (made-up data only)."""

import unittest
from datetime import datetime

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
        """Catches: no to-do for a student never messaged; one appearing before two weeks
        have passed (or not once they have); or it not opening the messages tab."""
        self.assertEqual(self.texts(), [("Made-up Ana", "Send an update (nothing sent yet)",
                                         todos.GO_MESSAGES)])
        self.db.add_message(self.sid, sent_at="2026-11-27 12:00", body="x")    # 13 days ago
        self.assertEqual(self.texts(), [])
        self.assertEqual(self.texts(datetime(2026, 12, 11, 12, 0)),          # 14 days later
                         [("Made-up Ana", "Send an update (last sent Nov 27)", todos.GO_MESSAGES)])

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
        db.update_todo(b, "Buy pens", None)
        db.set_todo_done(b, False)
        self.assertEqual([t.text for t in todos.by_hand(db)], ["Print the practice sheet", "Buy pens"])
        db.delete_todo(b)
        db.delete_student(sid)
        self.assertEqual(todos.by_hand(db, include_done=True), [])


if __name__ == "__main__":
    unittest.main()
