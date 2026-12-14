"""Combining two computers' data (merge.py, merge_check.py, importing.py). All data is made up."""

import hashlib
import itertools
import json
import shutil
import sqlite3
import unicodedata
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest import mock

from student_organizer import convert, exchange, importing, merge, merge_check, merge_data
from student_organizer import db as dbm
from tests import old_folders, two_computers
from tests.helpers import QuickDisk, TempFolderCase
from tests.two_computers import meaning


class Histories(QuickDisk, TempFolderCase):
    def test_nothing_ends_up_in_neither_place(self):
        """Catches: whatever nobody thought of. Two computers with random edits and imports in any order:
        every text must be somewhere on both, and both must end up the same (two_computers.py)."""
        seen = two_computers.Counter()
        for seed, start in ((1, "copy"), (2, "converted"), (3, "drifted"), (4, "separate")):
            with self.subTest(seed=seed, start=start):
                seen += two_computers.history(self.tmp / start, seed, start, rounds=3).seen
        self.assertTrue(seen["added"] and seen["changed"], seen)

    def test_three_computers(self):
        """Catches: a text lost that waits for a decision on one computer while another one deletes the entry, and
        whatever only three computers can do to each other (two_computers.three)."""
        for seed, start in ((5, "copy"), (6, "drifted")):
            with self.subTest(seed=seed, start=start):
                two_computers.three(self.tmp / start, seed, start, steps=6)


