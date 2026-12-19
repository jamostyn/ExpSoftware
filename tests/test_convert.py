"""Opening data of an older version never loses anything (student_organizer/convert.py, and the list
of intended changes in db.py). Made-up data folders of every version: tests/old_folders.py.

What was there is compared here by a reader of its own, in Python, not by the app's comparison.
"""

import errno
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest import mock

from student_organizer import convert, unfinished
from student_organizer import db as dbm
from student_organizer.times import local_offset
from tests import old_folders
from tests.helpers import PROJECT_ROOT, QuickDisk, TempFolderCase, all_tables, quick_stand_in, slow
from tests.window_checks import leave_timing

KEPT = f"before-v{dbm.SCHEMA_VERSION}.db"
AT_ONCE = max(2, min(8, os.cpu_count() or 2))      # processes at the same time (GitHub's machines have 3 or 4 cores)
SAMPLE_EVERY = 8                    # affected runs stop at every 8th step only; the full run and GitHub stop at all of them


def contents(path: Path) -> dict:
    """{table: {rowid: {column: (kind, value as bytes)}}}: every value in the file."""
    out = {}
    with closing(sqlite3.connect(path)) as conn:
        conn.text_factory = bytes
        tables = [t.decode() if isinstance(t, bytes) else t for t in all_tables(conn)]
        for table in tables:
            columns = [r[1].decode() for r in conn.execute(f"PRAGMA table_info({table})")]
            picks = ", ".join(f"typeof({c}), {c}" for c in columns)
            out[table] = {r[0]: {c: (r[1 + 2 * i], r[2 + 2 * i]) for i, c in enumerate(columns)}
                          for r in conn.execute(f"SELECT rowid, {picks} FROM {table}")}
    return out


def words(value: tuple) -> str:
    return (value[1] or b"").decode()


def meant(table: str, column: str, was: dict, now: dict, version: str) -> bool:
    """Is this changed value one the conversion is supposed to change, and to the right thing?"""
    old, new = was[column], now[column]
    if column == "utc_offset":
        at = was[dbm.TIMES[table]]
        return old[1] is None and new == (b"integer", local_offset(words(at)))
    if table == "students" and column in ("first_name", "last_name"):
        name = words(was["name"]).split()
        before = f"{words(was['first_name'])} {words(was['last_name'])}".split()
        right = name[:1] if column == "first_name" else name[1:]
        return before != name and words(new) == " ".join(right)
    if table == "contacts" and column == "role":
        return "14" not in version and words(old) == "" and words(new) in ("primary_parent", "counselor")
    if table == "students" and column == "notes" and version == "earliest":
        notes, grade = words(old), words(was["grade"])
        return bool(grade) and words(new) == notes + ("\n\n" if notes else "") + f"(Old grade setting: {grade})"
    if table == "students" and column == "notes" and "first_name" in was:
        notes, first, last = words(old), words(was["first_name"]), words(was["last_name"])
        return (f"{first}{last}" != "" and f"{first} {last}".split() != words(was["name"]).split() and words(new)
                == notes + ("\n\n" if notes else "") + f"(First and last name before: {first} / {last})")
    return False


