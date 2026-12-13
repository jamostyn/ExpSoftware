"""Primary parent / counselor marks: the version 14 upgrade, saving them, the 'No counselor' mark
(student_organizer/contact_roles.py, contacts.py, db.py). All data is made up."""

import sqlite3
import unittest
from unittest import mock

from student_organizer import contact_roles, contacts, student_form, todos
from student_organizer import db as dbm
from student_organizer.contact_roles import (ROLE_COUNSELOR, ROLE_PRIMARY, absent_roles,
                                           choose_roles)
from tests.helpers import TempFolderCase
from tests.test_upgrades import EARLIEST_TABLES, V13_TABLES


def row(relationship, name="", email="", phone=""):
    return {"relationship": relationship, "name": name, "email": email, "phone": phone}


# One made-up student per case; the contacts are in the order they were added.
CASES = {
    "no parent": [row("Counselor", "Sam", "sam@example.com")],
    "two parents": [row("Mother", "Pat", "pat@example.com"), row("Father", "Lee", "lee@example.com")],
    "parent without email": [row("Parent", "Kim"), row("Stepmother", "Joy", phone="555-0100")],
    "only an unreachable parent": [row("Parent", "Kim")],
    "two counselors": [row("School counselor", "Ann"), row("Counsellor", "Bo", "bo@example.com"),
                       row("Counselor", "Cy", "cy@example.com")],
    "odd words": [row("STEPFATHER", "Al", "al@example.com"), row("Guardian (aunt)", "Di", "di@example.com"),
                  row("Student themself", "", "me@example.com"), row("Friend", "Ed", "ed@example.com")],
    "nobody": [],
}
# The role each contact should get (same order as CASES).
ROLES = {
    "no parent": ["counselor"],
    "two parents": ["primary_parent", ""],
    "parent without email": ["", "primary_parent"],
    "only an unreachable parent": ["primary_parent"],
    "two counselors": ["", "counselor", ""],
    "odd words": ["primary_parent", "", "", ""],
    "nobody": [],
}


def rows_of(db, sid):
    return [(c["relationship"], c["name"], c["email"], c["phone"], c["role"])
            for c in db.list_contacts(sid)]


class ChooseRoles(unittest.TestCase):
    def test_who_gets_which_role(self):
        """Catches: the wrong contact picked as primary parent or counselor (an unreachable one
        before a reachable one, the second of two), a contact with a typed-differently
        relationship ('Stepmother', 'Counsellor') missed, or one contact made both."""
        for name, contacts_ in CASES.items():
            with self.subTest(name):
                self.assertEqual(choose_roles(contacts_), ROLES[name])


