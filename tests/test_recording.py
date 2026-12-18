"""Who is who and what changed (student_organizer/recording.py): every row has a permanent identity, and
every change and deletion is recorded by the database itself. All data is made up."""

import hashlib
import re
import shutil
import sqlite3
from contextlib import closing
from unittest import mock

from student_organizer import contacts, recording
from student_organizer import db as dbm
from tests import old_folders
from tests.helpers import PROJECT_ROOT, QuickDisk, all_tables
from tests.test_convert import Case


def live(conn) -> dict:
    """{(table, key): uid} of the rows that are there."""
    return {(r[0], r[1]): r[2] for r in conn.execute(
        "SELECT tbl, row_key, uid FROM identity WHERE deleted_at IS NULL")}


def changes(conn) -> dict:
    """{(table, key, part): (writer, n)}"""
    return {tuple(r[:3]): tuple(r[3:]) for r in conn.execute(
        "SELECT i.tbl, i.row_key, f.part, f.writer, f.n FROM field_changes f JOIN identity i ON i.id = f.record")}


def everything(conn) -> list:
    return [tuple(r) for t in recording.OURS for r in conn.execute(f"SELECT * FROM {t} ORDER BY rowid")]


class Recorded(QuickDisk, Case):
    def filled(self, version="late 14"):
        """Every table filled, opened (so converted) once."""
        db = self.open_db(self.old(version))
        db.conn.execute("PRAGMA foreign_keys = OFF")        # (the made-up folders have orphans)
        # (a typed note: no old version has any)
        db.save_typed_note(db.conn.execute("SELECT id FROM students").fetchone()[0], "Made-up typed note", "")
        return db

    def test_every_column_of_every_table_is_recorded(self):
        """Catches: a table or column added to the app without its changes being recorded; a change that
        is only in capitals, spaces or kind going unseen; or one recorded under the wrong name."""
        db = self.filled()
        self.assertEqual(set(dbm.RECORDED) | set(recording.OURS), all_tables(db.conn))
        for table in dbm.RECORDED:
            keys, columns = recording._columns(db.conn, table)
            parts = recording.parts_of(db.conn, table)
            self.assertEqual(sorted(c for p in parts.values() for c in p), sorted(columns))
            for part, together in parts.items():
                for column in together:
                    with self.subTest(table=table, column=column):
                        rowid, value = db.conn.execute(f"SELECT rowid, {column} FROM {table} LIMIT 1").fetchone()
                        new = value.swapcase() + " " if isinstance(value, str) and value.strip() else 4321
                        if (table, column) == ("contacts", "role"):
                            new = "made up"
                        db.conn.execute("DELETE FROM field_changes")
                        db.conn.execute(f"UPDATE {table} SET {column} = ? WHERE rowid = ?", (new, rowid))
                        self.assertEqual([(t, p) for t, _, p in changes(db.conn)], [(table, part)])

    def test_columns_another_tool_added_do_not_stop_the_app(self):
        """Catches: data that converts and then can't be opened, because somebody added a column whose name
        needs quotes; or its changes not being recorded."""
        folder = self.old("13")
        names = ["shoe size", "order", 'a "b"', "it's"]
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            for name in names:
                conn.execute(f"ALTER TABLE todos ADD COLUMN {recording.quoted(name)} TEXT DEFAULT 'x'")
        db = self.open_db(folder)
        for name in names:
            db.conn.execute(f"UPDATE todos SET {recording.quoted(name)} = 'y' WHERE id = 3")
        self.assertEqual({p for _, _, p in changes(db.conn)}, set(names))

    def test_columns_that_only_make_sense_together_are_one_part(self):
        """Catches: a text recorded apart from its formatting, or a time from its zone, so that combining
        could take one from each computer."""
        db = self.open_db()
        for table in dbm.RECORDED:
            parts = {c: p for p, together in recording.parts_of(db.conn, table).items() for c in together}
            for column in parts:
                if column.endswith("_rich"):
                    self.assertEqual(parts[column], parts[column.removesuffix("_rich")])
                if column == "utc_offset":
                    self.assertEqual(parts[column], parts[dbm.TIMES[table]])
        self.assertEqual(recording.parts_of(db.conn, "students")["name"], ("name", "first_name", "last_name"))

    def test_new_rows_changes_and_deletions_in_order(self):
        """Catches: a row without an identity, two with the same, a number given out twice, or a save that
        changed nothing being recorded."""
        db = self.open_db()
        sid = db.add_student(name="Made-up Ana", active=1)
        mid = db.add_meeting(sid, meeting_at="2026-12-01 10:00", title="One", notes="a")
        identity = live(db.conn)
        self.assertEqual(len(set(identity.values())), len(identity))
        was = everything(db.conn)
        db.update_meeting(mid, meeting_at="2026-12-01 10:00", title="One", notes="a")
        self.assertEqual(everything(db.conn), was)
        db.update_meeting(mid, title="Two", notes="b")
        db.update_meeting(mid, title="Three")
        got = changes(db.conn)
        self.assertEqual(set(got), {("meetings", mid, "title"), ("meetings", mid, "notes")})
        self.assertGreater(got["meetings", mid, "title"], got["meetings", mid, "notes"])
        numbers = [r[0] for r in db.conn.execute("SELECT n FROM identity WHERE n IS NOT NULL")] + [
            n for _, n in got.values()]
        self.assertEqual(len(set(numbers)), len(numbers))
        self.assertEqual(db.conn.execute("SELECT COUNT(*), last FROM writers").fetchone()[:], (1, max(numbers)))
        self.assertEqual(live(db.conn), identity)

    def test_deleting_a_student_records_everything_that_goes_with_it(self):
        """Catches: rows the database deletes by itself (contacts, sessions, links) not recorded as deleted,
        or their changes kept for ever."""
        db = self.open_db()
        ana, ben = (db.add_student(name=n, active=1) for n in ("Made-up Ana", "Made-up Ben"))
        db.add_name("subject", "Made-up subject")
        for sid in (ana, ben):
            db.set_student_contacts(sid, [{"relationship": "Mother", "name": "Pat"}])
            mid = db.add_meeting(sid, meeting_at="2026-12-01 10:00")
            db.update_meeting(mid, title="x")
            db.add_todo("Call", sid)
            db.set_student_names("subject", sid, ["Made-up subject"])
        before = live(db.conn)
        db.delete_student(ana)
        after = live(db.conn)
        rows = {(t, r[0]) for t in dbm.RECORDED for r in db.conn.execute(
            f"SELECT {recording._key('r', recording._columns(db.conn, t)[0])} FROM {t} r")}
        self.assertEqual(set(after), rows)
        self.assertFalse(recording.incomplete(db.conn, dbm.RECORDED))
        self.assertEqual(after, {k: v for k, v in before.items() if k in after})
        self.assertEqual({k[0] for k in set(before) - set(after)} - {"todos"},
                         {"students", "contacts", "meetings", "student_subjects"})
        self.assertNotIn(1, [k[1] for k in changes(db.conn) if k[0] == "meetings"])

    def test_a_link_taken_away_and_made_again_is_a_new_one(self):
        """Catches: every save of a student's subjects or tags counting as deleting and adding all of
        them; or a link that was taken away coming back as the old one."""
        db = self.open_db()
        sid = db.add_student(name="Made-up Ana", active=1)
        for name in ("One", "Two"):
            db.add_name("subject", name)
        db.set_student_names("subject", sid, ["One", "Two"])
        first = live(db.conn)
        was = everything(db.conn)
        db.set_student_names("subject", sid, ["Two", "One"])
        self.assertEqual(everything(db.conn), was)
        db.set_student_names("subject", sid, ["Two"])
        db.set_student_names("subject", sid, ["One", "Two"])
        self.assertEqual(db.get_student_names("subject", sid), ["One", "Two"])
        changed = {k for k, uid in live(db.conn).items() if first.get(k) != uid}
        self.assertEqual(len(changed), 1)

    def test_contacts_stay_the_same_through_saving_renaming_and_swapping_roles(self):
        """Catches: contacts getting a new identity at every save; or somebody new taking over another's
        identity because the role or the name fits."""
        db = self.open_db()
        sid, other = (db.add_student(name=n, active=1) for n in ("Made-up Ana", "Made-up Ben"))
        mom = {"relationship": "Mother", "name": "Pat", "email": "", "phone": "", "role": dbm.ROLE_PRIMARY}
        dad = {"relationship": "Father", "name": "Lee", "email": "", "phone": "", "role": ""}
        db.set_student_contacts(sid, [mom, dad])
        db.set_student_contacts(other, [mom])

        def who(student=sid):
            uid = live(db.conn)
            return {r["name"]: (uid["contacts", r["id"]], r["role"]) for r in db.list_contacts(student)}
        first, was = who(), everything(db.conn)
        form = contacts.split_contacts(contacts.as_dicts(db.list_contacts(sid)))
        db.set_student_contacts(sid, contacts.join_contacts(*form))         # as the form saves it
        db.set_student_contacts(sid, [mom, dad])                            # without saying which is which
        self.assertEqual(everything(db.conn), was)
        db.conn.execute("UPDATE contacts SET phone = NULL")                 # (as an older version left it)
        db.conn.commit()
        was = everything(db.conn)
        db.set_student_contacts(sid, contacts.join_contacts(*form))
        self.assertEqual(everything(db.conn), was)
        form[0]["name"], form[2][0]["name"] = "Patty", "Leo"
        db.set_student_contacts(sid, contacts.join_contacts(*form))
        self.assertEqual([who()[n][0] for n in ("Patty", "Leo")], [first[n][0] for n in ("Pat", "Lee")])
        pat, lee = contacts.as_dicts(db.list_contacts(sid))
        db.set_student_contacts(sid, [dict(lee, role=dbm.ROLE_PRIMARY), dict(pat, name="Patricia", role="")])
        self.assertEqual(who(), {"Patricia": (first["Pat"][0], ""), "Leo": (first["Lee"][0], dbm.ROLE_PRIMARY)})
        theirs = db.list_contacts(other)[0]["id"]
        db.set_student_contacts(sid, [dict(mom, name="Sam", id=theirs), dict(dad, role="")])
        self.assertNotIn(who()["Sam"][0], [first["Pat"][0], first["Lee"][0], who(other)["Pat"][0]])
        self.assertEqual([r["name"] for r in db.list_contacts(other)], ["Pat"])

    def test_an_undone_save_leaves_no_record_and_recording_goes_on(self):
        """Catches: a record of something that was never saved; or recording that stops for the rest of
        the opening after a save was undone (also if that was the very first one)."""
        db = self.open_db()
        for _ in range(2):
            was = everything(db.conn)
            db.conn.execute("INSERT INTO todos (text, created_at) VALUES ('x', 'x')")
            db.conn.rollback()
            self.assertEqual(everything(db.conn), was)
            tid = db.add_todo("Call")
            self.assertIn(("todos", tid), live(db.conn))

    def test_the_id_of_a_row_cannot_change(self):
        """Catches: code that gives a row another id, which would leave its identity with nobody."""
        db = self.open_db()
        db.add_todo("Call")
        with self.assertRaises(sqlite3.IntegrityError):
            db.conn.execute("UPDATE todos SET id = 99")
        db.conn.rollback()

    def test_nothing_is_replaced_behind_the_records_back(self):
        """Catches: 'INSERT OR REPLACE', whose hidden deletion the database does not report."""
        for path in (PROJECT_ROOT / "student_organizer").glob("*.py"):
            sql = re.findall(r"(?i)(?:insert|update)\s+or\s+replace\s+into|[\"']\s*replace\s+into",
                             path.read_text(encoding="utf-8"))
            self.assertEqual(sql, [], path.name)


