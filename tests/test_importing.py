"""Combining two computers' data (merge.py, merge_check.py, importing.py). All data is made up."""

import hashlib
import json
import shutil
import sqlite3
import unicodedata
import unittest
import zipfile
from contextlib import closing
from pathlib import PurePosixPath
from unittest import mock

from student_organizer import convert, exchange, importing, merge, merge_check, merge_data
from student_organizer import db as dbm
from tests import old_folders, two_computers
from tests.helpers import TempFolderCase
from tests.two_computers import meaning


class Histories(TempFolderCase):
    def test_nothing_ends_up_in_neither_place(self):
        """Catches: whatever nobody thought of. Two computers with random edits and imports in any order:
        every text must be somewhere on both, and both must end up the same (two_computers.py)."""
        seen = two_computers.Counter()
        for seed, start in ((1, "copy"), (2, "converted"), (3, "drifted"), (4, "separate")):
            with self.subTest(seed=seed, start=start):
                seen += two_computers.history(self.tmp / start, seed, start, rounds=3).seen
        self.assertTrue(seen["added"] and seen["changed"], seen)


class Case(TempFolderCase):
    """Two data folders, ``a`` and ``b``: b started as a copy of a."""

    def setUp(self):
        super().setUp()
        self.a, self.b = self.tmp / "a", self.tmp / "b"
        with closing(dbm.Database(self.a)) as db:
            self.ana = db.add_student(name="Ana Lee")
            self.ben = db.add_student(name="Ben Ng")
            self.session = db.add_meeting(self.ana, meeting_at="2026-12-01 10:00", notes="first")
            self.mother = self.contact(db, self.ana, "Mother", "Mia Lee", "primary_parent")
            self.father = self.contact(db, self.ana, "Father", "Max Lee")
            (self.a / "problem_files" / "sheet.csv").write_text("one")
            self.set = db.add_problem_set("Sheet", source_file="problem_files/sheet.csv")
        shutil.copytree(self.a, self.b)

    @staticmethod
    def contact(db, sid, relationship, name, role=""):
        return db._insert("contacts", {"student_id": sid, "relationship": relationship, "name": name, "role": role})

    def edit(self, folder, work) -> object:
        with closing(dbm.Database(folder)) as db:
            return work(db)

    def export(self, folder, name="x"):
        file = self.tmp / f"{name}{exchange.SUFFIX}"
        with closing(dbm.Database(folder)) as db, mock.patch.object(exchange, "this_computer", return_value=folder.name.upper()):
            exchange.export(db, file)
        return file

    def bring(self, into, other, agreed=(), **choices):
        """Import ``other``'s export into ``into`` the way the window does."""
        prepared = importing.prepare(into, self.export(other), agreed=agreed)
        try:
            done = importing.carry_out(prepared, agreed=agreed, **choices)
            done.holder.close()
        finally:
            prepared.close()
        return done

    def rows(self, folder, table, columns="*"):
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            return conn.execute(f"SELECT {columns} FROM {table} ORDER BY id").fetchall()

    def questions(self, folder):
        return importing.open_questions(folder / "organizer.db")

    def both_ways(self, **choices):
        self.bring(self.a, self.b, **choices)
        self.bring(self.b, self.a)
        one, two = self.meaning(self.a), self.meaning(self.b)
        self.assertEqual(one, two, two_computers.unlike(one, two))

    def meaning(self, folder):
        """With what is in the files instead of their names: those may differ."""
        out = meaning(folder / "organizer.db")
        for row in out.values():
            for c in {"source_file", "pdf_file"} & (row.keys() if isinstance(row, dict) else set()):
                row[c] = row[c] and (folder / row[c]).read_text()
        return out


