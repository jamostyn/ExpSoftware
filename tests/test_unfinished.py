"""Files SQLite leaves beside the data when a program stops while saving (student_organizer/unfinished.py).

The journal here is a real one: a program of its own is ended in the middle of a save.
"""

import os
import shutil
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from unittest import mock

from student_organizer import compat, convert, unfinished
from student_organizer import db as dbm
from tests import old_folders
from tests.helpers import PROJECT_ROOT
from tests.test_convert import Case, contents
from tests.window_checks import leave_timing

# The app: saves (argument 2: how often), is closed and opened again, and is ended in the middle of the
# first save of that opening.
APP_STOPPED = """
import os, sys
sys.path.insert(0, sys.argv[3])
from pathlib import Path
from student_organizer.db import Database
d = Database(Path(sys.argv[1]))
for n in range(int(sys.argv[2])):
    d.conn.execute("UPDATE messages SET body = ?", (f"typed on B {n} " * 90,))
    d.conn.commit()
d.close()
d = Database(Path(sys.argv[1]))
d.conn.execute("PRAGMA cache_size = 2")
d.conn.execute("BEGIN")
d.conn.execute("PRAGMA user_version = 15")      # (puts page 1 in the journal)
d.conn.execute("UPDATE messages SET body = upper(body)")
d.conn.execute("PRAGMA cache_spill = 1")
d.conn.execute("SELECT COUNT(*) FROM meetings, messages").fetchone()
os._exit(9)
"""

# Ended in the middle of a long save. Setting the version number first puts page 1 in the journal.
STOPPED = """
import os, sqlite3, sys
c = sqlite3.connect(sys.argv[1], isolation_level=None)
c.execute("PRAGMA cache_size = 5")
c.execute("BEGIN")
c.execute("PRAGMA user_version = 13")
c.execute("UPDATE meetings SET notes = 'half', ai_summary = 'half'")
c.execute("UPDATE messages SET body = 'half'")
for n in range(200):
    c.execute("INSERT INTO todos (text, created_at) VALUES (?, 'x')", ("h" * 3000,))
os._exit(9)
"""