class TwoComputers(QuickDisk, Case):
    def writers(self, folder) -> set:
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            return {r[0] for r in conn.execute("SELECT uid FROM writers")}

    def test_a_copied_folder_and_a_restored_backup_count_as_somebody_else(self):
        """Catches: two copies of a folder, on two computers or the same one, giving the same mark to
        different changes; or an opening that changes nothing being recorded."""
        here, there = self.tmp / "here", self.tmp / "there"
        db = dbm.Database(here)
        db.add_todo("Both have this")
        shared = live(db.conn)
        db.close()
        shutil.copytree(here, there)
        for folder in (here, there):
            dbm.Database(folder).close()                        # only looked at
        self.assertEqual(self.writers(here), self.writers(there))
        new = []
        for folder in (here, there):
            db = dbm.Database(folder)
            tid = db.add_todo("Only here")
            self.assertEqual({k: live(db.conn)[k] for k in shared}, shared)
            new.append((live(db.conn)["todos", tid], *self.writers(folder)))
            db.close()
        self.assertNotEqual(new[0][0], new[1][0])
        self.assertEqual(len(self.writers(here) & self.writers(there)), 1)
        self.assertEqual(len(self.writers(here) | self.writers(there)), 3)
        known = self.writers(here) | self.writers(there)
        backup = sorted((here / "backups").glob("organizer-*.db"))[0]
        shutil.copy(backup, here / "organizer.db")              # back to before "Only here"
        db = dbm.Database(here)
        db.add_todo("After going back")
        db.close()
        self.assertEqual(len(self.writers(here) - known), 1)