class Combining(Case):
    def test_changes_to_different_things_come_together_without_a_question(self):
        """Catches: one computer's edit of one field undoing the other's edit of another."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, title="from a"))
        self.edit(self.b, lambda d: (d.update_meeting(self.session, notes="from b"), d.add_todo("b's", self.ana)))
        self.both_ways()
        self.assertEqual(self.rows(self.b, "meetings", "title, notes"), [("from a", "from b")])
        self.assertEqual(self.rows(self.a, "todos", "text, student_id"), [("b's", self.ana)])
        self.assertEqual(self.questions(self.a), [])

    def test_the_same_field_changed_on_both(self):
        """Catches: the older text winning, the other not kept, or not being able to choose it later, on
        either computer; or the choice not reaching the other computer."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.edit(self.b, lambda d: d.update_meeting(self.session, notes="from b, later"))
        self.both_ways()
        for folder in (self.a, self.b):
            self.assertEqual(self.rows(folder, "meetings", "notes"), [("from b, later",)])
            (q,) = self.questions(folder)
            self.assertEqual((q.what, q.where, q.a, q.b), ("Sessions: Ana Lee, 2026-12-01 10:00", "Notes", "from b, later", "from a"))
        self.edit(self.b, lambda d: importing.use_other(d, q.uid))
        self.assertEqual(self.questions(self.b), [])
        self.bring(self.a, self.b)
        self.assertEqual(self.rows(self.a, "meetings", "notes"), [("from a",)])
        self.assertEqual(self.questions(self.a), [])
        self.assertIn("from b, later", self.rows(self.a, "questions", "unused")[0][0])

    def test_a_later_edit_of_what_was_seen_wins_without_a_question(self):
        """Catches: a question for every field, although the second computer had the first one's text."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.bring(self.b, self.a)
        self.edit(self.b, lambda d: d.update_meeting(self.session, notes="from a, continued on b"))
        self.both_ways()
        self.assertEqual(self.rows(self.a, "meetings", "notes"), [("from a, continued on b",)])
        self.assertEqual(self.questions(self.a), [])

    def test_deletions(self):
        """Catches: a deletion not carried over; or a student with news on the other computer deleted."""
        self.edit(self.a, lambda d: (d.delete_student(self.ana), d.delete_student(self.ben)))
        self.edit(self.b, lambda d: d.add_message(self.ana, sent_at="2026-12-02 10:00", body="news"))
        prepared = importing.prepare(self.b, self.export(self.a))
        prepared.close()
        self.assertEqual([importing.describe(r) for r, _ in prepared.report.deleted], ["Ben Ng"])
        self.assertEqual([importing.describe(r) for r in prepared.report.kept], ["Ana Lee"])
        other = importing.prepare(self.a, self.export(self.b))
        other.close()
        self.assertEqual([importing.describe(r) for r in other.report.back], ["Ana Lee"])
        self.assertIn("Comes back here", "".join(heading for heading, _ in importing.preview(other)))
        self.both_ways()
        for folder in (self.a, self.b):
            self.assertEqual(self.rows(folder, "students", "name"), [("Ana Lee",)])
            self.assertEqual(self.rows(folder, "messages", "body"), [("news",)])
            self.assertEqual(len(self.rows(folder, "contacts")), 2)
            self.assertEqual(len(self.rows(folder, "meetings")), 1)

    def test_deletions_can_be_kept_out(self):
        """Catches: the box not working, or the entry being deleted by the next import after all."""
        self.edit(self.a, lambda d: d.delete_student(self.ben))
        self.bring(self.b, self.a, keep_deleted=True)
        self.assertEqual(len(self.rows(self.b, "students")), 2)
        self.bring(self.b, self.a)
        self.assertEqual(len(self.rows(self.b, "students")), 2)
        self.bring(self.a, self.b)
        self.assertEqual(len(self.rows(self.a, "students")), 2)

    def test_the_same_student_added_on_both(self):
        """Catches: two people guessed into one, or the person not asked; a join that loses something or
        leaves two of it; and 'two different students' being forgotten."""
        def add(sid_notes):
            def work(d):
                sid = d.add_student(name="Dee Poe", preferred_name=sid_notes)
                d.add_meeting(sid, meeting_at=f"2026-12-0{len(sid_notes)} 09:00", notes=sid_notes)
            return work
        self.edit(self.a, add("on a"))
        self.edit(self.b, add("b-too"))
        different = self.tmp / "different"
        shutil.copytree(self.a, different)
        self.both_ways()
        for folder in (self.a, self.b):
            self.assertEqual([n for n, in self.rows(folder, "students", "name")].count("Dee Poe"), 2)
            (q,) = self.questions(folder)
            self.assertTrue(q.student and "Sessions: 1" in q.a and "Sessions: 1" in q.b)
        importing.same_student(self.a, q.uid).holder.close()
        self.assertEqual([n for n, in self.rows(self.a, "students", "name")].count("Dee Poe"), 1)
        self.assertEqual(len(self.rows(self.a, "meetings")), 3)
        self.assertEqual([(q.where, {q.a, q.b}) for q in self.questions(self.a)], [("Preferred name", {"on a", "b-too"})])
        self.bring(self.b, self.a)                      # the join reaches the other computer
        self.assertEqual([n for n, in self.rows(self.b, "students", "name")].count("Dee Poe"), 1)
        # and the other answer, which then stands against a join made elsewhere
        prepared = importing.prepare(different, self.export(self.b, "joined"))
        prepared.close()
        self.assertEqual(prepared.report.ask, [])       # (joined there with the one from here: no question)

    def test_different_students_stay_apart_until_the_person_agrees(self):
        """Catches: a join made on one computer silently overruling 'two different students' on the other."""
        self.edit(self.a, lambda d: d.add_student(name="Dee Poe"))
        self.edit(self.b, lambda d: d.add_student(name="Dee Poe"))
        self.both_ways()
        (q,) = self.questions(self.a)
        self.edit(self.a, lambda d: importing.two_students(d, q.uid))
        importing.same_student(self.b, q.uid).holder.close()
        with self.assertRaises(merge.Clash) as caught:
            self.bring(self.a, self.b)
        self.assertEqual(len(self.rows(self.a, "students")), 4)
        self.bring(self.a, self.b, agreed=[caught.exception.pair])
        self.assertEqual(len(self.rows(self.a, "students")), 3)

    def test_two_primary_parents(self):
        """Catches: an import stopped, or a role lost without a word, because both computers chose another one."""
        self.edit(self.a, lambda d: (d._update("contacts", self.mother, {"role": ""}),
                                     d._update("contacts", self.father, {"role": "primary_parent"})))
        self.edit(self.b, lambda d: (d._update("contacts", self.mother, {"role": ""}),
                                     self.contact(d, self.ana, "Aunt", "Amy Lee", "primary_parent")))
        self.both_ways()
        roles = dict(self.rows(self.a, "contacts", "name, role"))
        self.assertEqual(sorted(roles.values()), ["", "", "primary_parent"])
        (q,) = [q for q in self.questions(self.a) if q.where == importing.part_name("role")]
        self.edit(self.a, lambda d: importing.use_other(d, q.uid))
        after = dict(self.rows(self.a, "contacts", "name, role"))
        self.assertEqual(sorted(after.values()), ["", "", "primary_parent"])
        self.assertNotEqual(after, roles)

    def test_importing_ones_own_or_the_same_file_again_changes_nothing(self):
        """Catches: everything there twice."""
        before = meaning(self.a / "organizer.db")
        file = self.export(self.a)
        for _ in range(2):
            prepared = importing.prepare(self.a, file)
            self.assertTrue(prepared.report.known)
            importing.carry_out(prepared).holder.close()
            prepared.close()
        self.assertEqual(meaning(self.a / "organizer.db"), before)

    def test_computers_that_drifted_apart_before_the_records(self):
        """Catches: entries doubled, or anything deleted or overwritten without a question, when both
        folders were changed with a version that kept no records, and each was converted on its own."""
        a, b = old_folders.make(self.tmp / "old a", "13"), old_folders.make(self.tmp / "old b", "13")
        with closing(sqlite3.connect(a / "organizer.db")) as conn:
            session, = conn.execute("SELECT id FROM meetings WHERE meeting_at LIKE '2026-01%' ORDER BY id DESC").fetchone()
        with closing(sqlite3.connect(a / "organizer.db")) as conn:
            conn.execute("UPDATE meetings SET notes = 'a wrote this' WHERE id = ?", (session,))
            conn.execute("DELETE FROM todos WHERE id = 6")
            conn.commit()
        with closing(sqlite3.connect(b / "organizer.db")) as conn:
            conn.execute("UPDATE meetings SET notes = 'and b wrote this here' WHERE id = ?", (session,))
            conn.commit()
        self.edit(a, lambda d: None)                    # (opening converts it)
        counts = {t: len(old_rows(b, t)) for t in ("students", "meetings", "contacts", "todos", "attempts")}
        self.bring(a, b)
        self.bring(b, a)
        self.assertEqual(meaning(a / "organizer.db"), meaning(b / "organizer.db"))
        self.assertEqual({t: len(old_rows(a, t)) for t in counts}, counts)
        self.assertEqual([(q.where, q.a, q.b) for q in self.questions(a)],
                         [("Notes", "and b wrote this here", "a wrote this")])


class Rules(Case):
    """Cases the random histories rarely reach. Each names what went wrong, or could."""

    def test_both_put_the_other_text_in_use_after_different_edits(self):
        """Catches: a text in neither place, when both computers answered the same question with 'use the
        other' but had changed the text since."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.edit(self.b, lambda d: d.update_meeting(self.session, notes="from b"))
        self.both_ways()
        (q,) = self.questions(self.a)
        for folder in (self.a, self.b):
            self.edit(folder, lambda d: (d.update_meeting(self.session, notes=f"typed on {folder.name}"), importing.use_other(d, q.uid)))
        self.both_ways()
        kept = "".join(u for u, in self.rows(self.b, "questions", "unused"))
        self.assertIn("typed on a", kept)
        self.assertIn("typed on b", kept)

    def test_a_decision_brings_the_replaced_text_along(self):
        """Catches: the text that was in use before 'use the other' kept only on the computer where that was chosen."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.edit(self.b, lambda d: d.update_meeting(self.session, notes="from b"))
        self.both_ways()
        self.edit(self.a, lambda d: importing.use_other(d, self.questions(self.a)[0].uid))
        self.bring(self.b, self.a)
        self.assertEqual(self.rows(self.b, "meetings", "notes"), [("from a",)])
        self.assertIn("from b", self.rows(self.b, "questions", "unused")[0][0])

    def test_something_new_under_an_entry_two_levels_down_keeps_it(self):
        """Catches: a problem set deleted although the other computer has logged work on one of its problems,
        or only part of what was deleted with it coming back."""
        def more(d):
            pid = d.add_problem(self.set, number="1")
            d.add_problem(self.set, number="2")
            return pid
        pid = self.edit(self.a, more)
        self.both_ways()
        self.edit(self.a, lambda d: d.delete_problem_set(self.set))
        self.edit(self.b, lambda d: d.add_attempt(self.ana, problem_id=pid, attempted_at="2026-12-03 10:00", notes="work"))
        self.both_ways()
        self.assertEqual([len(self.rows(self.a, t)) for t in ("problem_sets", "problems", "attempts")], [1, 2, 1])

    def test_what_is_known_is_passed_on(self):
        """Catches: a later edit on one computer taken for one that did not know the other's, because an import
        did not note what it had seen: a needless question."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, title="a's"))
        self.bring(self.b, self.a)
        self.edit(self.b, lambda d: d.update_meeting(self.session, title="b's, after a's"))
        third = self.tmp / "c"
        shutil.copytree(self.a, third)                  # (a third computer, from a's folder)
        self.bring(third, self.b)
        self.bring(self.a, third)
        self.assertEqual(self.rows(self.a, "meetings", "title"), [("b's, after a's",)])
        self.assertEqual(self.questions(self.a), [])

    def test_exporting_again_without_closing_the_app(self):
        """Catches: what was typed after the first export, in the same opening of the app, not taken over or asked about."""
        with closing(dbm.Database(self.b)) as db:
            for n, text in enumerate(("first", "second")):
                db.update_meeting(self.session, notes=text)
                db.add_todo(text)
                file = self.tmp / f"{n}{exchange.SUFFIX}"
                exchange.export(db, file)
                prepared = importing.prepare(self.a, file)
                self.assertFalse(prepared.report.known)
                importing.carry_out(prepared).holder.close()
                prepared.close()
        self.assertEqual(self.rows(self.a, "meetings", "notes"), [("second",)])
        self.assertEqual(self.rows(self.a, "todos", "text"), [("first",), ("second",)])
        self.assertEqual(self.questions(self.a), [])

    def test_a_text_chosen_by_the_merge_can_be_changed_afterwards(self):
        """Catches: an edit made after both were combined asked about again, because the choice itself
        was not marked as something new."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.edit(self.b, lambda d: d.update_meeting(self.session, notes="from b"))
        self.both_ways()
        self.edit(self.a, lambda d: (importing.keep_used(d, self.questions(self.a)[0].uid),
                                     d.update_meeting(self.session, notes="both, put together")))
        self.both_ways()
        self.assertEqual(self.rows(self.b, "meetings", "notes"), [("both, put together",)])
        self.assertEqual(self.questions(self.b), [])

    def test_old_entries_edited_on_one_side_are_not_asked_about(self):
        """Catches: a question for every entry of a folder copied before the records, when only one of the two was
        changed: what it held before proves that."""
        a, b = old_folders.make(self.tmp / "old a", "13"), old_folders.make(self.tmp / "old b", "13")
        for folder, text in ((a, "typed on a"), (b, "typed on b")):
            with closing(dbm.Database(folder)) as db:       # (each converts its own copy)
                for m in db.conn.execute("SELECT id FROM meetings WHERE meeting_at <> '' ORDER BY id").fetchall()[folder == b::2]:
                    db.update_meeting(m[0], title=text)
        self.bring(a, b)
        self.assertEqual(self.questions(a), [])
        titles = [t for t, in self.rows(a, "meetings", "title")]
        self.assertTrue("typed on a" in titles and "typed on b" in titles)
        self.assertEqual(len(titles), old_folders.ROWS)

    def test_nothing_goes_because_of_a_deletion_before_the_records(self):
        """Catches: an entry deleted on evidence from before anything was recorded."""
        a, b = old_folders.make(self.tmp / "old a", "13"), old_folders.make(self.tmp / "old b", "13")
        with closing(sqlite3.connect(a / "organizer.db")) as conn:
            conn.execute("DELETE FROM meetings WHERE id = 3")
            conn.commit()
        self.edit(a, lambda d: None)
        self.edit(b, lambda d: None)
        self.edit(b, lambda d: d.delete_todo(3))            # (recorded, but b's entry was never known to be a's)
        self.bring(a, b)
        self.assertEqual([len(self.rows(a, t)) for t in ("meetings", "todos")], [old_folders.ROWS] * 2)

    def test_joining_two_students_joins_what_is_there_twice(self):
        """Catches: a parent listed twice, or a subject, after two students were found to be the same."""
        def add(d):
            sid = d.add_student(name="Dee Poe")
            self.contact(d, sid, "Mother", "Pia Poe")
            if not [r for r in d.list_subjects() if r["name"] == "Art"]:
                d.add_subject("Art")
            d.set_student_subjects(sid, ["Art"])
        self.edit(self.a, add)
        self.edit(self.b, add)
        self.both_ways()
        (q,) = self.questions(self.a)
        importing.same_student(self.a, q.uid).holder.close()
        self.assertEqual([n for n, in self.rows(self.a, "contacts", "name")].count("Pia Poe"), 1)
        self.assertEqual(len(old_rows(self.a, "student_subjects")), 1)
        self.bring(self.b, self.a)
        self.assertEqual(meaning(self.a / "organizer.db"), meaning(self.b / "organizer.db"))

    def test_a_number_is_never_given_out_twice(self):
        """Catches: an update's list of sessions pointing to another session, because the number of a deleted
        one was used again for an imported one."""
        def extra(d):
            mid = d.add_meeting(self.ana, meeting_at="2026-12-05 10:00", title="gone")
            d.add_update(self.ana, "body", "", [self.session, mid], "")
            d.delete_meeting(mid)
            return mid
        mid = self.edit(self.a, extra)
        self.edit(self.b, lambda d: d.add_meeting(self.ana, meeting_at="2026-12-06 10:00", title="b's"))
        self.both_ways()
        self.assertNotIn(mid, [i for i, in self.rows(self.a, "meetings", "id")])
        named = self.rows(self.b, "updates", "meeting_ids")[0][0].split(",")
        self.assertEqual([self.rows(self.b, "meetings", "id, title").count((int(i), "b's")) for i in named], [0, 0])


    def test_an_old_entry_seen_under_its_other_identity_can_be_deleted(self):
        """Catches: an import refused for no reason. Both converted the same old data; one took the other's new
        name over, and then the other deleted the entry."""
        for rename_on_a in (True, False):       # (which of the two identities stays is chance: the smaller one)
            with self.subTest(rename_on_a=rename_on_a):
                a, b = (old_folders.make(self.tmp / f"{n} {rename_on_a}", "13") for n in "ab")
                first, second = (a, b) if rename_on_a else (b, a)
                self.edit(first, lambda d: d.rename_subject(3, "Renamed"))
                self.edit(second, lambda d: None)
                self.bring(second, first)
                self.edit(first, lambda d: d.delete_subject(3))
                for into, other in ((first, second), (second, first)):
                    self.bring(into, other)
                    self.assertNotIn(("Renamed",), self.rows(into, "subjects", "name"))

    def test_the_number_of_an_entry_deleted_long_ago_stays_unused(self):
        """Catches: an imported session getting the number of one deleted before anything was recorded, which an older
        update may still name."""
        old = old_folders.make(self.tmp / "old", "13")
        with closing(sqlite3.connect(old / "organizer.db")) as conn:
            highest, = conn.execute("SELECT MAX(id) FROM meetings").fetchone()
            conn.execute("DELETE FROM meetings WHERE id = ?", (highest,))
            conn.commit()
        self.edit(old, lambda d: None)                  # (opening converts it)
        self.bring(old, self.a)
        (new,), = [r[:1] for r in self.rows(old, "meetings", "id, notes") if r[1] == "first"]
        self.assertGreater(new, highest)

    def test_an_update_that_names_a_session_nobody_knows(self):
        """Catches: every import refused because an old update names a session that was deleted before anything was recorded."""
        self.edit(self.b, lambda d: d.add_update(self.ana, "body", "", [self.session, 99], ""))
        self.both_ways()
        ids = self.rows(self.a, "updates", "meeting_ids")[0][0].split(",")
        self.assertEqual((ids[0], len(ids)), (str(self.session), 2))
        self.assertNotIn((int(ids[1]),), self.rows(self.a, "meetings", "id"))

    def test_columns_only_one_computer_has(self):
        """Catches: an import that fails, or a column's contents lost, because another program added a column on one
        of the two."""
        with closing(sqlite3.connect(self.a / "organizer.db")) as conn:
            conn.execute('ALTER TABLE todos ADD COLUMN "shoe size" TEXT DEFAULT \'none\'')
            conn.execute("INSERT INTO todos (text, created_at, student_id, \"shoe size\") VALUES ('mine', 'x', 1, '44')")
            conn.commit()
        self.edit(self.b, lambda d: (d.add_todo("theirs", self.ana), d.add_student(name="Dee Poe")))
        self.edit(self.a, lambda d: d.add_student(name="Dee Poe"))
        self.bring(self.a, self.b)
        (q,) = self.questions(self.a)
        importing.same_student(self.a, q.uid).holder.close()
        self.assertEqual(self.rows(self.a, "todos", '"shoe size"'), [("44",), ("none",)])
        with self.assertRaisesRegex(exchange.BadExport, "shoe size"):
            self.bring(self.b, self.a)


def old_rows(folder, table):
    with closing(sqlite3.connect(folder / "organizer.db")) as conn:
        return conn.execute(f"SELECT * FROM {table}").fetchall()


class Files(Case):
    def test_files_are_added_and_never_overwritten(self):
        """Catches: another file of the same name overwritten, or the entry pointing to the wrong one; the
        same file there twice; a name Windows refuses."""
        def add(text, name):
            def work(d):
                (d.data_dir / "problem_files" / name).write_text(text)
                d.add_problem_set(text, source_file=f"problem_files/{name}")
            return work
        self.edit(self.a, add("a's", "new.csv"))
        self.edit(self.b, add("b's", "new.csv"))
        self.edit(self.b, add("one", "sheet copy.csv"))
        # What the second "new.csv" would be called is taken as well.
        mark = hashlib.sha256(b"b's").hexdigest()
        (self.a / "problem_files" / f"new ({mark[:6]}).csv").write_bytes(b"mine")
        self.bring(self.a, self.b)
        with closing(dbm.Database(self.a)) as db:
            found = {r["name"]: (r["source_file"], db.problem_file_path(r["source_file"]).read_text())
                     for r in db.conn.execute("SELECT * FROM problem_sets")}
        self.assertEqual({n: text for n, (_, text) in found.items()}, {"Sheet": "one", "a's": "a's", "b's": "b's", "one": "one"})
        self.assertEqual(found["one"][0], "problem_files/sheet.csv")
        self.assertEqual(found["b's"][0], f"problem_files/new ({mark}).csv")
        self.assertEqual((self.a / "problem_files" / f"new ({mark[:6]}).csv").read_bytes(), b"mine")
        self.both_ways()                                # (names differ; what they hold doesn't double)
        self.assertEqual(len(list((self.a / "problem_files").iterdir())), 4)

    def export_with_names(self, names: list[str]):
        """b's export as another computer could have made it: with files of these names, which may not be possible
        on the disk of this one. Each file holds its own number."""
        def add(d):
            for n in range(len(names)):
                (self.b / "problem_files" / f"made-up-{n}.csv").write_bytes(str(n).encode())
                d.add_problem_set(f"set {n}", source_file=f"problem_files/made-up-{n}.csv")
        self.edit(self.b, add)
        other = self.tmp / f"names{exchange.SUFFIX}"
        with zipfile.ZipFile(self.export(self.b)) as z, zipfile.ZipFile(other, "w") as to:
            data = {n: z.read(n) for n in z.namelist()}
            about = json.loads(data.pop(exchange.CONTENTS))
            database = self.tmp / "renamed.db"
            database.write_bytes(data["organizer.db"])
            with closing(sqlite3.connect(database)) as conn:
                for n, name in enumerate(names):
                    conn.execute("UPDATE problem_sets SET source_file = ? WHERE name = ?", (name, f"set {n}"))
                    data[name] = data.pop(f"problem_files/made-up-{n}.csv")
                conn.commit()
            data["organizer.db"] = database.read_bytes()
            about["files"] = [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in data.items()]
            for n, d in {**data, exchange.CONTENTS: json.dumps(about).encode()}.items():
                to.writestr(n, d)
        return other

    def test_names_the_other_system_allows(self):
        """Catches: an import that fails on Windows, or a file put over another one, because a Mac allows names that
        Windows refuses, changes, or takes for the same; on every system, as a folder may be carried on."""
        top = "problem_files/"
        kept = {'what? "x".csv': "what_ _x_.csv", "CON.csv": "_CON.csv", "nul": "_nul", "aux.tar.gz": "_aux.tar.gz",
                "COM1 .txt": "_COM1 .txt", "console.csv": "console.csv", "ends with a dot.": "ends with a dot",
                "ends with a space ": "ends with a space", "a:b|c.csv": "a_b_c.csv", "Case.csv": "Case.csv",
                "sub./in a folder.csv": "sub/in a folder.csv", "both": "both"}
        others = ["case.csv", "SHEET.csv", "caf\u00e9.csv", "cafe\u0301.csv", "both /in it.csv", "Sub", "what_ _x_.csv", "a ..b. .",
                  "long " * 45 + ".csv", "long " * 45 + "2.csv", f"{'deep ' * 24}/{'deeper ' * 20}/x.csv", "new\nline.csv"]
        names = [top + n for n in (*kept, *others)]
        prepared = importing.prepare(self.a, self.export_with_names(names))
        importing.carry_out(prepared).holder.close()
        prepared.close()
        places = dict(self.rows(self.a, "problem_sets", "name, source_file")[1:])
        for n, wanted in enumerate(kept.values()):
            self.assertEqual(places[f"set {n}"], top + wanted)
        for n, name in enumerate(names):
            with self.subTest(name):
                path = places[f"set {n}"]
                self.assertEqual((self.a / path).read_bytes(), str(n).encode())
                self.assertLess(len(str(self.a / path)), 221)
                for part in path.split("/"):
                    self.assertNotRegex(part, r'[<>:"|?*\x00-\x1f\\]|[ .]$')
                    self.assertNotRegex(part, r"(?i)^(con|prn|aux|nul|com\d|lpt\d) *(\.|$)")
        alike = {unicodedata.normalize("NFC", p).casefold() for p in places.values()}
        self.assertEqual(len(alike), len(names))
        self.assertEqual((self.a / "problem_files" / "sheet.csv").read_text(), "one")
        again = importing.prepare(self.a, self.export_with_names(names[:1]))    # (nothing of it is added twice)
        again.close()
        self.assertEqual(len(again.new_files), 0, again.new_files)

    def test_a_backslash_in_a_name_does_not_stop_the_export(self):
        """Catches: no export at all because of one file whose name only a Mac allows. (Made up in the list of files:
        Windows can't have it.)"""
        real = self.b / "problem_files" / "plain.csv"
        real.write_bytes(b"x")

        class Odd(type(real)):
            def relative_to(self, *_):
                return PurePosixPath("problem_files/odd\\name.csv")
        self.edit(self.b, lambda d: d.add_problem_set("odd", source_file="problem_files/odd\\name.csv"))
        listed = type(real).rglob
        with mock.patch.object(type(real), "rglob", lambda p, pattern: [
                Odd(x) if x.name == "plain.csv" else x for x in listed(p, pattern)]):
            file = self.export(self.b)
            self.assertEqual(self.edit(self.b, exchange.missing_files), [])
        prepared = importing.prepare(self.a, file)
        importing.carry_out(prepared).holder.close()
        prepared.close()
        self.assertIn(("problem_files/odd/name.csv",), self.rows(self.a, "problem_sets", "source_file"))
        self.assertEqual((self.a / "problem_files/odd/name.csv").read_bytes(), b"x")

    def test_templates(self):
        """Catches: a wording lost or overwritten, or added again at every import."""
        self.edit(self.a, lambda d: d.set_templates([{"name": "Weekly", "text": "a"}, {"name": "Same", "text": "s"}]))
        self.edit(self.b, lambda d: d.set_templates([{"name": "Weekly", "text": "b"}, {"name": "Same", "text": "s"},
                                                     {"name": "Only b", "text": "o"}]))
        for _ in range(2):
            self.bring(self.a, self.b)
            got = [(t["name"], t["text"]) for t in self.edit(self.a, lambda d: d.get_templates())]
            self.assertEqual(got, [("Weekly", "a"), ("Same", "s"), ("Weekly (from B)", "b"), ("Only b", "o")])


class Undoing(Case):
    def test_undo(self):
        """Catches: an import that can't be taken back, or taking it back losing what came after it."""
        before = meaning(self.a / "organizer.db")
        self.edit(self.a, lambda d: d.set_templates([{"name": "Weekly", "text": "a"}]))
        self.edit(self.b, lambda d: (d.delete_student(self.ben), d.set_templates([{"name": "New", "text": "b"}])))
        self.bring(self.a, self.b)
        self.edit(self.a, lambda d: d.add_todo("after it"))
        last = self.edit(self.a, lambda d: importing.last_import(d.conn, self.a))
        self.assertEqual((last.computer, last.since), ("B", 1))
        done = importing.undo(self.a)
        done.holder.close()
        self.assertEqual(meaning(self.a / "organizer.db"), before)
        self.assertEqual([t["name"] for t in self.edit(self.a, lambda d: d.get_templates())], ["Weekly"])
        self.assertEqual(old_rows_of(done.kept, "todos"), 1)
        self.assertIsNone(self.edit(self.a, lambda d: importing.last_import(d.conn, self.a)))
        self.bring(self.a, self.b)                      # and it can be imported again
        self.assertEqual(len(self.rows(self.a, "students")), 1)

    def test_whatever_goes_wrong_leaves_everything_as_it_was(self):
        """Catches: half an import, after a crash, a full disk or a mistake of our own, at any step."""
        def other(d):
            d.add_student(name="New")
            for n in "xyz":
                (self.b / "problem_files" / f"{n}.csv").write_text(n)
                d.add_problem_set(n, source_file=f"problem_files/{n}.csv")
        self.edit(self.b, other)
        file = self.export(self.b)
        self.edit(self.a, lambda d: None)
        whole = {p: p.read_bytes() for p in self.a.rglob("*") if p.is_file() and "backups" not in p.parts}
        full = sqlite3.OperationalError("database or disk is full")
        real = convert.save_to_disk
        for where, name, effect in (
                (merge_data.Side, "save", full), (convert, "_keep", full), (convert, "_copy", full), (convert, "_swap", OSError(28, "x")),
                (merge_check, "problems", lambda *a, **k: ["students: an entry is missing"]), (merge, "combine", full),
                (importing, "_all_well", KeyboardInterrupt()),
                (convert, "save_to_disk", lambda p: (_ for _ in ()).throw(OSError(28, "x")) if p.name.endswith(".part")
                 and len(list((self.a / "problem_files").iterdir())) > 3 else real(p))):
            with self.subTest(name):
                prepared = importing.prepare(self.a, file)
                with mock.patch.object(where, name, side_effect=effect), \
                        self.assertRaises((convert.NotConverted, KeyboardInterrupt)) as caught:
                    importing.carry_out(prepared)
                prepared.close()
                if isinstance(caught.exception, convert.NotConverted):
                    self.assertIn("exactly as it was", str(caught.exception))
                self.assertEqual({p: p.read_bytes() for p in self.a.rglob("*") if p.is_file() and "backups" not in p.parts}, whole)

    def test_another_program_using_the_data(self):
        """Catches: importing under another open copy of the app."""
        prepared = importing.prepare(self.a, self.export(self.b))
        with closing(sqlite3.connect(self.a / "organizer.db", isolation_level=None)) as conn:
            conn.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(convert.NotConverted, "using the data"):
                importing.carry_out(prepared)
        prepared.close()


def old_rows_of(path, table) -> int:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class Checker(Case):
    def test_planted_mistakes_are_found(self):
        """Catches: the check letting a lost or invented entry, text, link or decision through."""
        self.edit(self.a, lambda d: (d.update_meeting(self.session, notes="from a"), d.add_subject("Made up"),
                                     d.set_student_subjects(self.ana, ["Made up"])))
        self.edit(self.b, lambda d: (d.update_meeting(self.session, notes="from b"), d.add_todo("b's", self.ben),
                                     d.add_student(name="Cy Ode")))
        paths = [f / "organizer.db" for f in (self.a, self.b)]
        good = self.tmp / "good.db"
        shutil.copy(paths[0], good)
        with closing(sqlite3.connect(good, isolation_level=None)) as conn:
            side = merge_data.Side(conn)
            merge.combine(side, importing._side(paths[1]))
            side.save(conn)
        self.assertEqual(merge_check.problems(*paths, good), [])
        for sql in ("DELETE FROM todos", "UPDATE identity SET deleted_at = 'x' WHERE tbl = 'students'; DELETE FROM students",
                    "UPDATE meetings SET notes = 'invented'", "UPDATE meetings SET title = 'invented'",
                    "DELETE FROM questions", "UPDATE questions SET unused = '{\"notes\": \"other\"}'",
                    f"UPDATE todos SET student_id = {self.ana}", "DELETE FROM student_subjects",
                    "UPDATE identity SET row_key = 999 WHERE tbl = 'students' AND row_key = 1; DELETE FROM students WHERE id = 1",
                    "UPDATE students SET active = 0 WHERE id = 1", "DELETE FROM writers WHERE id = 2",
                    "UPDATE writers SET last = last - 1", "UPDATE sqlite_sequence SET seq = 1",
                    "INSERT INTO todos (text, created_at) VALUES ('nobody wrote this', 'x'); INSERT INTO identity (uid, tbl, "
                    "row_key) VALUES ('new', 'todos', last_insert_rowid())",
                    "DELETE FROM aliases; DELETE FROM identity WHERE tbl = 'todos'"):
            with self.subTest(sql):
                bad = self.tmp / "bad.db"
                shutil.copy(good, bad)
                with closing(sqlite3.connect(bad)) as conn:
                    conn.executescript(sql)
                    conn.commit()
                try:
                    self.assertTrue(merge_check.problems(*paths, bad))
                except KeyError:
                    pass                                # (a row without an identity: stops it as well)

    def test_forgotten_decisions_and_identities_are_found(self):
        """Catches: 'two different students' or an answered question open again after an import, or an identity that
        was joined to another one forgotten: both would come back as something new."""
        for folder in (self.a, self.b):
            self.edit(folder, lambda d: d.add_student(name="Dee Poe"))
        self.both_ways()
        self.edit(self.b, lambda d: importing.two_students(d, self.questions(self.b)[0].uid))
        paths = [f / "organizer.db" for f in (self.a, self.b)]
        self.assertTrue(any("difference" in p for p in merge_check.problems(*paths, paths[0])))
        importing.same_student(self.a, self.questions(self.a)[0].uid).holder.close()
        joined = self.tmp / "joined.db"
        shutil.copy(paths[0], joined)
        with closing(sqlite3.connect(joined)) as conn:
            conn.execute("DELETE FROM aliases")
            conn.commit()
        self.assertTrue(any("not known" in p for p in merge_check.problems(paths[0], None, joined)))


if __name__ == "__main__":
    unittest.main()