class Case(QuickDisk, TempFolderCase):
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

    @staticmethod
    def strictly():
        """An import that the check refuses stays refused: it isn't done again the careful way."""
        combine = merge.combine
        return mock.patch.object(merge, "combine", lambda *a, careful=False, **k: combine(*a, **k))

    def old_pair(self, change, names="ab"):
        """Copies of one folder from before the records, each changed by ``change(conn, its name, a session)`` and then converted
        by itself. -> the folders, the session"""
        out = []
        for name in names:
            folder = old_folders.make(self.tmp / f"old {name}", "13")
            with closing(sqlite3.connect(folder / "organizer.db")) as conn:
                session, = conn.execute("SELECT MAX(id) FROM meetings WHERE meeting_at LIKE '2026-01%'").fetchone()
                change(conn, name, session)
                conn.commit()
            self.edit(folder, lambda d: None)
            out.append(folder)
        return *out, session

    def copy(self, folder, name):
        return Path(shutil.copytree(folder, self.tmp / name))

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
        # (A session that only has its student under another identity now was changed by nobody: with a mark, it would win later.)
        self.assertEqual([r for r in self.rows(self.a, "field_changes", "part") if r == ("student_id",)], [])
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

    def test_the_same_student_with_a_primary_parent_each(self):
        """Catches: 'Same student', and every import of that decision, refused for good: the parent who keeps the role has to
        move to the student whose own parent still has it."""
        for folder, parent in ((self.a, "Kim"), (self.b, "Pat")):
            self.edit(folder, lambda d: d.add_student(name="Dee Poe", preferred_name=parent))
        self.edit(self.b, lambda d: self.contact(d, 3, "Mother", "Pat", "primary_parent"))
        self.bring(self.a, self.b)
        self.edit(self.a, lambda d: self.contact(d, 3, "Mother", "Kim", "primary_parent"))      # (a higher number than Pat)
        pat = next(i for i, n in self.rows(self.a, "contacts", "id, name") if n == "Pat")
        for role in ("", "primary_parent"):                     # (given again: the later one)
            self.edit(self.a, lambda d: d._update("contacts", pat, {"role": role}))
        self.bring(self.b, self.a)
        before = Path(shutil.copytree(self.a, self.tmp / "before"))
        (q,) = self.questions(self.b)
        for folder in (self.a, self.b):
            importing.same_student(folder, q.uid).holder.close()
        self.bring(before, self.b)
        for folder in (self.a, self.b, before):
            roles = {n: (sid, role) for n, sid, role in self.rows(folder, "contacts", "name, student_id, role")}
            self.assertEqual((roles["Pat"][1], roles["Kim"][1], roles["Pat"][0]), ("primary_parent", "", roles["Kim"][0]))
            self.assertIn(importing.part_name("role"), [q.where for q in self.questions(folder)])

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
        (b / "problem_files" / "Zoë sheet.csv").unlink()        # (the same entry on both: no question about it)
        self.edit(a, lambda d: None)                    # (opening converts it)
        counts = {t: len(old_rows(b, t)) for t in ("students", "meetings", "contacts", "todos", "attempts")}
        self.bring(a, b)
        self.bring(b, a)
        one, two = ({k: {c: v for c, v in row.items() if c != "source_file"} for k, row in meaning(f / "organizer.db").items()}
                    for f in (a, b))                    # (the file that was missing there has another name now)
        self.assertEqual(one, two)
        names = [p for p, in self.rows(b, "problem_sets", "source_file") if "sheet" in (p or "")]
        self.assertTrue(names and all((b / p).read_bytes() == b"MATH,\n" for p in names), names)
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

    def deleted_there(self, a, b, text):
        """``a`` imports ``b``, which has deleted something: the text must stay within reach. And the check must notice
        by itself if the rule lets it go."""
        prepared = importing.prepare(a, self.export(b))
        with mock.patch.object(merge, "_seen", return_value=True), self.strictly(), \
                self.assertRaisesRegex(convert.NotConverted, "an entry is missing(.|\n)*What you can do"):
            importing.carry_out(prepared)
        done = importing.carry_out(prepared)
        done.holder.close()
        prepared.close()
        self.assertTrue(done.report.kept and not done.report.deleted)
        self.assertIn(text, [n for n, in self.rows(a, "meetings", "notes")] + [q.b for q in self.questions(a)])

    def test_a_text_that_waits_for_a_decision_keeps_its_entry(self):
        """Catches: a text that only this computer has going with a deletion on the other one, which never saw it: it
        waits under Differences here."""
        for number, delete in enumerate((lambda d: d.delete_meeting(self.session), lambda d: d.delete_student(self.ana))):
            a, b = (Path(shutil.copytree(self.a, self.tmp / f"{n}{number}")) for n in "ab")
            self.edit(a, lambda d: d.update_meeting(self.session, notes="only on a"))
            self.edit(b, lambda d: d.update_meeting(self.session, notes="b's, later"))
            self.bring(a, b)
            self.assertEqual([q.b for q in self.questions(a)], ["only on a"])
            self.edit(b, delete)
            with self.subTest(number):
                self.deleted_there(a, b, "only on a")
                self.assertEqual([q.b for q in self.questions(a)], ["only on a"])
                self.bring(b, a)                        # now b has seen it, and may delete it
                self.edit(b, delete)
                self.bring(a, b)
                self.assertEqual(self.rows(a, "meetings"), [])

    def test_a_decision_goes_with_the_entry_it_was_about(self):
        """Catches: a text in neither place: the other computer put it in use and then deleted the entry, which stays
        here, with the other text in use and this one still waiting."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.edit(self.b, lambda d: d.update_meeting(self.session, notes="from b, later"))
        self.both_ways()
        (q,) = self.questions(self.b)
        self.edit(self.b, lambda d: (importing.use_other(d, q.uid), d.delete_meeting(self.session)))
        self.edit(self.a, lambda d: d.update_meeting(self.session, title="new here"))
        for into, other in ((self.a, self.b), (self.b, self.a)):
            self.bring(into, other)
            self.assertEqual(self.rows(into, "meetings", "notes"), [("from b, later",)])
            self.assertEqual([q.b for q in self.questions(into)], ["from a"])

    def test_a_text_from_before_the_records_keeps_its_entry(self):
        """Catches: a text typed here before the records began going with a deletion on a computer that never had it. Which
        of the two random identities stays must not matter."""
        for first, second in (("0", "f"), ("f", "0")):
            a, b = (old_folders.make(self.tmp / f"{n}{first}", "13") for n in "ab")
            for folder, mark in ((a, first), (b, second)):
                with closing(sqlite3.connect(folder / "organizer.db")) as conn:
                    session, = conn.execute("SELECT MAX(id) FROM meetings WHERE meeting_at LIKE '2026-01%'").fetchone()
                    conn.execute("UPDATE meetings SET notes = ?, title = ? WHERE id = ?",
                                 (*(("a long text that only a has", "a title of a") if folder == a else ("", "")), session))
                    conn.commit()
                self.edit(folder, lambda d: None)               # (opening converts it)
                with closing(sqlite3.connect(folder / "organizer.db")) as conn:
                    conn.execute("UPDATE identity SET uid = ? || substr(uid, 2)", (mark,))
                    conn.commit()
            self.bring(a, b)
            self.edit(b, lambda d: d.delete_meeting(session))
            with self.subTest(first):
                self.deleted_there(a, b, "a long text that only a has")

    def test_an_old_text_is_not_replaced_by_one_who_never_saw_it(self):
        """Catches: a text from before the records going without a question, because the other computer knows ONE of the
        identities the entry has had."""
        for first, second in (("0", "f"), ("f", "0")):
            a, b = (old_folders.make(self.tmp / f"{n}{first}", "13") for n in "ab")
            for folder, mark in ((a, first), (b, second)):
                with closing(sqlite3.connect(folder / "organizer.db")) as conn:
                    session, = conn.execute("SELECT MAX(id) FROM meetings WHERE meeting_at LIKE '2026-01%'").fetchone()
                    conn.execute("UPDATE meetings SET notes = ? WHERE id = ?", ("only on a" if folder == a else "", session))
                    conn.commit()
                self.edit(folder, lambda d: None)
                with closing(sqlite3.connect(folder / "organizer.db")) as conn:
                    conn.execute("UPDATE identity SET uid = ? || substr(uid, 2)", (mark,))
                    conn.commit()
            self.bring(a, b)
            self.edit(b, lambda d: d.update_meeting(session, notes="typed on b"))
            self.bring(a, b)
            with self.subTest(first):
                self.assertEqual([q.b for q in self.questions(a)], ["only on a"])

    def test_two_old_texts_are_always_asked_about(self):
        """Catches: a text from before the records going without a question, because the other computer knows the entry
        (it met it in one of two copies, say) and holds another text from before the records."""
        a, b = (old_folders.make(self.tmp / n, "13") for n in ("old a", "old b"))
        for folder, text in ((a, "only on a"), (b, "only on b, and longer")):
            with closing(sqlite3.connect(folder / "organizer.db")) as conn:
                session, = conn.execute("SELECT MAX(id) FROM meetings WHERE meeting_at LIKE '2026-01%'").fetchone()
                conn.execute("UPDATE meetings SET notes = ? WHERE id = ?", (text, session))
                conn.commit()
            self.edit(folder, lambda d: None)
        who = "SELECT uid, id FROM identity WHERE tbl = 'meetings' AND row_key = ?"
        with closing(sqlite3.connect(a / "organizer.db")) as one, closing(sqlite3.connect(b / "organizer.db")) as two:
            two.execute("INSERT INTO aliases (uid, record) VALUES (?, ?)",
                        (one.execute(who, (session,)).fetchone()[0], two.execute(who, (session,)).fetchone()[1]))
            two.commit()
        for into, other in ((a, b), (b, a), (a, b)):
            self.bring(into, other)
            self.assertEqual([q.b for q in self.questions(into)], ["only on a"])        # (once)

    def entry_of_two_students(self):
        """The same old session under another student on each computer, each with an export from before they met."""
        def change(conn, name, session):
            first, second = [i for i, in conn.execute("SELECT id FROM students ORDER BY id LIMIT 2")]
            conn.execute("UPDATE meetings SET student_id = ? WHERE id = ?", (first if name == "a" else second, session))
        a, b, session = self.old_pair(change)
        who = "SELECT uid, id FROM identity WHERE tbl = 'meetings' AND row_key = ?"
        with closing(sqlite3.connect(a / "organizer.db")) as one, closing(sqlite3.connect(b / "organizer.db")) as two:
            two.execute("INSERT INTO aliases (uid, record) VALUES (?, ?)",
                        (one.execute(who, (session,)).fetchone()[0], two.execute(who, (session,)).fetchone()[1]))
            two.commit()
        return a, b, session

    def student_of(self, folder, session):
        return dict(self.rows(folder, "meetings", "id, student_id"))[session]

    def test_which_text_wins_does_not_change_with_another_entry(self):
        """Catches: two computers that refuse each other's data for good: which student an entry belongs to was chosen by how much
        is written in the students, so an edit of one of them between the two imports turned the choice round."""
        a, b, session = self.entry_of_two_students()
        before = self.copy(a, "before")
        both = {self.student_of(a, session), self.student_of(b, session)}
        with self.strictly():
            self.bring(a, b)
            loser, = both - {self.student_of(a, session)}
            self.edit(b, lambda d: d.update_student(loser, preferred_name="a long name " * 9))
            self.bring(b, before)
            for into, other in ((a, b), (b, a), (a, b)):
                self.bring(into, other)
            self.assertEqual(self.student_of(a, session), self.student_of(b, session))
            self.assertEqual(meaning(a / "organizer.db"), meaning(b / "organizer.db"))
            self.assertEqual([len([q for q in self.questions(f) if q.where == "Student"]) for f in (a, b)], [1, 1])

    def test_two_computers_that_chose_differently_get_free_again(self):
        """Catches: data of the earlier rule that stays stuck: each has the same question, about the other one's text."""
        a, b, session = self.entry_of_two_students()
        with self.strictly():
            self.bring(a, b)
            self.bring(b, a)
            with closing(sqlite3.connect(b / "organizer.db")) as conn:
                uid, unused = conn.execute("SELECT uid, unused FROM questions WHERE part = 'student_id'").fetchone()
                was = self.student_of(b, session)
                other, = conn.execute("SELECT row_key FROM identity WHERE uid = ?1 OR id = (SELECT record FROM aliases WHERE uid = ?1)",
                                      (json.loads(unused)["student_id"]["row"],)).fetchone()
                mine, = conn.execute("SELECT uid FROM identity WHERE tbl = 'students' AND row_key = ?", (was,)).fetchone()
                conn.execute("UPDATE meetings SET student_id = ? WHERE id = ?", (other, session))
                conn.execute("UPDATE questions SET unused = ? WHERE uid = ?", (json.dumps({"student_id": {"row": mine}}), uid))
                conn.commit()
            self.assertNotEqual(self.student_of(a, session), self.student_of(b, session))
            for n, student in enumerate((was, other)):          # (by the earlier rule this one then won)
                start = [self.copy(f, f"stuck {n} {f.name}") for f in (a, b)]
                self.edit(start[0], lambda d: d.update_student(student, preferred_name="a long name " * 9))
                again = [self.copy(f, f"again {f.name}") for f in start]
                for one, two in (start, again[::-1]):
                    self.bring(one, two)
                    self.bring(two, one)
                    self.assertEqual(self.student_of(one, session), self.student_of(two, session))
                    for f in (one, two):
                        (q,) = [q for q in self.questions(f) if q.where == "Student"]
                        self.assertNotEqual(q.a, q.b)

    def test_texts_decided_against_each_other_are_open_again(self):
        """Catches: a text in use that the person here had decided against, with nothing left to look at: each computer kept
        its own one of two, or another text than the other's waits there."""
        for decided, other, left in (("", "", ["two"]), ("kept", "kept", ["two"]), ("kept", "", ["two"])):
            side = two_computers.t2(self.a / "organizer.db")
            rec = next(r for r in side.live("todos")) if side.live("todos") else next(r for r in side.live("problem_sets"))
            part = "text" if rec.tbl == "todos" else "name"
            rec.row[part] = "one"
            ask = lambda text, d: side.ask(merge_data.Question("q", rec, None, part, json.dumps({part: text}), "", "", "", "", "", d))
            with self.subTest(f"{decided} {other}"):
                ask("one", decided)                     # (here: 'two' was in use, this is the one that waited)
                ask("two", other)
                self.assertEqual(sorted(json.loads(q.unused)[part] for q in side.questions if not q.decided), left)
                ask("three", "")
                self.assertIn("three", [json.loads(q.unused)[part] for q in side.questions if not q.decided])

    def test_an_overtaken_decision_of_either_computer(self):
        """Catches: three computers of which two refuse each other for good: one holds 'the other text was put in use', the
        other one still has the question, and the text put away is the one in use after the import."""
        def change(conn, name, session):
            conn.execute("UPDATE meetings SET notes = ? WHERE id = ?", ("only on a" if name == "a" else "on b and c, and longer", session))
        a, b, c, session = self.old_pair(change, "abc")
        with self.strictly():
            self.bring(b, a)
            self.bring(c, b)
            (q,) = [q for q in self.questions(b) if q.where == "Notes"]
            self.edit(b, lambda d: (importing.use_other(d, q.uid), d.delete_meeting(session)))
            self.bring(a, b, keep_deleted=True)
            for into, other in ((a, c), (c, a), (a, c)):
                self.bring(into, other)
                self.assertEqual(sorted({q.a, q.b} for q in self.questions(into) if q.where == "Notes"), [{"only on a", "on b and c, and longer"}])
            self.assertEqual(meaning(a / "organizer.db"), meaning(c / "organizer.db"))

    def test_three_computers_converted_by_themselves(self):
        """Catches: every student there twice on the third computer, because the entry of the second already has two identities
        that say the same."""
        a, b, c, _ = self.old_pair(lambda *_: None, "abc")
        count = len(self.rows(c, "students"))
        self.bring(b, a)
        self.bring(c, b)
        self.assertEqual(len(self.rows(c, "students")), count)

    def test_a_text_written_by_a_program_that_does_not_record(self):
        """Catches: a text gone without a word: an old version of the app wrote it here, and the other computer, which never saw
        it, typed over the one before."""
        a, b, session = self.old_pair(lambda *_: None)
        self.bring(a, b)
        self.bring(b, a)
        with closing(sqlite3.connect(a / "organizer.db")) as conn:
            conn.execute("UPDATE meetings SET notes = 'by an old version' WHERE id = ?", (session,))
            conn.commit()
        self.edit(b, lambda d: d.update_meeting(session, notes="typed on b"))      # (b has the same number for it)
        before = self.copy(a, "before")
        self.bring(a, b)
        self.bring(b, before)
        for folder in (a, b):
            self.assertIn(("typed on b",), self.rows(folder, "meetings", "notes"))
            self.assertEqual([q.b for q in self.questions(folder)], ["by an old version"])
        with closing(sqlite3.connect(a / "organizer.db")) as conn:
            conn.execute("DELETE FROM questions")
            conn.commit()
        self.assertIn("meetings.notes: a value is missing", merge_check.problems(*(f / "organizer.db" for f in (before, b, a))))

    def test_each_computer_deletes_another_copy_that_differs_in_a_detail(self):
        """Catches: a session with its notes gone on both computers: it was there twice, differing only in the date or the title,
        and each deleted another one. Or the two ending with different ones, or the person not told about the detail."""
        base = {"meeting_at": "2026-12-04 10:00", "notes": "twice", "title": "one"}
        for n, (detail, value, where) in enumerate((("meeting_at", "2026-12-05 10:00", "Date and time"), ("title", "x", "Title"),
                                                    ("duration_min", 50, "Length"), ("subject", "Math", "Subject"))):
            a, b = self.copy(self.a, f"a{n}"), self.copy(self.b, f"b{n}")
            one, two = self.edit(a, lambda d: [d.add_meeting(self.ben, **v) for v in (base, {**base, detail: value})])
            self.bring(b, a)
            self.assertEqual(self.rows(a, "meetings", "id, notes"), self.rows(b, "meetings", "id, notes"))      # (the same numbers)
            self.edit(a, lambda d: d.delete_meeting(one))
            self.edit(b, lambda d: d.delete_meeting(two))
            before = self.copy(a, f"before{n}")
            with self.subTest(detail), self.strictly():
                prepared = importing.prepare(a, self.export(b))
                self.assertIn("One of two copies stays", " ".join(h for h, _ in importing.preview(prepared)))
                with mock.patch.object(merge, "_copies", return_value=[]), self.assertRaisesRegex(convert.NotConverted, "nearly the same"):
                    importing.carry_out(prepared)
                prepared.close()
                for into, other in ((a, b), (b, before), (a, b), (b, a)):
                    self.bring(into, other)
                    self.assertEqual([x for x, in self.rows(into, "meetings", "notes")], ["first", "twice"])
                    self.assertEqual([q.where for q in self.questions(into)], [where])
                self.assertEqual(meaning(a / "organizer.db"), meaning(b / "organizer.db"))

    def test_the_rule_and_the_check_mean_the_same_details(self):
        """Catches: a detail added to merge.py's list only (or misspelt in one), so that good imports are refused or a lost copy
        isn't noticed."""
        side = two_computers.t2(self.a / "organizer.db")
        self.assertEqual({t: {tuple(d.split()) for d in details} for t, (details, _) in merge_check.NEARLY.items()},
                         {t: {side.parts[t][p] for p in parts} for t, parts in merge.DETAILS.items()})
        self.assertEqual({t: texts for t, (_, texts) in merge_check.NEARLY.items()}, merge.MAIN)
        for t, texts in merge.MAIN.items():
            self.assertLessEqual(set(texts), {c for columns in side.parts[t].values() for c in columns})

    def test_two_different_entries_deleted_one_on_each(self):
        """Catches: deleted entries back, because two that are only alike count as one that is there twice."""
        made = self.edit(self.a, lambda d: [d.add_todo("call the mother", self.ben), d.add_todo("call the father", self.ben),
                                            d.add_meeting(self.ben, meeting_at="2026-12-04 10:00"),
                                            d.add_meeting(self.ben, meeting_at="2026-12-05 10:00")])
        self.bring(self.b, self.a)
        for folder, n in ((self.a, 0), (self.b, 1)):
            self.edit(folder, lambda d: (d.delete_todo(made[n]), d.delete_meeting(made[2 + n])))
        self.both_ways()
        for folder in (self.a, self.b):
            self.assertEqual(self.rows(folder, "todos"), [])
            self.assertEqual(len(self.rows(folder, "meetings")), 1)

    def test_an_import_that_the_check_refuses_is_done_again_carefully(self):
        """Catches: two computers that can't exchange data any more because of a mistake in the rules nobody knows of yet: here a
        deletion that should not count, and a text replaced without a question. And that the other computer, for which the
        check finds nothing wrong, then ends up with something else."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="typed here"))
        self.edit(self.b, lambda d: d.delete_meeting(self.session))
        for wrong in ({"_seen": mock.Mock(return_value=True)}, {"_knows": mock.Mock(side_effect=itertools.cycle((False, True)))}):
            a, b = self.copy(self.a, f"a {len(wrong)} {next(iter(wrong))}"), self.copy(self.b, f"b {next(iter(wrong))}")
            if "_knows" in wrong:
                self.bring(b, a)
                self.edit(a, lambda d: d.update_meeting(self.session, notes="typed here, and more"))
                self.edit(b, lambda d: d.update_meeting(self.rows(b, "meetings", "id")[0][0], notes="b's, later"))
            with self.subTest(next(iter(wrong))):
                with mock.patch.multiple(merge, **wrong):
                    done = self.bring(a, b)
                self.assertIn(importing.CAREFUL, " ".join(done.notes))
                self.assertFalse(done.report.deleted)
                self.assertTrue([n for n, in self.rows(a, "meetings", "notes") if "typed here" in n]
                                + [q.b for q in self.questions(a) if "typed here" in q.b])
                for into, other in ((b, a), (a, b)):
                    self.assertEqual(self.bring(into, other).notes, [])
                self.assertEqual(meaning(a / "organizer.db"), meaning(b / "organizer.db"))

    def both_have_dee(self):
        """The same student made on both, with a session; each has imported the other. -> the question"""
        for folder in (self.a, self.b):
            self.edit(folder, lambda d: d.add_meeting(d.add_student(name="Dee Poe", preferred_name=folder.name),
                                                      meeting_at="2026-12-03 10:00", notes=f"dee on {folder.name}"))
        self.both_ways()
        (q,) = self.questions(self.a)
        return q

    def dees(self, folder):
        return sorted(n for n, in self.rows(folder, "students", "preferred_name") if n in ("a", "b"))

    def test_a_student_asked_about_can_be_deleted(self):
        """Catches: a deleted student back after every exchange, as long as 'the same student?' is open. But it stays with who
        has that question if the one who deleted it never saw it."""
        self.edit(self.a, lambda d: d.add_meeting(d.add_student(name="Dee Poe", preferred_name="a"), meeting_at="2026-12-03 10:00"))
        self.edit(self.b, lambda d: d.add_student(name="Dee Poe", preferred_name="b"))
        self.bring(self.a, self.b)
        never = Path(shutil.copytree(self.b, self.tmp / "never"))
        self.edit(never, lambda d: d.delete_student(3))
        kept = Path(shutil.copytree(self.a, self.tmp / "kept"))
        for into, other in ((kept, never), (never, kept)):
            prepared = importing.prepare(into, self.export(other))
            prepared.close()
            said = " ".join(heading for heading, _ in importing.preview(prepared))
            self.assertIn("Stays here" if into == kept else "Comes back here", said)
            self.bring(into, other)
            self.assertEqual(self.dees(into), ["a", "b"])
        self.bring(self.b, self.a)
        self.edit(self.a, lambda d: d.delete_student(dict(self.rows(self.a, "students", "preferred_name, id"))["b"]))
        for into, other in ((self.b, self.a), (self.a, self.b)):
            self.bring(into, other)
            self.assertEqual(self.dees(into), ["a"])

    def test_the_same_student_after_one_of_them_was_deleted(self):
        """Catches: what belonged to a student gone, or an import refused: one computer said 'same student', the other one had
        deleted one of the two."""
        q = self.both_have_dee()
        importing.same_student(self.a, q.uid).holder.close()
        for gone in "ab":
            a, b = (Path(shutil.copytree(f, self.tmp / f"{f.name} {gone}")) for f in (self.a, self.b))
            self.edit(b, lambda d: d.delete_student(dict(self.rows(b, "students", "preferred_name, id"))[gone]))
            old = Path(shutil.copytree(b, self.tmp / f"old {gone}"))
            for into, other in ((b, a), (a, old)):
                with self.subTest(gone=gone, into=into.name):
                    self.bring(into, other)
                    self.assertEqual(len(self.dees(into)), 1)
                    self.assertEqual({n for n, in self.rows(into, "meetings", "notes")}, {"first", "dee on a", "dee on b"})

    def test_joined_decided_deleted_and_back(self):
        """Catches: every later import refused: two students were joined, a text chosen and the student deleted, and one of the two
        came back from a computer that had only that one. A computer that has both, not joined, then asks the same question anew."""
        self.both_have_dee()
        third = Path(shutil.copytree(self.b, self.tmp / "third"))
        of = lambda f, name: next(i for i, n in self.rows(f, "students", "id, preferred_name") if n == name)
        self.edit(third, lambda d: d.delete_student(of(third, "a")))
        (q,) = self.questions(self.b)
        importing.same_student(self.b, q.uid).holder.close()
        (text,) = self.questions(self.b)
        self.assertEqual((text.a, text.b), ("b", "a"))          # (the later one is in use)
        self.edit(self.b, lambda d: (importing.use_other(d, text.uid), d.delete_student(of(self.b, "a"))))
        self.edit(third, lambda d: d.add_meeting(of(third, "b"), meeting_at="2026-12-05 10:00", notes="new"))
        for into, other in ((self.b, third), (self.a, self.b), (self.b, self.a)):
            self.bring(into, other)
            self.assertEqual(self.dees(into), ["b"])
            if into == self.a or other == self.a:
                self.assertEqual([q.b for q in self.questions(into)], ["a"])

    def test_each_computer_deletes_another_copy(self):
        """Catches: an entry that was there twice gone for good, because each computer deleted another copy of it; or a copy
        back that one computer deleted knowing that there was no other."""
        def twice(d):
            for _ in range(2):
                d.add_meeting(self.ben, meeting_at="2026-12-04 10:00", notes="twice")
        self.edit(self.a, twice)
        self.both_have_dee()
        twins = lambda f: [i for i, n in self.rows(f, "meetings", "id, notes") if n == "twice"]
        dee = lambda f, name: dict(self.rows(f, "students", "preferred_name, id"))[name]
        ways = {"a session": (lambda f, n: lambda d: d.delete_meeting(twins(f)[n]), lambda f: len(twins(f))),
                "maybe the same student": (lambda f, n: lambda d: d.delete_student(dee(f, "ab"[n])), lambda f: len(self.dees(f)))}
        for what, (delete, left) in ways.items():
            a, b, old = (Path(shutil.copytree(f, self.tmp / f"{what} {n}")) for n, f in zip(("a", "b", "old"), (self.a, self.b, self.a)))
            with self.subTest(what):
                for folder, n in ((a, 0), (b, 1), (old, 0)):
                    self.edit(folder, delete(folder, n))
                prepared = importing.prepare(a, self.export(b))
                self.assertIn("One of two copies stays", " ".join(h for h, _ in importing.preview(prepared)))
                with mock.patch.object(merge, "_copies", return_value=[]), self.strictly(), self.assertRaisesRegex(convert.NotConverted, "the last"):
                    importing.carry_out(prepared)
                prepared.close()
                for into, other in ((a, b), (b, old), (b, a), (a, b)):      # (crossed, then in turn)
                    self.bring(into, other)
                    self.assertEqual(left(into), 1)
                self.assertEqual(meaning(a / "organizer.db"), meaning(b / "organizer.db"))
                last = twins(a)[0] if what == "a session" else None
                if last:
                    self.edit(a, lambda d: d.delete_meeting(last))
                    self.bring(b, a)
                    self.assertEqual(left(b), 0)

    def test_three_students_that_may_be_the_same_each_side_deleted_others(self):
        """Catches: all three of a chain of students that may be the same gone for good, one side having deleted the first two,
        the other one the third; or such an import refused for no reason."""
        third = self.tmp / "c"
        self.edit(self.a, lambda d: d.add_student(name="Dee Poe", preferred_name="a"))
        shutil.copytree(self.a, third)
        for folder, name in ((self.b, "b"), (third, "c")):
            self.edit(folder, lambda d: d.add_student(name="Dee Poe", preferred_name=name))
        self.bring(self.a, self.b)
        self.bring(self.a, third)
        self.assertEqual(len(self.questions(self.a)), 2)                # a chain: a-b, and c with one of them
        dee = lambda f, name: dict(self.rows(f, "students", "preferred_name, id"))[name]
        other = Path(shutil.copytree(self.a, self.tmp / "a2"))
        self.edit(self.a, lambda d: (d.delete_student(dee(self.a, "a")), d.delete_student(dee(self.a, "b"))))
        self.edit(other, lambda d: d.delete_student(dee(other, "c")))
        mixed = lambda f: sorted(n for n, in self.rows(f, "students", "preferred_name") if n in ("a", "b", "c"))
        prepared = importing.prepare(self.a, self.export(other))
        with mock.patch.object(merge, "_copies", return_value=[]), self.strictly(), self.assertRaisesRegex(convert.NotConverted, "the last"):
            importing.carry_out(prepared)
        prepared.close()
        self.bring(self.a, other)
        self.bring(other, self.a)
        self.assertEqual(mixed(self.a), mixed(other))
        self.assertEqual(len(mixed(self.a)), 1)

    def test_the_same_parent_under_two_students_that_may_be_one(self):
        """Catches: a parent gone for good: there under each of two students that may be the same; one computer deleted one of
        the students, the other one the parent of the other."""
        for folder in (self.a, self.b):
            self.edit(folder, lambda d: self.contact(d, d.add_student(name="Dee Poe", preferred_name=folder.name), "Mother", "Pia Poe"))
        self.both_ways()
        of = lambda f, name: next(i for i, n in self.rows(f, "students", "id, preferred_name") if n == name)
        self.edit(self.a, lambda d: d.delete_student(of(self.a, "a")))
        self.edit(self.b, lambda d: (d.conn.execute("DELETE FROM contacts WHERE student_id = ?", (of(self.b, "b"),)), d.conn.commit()))
        self.both_ways()
        for folder in (self.a, self.b):
            self.assertEqual(self.dees(folder), ["b"])
            self.assertEqual([n for n, in self.rows(folder, "contacts", "name")].count("Pia Poe"), 1)

    def test_decided_on_both_and_deleted_on_one(self):
        """Catches: a deletion refused, because the two computers had decided differently about a text in the entry."""
        for folder, text in ((self.a, "from a"), (self.b, "from b, later")):
            self.edit(folder, lambda d: d.update_meeting(self.session, notes=text))
        self.both_ways()
        (q,) = self.questions(self.a)
        self.edit(self.a, lambda d: importing.keep_used(d, q.uid))
        self.edit(self.b, lambda d: (importing.use_other(d, q.uid), d.delete_meeting(self.session)))
        self.both_ways()
        for folder in (self.a, self.b):
            self.assertEqual(self.rows(folder, "meetings"), [])
        self.assertEqual(meaning(self.a / "organizer.db"), meaning(self.b / "organizer.db"))

    def test_a_decision_about_an_entry_that_went_and_came_back(self):
        """Catches: a text that waits here gone without a word: another computer had put it in use and deleted the entry, which
        then came back to it from a third one, with the other text."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.edit(self.b, lambda d: d.update_meeting(self.session, notes="from b, later"))
        third = Path(shutil.copytree(self.b, self.tmp / "third"))
        self.both_ways()
        (q,) = self.questions(self.b)
        self.edit(self.b, lambda d: (importing.use_other(d, q.uid), d.delete_meeting(self.session)))
        self.edit(third, lambda d: d.update_meeting(self.session, title="new there"))
        self.bring(self.b, third)
        self.assertEqual(self.rows(self.b, "meetings", "notes"), [("from b, later",)])
        for into, other in ((self.a, self.b), (self.b, self.a)):
            self.bring(into, other)
            self.assertEqual([q.b for q in self.questions(into)], ["from a"])

    def test_which_identity_and_which_mark_come_first(self):
        """Catches: the mark of a choice giving way to 'from before the records', or an old entry that takes on the
        identity of a new one, so that its texts count as typed later."""
        side = two_computers.t2(self.a / "organizer.db")
        for old, new in (("a", "b"), ("b", "a")):
            for swap in (False, True):
                recs = [merge_data.Rec("todos", old, evidence=(1, "", "x")), merge_data.Rec("todos", new, made=merge_data.Stamp("w", 1))]
                recs = recs[::-1] if swap else recs
                merge._unify(side, *recs)
                self.assertEqual((recs[0].uid, recs[0].made, set(recs[0].others)), (old, None, {new}))
        self.assertTrue(merge._newer(merge_data.Stamp("0", 1), merge_data.Stamp(merge_data.OLD + "x", 0)))

    def test_a_student_asked_about_is_deleted_on_one(self):
        """Catches: an import refused, because 'are these the same student?' names the two in another order there."""
        for folder in (self.a, self.b):
            self.edit(folder, lambda d: d.add_student(name="Dee Poe"))
        self.both_ways()
        with closing(sqlite3.connect(self.a / "organizer.db")) as conn:
            conn.execute("UPDATE questions SET record = other, other = record")     # (both can ask it by themselves)
            uid, key = conn.execute("SELECT i.uid, i.row_key FROM questions q JOIN identity i ON i.id = q.record").fetchone()
            conn.commit()
        with closing(sqlite3.connect(self.b / "organizer.db")) as conn:
            there, = conn.execute("SELECT row_key FROM identity WHERE uid = ?", (uid,)).fetchone()
        self.edit(self.a, lambda d: d.delete_student(key))
        self.edit(self.b, lambda d: d.update_student(there, preferred_name="Deedee"))
        self.bring(self.a, self.b)
        self.assertEqual(len(self.questions(self.a)), 1)

    def test_an_entry_made_on_both_and_deleted_on_one(self):
        """Catches: an import refused, or a text marked as typed by the other computer, because an entry that stays took on
        the identity of the one deleted there."""
        def made(d):
            d.conn.execute("INSERT INTO subjects (name) VALUES ('Math')")
            d.conn.commit()

        def gone(d):
            d.conn.execute("DELETE FROM subjects WHERE name = 'Math'")
            d.conn.commit()
        for folder, mark in ((self.a, "f"), (self.b, "0")):
            self.edit(folder, made)
            with closing(sqlite3.connect(folder / "organizer.db")) as conn:
                conn.execute("UPDATE identity SET uid = ? || substr(uid, 2) WHERE tbl = 'subjects'", (mark,))
                conn.commit()
        self.bring(self.b, self.a)
        self.edit(self.b, gone)
        self.edit(self.a, lambda d: (d.conn.execute("INSERT INTO student_subjects (student_id, subject_id) SELECT ?, id FROM subjects "
                                                    "WHERE name = 'Math'", (self.ana,)), d.conn.commit()))
        self.bring(self.a, self.b)
        self.assertEqual(self.rows(self.a, "subjects", "name").count(("Math",)), 1)

    def test_an_edit_keeps_what_the_other_computer_deleted(self):
        """Catches: a text typed here going with a deletion on a computer that had only seen the one before it."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="typed here"))
        self.edit(self.b, lambda d: d.delete_meeting(self.session))
        self.deleted_there(self.a, self.b, "typed here")

    def test_a_role_changed_there_and_given_to_another_here(self):
        """Catches: an import refused, because a role that was changed on purpose then had to give way to another one."""
        self.edit(self.a, lambda d: d._update("contacts", self.mother, {"role": "counselor"}))
        self.edit(self.b, lambda d: self.contact(d, self.ana, "Counselor", "Amy Lee", "counselor"))
        self.bring(self.b, self.a)
        self.assertEqual(sorted(r for r, in self.rows(self.b, "contacts", "role")), ["", "", "counselor"])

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


    def test_an_old_entry_can_be_deleted_once_both_have_seen_it(self):
        """Catches: an import refused for no reason, or a deletion that never carries over. Both converted the same
        old data; one took the other's new name over, and then the other, which never saw that one's, deleted the entry."""
        first, second = (old_folders.make(self.tmp / f"old {n}", "13") for n in "ab")
        self.edit(first, lambda d: d.rename_subject(3, "Renamed"))
        self.edit(second, lambda d: None)
        self.bring(second, first)
        self.edit(first, lambda d: d.delete_subject(3))
        self.bring(second, first)
        self.assertIn(("Renamed",), self.rows(second, "subjects", "name"))
        self.bring(first, second)                       # (comes back: now seen)
        (again,) = [i for i, name in self.rows(first, "subjects", "id, name") if name == "Renamed"]
        self.edit(first, lambda d: d.delete_subject(again))
        self.bring(second, first)
        self.assertNotIn(("Renamed",), self.rows(second, "subjects", "name"))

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

    def test_a_file_that_is_missing_there_never_shows_another_one(self):
        """Catches: an entry whose file didn't come along opening a file of the same name here; and one whose name is
        written with other capitals or accents in the data taken for missing, or it staying missing once its file comes."""
        for name in ("sheet two.csv", "Z\u00f6e.csv"):
            (self.a / "problem_files" / name).write_bytes(b"of a")
        (self.b / "problem_files" / "Z\u00f6e.csv").write_bytes(b"of b")
        wanted = {"gone": ("problem_files/Sheet two.csv", None), "away": ("../a/problem_files/sheet two.csv", None),
                  "old folder": ("sheets.csv", None), "accent": ("problem_files/Zo\u0308e.csv", b"of b"),
                  "capitals": ("problem_files/z\u00f6e.CSV", b"of b")}
        (self.b / "sheets.csv").write_bytes(b"not where files belong")
        (self.a / "sheets.csv").write_bytes(b"of a")
        self.edit(self.b, lambda d: [d.add_problem_set(n, source_file=path) for n, (path, _) in wanted.items()])
        missing = self.edit(self.b, exchange.missing_files)
        self.assertEqual(sorted(missing), sorted(p for p, data in wanted.values() if data is None))

        def shown():
            paths = dict(self.rows(self.a, "problem_sets", "name, source_file"))
            return {n: f.read_bytes() if (f := self.a / paths[n]).is_file() else None for n in wanted}
        self.bring(self.a, self.b)
        self.assertEqual(shown(), {n: data for n, (_, data) in wanted.items()})
        upload = self.tmp / "sheets (missing).csv"
        upload.write_bytes(b"new")
        self.assertIn((f"problem_files/{upload.name}",), self.rows(self.a, "problem_sets", "source_file"))
        new = self.edit(self.a, lambda d: d.copy_problem_file(upload))
        self.assertNotIn((new,), self.rows(self.a, "problem_sets", "source_file"))      # (nor a file uploaded later)
        (self.b / "problem_files" / "Sheet two.csv").write_bytes(b"found again")
        self.bring(self.a, self.b)
        self.assertEqual(shown()["gone"], b"found again")

    def test_a_file_never_lands_under_the_name_of_a_missing_one(self):
        """Catches: an entry here whose file is missing opening the file of another entry that came with an import."""
        for folder in (self.a, self.b):
            def add(d):
                (folder / "problem_files" / "Work.csv").write_text(folder.name)
                d.add_problem_set(f"of {folder.name}", source_file="problem_files/Work.csv")
            self.edit(folder, add)
        (self.b / "problem_files" / "Work.csv").unlink()
        self.bring(self.b, self.a)
        files = dict(self.rows(self.b, "problem_sets", "name, source_file"))
        self.assertEqual((self.b / files["of a"]).read_text(), "a")
        self.assertEqual(files["of b"], "problem_files/Work.csv")
        self.assertFalse((self.b / files["of b"]).exists())

    def test_a_lost_or_changed_file_name_is_noticed(self):
        """Catches: the check letting an entry through that lost the name of its file or got that of another one: it once took
        every difference of a file's name for 'the same file, called something else here'."""
        def change(conn, name, session):
            conn.execute("UPDATE problem_sets SET source_file = 'problem_files/same.csv' WHERE id = (SELECT MIN(id) FROM problem_sets)")
        a, b, _ = self.old_pair(change)
        for folder in (a, b):
            (folder / "problem_files").mkdir(exist_ok=True)
            (folder / "problem_files" / "same.csv").write_text(folder.name)
        before, file = self.copy(a, "before") / "organizer.db", self.export(b)
        prepared = importing.prepare(a, file)
        importing.carry_out(prepared).holder.close()
        theirs, good = prepared.exported.database, a / "organizer.db"
        self.addCleanup(prepared.close)
        self.assertEqual(merge_check.problems(before, theirs, good, prepared.places), [])
        for sql in ("UPDATE problem_sets SET source_file = ''", "DELETE FROM questions WHERE part = 'source_file'",
                    "UPDATE problem_sets SET source_file = 'problem_files/other.csv' WHERE source_file > ''",
                    "UPDATE updates SET pdf_file = ''"):
            bad = self.tmp / "bad.db"
            shutil.copy(good, bad)
            with closing(sqlite3.connect(bad)) as conn:
                self.assertGreater(conn.execute(sql).rowcount, 0)
                conn.commit()
            with self.subTest(sql):
                self.assertTrue(merge_check.problems(before, theirs, bad, prepared.places))

    def test_what_only_a_file_or_template_is_new(self):
        """Catches: 'There is nothing new in this file' with a file or email template in it that isn't here, also after an
        import that could not bring the templates."""
        self.edit(self.b, lambda d: (d.add_todo("x"), d.set_templates([{"name": "n", "text": "b's"}])))
        with mock.patch.object(importing, "_bring_words", side_effect=OSError(28, "full")):
            self.bring(self.a, self.b)
        for add in (lambda: None, lambda: (self.b / "updates" / "new.pdf").parent.mkdir(exist_ok=True) or
                    (self.b / "updates" / "new.pdf").write_bytes(b"pdf")):
            add()
            file = self.export(self.b)
            for new in (True, False):
                prepared = importing.prepare(self.a, file)
                self.assertTrue(prepared.report.known)
                self.assertEqual(prepared.nothing_new, not new)
                self.assertEqual(any("emplates" in h or h.startswith("Files") for h, _ in importing.preview(prepared)), new)
                importing.carry_out(prepared).holder.close()
                prepared.close()

    def test_a_file_that_comes_along_is_compared_with_its_source(self):
        """Catches: a copy that came out different (a full or failing disk, a virus scanner) put in the data folder as
        if it were the file, and the entry pointing at it."""
        def work(d):
            (d.data_dir / "problem_files" / "new.csv").write_text("the real text")
            d.add_problem_set("New", source_file="problem_files/new.csv")
        self.edit(self.b, work)
        prepared = importing.prepare(self.a, self.export(self.b))
        real = shutil.copyfile

        def spoiled(source, to):
            real(source, to)
            with open(to, "ab") as f:
                f.write(b"!")
            return to
        with mock.patch.object(importing.shutil, "copyfile", spoiled), self.assertRaises(convert.NotConverted):
            importing.carry_out(prepared)
        prepared.close()
        self.assertEqual(sorted(p.name for p in (self.a / "problem_files").iterdir()), ["sheet.csv"])
        self.assertEqual(len(self.rows(self.a, "problem_sets")), 1)

    def test_the_kept_copies_of_the_email_templates_are_compared_and_written_to_the_disk(self):
        """Catches: a kept copy of the templates (what an undo puts back) that is cut short or different, or lost in a power
        cut, with nobody told; the same for the copy kept when undoing."""
        self.edit(self.a, lambda d: d.set_templates([{"name": "Weekly", "text": "a"}]))
        self.edit(self.b, lambda d: d.set_templates([{"name": "Only b", "text": "o"}]))
        real, kept = convert.save_to_disk, "update_templates.json"
        flushed = []

        def flush(path):
            flushed.append((Path(path).name, sorted(p.name for p in (self.a / "backups").glob(f"before-*-{kept}"))))
            real(path)
        with mock.patch.object(convert, "save_to_disk", flush):
            self.bring(self.a, self.b)
            (name,) = (self.a / "backups").glob(f"before-import-*-{kept}")
            self.assertEqual(json.loads(name.read_text(encoding="utf-8")), [{"name": "Weekly", "text": "a"}])
            self.assertTrue(any(n.endswith(".part") and not names for n, names in flushed))      # the file, before it was named
            self.assertIn(("backups", [name.name]), flushed)                                    # and the folder after
            flushed.clear()
            importing.undo(self.a).holder.close()
            self.assertIn(("backups", sorted(p.name for p in (self.a / "backups").glob(f"before-*-{kept}"))), flushed)
        # one that comes out different is never left, and what is ours is not touched
        shutil.rmtree(self.a / "backups")
        (self.a / "backups").mkdir()
        shutil.copy(self.b / kept, self.tmp / "b.json")
        real_copy = shutil.copyfile

        def spoiled(source, to):
            real_copy(source, to)
            with open(to, "ab") as f:
                f.write(b" ")
            return to
        self.edit(self.b, lambda d: d.set_templates([{"name": "Newer b", "text": "n"}]))
        with mock.patch.object(importing.shutil, "copyfile", spoiled):
            done = self.bring(self.a, self.b)
        self.assertTrue(any("could not be brought over" in n for n in done.notes), done.notes)
        self.assertEqual([t["name"] for t in self.edit(self.a, lambda d: d.get_templates())], ["Weekly"])
        self.assertEqual(list((self.a / "backups").glob(f"before-import-*-{kept}")), [])

    def test_places_for_files_need_no_tables(self):
        """Catches: a crash (no such table) when the data folder holds a database without the tables that name files: an empty
        or unfinished one. Found by a window test that gave the import window a folder with no data."""
        empty = self.tmp / "empty"
        empty.mkdir()
        places = importing.Places(empty, {})
        self.assertEqual(places.at, {})
        sqlite3.connect(empty / "organizer.db").close()
        with closing(sqlite3.connect(empty / "organizer.db")) as conn:
            conn.execute("CREATE TABLE problem_sets (id INTEGER, source_file TEXT)")
            conn.execute("INSERT INTO problem_sets VALUES (1, 'problem_files\\x.csv')")
            conn.commit()
        self.assertIn("problem_files/x.csv", importing._named_files(empty / "organizer.db"))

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
        self.edit(self.a, lambda d: d.set_templates([{"name": "Weekly", "text": "a"}]))
        self.edit(self.b, lambda d: (d.delete_student(self.ben), d.set_templates([{"name": "New", "text": "b"}])))
        for folder in (self.a, self.b):
            self.edit(folder, lambda d: d.update_meeting(self.session, notes=folder.name))
        before = meaning(self.a / "organizer.db")
        self.bring(self.a, self.b)
        (q,) = self.questions(self.a)
        after = [("B", 0)]
        for change in (lambda d: d.add_todo("after it"), lambda d: importing.keep_used(d, q.uid),
                       lambda d: d.set_templates([{"name": "Weekly", "text": "changed since"}])):
            self.edit(self.a, change)
            last = self.edit(self.a, lambda d: importing.last_import(d.conn, self.a))
            after.append((last.computer, last.since))
        self.assertEqual(after[1:], [("B", 1), ("B", 2), ("B", 3)])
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
        with closing(sqlite3.connect(self.a / "organizer.db", isolation_level=None)) as conn, \
                mock.patch.object(convert, "BUSY_SECONDS", .1):
            conn.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(convert.NotConverted, "using the data"):
                importing.carry_out(prepared)
        prepared.close()