class OldRows(QuickDisk, Case):
    def records(self, folder) -> dict:
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            return {(r[0], r[1]): r[2:] for r in conn.execute(
                "SELECT tbl, old_key, old_print, old_at, deleted_at, uid, writer FROM identity")}

    def test_every_old_row_gets_an_identity_and_everyone_the_same_fingerprint(self):
        """Catches: a row of some old version left out; a fingerprint that depends on the version the
        data had or the app has; or the same identity given out on two computers."""
        found = {}
        for version in old_folders.VERSIONS:
            with self.subTest(version=version):
                folder = self.old(version, f"v {version}")
                db = dbm.Database(folder)
                self.assertFalse(recording.incomplete(db.conn, dbm.RECORDED))
                self.assertEqual(len(live(db.conn)), sum(
                    db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in dbm.RECORDED))
                db.close()
                found[version] = self.records(folder)
                self.assertEqual([r for r in found[version].values() if r[4] is not None], [])
        new, late = found["13"], found["late 14"]
        self.assertEqual({k: v[:3] for k, v in new.items()}, {k: v[:3] for k, v in late.items()})
        self.assertFalse({v[3] for v in new.values()} & {v[3] for v in late.values()})
        self.assertEqual(new["meetings", 1][2], "")             # an update names it, but it is gone
        self.assertNotIn(("meetings", 9), [k for k, v in new.items() if v[2] == ""])

    def test_the_fingerprint_never_changes(self):
        """Catches: another way of making it, or another list of columns: then rows two computers both
        had from before could no longer be matched. DO NOT edit these values."""
        self.assertEqual(recording.fingerprint("text", "Zoë".encode(), "real", 0.1, "null", None, "integer", 3),
                         "461415aa11505c7e5d19b6e816a30231")
        self.assertEqual(hashlib.sha256(repr(recording.PRINTED).encode()).hexdigest()[:32], "34a435ecedc0d37c5bbb60e61958ac98")

    def test_what_an_old_row_held_before_its_first_change_is_kept(self):
        """Catches: the mark of the old value missing, or moved along with later changes; or one kept for
        rows that are not old."""
        db = self.open_db(self.old())
        was = db.conn.execute("SELECT title FROM meetings WHERE id = 3").fetchone()[0]
        kind = {str: "text", type(None): "null"}[type(was)]
        for title in ("New title", "Newer"):
            db.update_meeting(3, title=title)
        tid = db.add_todo("Call")
        db.update_todo(tid, "Call again", None, "")
        base = {r[0]: r[1] for r in db.conn.execute(
            "SELECT i.tbl, f.base FROM field_changes f JOIN identity i ON i.id = f.record")}
        self.assertEqual(base, {"meetings": recording.fingerprint(kind, was.encode() if was else was), "todos": None})

    def test_rows_an_older_copy_of_the_app_wrote_are_recorded_at_the_next_opening(self):
        """Catches: an early version 14 adding, or deleting, in the same folder without anyone noticing."""
        folder = self.old("late 14")
        dbm.Database(folder).close()
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            before = live(conn)
            conn.execute("INSERT INTO todos (id, text, created_at) VALUES (500, 'x', 'x')")
            conn.execute("DELETE FROM todos WHERE id = 3")
            conn.commit()
        self.assertTrue(dbm.must_convert(folder))
        db = self.open_db(folder)
        after = live(db.conn)
        self.assertEqual(set(after) ^ set(before), {("todos", 500), ("todos", 3)})
        self.assertFalse(dbm.must_convert(folder))

    def test_a_wrong_record_stops_the_conversion(self):
        """Catches: identities missing, doubled, made up, or with a wrong fingerprint, time or owner
        getting past the checks of the conversion."""
        spoil = {
            "missing": "DELETE FROM identity WHERE tbl = 'todos' AND row_key = 3",
            "for nobody": "INSERT INTO identity (uid, tbl, row_key, old_key) VALUES (hex(randomblob(16)), 'todos', 77, 77)",
            "gone, but there": "UPDATE identity SET deleted_at = '' WHERE tbl = 'todos' AND row_key = 3",
            "fingerprint": "UPDATE identity SET old_print = 'x' WHERE tbl = 'messages' AND row_key = 3",
            "time": "UPDATE identity SET old_at = 'other' WHERE tbl = 'meetings' AND row_key = 3",
            "old number": "UPDATE identity SET old_key = 4 WHERE tbl = 'todos' AND row_key = 3",
            "a writer": "INSERT INTO writers (uid, started) VALUES ('x', 'x')"}
        real = recording.identify
        for name, sql in spoil.items():
            with self.subTest(name):
                folder = self.old("13", name)

                def spoiled(conn, *args, sql=sql):
                    real(conn, *args)
                    conn.execute(sql)
                dbm._todays_shape()
                with mock.patch.object(recording, "identify", spoiled):
                    self.refused(folder)
        folder = self.old("late 14", "again")                   # and with records already there
        dbm.Database(folder).close()
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            conn.execute("DELETE FROM todos WHERE id = 3")
            conn.commit()

        def all_gone(conn, *args):
            real(conn, *args)
            conn.execute("UPDATE identity SET deleted_at = '' WHERE tbl = 'todos'")
        with mock.patch.object(recording, "identify", all_gone):
            self.refused(folder, "did not match")