def other_files(folder: Path) -> dict:
    """Everything in the folder but the database and the copies the app makes of it."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()
            and p.name not in ("organizer.db", "in-use.json") and not p.name.startswith("before-v")
            and not p.name.startswith("organizer-2026121") and "unfinished" not in str(p)}


class Case(TempFolderCase):
    def old(self, version="13", name="old") -> Path:
        return old_folders.make(self.tmp / name, version)

    def assertNothingLost(self, before: dict, path: Path, version: str):
        after = contents(path)
        for table, rows in before.items():
            self.assertEqual(set(after[table]), set(rows), f"rows of {table}")
            for rowid, was in rows.items():
                now = after[table][rowid]
                for column in was:
                    if now[column] != was[column] and not meant(table, column, was, now, version):
                        self.fail(f"{table}.{column} row {rowid}: {was[column]!r} became {now[column]!r}")

    def refused(self, folder: Path, why: str = ""):
        """Opening is refused and the data is byte for byte what it was; returns the message."""
        path = folder / "organizer.db"
        was, others = path.read_bytes(), other_files(folder)
        with self.assertRaises(convert.NotConverted) as caught:
            dbm.Database(folder)
        self.assertEqual(path.read_bytes(), was)
        self.assertEqual(other_files(folder), others)           # and nothing of ours is left behind
        self.assertIn("exactly as it was", str(caught.exception))
        self.assertIn(why, str(caught.exception))
        return str(caught.exception)


class EveryVersion(QuickDisk, Case):
    def test_every_value_of_every_version_is_still_there(self):
        """Catches: a conversion from any version the app ever had losing or changing a row or a
        value (only what is on the list may change), refusing real data, or touching another file
        in the folder; and a kept copy that isn't the data as it was."""
        for version in old_folders.VERSIONS:
            with self.subTest(version=version):
                folder = self.old(version, f"v {version}")
                path = folder / "organizer.db"
                before, others = contents(path), other_files(folder)
                self.assertTrue(all(before.values()), "a table was left empty")
                dbm.Database(folder).close()
                self.assertNothingLost(before, path, version)
                self.assertEqual(contents(folder / "backups" / KEPT), before)
                self.assertEqual(other_files(folder), others)
                with closing(sqlite3.connect(path)) as conn:
                    self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], dbm.SCHEMA_VERSION)
                    self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_the_made_up_folders_make_the_conversion_do_all_its_work(self):
        """Catches: the test above passing because there was nothing to convert (no time without a
        zone, no name to split, no parent to copy, no old grade, no orphan)."""
        folder = self.old("earliest")
        dbm.Database(folder).close()
        after = contents(folder / "organizer.db")
        notes = [words(r["notes"]) for r in after["students"].values()]
        self.assertTrue(any("Old grade setting" in n for n in notes))
        self.assertTrue(any(words(r["grad_date"]) for r in after["students"].values()))
        self.assertTrue(after["contacts"])
        self.assertTrue(any(words(r["role"]) for r in after["contacts"].values()))
        before = contents(old_folders.make(self.tmp / "v12", "12") / "organizer.db")
        self.assertTrue(any(r["utc_offset"][1] is None for r in before["meetings"].values()))
        self.assertIn(999, [r["student_id"][1] for r in before["meetings"].values()])

    def test_opening_converted_data_again_changes_nothing(self):
        """Catches: the file being written to on every opening, or another kept copy each time."""
        folder = self.old("10")
        dbm.Database(folder).close()
        path = folder / "organizer.db"
        was, when = path.read_bytes(), path.stat().st_mtime_ns
        for _ in range(2):
            self.assertFalse(dbm.must_convert(folder))
            dbm.Database(folder).close()
        self.assertEqual((path.read_bytes(), path.stat().st_mtime_ns), (was, when))
        self.assertEqual([p.name for p in (folder / "backups").glob("before-*")], [KEPT])


# Runs the app's opening in a program of its own and ends that program, without any tidying up, at
# the moment asked for: the n-th time a function of convert.py, db.py or recording.py starts or returns.
CHILD = """
import os, sys
sys.path.insert(0, sys.argv[1])
from student_organizer import convert, db, recording
db._todays_shape()
stop, seen, count = int(sys.argv[3]), [], 0
ours = {convert.__file__, db.__file__, recording.__file__}
def watch(frame, event, arg):
    global count
    if event in ("call", "return") and frame.f_code.co_filename in ours:
        step = (frame.f_code.co_name, event)
        if sys.argv[4] == "all" or step not in seen:
            seen.append(step)
            count += 1
            if count == stop:
                os._exit(9)
sys.setprofile(watch)
from pathlib import Path
db.Database(Path(sys.argv[2])).close()
sys.setprofile(None)
print(count)
"""


def open_and_stop(folder: Path, stop: int, which: str = "first"):
    return subprocess.run([sys.executable, "-c", CHILD, str(PROJECT_ROOT), str(folder), str(stop), which],
                          capture_output=True, text=True)