class Unfinished(Case):
    def setUp(self):
        super().setUp()
        # These tests need data big enough that a save spills pages to the journal while it is going on: the long
        # text is 100 KB here (the other tests use 7 KB, which is faster to copy and check).
        big = ["long " * 20000 if v == "long " * 1500 else v for v in old_folders.AWKWARD]
        patch = mock.patch.object(old_folders, "AWKWARD", big)
        patch.start()
        self.addCleanup(patch.stop)
        self.folder = self.old()
        self.path = self.folder / "organizer.db"
        self.journal = self.folder / "organizer.db-journal"
        self.before, self.raw = contents(self.path), self.path.read_bytes()
        stopped = self.tmp / "stopped.db"
        shutil.copy(self.path, stopped)
        subprocess.run([sys.executable, "-c", STOPPED, str(stopped)])
        self.half = stopped.read_bytes()
        self.left = (self.tmp / "stopped.db-journal").read_bytes()
        self.assertEqual(self.left[:8], convert.JOURNAL_MAGIC)
        self.assertNotEqual(self.half, self.raw)
        patch = mock.patch.object(unfinished, "WAIT_SECONDS", 0)
        patch.start()
        self.addCleanup(patch.stop)

    def save(self, times: int):
        with closing(sqlite3.connect(self.path)) as conn:
            for n in range(times):
                conn.execute("INSERT INTO todos (text, created_at) VALUES (?, 'x')", (f"newer {n} " * 900,))
                conn.commit()
        return contents(self.path), self.path.read_bytes()

    def kept(self) -> list[Path]:
        return list((self.folder / "backups").glob("unfinished-*"))

    def test_another_copys_journal_is_not_used_on_newer_data(self):
        """Catches: SQLite putting old contents over newer data because a journal of another copy of it
        lies beside it, without a word."""
        newer, raw = self.save(3)
        self.journal.write_bytes(self.left)
        db = dbm.Database(self.folder)
        db.close()
        self.assertNothingLost(newer, self.path, "13")
        self.assertEqual(contents(self.folder / "backups" / f"before-v{dbm.SCHEMA_VERSION}.db"), newer)
        kept, = self.kept()
        self.assertIn(str(kept), db.settled)
        self.assertIn("another copy", db.settled)
        self.assertEqual([(kept / p).read_bytes() for p in (self.path.name, self.journal.name)], [raw, self.left])
        self.assertFalse(self.journal.exists())

    def test_the_person_is_asked_when_it_cannot_be_told(self):
        """Catches: newer data (one save later) rolled back without asking; something changed while the
        question is open; a full copy added at every attempt; or either answer doing the other."""
        newer, raw = self.save(1)
        self.journal.write_bytes(self.left)
        for _ in range(3):
            with self.assertRaises(unfinished.Unsettled) as caught:
                dbm.Database(self.folder)
            self.assertIn(str(self.kept()[0]), str(caught.exception))
            self.assertEqual((self.path.read_bytes(), self.journal.read_bytes()), (raw, self.left))
        with self.assertRaises(convert.NotConverted):       # and nobody opens it past the question
            dbm.must_convert(self.folder)
        self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(len(self.kept()), 1)
        self.assertEqual(list((self.folder / "backups").glob("unchecked-*")), [])
        other = shutil.copytree(self.folder, self.tmp / "other answer")
        dbm.settle_unfinished(self.folder, unfinished.LEAVE_OUT)
        self.assertEqual(contents(self.path), newer)
        dbm.settle_unfinished(other, unfinished.REPAIR)
        self.assertEqual(contents(other / "organizer.db"), self.before)

    def test_a_save_that_was_cut_off_here_is_undone_and_said(self):
        """Catches: half a save kept, a a question where only the repaired data is whole, none where the
        half-saved file looks whole and nothing proves whose the save is (data of version 13), or the repair done without telling where the copy is."""
        calm = STOPPED[:STOPPED.index('c.execute("UPDATE')] + (
            "c.execute(\"UPDATE messages SET body = upper(body)\")\nos._exit(9)\n")
        page = 4096
        for name, program in (("torn", STOPPED), ("looks whole", calm)):
            with self.subTest(name):
                folder = self.old(name=name)
                path, journal = folder / "organizer.db", folder / "organizer.db-journal"
                subprocess.run([sys.executable, "-c", program, str(path)])
                half = path.read_bytes()
                self.assertEqual(journal.read_bytes()[:8], convert.JOURNAL_MAGIC)
                path.write_bytes(self.raw[:page] + half[page:])     # page 1 not written yet
                if name == "looks whole":
                    alone = self.tmp / "alone.db"
                    shutil.copy(path, alone)
                    self.assertEqual(convert._sound(alone), [])
                    self.assertNotEqual(contents(alone), self.before)
                if name == "looks whole":
                    with self.assertRaises(unfinished.Unsettled):
                        dbm.settle_unfinished(folder)
                done = dbm.settle_unfinished(folder, unfinished.REPAIR)
                self.assertEqual(contents(path), self.before)
                self.assertIn("unfinished-", done)
                self.assertEqual(dbm.settle_unfinished(folder), "")

    def test_trouble_while_trying_does_not_decide_anything(self):
        """Catches: our own unfinished save thrown away because the try-out failed for want of room, or
        because the data file is write-protected, and half a save taken for the data."""
        self.save(1)
        raw = self.path.read_bytes()
        self.journal.write_bytes(self.left)
        real = convert._sound

        def no_room(path):
            if path.parent.name == "repaired":
                raise sqlite3.OperationalError("database or disk is full")
            return real(path)
        with mock.patch.object(convert, "_sound", no_room), self.assertRaises(convert.NotConverted) as caught:
            dbm.settle_unfinished(self.folder)
        self.assertIn("not enough free space", str(caught.exception))
        self.path.chmod(0o444)
        self.addCleanup(self.path.chmod, 0o600)
        with self.assertRaises(unfinished.Unsettled):
            dbm.settle_unfinished(self.folder)
        self.path.chmod(0o600)
        self.assertEqual((self.path.read_bytes(), self.journal.read_bytes()), (raw, self.left))

    def test_making_sure_a_file_is_on_the_disk_never_changes_it(self):
        """Catches: Windows cutting off a last byte 1A. It does that when a file is opened for writing as a text, and every
        file is one unless the call says 'binary'. An unfinished save ends in a random byte: 1 in 256 was refused."""
        real, binary = os.open, 0x8000

        def as_windows_does(path, flags, *args, **kwargs):
            if flags & os.O_RDWR and not flags & binary:
                data = Path(path).read_bytes()
                Path(path).write_bytes(data[:-1] if data.endswith(b"\x1a") else data)
            return real(path, flags & ~binary, *args, **kwargs)
        self.save(1)
        self.journal.write_bytes(self.left + b"\x1a")
        if compat.IS_WIN:
            trial = self.tmp / "trial"
            trial.write_bytes(b"x\x1a")
            os.close(os.open(trial, os.O_RDWR))
            leave_timing(f"Windows cut a last byte 1A off a file opened as a text: {trial.read_bytes() == b'x'}")
        else:
            for patch in (mock.patch.object(os, "O_BINARY", binary, create=True), mock.patch.object(os, "open", as_windows_does)):
                patch.start()
                self.addCleanup(patch.stop)
        unfinished._keep([self.path, self.journal], self.folder / "backups")
        kept, = self.kept()
        self.assertEqual((kept / self.journal.name).read_bytes(), self.left + b"\x1a")

    def test_a_good_copy_with_an_outdated_size_is_not_taken_for_a_bad_one(self):
        """Catches: opening refused because Windows still gives the old size of a file just written
        (a virus scanner has it open); or a copy that really is different being trusted."""
        self.save(1)
        self.journal.write_bytes(self.left)
        real = os.stat

        def outdated(path, *args, **kwargs):
            got = real(path, *args, **kwargs)
            if "unfinished-" in str(path) and stat.S_ISREG(got.st_mode):
                return os.stat_result([*got[:6], 0, *got[7:]])
            return got
        with mock.patch.object(os, "stat", outdated):
            unfinished._keep([self.path, self.journal], self.folder / "backups")
        kept, = self.kept()
        self.assertEqual((kept / self.path.name).read_bytes(), self.path.read_bytes())

        def cut_short(source, target):
            Path(target).write_bytes(Path(source).read_bytes()[:-1])
        with mock.patch.object(shutil, "copy2", cut_short), self.assertRaises(OSError):
            unfinished._keep([self.path], self.folder / "backups")

    def test_damaged_data_with_a_journal_that_does_not_help_is_left_alone(self):
        """Catches: such data changed, or opened."""
        self.save(3)
        damaged = self.path.read_bytes()
        quarter = len(damaged) // 4
        damaged = damaged[:quarter] + b"\xff" * quarter + damaged[2 * quarter:]
        self.path.write_bytes(damaged)
        self.journal.write_bytes(self.left[:5000])
        with self.assertRaises(convert.NotConverted) as caught:
            dbm.Database(self.folder)
        self.assertIn("damaged", str(caught.exception))
        self.assertEqual(self.path.read_bytes(), damaged)

    def test_harmless_leftovers_do_not_get_in_the_way(self):
        """Catches: an empty or finished file beside the data stopping the conversion for good, or
        adding a full copy at every attempt."""
        for end, data in (("-journal", b""), ("-journal", bytes(512) + b"old page" * 3000), ("-wal", b""),
                          ("-wal", b"junk" * 50), ("-shm", b""), ("-shm", bytes(32768))):
            with self.subTest(end=end, size=len(data)):
                folder = shutil.copytree(self.folder, self.tmp / f"harmless{end}{len(data)}")
                side = folder / f"organizer.db{end}"
                side.write_bytes(data)
                db = dbm.Database(folder)
                db.close()
                self.assertEqual(db.settled, "")
                self.assertNothingLost(self.before, folder / "organizer.db", "13")
                self.assertFalse(dbm.must_convert(folder))
                side.write_bytes(data)
                dbm.Database(folder).close()                    # and with data of today's version
                self.assertEqual(list((folder / "backups").glob("unfinished-*")), [])