class Upgrade(TempFolderCase):
    def make(self, tables=V13_TABLES, version=13):
        folder = self.tmp / "old"
        folder.mkdir()
        conn = sqlite3.connect(folder / "organizer.db")
        conn.executescript(tables)
        for n, (name, contacts_) in enumerate(CASES.items(), start=1):
            conn.execute("INSERT INTO students (id, name, created_at) VALUES (?, ?, 'x')", (n, name))
            conn.executemany("INSERT INTO contacts (student_id, relationship, name, email, phone) "
                             "VALUES (?, ?, ?, ?, ?)",
                             [(n, *(c[k] for k in ("relationship", "name", "email", "phone")))
                              for c in contacts_])
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
        conn.close()
        return folder

    def upgraded(self, db):
        return {name: rows_of(db, n) for n, name in enumerate(CASES, start=1)}

    def test_every_contact_is_kept_word_for_word_and_marked_as_planned(self):
        """Catches: a contact lost or reworded by the upgrade; the planned roles (no parent,
        two parents, parent without email, two counselors, odd words) not applied."""
        db = self.open_db(self.make())
        got = self.upgraded(db)
        for name, contacts_ in CASES.items():
            with self.subTest(name):
                self.assertEqual(sorted(r[:4] for r in got[name]),
                                 sorted(tuple(c.values()) for c in contacts_))
                self.assertEqual(sorted(r[4] for r in got[name]), sorted(ROLES[name]))
        self.assertEqual({(r["no_counselor"], r["no_parent"])
                          for r in db.list_students(include_inactive=True)}, {(0, 0)})
        by_role = {r[4]: r[1] for r in got["two parents"]}
        self.assertEqual((by_role["primary_parent"], by_role[""]), ("Pat", "Lee"))

    def test_running_it_twice_changes_nothing(self):
        """Catches: a second open (or a second run of the upgrade) marking different contacts,
        or marking ones the tutor had since changed."""
        folder = self.make()
        first = dbm.Database(folder)
        before = self.upgraded(first)
        # The tutor makes the second parent the primary one.
        two = [dict(zip(("relationship", "name", "email", "phone", "role"), r))
               for r in before["two parents"]]
        for c in two:
            c["role"] = ROLE_PRIMARY if c["name"] == "Lee" else ""
        first.set_student_contacts(2, two)
        changed = self.upgraded(first)
        first.close()
        again = dbm.Database(folder)
        self.addCleanup(again.close)
        self.assertEqual(self.upgraded(again), changed)
        again.close()
        # Even with the version number put back (the upgrade running again), marks stay.
        conn = sqlite3.connect(folder / "organizer.db")
        conn.execute("PRAGMA user_version = 13")
        conn.close()
        third = self.open_db(folder)
        self.assertEqual(self.upgraded(third), changed)

    def test_a_copy_of_the_data_as_it_was_is_kept_and_never_replaced(self):
        """Catches: no way back after the upgrade (the rolling backups are pruned each open),
        or the kept copy being overwritten by a later open."""
        folder = self.make()
        self.open_db(folder).close()
        kept = folder / "backups" / "before-v14.db"
        self.assertTrue(kept.is_file())
        conn = sqlite3.connect(kept)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], 13)
        self.assertNotIn("role", {r[1] for r in conn.execute("PRAGMA table_info(contacts)")})
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0],
                         sum(len(c) for c in CASES.values()))
        before = kept.read_bytes()
        for _ in range(3):
            self.open_db(folder).close()
        self.assertEqual(kept.read_bytes(), before)
        self.assertEqual(list((folder / "backups").glob("organizer-before*")), [])

    def test_an_old_parent_field_becomes_the_primary_parent(self):
        """Catches: a folder from before contacts existed ending up with a parent nobody is
        marked as (so every student is flagged as missing one)."""
        folder = self.tmp / "ancient"
        folder.mkdir()
        conn = sqlite3.connect(folder / "organizer.db")
        conn.executescript(EARLIEST_TABLES + """
            INSERT INTO students (name, parent_name, parent_email, created_at)
                VALUES ('Ana', 'Pat', 'pat@example.com', 'x');""")
        conn.commit()
        conn.close()
        db = self.open_db(folder)
        self.assertEqual(rows_of(db, 1), [("Parent", "Pat", "pat@example.com", "", ROLE_PRIMARY)])
        self.assertEqual(todos_missing(db, 1), ["a counselor contact"])


def todos_missing(db, sid):
    return contacts.missing_contacts(db.list_contacts(sid), absent_roles(db.get_student(sid)))