def old_rows_of(path, table) -> int:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


class Checker(Case):
    def test_one_of_two_entries_that_are_the_same_was_edited(self):
        """Catches: an import or 'Same student' refused for no reason: the same student twice from before the records, one
        of them edited since. Or the other one's text gone without a word, as if it had been typed over too."""
        old = old_folders.make(self.tmp / "old", "13")
        with closing(sqlite3.connect(old / "organizer.db")) as conn:
            conn.executemany("INSERT INTO students (name, preferred_name, created_at) VALUES ('Dee Poe', 'Dee', ?)", [("1",), ("2",)])
            conn.commit()
        one, two = [i for i, name in self.edit(old, lambda d: [tuple(r) for r in d.conn.execute(
            "SELECT id, name FROM students")]) if name == "Dee Poe"]
        self.edit(old, lambda d: d.update_student(two, preferred_name="Deedee"))
        before, after = old / "organizer.db", self.tmp / "after.db"
        shutil.copy(before, after)
        with closing(sqlite3.connect(after, isolation_level=None)) as conn:
            side = merge_data.Side(conn)
            merge.join(side, *[r for r in side.live("students") if r.key in (one, two)], [])
            merge.tidy(side, [])
            side.save(conn)
        self.assertEqual(merge_check.problems(before, None, after), [])
        with closing(sqlite3.connect(after)) as conn:
            self.assertEqual([json.loads(u)["preferred_name"] for u, in conn.execute("SELECT unused FROM questions WHERE part = 'preferred_name'")],
                             ["Dee"])
            conn.execute("DELETE FROM questions")
            conn.commit()
        self.assertIn("students.preferred_name: a value is missing", merge_check.problems(before, None, after))

    def test_a_text_typed_again_as_it_first_was(self):
        """Catches: the check taking a text for one that was typed over, because an earlier change began with the same."""
        a, b = (old_folders.make(self.tmp / f"old {n}", "13") for n in "ab")
        with closing(dbm.Database(a)) as db:
            session, was = db.conn.execute("SELECT id, notes FROM meetings WHERE meeting_at LIKE '2026-01%' AND notes > ''").fetchone()
            db.update_meeting(session, notes="for a moment")
            db.update_meeting(session, notes=was)
        with closing(sqlite3.connect(b / "organizer.db")) as conn:
            conn.execute("UPDATE meetings SET notes = 'b began with this' WHERE id = ?", (session,))
            conn.commit()
        self.edit(b, lambda d: d.update_meeting(session, notes="b's, later"))
        paths, before = [f / "organizer.db" for f in (a, b)], self.tmp / "before.db"
        shutil.copy(paths[0], before)
        self.bring(a, b)
        self.assertEqual([q.b for q in self.questions(a)], [was])
        with closing(sqlite3.connect(paths[0])) as conn:
            conn.execute("DELETE FROM questions")
            conn.commit()
        self.assertIn("meetings.notes: a value is missing", merge_check.problems(before, paths[1], paths[0]))

    def test_planted_mistakes_in_what_was_there_before_are_found(self):
        """Catches: the check letting through a difference that moved to another entry or was decided by nobody, or a
        deletion that no longer says whose it was."""
        self.edit(self.a, lambda d: d.update_meeting(self.session, notes="from a"))
        self.edit(self.b, lambda d: (d.update_meeting(self.session, notes="from b"), d.delete_student(self.ben)))
        self.bring(self.a, self.b)
        paths = [f / "organizer.db" for f in (self.a, self.b)]
        self.assertEqual(merge_check.problems(*paths, paths[0]), [])
        for sql in ("UPDATE questions SET decided = 'kept'", "UPDATE questions SET record = record + 1",
                    "UPDATE questions SET unused = '{}'", "UPDATE identity SET deleted_writer = 1, deleted_n = 1 WHERE deleted_at > ''"):
            bad = self.tmp / "bad.db"
            shutil.copy(paths[0], bad)
            with closing(sqlite3.connect(bad)) as conn:
                conn.execute("INSERT OR IGNORE INTO writers (id, uid, computer, started, last) VALUES (99, 'x', 'x', 'x', 9)")
                self.assertGreater(conn.execute(sql.replace("= 1,", "= 99,")).rowcount, 0)
                conn.commit()
            with self.subTest(sql):
                self.assertTrue(merge_check.problems(*paths, bad))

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
                    "DELETE FROM aliases; DELETE FROM identity WHERE tbl = 'todos'",
                    "UPDATE questions SET decided = 'kept'",
                    "DELETE FROM field_changes", "UPDATE field_changes SET writer = (SELECT MIN(id) FROM writers), n = 1",
                    "UPDATE identity SET writer = (SELECT MIN(id) FROM writers), n = 1 WHERE tbl = 'todos'"):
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