class WhoseSave(Case):
    """Data of today's version: every opening that saves leaves its mark in it."""
    PAGE = 4096

    def stopped(self, folder, saves):
        """The app saves, then is ended in the middle of another save whose page 1 wasn't written."""
        subprocess.run([sys.executable, "-c", APP_STOPPED, str(folder), str(saves), str(PROJECT_ROOT)])
        path, journal = folder / "organizer.db", folder / "organizer.db-journal"
        self.assertEqual(journal.read_bytes()[:8], convert.JOURNAL_MAGIC)
        first = dict(unfinished._pages(journal))[1]
        path.write_bytes(first + path.read_bytes()[self.PAGE:])
        return path, journal

    def setUp(self):
        super().setUp()
        self.base = self.old("13", "base")
        db = dbm.Database(self.base)
        db.conn.execute("UPDATE messages SET body = ?", ("typed before 0 "[:13] * 90,))     # (then every save
        db.conn.commit()                                                                    # fits in its place)
        db.close()
        patch = mock.patch.object(unfinished, "WAIT_SECONDS", 0)
        patch.start()
        self.addCleanup(patch.stop)

    def test_another_copy_with_as_many_saves_is_not_taken_for_this_data(self):
        """Catches: two copies of a folder, saved equally often since: the unfinished save of one put over
        the newer texts of the other, without asking, with the words 'the data was repaired'."""
        for saves in (1, 2, 3):
            with self.subTest(saves=saves):
                a, b = (shutil.copytree(self.base, self.tmp / f"{n} {saves}") for n in "ab")
                db = dbm.Database(a)
                for n in range(saves):
                    db.conn.execute("UPDATE messages SET body = ?", (f"typed on A {n} " * 90,))
                    db.conn.commit()
                db.close()
                path, journal = self.stopped(b, saves)
                shutil.copyfile(a / "organizer.db", path)       # A's folder laid over B's
                newer = contents(a / "organizer.db")
                self.assertTrue(unfinished._belongs(path, journal))     # the counters say nothing
                with mock.patch.object(unfinished, "_same_openings", side_effect=unfinished._same_openings) as marks:
                    done = dbm.settle_unfinished(b)
                marks.assert_called_once()              # (so the repaired data was whole: it would have been used)
                self.assertEqual(contents(path), newer)
                self.assertIn("another copy", done)

    def test_this_datas_own_save_is_undone_without_asking(self):
        """Catches: a needless question after every crash: the marks prove that the save is this data's,
        although the half-saved file looks whole."""
        folder = shutil.copytree(self.base, self.tmp / "own")
        path, journal = self.stopped(folder, 1)
        alone = self.tmp / "alone.db"
        shutil.copy(path, alone)
        self.assertEqual(convert._sound(alone), [])
        half = contents(alone)
        done = dbm.settle_unfinished(folder)
        self.assertIn("repaired", done)
        self.assertNotEqual(contents(path)["messages"], half["messages"])
        self.assertTrue(all(r["body"][1].startswith(b"typed on B 0") for r in contents(path)["messages"].values()))

    def test_marks_that_prove_nothing(self):
        """Catches: more being claimed than the marks say: pages without the newest opening in them, or
        data that has no marks yet."""
        alone = self.base / "organizer.db"
        self.assertIsNone(unfinished._same_openings(alone, alone, []))
        db = dbm.Database(self.base)
        db.add_todo("x")
        uid = db.conn.execute("SELECT uid FROM writers ORDER BY id DESC").fetchone()[0].encode()
        db.close()
        self.assertIsNone(unfinished._same_openings(alone, alone, [(5, b"something else")]))
        self.assertTrue(unfinished._same_openings(alone, alone, [(5, b".." + uid + b"..")]))
        old = self.old("13", "no marks") / "organizer.db"
        self.assertIsNone(unfinished._same_openings(old, old, [(5, uid)]))

    def test_words_only_say_what_is_known(self):
        """Catches: 'belongs to another copy' or 'was repaired' after the person decided something the app
        couldn't tell."""
        for choice, right, wrong in ((unfinished.LEAVE_OUT, "you chose", "another copy"),
                                     (unfinished.REPAIR, "you chose", "repaired")):
            folder = shutil.copytree(self.base, self.tmp / choice)
            self.stopped(folder, 1)
            with mock.patch.object(unfinished, "_same_openings", return_value=None):
                done = dbm.settle_unfinished(folder, choice)
            self.assertIn(right, done)
            self.assertNotIn(wrong, done)

    def test_another_program_writing_meanwhile_stops_it(self):
        """Catches: the data changed by us although somebody else changed it while we were trying."""
        folder = shutil.copytree(self.base, self.tmp / "busy")
        path, journal = self.stopped(folder, 1)
        real, raw = unfinished._whole, path.read_bytes()

        def meanwhile(p):
            with journal.open("ab") as f:
                f.write(b"more")
            return real(p)
        with mock.patch.object(unfinished, "_whole", meanwhile), self.assertRaises(convert.NotConverted) as caught:
            dbm.settle_unfinished(folder)
        self.assertIn("Another program", str(caught.exception))
        self.assertEqual(path.read_bytes(), raw)
        self.assertTrue(journal.exists())

    def test_the_kept_copy_is_on_the_disk_before_anything_is_decided(self):
        """Catches: the data changed while the kept copy is only in the computer's memory: a power cut would
        lose both."""
        folder = shutil.copytree(self.base, self.tmp / "flush")
        self.stopped(folder, 1)
        steps, real = [], unfinished._whole
        with mock.patch.object(unfinished, "save_to_disk", side_effect=lambda p: steps.append(Path(p).name)), \
                mock.patch.object(unfinished, "_whole", side_effect=lambda p: steps.append("try") or real(p)):
            dbm.settle_unfinished(folder)
        self.assertEqual(steps[:3], ["organizer.db", "organizer.db-journal", "try"])
