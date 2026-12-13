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

from student_organizer import convert, unfinished
from student_organizer import db as dbm
from tests.test_convert import Case, contents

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
        self.assertEqual(contents(self.folder / "backups" / "before-v14.db"), newer)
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
        """Catches: half a save kept, a needless question when the save is surely this data's (also when
        the half-saved file looks whole), or the repair done without telling where the copy is."""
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
                done = dbm.settle_unfinished(folder)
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
        damaged = damaged[:20000] + b"\xff" * 30000 + damaged[50000:]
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
