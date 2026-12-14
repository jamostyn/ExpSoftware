"""The export file (student_organizer/exchange.py). All data is made up."""

import json
import os
import sqlite3
import time
import unittest
import zipfile
from contextlib import closing
from unittest import mock

from student_organizer import convert, exchange, importing
from student_organizer import db as dbm
from tests import old_folders
from tests.helpers import QuickDisk, TempFolderCase
from tests.test_convert import contents


class Export(QuickDisk, TempFolderCase):
    def setUp(self):
        super().setUp()
        self.folder = old_folders.make(self.tmp / "data", "13")
        self.db = self.open_db(self.folder)
        self.file = self.tmp / f"made up{exchange.SUFFIX}"

    def unpack(self, file=None):
        to = self.tmp / f"unpacked {len(list(self.tmp.iterdir()))}"
        to.mkdir()
        return exchange.unpack(file or self.file, to)

    def rewrite(self, change=lambda about: None, **replaced):
        """A copy of the export with its contents list, or a file in it, changed."""
        other = self.tmp / f"changed{exchange.SUFFIX}"
        with zipfile.ZipFile(self.file) as z, zipfile.ZipFile(other, "w") as to:
            for name in z.namelist():
                data = z.read(name)
                if name == exchange.CONTENTS:
                    about = json.loads(data)
                    change(about)
                    data = json.dumps(about).encode()
                to.writestr(name, replaced.get(name.split(".")[0], data))
        return other

    def test_everything_comes_out_as_it_went_in(self):
        """Catches: a row, a value, a file or a template left out or changed by exporting; or anything in
        the data folder changed or left behind by it."""
        before = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        exchange.export(self.db, self.file)
        self.assertEqual({p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}, before)
        self.assertEqual([p.name for p in self.folder.iterdir() if p.name.startswith(exchange.SCRATCH)], [])
        got = self.unpack()
        here, there = contents(self.folder / "organizer.db"), contents(got.database)
        for table in here:
            self.assertEqual(sorted(map(repr, here[table].values())), sorted(map(repr, there[table].values())), table)
        self.assertEqual({n: p.read_bytes() for n, p in got.files.items()}, {
            p.relative_to(self.folder).as_posix(): data for p, data in before.items()
            if p.parts[len(self.folder.parts)] in ("problem_files", "updates", *exchange.WORDS_FILES)})
        self.assertEqual(len(got.files), 4)

    def test_what_was_deleted_is_not_in_the_file(self):
        """Catches: a deleted student still readable in the file that is carried around."""
        sid = self.db.add_student(name="Made-up Zebulon", active=1)
        self.db.add_meeting(sid, meeting_at="2026-12-01 10:00", notes="secret zebra " * 500)
        self.db.delete_student(sid)
        exchange.export(self.db, self.file)
        self.assertNotIn(b"secret zebra", self.unpack().database.read_bytes())

    def test_a_file_that_cannot_be_trusted_is_refused(self):
        """Catches: a damaged, cut short, newer or foreign file being used, or one that would write
        outside the data folder."""
        exchange.export(self.db, self.file)
        whole = self.file.read_bytes()

        def add(name):
            return lambda about: about["files"].append({"name": name, "size": 0, "sha256": ""})

        def renamed(name):
            other = self.tmp / f"renamed{exchange.SUFFIX}"
            with zipfile.ZipFile(self.rewrite(lambda a: a["files"][1].update(name=name))) as z, \
                    zipfile.ZipFile(other, "w") as to:
                for n in z.namelist():
                    to.writestr(name if n == "update_templates.json" else n, z.read(n))
            return other
        bad = {"cut short": whole[:len(whole) // 2], "empty": b"", "a byte changed":
               whole[:2000] + bytes([whole[2000] ^ 255]) + whole[2001:]}
        for name, data in bad.items():
            with self.subTest(name), self.assertRaisesRegex(exchange.BadExport, "damaged or not complete"):
                (self.tmp / f"bad{exchange.SUFFIX}").write_bytes(data)
                self.unpack(self.tmp / f"bad{exchange.SUFFIX}")
        for name in ("../evil.txt", "/evil.txt", "problem_files/../../evil.txt", "C:/evil.txt", "backups/evil.db",
                     "problem_files\\..\\evil.txt", "updates//x", "in-use.json"):
            with self.subTest(name), self.assertRaisesRegex(exchange.BadExport, "damaged"):
                self.unpack(renamed(name))
        with self.assertRaisesRegex(exchange.BadExport, "damaged"):
            self.unpack(self.rewrite(add("problem_files/missing.csv")))
        with self.assertRaisesRegex(exchange.BadExport, "damaged"):
            self.unpack(self.rewrite(organizer=b"SQLite format 3\0 not really"))
        for key in ("format", "data_version"):
            with self.assertRaisesRegex(exchange.BadExport, "newer version"):
                self.unpack(self.rewrite(lambda a, key=key: a.update({key: 99})))
        with self.assertRaisesRegex(exchange.BadExport, "not a file made by"):
            self.unpack(self.rewrite(lambda a: a.update(kind="x")))
        (self.tmp / "photo.jpg").write_bytes(b"x" * 100)
        with self.assertRaisesRegex(exchange.BadExport, "not a file made by"):
            self.unpack(self.tmp / "photo.jpg")
        self.assertFalse(list(self.tmp.parent.glob("evil*")) + list(self.tmp.rglob("evil*")))

    def test_a_file_from_an_older_version_is_brought_to_todays_form(self):
        """Catches: an export made before an update being unusable after it."""
        exchange.export(self.db, self.file)
        old = old_folders.make(self.tmp / "older", "12") / "organizer.db"
        data = old.read_bytes()

        def describe(about):
            with old.open("rb") as f:
                size, sha = exchange.digest(f)
            about["data_version"] = 12
            about["files"][0].update(size=size, sha256=sha)
        got = self.unpack(self.rewrite(describe, organizer=data))
        with closing(sqlite3.connect(got.database)) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], dbm.SCHEMA_VERSION)

    def test_a_failed_export_leaves_the_earlier_file_and_no_half_one(self):
        """Catches: a full disk, or a copy that isn't right, leaving half an export that looks whole."""
        exchange.export(self.db, self.file)
        was = self.file.read_bytes()
        full = OSError(28, "No space left on device")
        for target, name, effect in ((zipfile.ZipFile, "write", full), (exchange, "_read", exchange.BadExport("x")),
                                     (convert, "differences", lambda *a: ["x"])):
            with self.subTest(name), mock.patch.object(target, name, side_effect=effect):
                with self.assertRaises((OSError, exchange.BadExport)):
                    exchange.export(self.db, self.file)
            self.assertEqual(self.file.read_bytes(), was)
            self.assertEqual([p.name for p in self.tmp.iterdir() if "part" in p.name], [])
            self.assertEqual([p for p in self.folder.iterdir() if p.name.startswith(exchange.SCRATCH)], [])
        with self.assertRaisesRegex(exchange.BadExport, "outside the data folder"):
            exchange.export(self.db, self.folder / "x" / "y.expsoftware")

    def test_files_that_are_not_here_are_named(self):
        """Catches: an uploaded file or PDF that iCloud took away being left out without a word."""
        self.assertIn("problem_files/Zoë sheet.csv", {r[0] for r in self.db.conn.execute(
            "SELECT source_file FROM problem_sets")})
        self.assertNotIn("problem_files/Zoë sheet.csv", exchange.missing_files(self.db))
        (self.folder / "problem_files" / "Zoë sheet.csv").unlink()
        self.assertIn("problem_files/Zoë sheet.csv", exchange.missing_files(self.db))

    def test_what_stays_behind_is_said(self):
        """Catches: a file left out of the export without a word, or a whole export failing because of one name. What is
        outside the data folder is never taken along."""
        files = self.folder / "problem_files"
        (files / ".begins with a dot.csv").write_bytes(b"dot")
        (files / ".DS_Store").write_bytes(b"the Mac's own")
        out = []
        if os.name != "nt":                             # (Windows has no such names, and links need special rights)
            (files / "a").mkdir()
            for name in ("a/b.csv", "a\\b.csv", "c\\d.csv", "ends\\"):
                (files / name).write_bytes(name.encode())
            (self.tmp / "outside").mkdir()
            (self.tmp / "outside" / "private.txt").write_bytes(b"x")
            (files / "linked").symlink_to(self.tmp / "outside")
            (files / "linked.txt").symlink_to(self.tmp / "outside" / "private.txt")
            out = ["a\\b.csv (its name can't", "ends\\ (its name can't", "linked (a link", "linked.txt (a link"]
        left = [x for x in exchange.export(self.db, self.file) if "not on this computer" not in x]
        for said, wanted in zip(sorted(left), out, strict=True):
            self.assertTrue(said.startswith(f"problem_files/{wanted}"), said)
        got = {n: p.read_bytes() for n, p in self.unpack().files.items()}
        self.assertEqual(got["problem_files/.begins with a dot.csv"], b"dot")
        if out:
            self.assertEqual(got["problem_files/a/b.csv"], b"a/b.csv")
            self.assertEqual(got["problem_files/c/d.csv"], b"c\\d.csv")
        self.assertFalse([n for n in got if "linked" in n or "DS_Store" in n])

    def test_what_a_stopped_export_left_goes_at_the_next_start(self):
        """Catches: student data left behind, in the data folder or beside the export file, after the app was stopped; and
        a folder removed that is in use, or is the user's."""
        mine = self.folder / "exchange-notes"
        mine.mkdir()
        (mine / exchange.IN_USE).write_bytes(b"")
        stopped, half = exchange.OwnFolder(self.folder), self.tmp / f"x{exchange.SUFFIX}.part-{'0' * 32}"
        half.write_bytes(b"half")
        (stopped.path / exchange.HALF).write_text(str(half), encoding="utf-8")
        exchange.clean_up(self.folder)
        self.assertTrue(stopped.path.is_dir() and half.exists())
        stopped._lock.close()                           # (as the system does when a program ends)
        exchange.clean_up(self.folder)
        self.assertFalse(stopped.path.exists() or half.exists())
        self.assertTrue(mine.is_dir())

    def test_an_empty_folder_of_ours_that_was_left_goes_too(self):
        """Catches: one empty folder left in the data folder for good when the app was stopped just after making its
        working folder; and a folder removed that is new (about to be locked), holds something, or is not ours."""
        def make(name, age=3600, inside=None):
            folder = self.folder / name
            folder.mkdir()
            if inside:
                (folder / inside).write_bytes(b"x")
            os.utime(folder, (time.time() - age,) * 2)
            return folder
        ours = exchange.SCRATCH + "a" * 32
        gone = make(ours)
        stay = [make(exchange.SCRATCH + "b" * 32, age=5), make(exchange.SCRATCH + "c" * 32, inside="x.txt"),
                make(exchange.SCRATCH + "notes"), make(exchange.SCRATCH + "D" * 32), make("other")]
        exchange.clean_up(self.folder)
        self.assertFalse(gone.exists())
        self.assertTrue(all(p.is_dir() for p in stay))
        with mock.patch.object(exchange, "_locked", side_effect=sqlite3.OperationalError("locked")), \
                self.assertRaises(sqlite3.OperationalError):
            exchange.OwnFolder(self.folder)
        self.assertEqual(sorted(p.name for p in self.folder.glob(f"{exchange.SCRATCH}*")), sorted(p.name for p in stay[:-1]))

    def test_a_file_whose_records_do_not_fit_together_is_refused(self):
        """Catches: an error the window doesn't know, from a file that was changed after it was exported."""
        exchange.export(self.db, self.file)
        database = self.tmp / "changed.db"
        for sql in (
                "UPDATE identity SET writer = 999 WHERE id = 1",
                "INSERT INTO questions (uid, record, part, unused, made) VALUES ('q', 1, 'name', '{oops', 'x')"):
            database.write_bytes(self.unpack().database.read_bytes())
            with closing(sqlite3.connect(database)) as conn:
                conn.execute(sql)
                conn.commit()
            with database.open("rb") as f:
                size, sha = exchange.digest(f)
            file = self.rewrite(lambda about: about["files"][0].update(size=size, sha256=sha), organizer=database.read_bytes())
            with self.subTest(sql), self.assertRaisesRegex(exchange.BadExport, "doesn't fit together"):
                importing.prepare(self.folder, file)