class Saving(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Made-up Ana")
        self.other = self.db.add_student(name="Made-up Ben")

    def test_marks_survive_saving_and_come_back_primary_counselor_others(self):
        """Catches: the marks lost when contacts are saved again (they are deleted and
        inserted), the order of the list following the order typed, or one student's marks
        landing on another."""
        mom, lee = row("Mother", "Pat", "pat@example.com"), row("Father", "Lee")
        ben = row("Counselor", "Sam", "sam@example.com")
        self.db.set_student_contacts(self.sid, [
            lee, dict(row("School counselor", "Ann", "ann@example.com"), role=ROLE_COUNSELOR),
            dict(mom, role=ROLE_PRIMARY)])
        self.db.set_student_contacts(self.other, [dict(ben, role=ROLE_COUNSELOR)])
        self.assertEqual([(r[1], r[4]) for r in rows_of(self.db, self.sid)],
                         [("Pat", ROLE_PRIMARY), ("Ann", ROLE_COUNSELOR), ("Lee", "")])
        saved = [dict(c) for c in self.db.list_contacts(self.sid)]
        self.db.set_student_contacts(self.sid, saved)       # saved again, as the form does
        self.assertEqual([(r[1], r[4]) for r in rows_of(self.db, self.sid)],
                         [("Pat", ROLE_PRIMARY), ("Ann", ROLE_COUNSELOR), ("Lee", "")])
        self.assertEqual([r[4] for r in rows_of(self.db, self.other)], [ROLE_COUNSELOR])

    def test_two_primary_parents_are_refused_and_nothing_is_lost(self):
        """Catches: a refused save leaving the student with no contacts (the old ones deleted
        and none inserted), or the database accepting two primary parents."""
        keep = [dict(row("Mother", "Pat", "pat@example.com"), role=ROLE_PRIMARY)]
        self.db.set_student_contacts(self.sid, keep)
        two = [dict(row("Mother", "A"), role=ROLE_PRIMARY), dict(row("Father", "B"), role=ROLE_PRIMARY)]
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.set_student_contacts(self.sid, two)
        self.assertEqual([r[1] for r in rows_of(self.db, self.sid)], ["Pat"])

    def test_no_counselor_clears_the_counselor_flag_and_keeps_the_details(self):
        """Catches: ticking 'No counselor' deleting what was typed, or the flag still
        showing for a student with the mark."""
        ann = dict(row("School counselor", "Ann", "ann@example.com"), role=ROLE_COUNSELOR)
        mom = dict(row("Mother", "Pat", "pat@example.com"), role=ROLE_PRIMARY)
        self.db.set_student_contacts(self.sid, [mom])
        self.assertEqual(todos_missing(self.db, self.sid), ["a counselor contact"])
        self.db.update_student(self.sid, no_counselor=1)
        self.assertEqual(todos_missing(self.db, self.sid), [])
        self.db.set_student_contacts(self.sid, [mom, ann])        # details typed, box still ticked
        self.assertEqual(self.db.get_student(self.sid)["no_counselor"], 1)
        self.assertEqual([r[1] for r in rows_of(self.db, self.sid)], ["Pat", "Ann"])
        self.assertEqual(todos_missing(self.db, self.sid), [])


class Marks(TempFolderCase):
    """'No parent' and 'No counselor' through the student form's own values and the database
    (no window): the marks are saved with the student, come back, and flag independently."""
    PAT = dict(row("Mother", "Pat", "pat@example.com"), role=ROLE_PRIMARY)
    ANN = dict(row("School counselor", "Ann", "ann@example.com"), role=ROLE_COUNSELOR)

    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Made-up Ana")

    def submit(self, **changes):
        """Open the form on the saved student, change what is given, save like the app does."""
        shown = student_form.form_values(self.db.get_student(self.sid), self.db)
        for section, new in changes.items():
            blank = {"relationship": "", "name": "", "email": "", "phone": ""}   # as ContactBox.get
            shown[section] = {**blank, **shown[section], **new}
        values = {k: shown[k] for k in ("first_name", "last_name", "preferred_name", "email",
                                        "grad_date", "time_zone", "active", "contacts",
                                        "primary_parent", "counselor")}
        values = student_form.validate_student(values, shown["email"])
        self.db.update_student(self.sid, **values)
        self.db.set_student_contacts(self.sid, values["contacts"])

    def test_the_four_combinations_flag_each_contact_on_its_own(self):
        """Catches: either mark hiding the other contact's flag, the marks not reaching the
        'missing' check, or both ticked still flagging something."""
        for no_parent in (False, True):
            for no_counselor in (False, True):
                with self.subTest(no_parent=no_parent, no_counselor=no_counselor):
                    self.db.set_student_contacts(self.sid, [])
                    self.submit(primary_parent={"no_parent": no_parent},
                                counselor={"no_counselor": no_counselor})
                    want = ([] if no_parent else ["a parent contact"]) + (
                        [] if no_counselor else ["a counselor contact"])
                    self.assertEqual(todos_missing(self.db, self.sid), want)

    def test_ticked_details_are_kept_saved_and_come_back_ticked(self):
        """Catches: details typed in a greyed section being dropped on save (either section),
        a mark not coming back ticked when the form is opened again, one mark overwriting
        the other, or unticking not putting the contact back to counting."""
        self.submit(primary_parent={"name": "Pat", "email": "pat@example.com", "no_parent": True},
                    counselor={"name": "Ann", "email": "ann@example.com", "no_counselor": True})
        saved = self.db.get_student(self.sid)
        self.assertEqual((saved["no_parent"], saved["no_counselor"]), (1, 1))
        self.assertEqual([(r[1], r[4]) for r in rows_of(self.db, self.sid)],
                         [("Pat", ROLE_PRIMARY), ("Ann", ROLE_COUNSELOR)])
        again = student_form.form_values(saved, self.db)
        self.assertEqual((again["primary_parent"]["no_parent"], again["primary_parent"]["name"]),
                         (True, "Pat"))
        self.assertEqual((again["counselor"]["no_counselor"], again["counselor"]["name"]),
                         (True, "Ann"))
        self.submit(primary_parent={"no_parent": False})           # only the parent unticked
        saved = self.db.get_student(self.sid)
        self.assertEqual((saved["no_parent"], saved["no_counselor"]), (0, 1))
        self.assertEqual(todos_missing(self.db, self.sid), [])     # Pat counts again, no counselor asked

    def test_the_two_boxes_use_one_widget_class_with_their_own_mark(self):
        """Catches: the two sections each having their own copy of the tick box code, or both
        ticks answering to the same key (one tick changing both marks)."""
        from student_organizer import contact_form
        self.assertEqual(
            {role: mark for role, mark in contact_roles.ABSENT_MARKS.items()},
            {ROLE_PRIMARY: "no_parent", ROLE_COUNSELOR: "no_counselor"})
        keys = {}
        for field in (contact_form.primary_parent_field(), contact_form.counselor_field()):
            captured = {}
            with mock.patch.object(contact_form, "ContactBox",
                                   lambda master, **kw: captured.update(kw)):
                field["make"](None)
            keys[field["key"]] = (captured["none_label"], captured["none_key"])
        self.assertEqual(keys, {"primary_parent": ("No parent", "no_parent"),
                                "counselor": ("No counselor", "no_counselor")})


class FormLists(unittest.TestCase):
    def test_sections_become_one_list_with_roles_and_back(self):
        """Catches: an empty section being saved as a blank contact, a typed counselor
        relationship ('School counselor') being replaced, the others gaining a role, or the
        list not splitting back into the same three parts."""
        primary = {"relationship": "", "name": "Pat", "email": "p@example.com", "phone": ""}
        counselor = {"relationship": "School counselor", "name": "", "email": "", "phone": "",
                     "no_counselor": False}
        others = [dict(row("Father", "Lee"), role="")]
        joined = contacts.join_contacts(primary, counselor, others)
        self.assertEqual([(c["relationship"], c["role"]) for c in joined],
                         [("Parent", ROLE_PRIMARY), ("Father", "")])
        counselor.update(name="Ann")
        joined = contacts.join_contacts(primary, counselor, others)
        self.assertEqual([(c["relationship"], c["role"]) for c in joined],
                         [("Parent", ROLE_PRIMARY), ("School counselor", ROLE_COUNSELOR),
                          ("Father", "")])
        p, c, o = contacts.split_contacts(joined)
        self.assertEqual((p["name"], c["name"], [x["name"] for x in o]), ("Pat", "Ann", ["Lee"]))
        self.assertEqual(contacts.split_contacts([]), ({}, {}, []))


if __name__ == "__main__":
    unittest.main()