class Interrupted(Case):
    @slow
    def test_the_app_ended_at_any_step(self):
        """Catches: the data half converted after the app or the computer stops part-way, or a
        conversion that can't be finished afterwards. Every step is stopped as it starts and as it
        ends."""
        self.stop_at_steps(1)

    @quick_stand_in
    def test_the_app_ended_at_a_sample_of_steps(self):
        """Catches: the same as the test of every step, for every 8th step: for affected runs."""
        self.stop_at_steps(SAMPLE_EVERY)

    def stop_at_steps(self, every_nth: int):
        started = time.monotonic()
        original = self.old("earliest", "original")
        before = contents(original / "organizer.db")
        as_it_was = (original / "organizer.db").read_bytes()
        done = open_and_stop(shutil.copytree(original, self.tmp / "whole"), 0)
        steps = int(done.stdout or self.fail(done.stderr))
        self.assertGreater(steps, 40)
        untouched = 0
        # On Windows every stop takes a second or more, so each of GitHub's three Windows jobs does every third one
        # (STOPS, tests.yml): together all of them.
        first, every = map(int, os.environ.get("STOPS", "1/1").split("/"))
        stops = range(first, steps + 1, every * every_nth)
        folders = [shutil.copytree(original, self.tmp / f"stop {stop}") for stop in stops]
        # Starting Python takes most of the time, on Windows over a minute one after the other.
        with ThreadPoolExecutor(AT_ONCE) as pool:
            ended = list(pool.map(open_and_stop, folders, stops))
        for stop, folder, child in zip(stops, folders, ended):
            with self.subTest(stop=stop):
                path = folder / "organizer.db"
                self.assertEqual(child.returncode, 9)
                if path.read_bytes() == as_it_was:
                    untouched += 1
                else:
                    self.assertNothingLost(before, path, "earliest")
                    self.assertFalse(dbm.must_convert(folder))          # all of it, not a part
                dbm.Database(folder).close()
                self.assertNothingLost(before, path, "earliest")
                self.assertEqual(contents(folder / "backups" / KEPT), before)
                self.assertEqual([p.name for p in folder.rglob("*")
                                  if p.name.startswith((convert.WORKING, convert.UNCHECKED))], [])
                shutil.rmtree(folder)
        self.assertGreater(untouched, len(stops) // 2)
        leave_timing(f"Conversion stopped at {len(stops)} of {steps} steps: {time.monotonic() - started:.0f} s")

    def test_a_conversion_saves_to_disk_once(self):
        """Catches: a conversion that flushes the disk for every table it adds: slow on Windows, and slower with each
        new table."""
        saves = []
        real = dbm.Database._convert

        def counted(db, copy):
            before = copy.read_bytes()[24:28]
            real(db, copy)
            saves.append(int.from_bytes(copy.read_bytes()[24:28], "big") - int.from_bytes(before, "big"))
        with mock.patch.object(dbm.Database, "_convert", counted):
            dbm.Database(self.old("earliest")).close()
        self.assertEqual(saves, [1])


class KeptCopy(Case):
    def test_an_earlier_copy_is_only_trusted_if_it_is_the_same(self):
        """Catches: a damaged, cut-short or older before-v<version>.db taken for a copy of today's data, or
        overwritten."""
        whole = (self.old("13", "for a copy") / "organizer.db").read_bytes()
        older = old_folders.make(self.tmp / "version 12", "12") / "organizer.db"
        for name, data in (("damaged", b"not a database"), ("cut short", whole[:len(whole) // 2]),
                           ("damaged inside", whole[:-len(whole) // 4] + b"\xff" * (len(whole) // 4)), ("older", older.read_bytes())):
            with self.subTest(name):
                folder = self.old("13", name)
                before = contents(folder / "organizer.db")
                (folder / "backups" / KEPT).write_bytes(data)
                dbm.Database(folder).close()
                self.assertEqual((folder / "backups" / KEPT).read_bytes(), data)
                self.assertEqual(contents(folder / "backups" / f"before-v{dbm.SCHEMA_VERSION}-2.db"), before)
                self.assertNothingLost(before, folder / "organizer.db", "13")

    def test_a_copy_that_is_the_same_is_used_again(self):
        """Catches: a new copy for every attempt, filling the disk."""
        folder = self.old()
        with mock.patch.object(convert, "_swap", side_effect=OSError("made up")):
            self.refused(folder, "made up")
            self.refused(folder, str(folder / "backups" / KEPT))
        self.assertEqual([p.name for p in (folder / "backups").glob("before-*")], [KEPT])

    def test_no_checked_copy_no_conversion(self):
        """Catches: converting although the copy can't be written or came out different."""
        folder = self.old()
        with mock.patch.object(convert, "_copy", side_effect=sqlite3.OperationalError("database or disk is full")):
            self.refused(folder, "not enough free space")
        real = convert._copy

        def spoiled(original, to):
            real(original, to)
            with closing(sqlite3.connect(to)) as conn:
                conn.execute("UPDATE meetings SET notes = notes || ' '")
                conn.commit()
        with mock.patch.object(convert, "_copy", spoiled):
            self.refused(folder, "did not come out the same")
        self.assertEqual(list((folder / "backups").glob("before-*")), [])


class Refused(QuickDisk, Case):
    def test_a_conversion_that_changes_anything_else_is_refused(self):
        """Catches: the comparison missing a lost row, column or index, an added row, or a value that
        differs only in capitals, spaces or kind; or the list of intended changes letting more
        through than it says."""
        spoil = {
            "a lost row": "DELETE FROM todos WHERE id = 3",
            "a lost orphan": "DELETE FROM meetings WHERE student_id = 999",
            "an added row": "INSERT INTO todos (text, created_at) VALUES ('x', 'x')",
            "a moved row": "UPDATE todos SET id = 1000 WHERE id = 3",
            "capitals": "UPDATE subjects SET name = upper(name)",
            "spaces": "UPDATE meetings SET notes = trim(notes)",
            "after a NUL": "UPDATE meetings SET notes = 'a' WHERE CAST(notes AS BLOB) = x'610062'",
            "another kind": "UPDATE meetings SET notes = CAST(notes AS BLOB)",
            "empty for NULL": "UPDATE meetings SET notes = '' WHERE notes IS NULL",
            "a lost column": "ALTER TABLE messages DROP COLUMN cc",
            "a lost index": "DROP INDEX my_index",
            "a zone that was known": "UPDATE meetings SET utc_offset = 0 WHERE utc_offset = -300",
            "a name that was right": "UPDATE students SET first_name = 'Other' WHERE id = 3",
            "a name that isn't the name": "UPDATE students SET first_name = 'Other' WHERE first_name = ''",
            "the whole name": "UPDATE students SET name = trim(name)",
            "an id to be used again": "UPDATE sqlite_sequence SET seq = 1 WHERE name = 'meetings'",
            "a made-up role": "UPDATE contacts SET role = 'x' WHERE role = ''"}
        original = self.old("half converted")
        with closing(sqlite3.connect(original / "organizer.db")) as conn:
            conn.execute("CREATE INDEX my_index ON meetings(title)")
        real = dbm.Database._mark_contact_roles
        for name, sql in spoil.items():
            if "DROP COLUMN" in sql and sqlite3.sqlite_version_info < (3, 35):
                continue
            with self.subTest(name):
                folder = shutil.copytree(original, self.tmp / name)

                def spoiled(db, sql=sql):
                    real(db)
                    db.conn.execute("PRAGMA foreign_keys = OFF")
                    db.conn.execute(sql)
                with mock.patch.object(dbm.Database, "_mark_contact_roles", spoiled):
                    self.refused(folder, "did not match")
        dbm.Database(original).close()              # and without the planted mistakes it converts

    def test_wrong_values_where_the_conversion_fills_something_in_are_refused(self):
        """Catches: a wrong time zone, name, year, subject, role or mark written by the conversion itself
        getting through because only old values are compared; or a new row that belongs to nobody."""
        spoil = {
            "zone": ("12", "UPDATE meetings SET utc_offset = 99999 WHERE utc_offset <> -300"),
            "zone, new": ("6", "UPDATE meetings SET utc_offset = 99999"),
            "names": ("12", "UPDATE students SET first_name = last_name, last_name = first_name"),
            "no parent": ("12", "UPDATE students SET no_parent = 1"),
            "no counselor": ("12", "UPDATE students SET no_counselor = 1"),
            "role, new": ("13", "UPDATE contacts SET role = ''"),
            "subject": ("10", "UPDATE meetings SET subject = 'Other'"),
            "year": ("earliest", "UPDATE students SET grad_date = '1999'"),
            "empty new column": ("13", "UPDATE todos SET due = '2026-01-01'"),
            "orphan": ("5", "INSERT INTO contacts (student_id, name) VALUES (4242, 'x')")}
        real = dbm.Database._mark_contact_roles
        for name, (version, sql) in spoil.items():
            with self.subTest(name):
                folder = self.old(version, name)

                def spoiled(db, sql=sql):
                    real(db)
                    db.conn.commit()            # (the next line does nothing within a transaction)
                    db.conn.execute("PRAGMA foreign_keys = OFF")
                    db.conn.execute(sql)
                with mock.patch.object(dbm.Database, "_mark_contact_roles", spoiled):
                    self.refused(folder, "no longer belong to anything" if name == "orphan" else "did not match")

    def test_a_typed_split_that_no_longer_fits_the_name_stays_readable(self):
        """Catches: a first and last name somebody typed replaced without a trace they can see."""
        folder = self.old("13")
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            conn.execute("UPDATE students SET name = 'Beth Other', first_name = 'Mary Ann', last_name = 'Smith', "
                         "notes = 'mine' WHERE id = 3")
            conn.commit()
        db = dbm.Database(folder)
        self.addCleanup(db.close)
        got = db.get_student(3)
        self.assertEqual((got["first_name"], got["last_name"]), ("Beth", "Other"))
        self.assertEqual(got["notes"], "mine\n\n(First and last name before: Mary Ann / Smith)")

    def test_both_copies_are_on_the_disk_before_the_switch(self):
        """Catches: a power cut just after the switch leaving an empty or cut-short file, because the
        converted copy (after its last change) or the kept copy was never really written."""
        steps = []
        names = {"save_to_disk": lambda path: f"saved {path.name.split('-')[0]}",
                 "_check": lambda *a: "checked", "_swap": lambda *a: "switched"}
        with mock.patch.multiple(convert, **{
                name: (lambda *a, real=getattr(convert, name), say=say: (steps.append(say(*a)), real(*a))[1])
                for name, say in names.items()}):
            dbm.Database(self.old()).close()
        done = steps[:steps.index("switched")]
        self.assertIn("saved unchecked", done)
        self.assertIn("saved converting", done[done.index("checked"):])

    def test_the_backups_folder_and_the_data_folder_are_on_the_disk_too(self):
        """Catches: the kept copy's NAME lost in a power cut (the file is there but the folder doesn't list it), or
        the switch itself (the new file's name in the data folder) lost. Windows can't flush a folder, so what is checked
        is that it is asked, and when."""
        folder, steps = self.old(), []
        backups = (folder / "backups").resolve()

        def flush(path):
            steps.append(("flushed", Path(path).resolve(), (backups / KEPT).is_file() and (backups / KEPT).stat().st_size > 0))

        def switch(*args, real=convert._swap):
            real(*args)
            steps.append(("switched", None, None))
        with mock.patch.object(convert, "save_to_disk", flush), mock.patch.object(convert, "_swap", switch):
            dbm.Database(folder).close()
        self.assertIn(("flushed", backups, True), steps)
        self.assertIn(("flushed", folder.resolve(), True), steps[steps.index(("switched", None, None)):])

    def test_technical_errors_become_plain_words(self):
        """Catches: "UNIQUE constraint failed: ..." shown to a tutor as the whole explanation."""
        folder = self.old("half converted")
        with closing(sqlite3.connect(folder / "organizer.db")) as conn:
            conn.execute("DROP INDEX idx_contacts_role")
            conn.execute("UPDATE contacts SET role = 'counselor', student_id = 3")
            conn.commit()
        self.refused(folder, "can't go together")

    def test_data_that_cannot_be_looked_at_is_not_opened(self):
        """Catches: a moment's trouble reading the data taken for "nothing to convert", and old data
        opened as it is."""
        folder = self.old()
        was = (folder / "organizer.db").read_bytes()
        for trouble in (sqlite3.OperationalError("disk I/O error"), TypeError("made up")):
            with mock.patch.object(dbm, "_needs_conversion", side_effect=trouble), \
                    self.assertRaises(convert.NotConverted) as caught:
                dbm.Database(folder)
            self.assertIn("could not be read", str(caught.exception))
        self.assertEqual((folder / "organizer.db").read_bytes(), was)

    def test_any_sign_of_earlier_data_stops_a_new_empty_database(self):
        """Catches: a folder whose database iCloud has taken away (a hidden stub), or that still holds the
        app's other files, silently getting a new empty one."""
        for n, sign in enumerate((".organizer.db.icloud", f"backups/.before-v{dbm.SCHEMA_VERSION}.db.icloud", "update_templates.json",
                                  "update_words.json", "updates/Sam Lee/x.pdf", "problem_files/x.csv", "in-use.json",
                                  "organizer.db-journal", "organizer (1).db", "converting-x.db")):
            with self.subTest(sign):
                folder = self.tmp / f"signs {n}"
                (folder / sign).parent.mkdir(parents=True)
                (folder / sign).write_bytes(b"x")
                with self.assertRaises(convert.NotConverted) as caught:
                    dbm.Database(folder)
                self.assertIn("there was some here before", str(caught.exception))
                self.assertFalse((folder / "organizer.db").exists())
        fresh = self.tmp / "fresh"
        fresh.mkdir()
        (fresh / ".DS_Store").write_bytes(b"x")
        dbm.Database(fresh).close()                 # an ordinary empty folder still starts empty

    def test_cleaning_up_backups_never_takes_the_kept_copies(self):
        """Catches: before-v<version>.db (or the files of an unfinished save) deleted as one of the oldest
        backups after enough openings."""
        folder = self.old()
        backups = folder / "backups"
        dbm.Database(folder).close()
        for name in (f"before-v{dbm.SCHEMA_VERSION}-2.db", "unfinished-x.db"):
            shutil.copy(backups / KEPT, backups / name)
        for n in range(dbm.MAX_BACKUPS + 5):
            (backups / f"organizer-20260201-0000{n:02}.db").write_bytes(b"x")
        kept = {p: p.read_bytes() for p in (backups / KEPT, backups / f"before-v{dbm.SCHEMA_VERSION}-2.db", backups / "unfinished-x.db")}
        for _ in range(2):
            dbm.Database(folder).close()
        self.assertEqual({p: p.read_bytes() for p in kept if p.exists()}, kept)
        self.assertEqual(len(list(backups.glob("organizer-*.db"))), dbm.MAX_BACKUPS)

    def test_a_full_disk(self):
        """Catches: data damaged or half converted when there is no room left, at any of the three
        places that need room."""
        folder = self.old("earliest")
        real = dbm.Database._connect

        def no_room(db, path):                      # SQLite's own "full", from a real limit
            real(db, path)
            if convert.WORKING in str(path):
                pages = db.conn.execute("PRAGMA page_count").fetchone()[0]
                db.conn.execute(f"PRAGMA max_page_count = {pages}")
        with mock.patch.object(dbm.Database, "_connect", no_room):
            self.refused(folder, "not enough free space")
        full = OSError(errno.ENOSPC, "No space left on device")
        with mock.patch.object(convert, "save_to_disk", side_effect=full):
            self.refused(folder, "not enough free space")
        with mock.patch.object(convert.os, "replace", side_effect=full):
            self.refused(folder, "not enough free space")
        self.assertEqual(list((folder / "backups").glob("organizer-202612*")), [])  # nothing pushed out

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0,
                     "folders can't be made read-only here")
    def test_a_read_only_folder(self):
        """Catches: an unreadable message, or a partial conversion, when nothing can be written."""
        folder = self.old()
        for part in (folder, folder / "backups"):
            part.chmod(0o500)
            self.addCleanup(part.chmod, 0o700)
        with mock.patch.object(convert, "SWAP_SECONDS", 0):
            self.refused(folder, "can't be written")

    def test_damaged_data_is_not_converted(self):
        """Catches: converting (and then trusting) a data file that is already damaged."""
        folder = self.old()
        path = folder / "organizer.db"
        data = bytearray(path.read_bytes())
        data[len(data) // 2:len(data) // 2 + 6000] = b"\xff" * 6000
        path.write_bytes(bytes(data))
        self.refused(folder)

    def test_missing_or_empty_data_beside_backups_is_not_replaced_by_new_data(self):
        """Catches: a folder whose sync hasn't finished getting a new empty database, which then
        takes the place of the real one everywhere."""
        folder = self.old()
        path = folder / "organizer.db"
        path.unlink()
        for _ in range(2):                          # missing, then empty
            with self.assertRaises(convert.NotConverted) as caught:
                dbm.Database(folder)
            self.assertIn("copy the whole folder again", str(caught.exception))
            self.assertFalse(path.exists() and path.stat().st_size)
            path.write_bytes(b"")

    def test_trouble_after_the_switch_does_not_say_nothing_changed(self):
        """Catches: "left exactly as it was" for data that is already converted."""
        folder = self.old()
        real = dbm.Database._connect

        def fails(db, path):
            if path == db.path:
                raise sqlite3.OperationalError("made up")
            real(db, path)
        with mock.patch.object(dbm.Database, "_connect", fails), self.assertRaises(RuntimeError) as caught:
            dbm.Database(folder)
        self.assertIn("was converted", str(caught.exception))
        self.assertIn(KEPT, str(caught.exception))
        self.assertFalse(dbm.must_convert(folder))


class OthersUsingTheData(Case):
    def during(self, step: str, action):
        """Run ``action`` just before a step of the conversion."""
        real = getattr(convert, step)

        def wrapped(*args, **kw):
            action()
            return real(*args, **kw)
        return mock.patch.object(convert, step, wrapped)

    def write(self, path, text="late"):
        with closing(sqlite3.connect(path, timeout=0)) as conn:
            conn.execute("INSERT INTO todos (text, created_at) VALUES (?, 'x')", (text,))
            conn.commit()

    def test_nobody_can_write_between_the_copy_and_the_switch(self):
        """Catches: something saved by another copy of the app during the conversion being lost."""
        folder = self.old()
        path = folder / "organizer.db"
        for step in ("_keep", "_copy", "_check", "_swap"):
            with self.subTest(step):
                shutil.rmtree(folder)
                self.old()

                def attempt():
                    with self.assertRaises(sqlite3.OperationalError):
                        self.write(path)
                with self.during(step, attempt):
                    dbm.Database(folder).close()

    def test_data_replaced_by_a_sync_app_meanwhile_is_kept(self):
        """Catches: a newer file that arrived from another computer being overwritten."""
        folder = self.old()
        path, arrived = folder / "organizer.db", self.tmp / "arrived.db"
        shutil.copy(path, arrived)
        self.write(arrived, "from the other computer")
        newer, before, blocked = arrived.read_bytes(), contents(path), []

        def arrives():
            try:
                os.replace(arrived, path)
            except PermissionError as exc:          # Windows: not while we have the file open
                blocked.append(exc)
        with self.during("_swap", arrives):
            try:
                dbm.Database(folder).close()
            except convert.NotConverted as exc:
                self.assertEqual(blocked, [])
                self.assertIn("changed by another program", str(exc))
                self.assertEqual(path.read_bytes(), newer)
                return
        self.assertTrue(blocked, "converted over the newer data")
        self.assertEqual(arrived.read_bytes(), newer)       # the sync app still has it, to try again
        self.assertNothingLost(before, path, "13")

    def test_a_file_that_appears_beside_the_data_stops_the_switch(self):
        """Catches: the converted data put beside another program's unfinished save, which SQLite would
        then use on it."""
        folder = self.old()
        path, journal = folder / "organizer.db", folder / "organizer.db-journal"
        was = path.read_bytes()
        with self.during("_swap", lambda: journal.write_bytes(convert.JOURNAL_MAGIC + bytes(600))), \
                self.assertRaises(convert.NotConverted) as caught:
            dbm.Database(folder)
        self.assertIn("changed by another program", str(caught.exception))
        self.assertEqual(path.read_bytes(), was)

    def test_where_an_open_file_cannot_be_replaced(self):
        """Catches (what Windows does, acted out): the last step failing for good because we have the
        file open ourselves, or something saved in the moment the lock is let go being lost."""
        real, folder = os.replace, self.old()
        path = folder / "organizer.db"
        before = contents(path)
        for late in (False, True):
            with self.subTest(saved_meanwhile=late):
                shutil.rmtree(folder)
                self.old()
                tries = []

                def replace(src, dst):
                    if Path(dst) == path:
                        tries.append(src)
                        if len(tries) < 3:
                            raise PermissionError(errno.EACCES, "in use")
                        if late:
                            raise AssertionError("replaced data that had changed")
                    real(src, dst)

                def wait(seconds):                  # after the lock was let go
                    if late:
                        self.write(path)
                with mock.patch.object(convert.os, "replace", replace), \
                        mock.patch.object(convert.time, "sleep", wait):
                    if late:
                        with self.assertRaises(convert.NotConverted):
                            dbm.Database(folder)
                        self.assertIn(b"late", [r["text"][1] for r in contents(path)["todos"].values()])
                    else:
                        dbm.Database(folder).close()
                        self.assertNothingLost(before, path, "13")

    def test_an_older_app_that_still_has_the_data_open_is_told(self):
        """Catches: an older copy of the app saving into the file that was replaced (on a Mac it stays
        usable without a name), so that what it saved is gone without a word."""
        folder = self.old()
        path = folder / "organizer.db"
        was = path.read_bytes()
        older = sqlite3.connect(path, timeout=0)
        self.addCleanup(older.close)
        older.execute("SELECT COUNT(*) FROM todos").fetchone()
        with mock.patch.object(convert, "SWAP_SECONDS", 0.5):
            try:
                db = dbm.Database(folder)
            except convert.NotConverted as exc:     # Windows: not replaced while it is open
                self.assertIn("another program has the file open", str(exc))
                self.assertEqual(path.read_bytes(), was)
                return
        self.addCleanup(db.close)
        with self.assertRaises(sqlite3.OperationalError):
            older.execute("INSERT INTO todos (text, created_at) VALUES ('late', 'x')")

    def test_opened_twice_at_once(self):
        """Catches: two copies of the new version converting the same data over each other."""
        folder = self.old("8")
        before = contents(folder / "organizer.db")
        both = [subprocess.Popen([sys.executable, "-c", CHILD, str(PROJECT_ROOT), str(folder), "0", "first"],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        ends = [(p.communicate(timeout=60), p.returncode) for p in both]
        self.assertIn(0, [code for _, code in ends], ends)
        for (_, trouble), code in ends:
            self.assertTrue(code == 0 or "NotConverted" in trouble or "locked" in trouble, trouble)
        self.assertNothingLost(before, folder / "organizer.db", "8")
        self.assertFalse(dbm.must_convert(folder))
        self.assertEqual(contents(folder / "backups" / KEPT), before)

    @slow
    def test_changes_still_in_a_second_file_come_along(self):
        """Catches: the last changes lost when the data has a -wal file beside it, that file left
        beside the converted data (it would be read into it), or the files not kept first."""
        source = self.old("13", "source")
        writer = sqlite3.connect(source / "organizer.db")
        self.addCleanup(writer.close)
        writer.execute("PRAGMA journal_mode = WAL")
        writer.execute("INSERT INTO todos (text, created_at) VALUES ('only in the second file', 'x')")
        writer.commit()
        folder = shutil.copytree(source, self.tmp / "copy", ignore=shutil.ignore_patterns("*-shm"))
        path = folder / "organizer.db"
        both = {p.name: p.read_bytes() for p in (path, folder / "organizer.db-wal")}
        with self.assertRaises(unfinished.Unsettled):       # whose it is can't be told: ask
            dbm.Database(folder)
        dbm.settle_unfinished(folder, unfinished.REPAIR)
        dbm.Database(folder).close()
        self.assertIn(b"only in the second file", [r["text"][1] for r in contents(path)["todos"].values()])
        self.assertEqual(convert.side_files(path), [])
        kept = next((folder / "backups").glob("unfinished-*"))
        self.assertEqual({p.name: p.read_bytes() for p in kept.iterdir()}, both)

    @unittest.skipIf(os.name == "nt", "links need special rights on Windows")
    def test_a_link_to_the_data_stays_a_link(self):
        """Catches: the link replaced by a file, so the real data stays old and the two drift apart."""
        real = self.old("13", "real")
        folder = self.tmp / "linked"
        folder.mkdir()
        (folder / "organizer.db").symlink_to(real / "organizer.db")
        dbm.Database(folder).close()
        self.assertTrue((folder / "organizer.db").is_symlink())
        self.assertFalse(dbm.must_convert(real))


if __name__ == "__main__":
    unittest.main()
