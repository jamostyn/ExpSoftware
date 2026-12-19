"""Opening data folders made by older versions of the app (db.py: SCHEMA + _migrate).

The rule: a new column goes in SCHEMA for new folders AND in
Database._migrate() for existing ones, and SCHEMA_VERSION is bumped.
"""

import shutil
import sqlite3
from datetime import date

from student_organizer import db as dbm
from tests.helpers import (LOS_ANGELES, NEW_YORK, TempFolderCase, all_tables, computer_in,
                           table_columns)

# The tables exactly as version 5 of the app creates them (frozen copy, 2026-12-03).
# DO NOT edit this when the schema changes: it stands in for the data folders
# that already exist on the owner's computers.
V5_TABLES = """
CREATE TABLE students (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    grade TEXT DEFAULT '', grad_date TEXT DEFAULT '', school TEXT DEFAULT '',
    parent_name TEXT DEFAULT '', parent_email TEXT DEFAULT '', parent_phone TEXT DEFAULT '',
    notes TEXT DEFAULT '', active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE meetings (id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    meeting_at TEXT NOT NULL, duration_min INTEGER, title TEXT DEFAULT '',
    ai_summary TEXT DEFAULT '', notes TEXT DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    sent_at TEXT NOT NULL, recipient TEXT DEFAULT '', channel TEXT DEFAULT 'Email',
    subject TEXT DEFAULT '', body TEXT DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE problem_sets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    subject TEXT DEFAULT '', source_file TEXT DEFAULT '', notes TEXT DEFAULT '',
    created_at TEXT NOT NULL);
CREATE TABLE problems (id INTEGER PRIMARY KEY AUTOINCREMENT,
    set_id INTEGER NOT NULL REFERENCES problem_sets(id) ON DELETE CASCADE,
    section TEXT DEFAULT '', number TEXT DEFAULT '', prompt TEXT DEFAULT '',
    answer TEXT DEFAULT '', topic TEXT DEFAULT '', difficulty TEXT DEFAULT '');
CREATE TABLE attempts (id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    problem_id INTEGER NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
    attempted_at TEXT NOT NULL, context TEXT DEFAULT 'Homework', num_questions INTEGER,
    num_missed INTEGER, correct INTEGER, score REAL, time_spent_min REAL,
    student_answer TEXT DEFAULT '', notes TEXT DEFAULT '');
CREATE TABLE subjects (id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE student_subjects (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    PRIMARY KEY (student_id, subject_id));
CREATE TABLE plan_items (id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    problem_id INTEGER NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'Session', position INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    done_attempt_id INTEGER REFERENCES attempts(id) ON DELETE SET NULL);
"""

# What version 6 added (frozen 2026-12-07). DO NOT edit, for the same reason.
V6_TABLES = V5_TABLES + """
ALTER TABLE students ADD COLUMN preferred_name TEXT DEFAULT '';
CREATE TABLE contacts (id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    relationship TEXT NOT NULL DEFAULT '', name TEXT DEFAULT '', email TEXT DEFAULT '',
    phone TEXT DEFAULT '');
"""

# What version 7 added (frozen 2026-12-07). DO NOT edit, for the same reason.
V7_TABLES = V6_TABLES + """
ALTER TABLE students ADD COLUMN time_zone TEXT DEFAULT '';
ALTER TABLE meetings ADD COLUMN utc_offset INTEGER;
ALTER TABLE messages ADD COLUMN utc_offset INTEGER;
ALTER TABLE attempts ADD COLUMN utc_offset INTEGER;
ALTER TABLE plan_items ADD COLUMN utc_offset INTEGER;
"""

# What version 8 added (frozen 2026-12-09). DO NOT edit, for the same reason.
V8_TABLES = V7_TABLES + """
CREATE TABLE tags (id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE student_tags (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (student_id, tag_id));
"""

# What version 9 added (frozen 2026-12-09). DO NOT edit, for the same reason.
V9_TABLES = V8_TABLES + """
ALTER TABLE meetings ADD COLUMN ai_summary_rich TEXT DEFAULT '';
ALTER TABLE meetings ADD COLUMN notes_rich TEXT DEFAULT '';
ALTER TABLE messages ADD COLUMN body_rich TEXT DEFAULT '';
"""

# What version 10 added (frozen 2026-12-09). DO NOT edit, for the same reason.
V10_TABLES = V9_TABLES + """
CREATE TABLE updates (id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL, utc_offset INTEGER, body TEXT DEFAULT '',
    recipients TEXT DEFAULT '', meeting_ids TEXT DEFAULT '', pdf_file TEXT DEFAULT '');
"""

# What version 11 added (frozen 2026-12-09). DO NOT edit, for the same reason.
V11_TABLES = V10_TABLES + """
ALTER TABLE meetings ADD COLUMN subject TEXT DEFAULT '';
"""

# What version 12 added (frozen 2026-12-10). DO NOT edit, for the same reason.
V12_TABLES = V11_TABLES + """
CREATE TABLE todos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER REFERENCES students(id) ON DELETE CASCADE,
    text        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    done_at     TEXT DEFAULT ''
);
"""

# What version 13 added (frozen 2026-12-13). DO NOT edit, for the same reason.
V13_TABLES = V12_TABLES + """
ALTER TABLE students ADD COLUMN first_name TEXT DEFAULT '';
ALTER TABLE students ADD COLUMN last_name TEXT DEFAULT '';
"""

# What version 14 added first (frozen 2026-12-13): the shape of a folder a development copy upgraded
# before the "No parent" mark existed. Version 14 was never released, so that column was added to
# version 14 itself. DO NOT edit, for the same reason.
V14_EARLY_TABLES = V13_TABLES + """
ALTER TABLE students ADD COLUMN no_counselor INTEGER NOT NULL DEFAULT 0;
ALTER TABLE contacts ADD COLUMN role TEXT NOT NULL DEFAULT '';
ALTER TABLE messages ADD COLUMN cc TEXT DEFAULT '';
ALTER TABLE updates ADD COLUMN cc TEXT DEFAULT '';
CREATE UNIQUE INDEX idx_contacts_role ON contacts(student_id, role) WHERE role != '';
"""

# What version 14 was next (frozen 2026-12-13): with the "No parent" mark, before to-dos had a
# deadline. DO NOT edit, for the same reason.
V14_MID_TABLES = V14_EARLY_TABLES + """
ALTER TABLE students ADD COLUMN no_parent INTEGER NOT NULL DEFAULT 0;
"""

# What version 14 was next (frozen 2026-12-13): with deadlines, before the records of who is who and
# what changed. DO NOT edit, for the same reason.
V14_LATE_TABLES = V14_MID_TABLES + """
ALTER TABLE todos ADD COLUMN due TEXT DEFAULT '';
"""

# What version 14 was next (frozen 2026-12-13): with the records of who is who and what changed, before imports.
# DO NOT edit, for the same reason.
V14_RECORDED_TABLES = V14_LATE_TABLES + """
CREATE TABLE writers (
    id INTEGER PRIMARY KEY, uid TEXT NOT NULL UNIQUE, computer TEXT DEFAULT '', started TEXT NOT NULL,
    last INTEGER NOT NULL DEFAULT 0);
CREATE TABLE identity (
    id INTEGER PRIMARY KEY, uid TEXT NOT NULL UNIQUE, tbl TEXT NOT NULL, row_key,
    writer INTEGER REFERENCES writers(id), n INTEGER, at TEXT,
    deleted_writer INTEGER REFERENCES writers(id), deleted_n INTEGER, deleted_at TEXT,
    old_key, old_at TEXT, old_print TEXT);
CREATE UNIQUE INDEX idx_identity_row ON identity(tbl, row_key) WHERE deleted_at IS NULL;
CREATE TABLE field_changes (
    id INTEGER PRIMARY KEY, record INTEGER NOT NULL REFERENCES identity(id), part TEXT NOT NULL,
    writer INTEGER NOT NULL REFERENCES writers(id), n INTEGER NOT NULL, at TEXT NOT NULL, base TEXT,
    UNIQUE (record, part));
"""

# What version 14 is now (frozen 2026-12-13). DO NOT edit, for the same reason.
V14_TABLES = V14_RECORDED_TABLES + """
CREATE TABLE aliases (uid TEXT PRIMARY KEY, record INTEGER NOT NULL REFERENCES identity(id), old_key,
    old_at TEXT, old_print TEXT);
CREATE TABLE questions (
    id INTEGER PRIMARY KEY, uid TEXT NOT NULL UNIQUE, record INTEGER NOT NULL REFERENCES identity(id),
    other INTEGER REFERENCES identity(id), part TEXT NOT NULL DEFAULT '', unused TEXT NOT NULL DEFAULT '',
    used_by TEXT NOT NULL DEFAULT '', used_at TEXT NOT NULL DEFAULT '', unused_by TEXT NOT NULL DEFAULT '',
    unused_at TEXT NOT NULL DEFAULT '', made TEXT NOT NULL, decided TEXT NOT NULL DEFAULT '');
CREATE TABLE imports (
    id INTEGER PRIMARY KEY, file_id TEXT NOT NULL, computer TEXT NOT NULL DEFAULT '',
    exported_at TEXT NOT NULL DEFAULT '', at TEXT NOT NULL, kept TEXT NOT NULL DEFAULT '',
    changes INTEGER NOT NULL DEFAULT 0);
"""

# What version 15 is now (frozen 2026-12-18: the typed notes of the Notes page). DO NOT edit.
V15_TABLES = V14_TABLES + """
CREATE TABLE student_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    written_at TEXT NOT NULL, utc_offset INTEGER, text TEXT NOT NULL DEFAULT '', text_rich TEXT NOT NULL DEFAULT '',
    placed_at TEXT NOT NULL DEFAULT '');
CREATE INDEX idx_student_notes_student ON student_notes(student_id);
"""

# What version 16 is now (frozen 2026-12-18: formatting for practice notes, problems and update emails). DO NOT edit.
V16_TABLES = V15_TABLES + """
ALTER TABLE problem_sets ADD COLUMN notes_rich TEXT DEFAULT '';
ALTER TABLE problems ADD COLUMN prompt_rich TEXT DEFAULT '';
ALTER TABLE attempts ADD COLUMN notes_rich TEXT DEFAULT '';
ALTER TABLE updates ADD COLUMN body_rich TEXT DEFAULT '';
"""

# The earliest shape the upgrade code knows about: before graduation dates,
# sections, homework/session logging, subjects and plans existed.
EARLIEST_TABLES = """
CREATE TABLE students (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    grade TEXT DEFAULT '', school TEXT DEFAULT '', parent_name TEXT DEFAULT '',
    parent_email TEXT DEFAULT '', parent_phone TEXT DEFAULT '', notes TEXT DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL);
CREATE TABLE problem_sets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
    subject TEXT DEFAULT '', source_file TEXT DEFAULT '', notes TEXT DEFAULT '',
    created_at TEXT NOT NULL);
CREATE TABLE problems (id INTEGER PRIMARY KEY AUTOINCREMENT, set_id INTEGER NOT NULL,
    number TEXT DEFAULT '', prompt TEXT DEFAULT '', answer TEXT DEFAULT '',
    topic TEXT DEFAULT '', difficulty TEXT DEFAULT '');
CREATE TABLE attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER NOT NULL,
    problem_id INTEGER NOT NULL, attempted_at TEXT NOT NULL, correct INTEGER, score REAL,
    time_spent_min REAL, student_answer TEXT DEFAULT '', notes TEXT DEFAULT '');
"""


def shape(conn) -> dict:
    return {t: table_columns(conn, t) for t in all_tables(conn)}


class Upgrades(TempFolderCase):
    def make_old_folder(self, script: str, extra_sql: str = ""):
        folder = self.tmp / "old"
        folder.mkdir()
        conn = sqlite3.connect(folder / "organizer.db")
        conn.executescript(script + extra_sql)
        conn.commit()
        conn.close()
        return folder

    def fresh_shape(self) -> dict:
        return shape(self.open_db(self.tmp / "fresh").conn)

    def test_version_5_folder_ends_up_identical_to_a_new_one(self):
        """Catches: a column or table added to SCHEMA but not to _migrate(), so the
        app crashes on every existing data folder while working on new ones."""
        upgraded = self.open_db(self.make_old_folder(V5_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_6_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since contacts were added."""
        upgraded = self.open_db(self.make_old_folder(V6_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_7_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since time zones were added."""
        upgraded = self.open_db(self.make_old_folder(V7_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_8_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since tags were added."""
        upgraded = self.open_db(self.make_old_folder(V8_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_9_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since formatted text was added."""
        upgraded = self.open_db(self.make_old_folder(V9_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_10_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since updates were added."""
        upgraded = self.open_db(self.make_old_folder(V10_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_11_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since sessions got subjects."""
        upgraded = self.open_db(self.make_old_folder(V11_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_12_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since the to-do list."""
        upgraded = self.open_db(self.make_old_folder(V12_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_13_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since first and last names."""
        upgraded = self.open_db(self.make_old_folder(V13_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_version_14_folder_ends_up_identical_to_a_new_one(self):
        """Catches: the same mistake for folders made since contact roles, CC and the
        'No counselor' and 'No parent' marks and to-do deadlines."""
        for tables in (V14_LATE_TABLES, V14_RECORDED_TABLES, V14_TABLES, V15_TABLES, V16_TABLES):
            folder = self.make_old_folder(tables)
            upgraded = self.open_db(folder)
            self.assertEqual(shape(upgraded.conn), self.fresh_shape())
            upgraded.close()
            shutil.rmtree(folder)

    def test_a_version_14_folder_without_deadlines_gets_the_column_and_keeps_its_to_dos(self):
        """Catches: a folder a development copy upgraded to 14 before to-dos had a deadline (and
        one from the early 14, which also lacks it) failing to open, losing a to-do or its
        ticked-off time, being given a deadline it never had, or being changed without a kept
        copy."""
        for name, tables in (("mid", V14_MID_TABLES), ("early", V14_EARLY_TABLES)):
            with self.subTest(name):
                folder = self.make_old_folder(tables, """
                    INSERT INTO students (id, name, created_at) VALUES (1, 'Ana', 'x');
                    INSERT INTO todos (id, student_id, text, created_at, done_at)
                        VALUES (1, 1, 'Print sheet', '2026-12-01 09:00', '');
                    INSERT INTO todos (id, student_id, text, created_at, done_at)
                        VALUES (2, NULL, 'Buy pens', '2026-12-01 09:00', '2026-12-02 10:00');
                    PRAGMA user_version = 14;""")
                db = self.open_db(folder)
                self.assertEqual(shape(db.conn), self.fresh_shape())
                self.assertEqual([tuple(r) for r in db.conn.execute(
                    "SELECT id, student_id, text, done_at, due FROM todos ORDER BY id")],
                    [(1, 1, "Print sheet", "", ""), (2, None, "Buy pens", "2026-12-02 10:00", "")])
                self.assertTrue((folder / "backups" / f"before-v{dbm.SCHEMA_VERSION}.db").exists())
                db.update_todo(1, "Print sheet", 1, "2026-12-20")
                db.close()
                again = self.open_db(folder)
                self.assertEqual(again.list_todos()[0]["due"], "2026-12-20")
                again.close()
                shutil.rmtree(folder)

    def test_a_version_13_folder_keeps_its_to_dos_with_no_deadline(self):
        """Catches: the 13 -> 14 upgrade dropping or changing a to-do, or giving one a deadline."""
        db = self.open_db(self.make_old_folder(V13_TABLES, """
            INSERT INTO todos (id, text, created_at, done_at) VALUES (1, 'Buy pens', 'x', '');
            INSERT INTO todos (id, text, created_at, done_at) VALUES (2, 'Old one', 'x', 'y');"""))
        self.assertEqual([tuple(r) for r in db.conn.execute(
            "SELECT id, text, done_at, due FROM todos ORDER BY id")],
            [(1, "Buy pens", "", ""), (2, "Old one", "y", "")])

    def test_an_early_version_14_folder_gets_the_no_parent_column_and_keeps_everything(self):
        """Catches: a folder already upgraded to 14 by a development copy (no `no_parent`
        column, stamped 14) failing to open, losing a student or a contact, getting a mark it
        never had, having its contact roles redone, or being changed without a kept copy."""
        folder = self.make_old_folder(V14_EARLY_TABLES, """
            INSERT INTO students (id, name, created_at, no_counselor) VALUES (1, 'Ana', 'x', 1);
            INSERT INTO students (id, name, created_at) VALUES (2, 'Ben', 'x');
            INSERT INTO contacts (student_id, relationship, name, email, role)
                VALUES (1, 'Mother', 'Pat', 'pat@example.com', 'primary_parent');
            INSERT INTO contacts (student_id, relationship, name, email, role)
                VALUES (2, 'Mother', 'Kim', 'kim@example.com', '');
            PRAGMA user_version = 14;""")
        db = self.open_db(folder)
        self.assertEqual(shape(db.conn), self.fresh_shape())
        self.assertEqual([tuple(r) for r in db.conn.execute(
            "SELECT id, no_counselor, no_parent FROM students ORDER BY id")], [(1, 1, 0), (2, 0, 0)])
        self.assertEqual([tuple(r) for r in db.conn.execute(
            "SELECT student_id, name, role FROM contacts ORDER BY id")],
            [(1, "Pat", "primary_parent"), (2, "Kim", "")])        # Kim stays unmarked: no re-sort
        self.assertTrue((folder / "backups" / f"before-v{dbm.SCHEMA_VERSION}.db").exists())
        db.update_student(1, no_parent=1)
        db.close()
        self.assertEqual(self.open_db(folder).get_student(1)["no_parent"], 1)   # reopened: kept

    def names(self, db):
        return [tuple(r) for r in db.conn.execute(
            "SELECT name, first_name, last_name FROM students ORDER BY id")]

    def test_upgrade_splits_every_name_without_changing_it_and_only_once(self):
        """Catches: a name lost or altered by the upgrade (one word, several-word surname,
        extra spaces), first + last not rebuilding the old name, or a second open
        changing anything."""
        old = ["Ana Example", "Madonna", "Mary Ann  Van Dyke", "  Spaced   Out  ", ""]
        folder = self.make_old_folder(V12_TABLES, "".join(
            f"INSERT INTO students (name, created_at) VALUES ('{n}', 'x');" for n in old))
        db = self.open_db(folder)
        got = self.names(db)
        self.assertEqual([r[0] for r in got], old)                     # `name` untouched
        self.assertEqual(got[:4], [("Ana Example", "Ana", "Example"), ("Madonna", "Madonna", ""),
                                   ("Mary Ann  Van Dyke", "Mary", "Ann Van Dyke"),
                                   ("  Spaced   Out  ", "Spaced", "Out")])
        for name, first, last in got:                                  # nothing lost
            self.assertEqual(" ".join(f"{first} {last}".split()), " ".join(name.split()))
        db.close()
        self.assertEqual(self.names(self.open_db(folder)), got)        # twice: the same

    def test_a_split_corrected_by_hand_survives_reopening(self):
        """Catches: a name stored with double spaces looking mismatched on every open, so
        a split the tutor corrected is overwritten by the automatic one."""
        folder = self.make_old_folder(V12_TABLES, """
            INSERT INTO students (name, created_at) VALUES ('Mary  Ann Smith', 'x');""")
        db = self.open_db(folder)
        self.assertEqual(self.names(db), [("Mary  Ann Smith", "Mary", "Ann Smith")])
        db.update_student(1, first_name="Mary Ann", last_name="Smith")   # the tutor's fix
        self.assertEqual(self.names(db), [("Mary Ann Smith", "Mary Ann", "Smith")])
        db.close()
        self.assertEqual(self.names(self.open_db(folder)),
                         [("Mary Ann Smith", "Mary Ann", "Smith")])
        # Spaced-out name whose split was corrected by hand (name itself left as stored).
        db = self.open_db(folder)
        db.conn.execute("UPDATE students SET name = 'Mary  Ann  Smith'")
        db.conn.commit()
        db.close()
        self.assertEqual(self.names(self.open_db(folder))[0][1:], ("Mary Ann", "Smith"))

    def test_a_name_changed_by_an_older_copy_of_the_app_is_split_again(self):
        """Catches: first and last names going stale after an older app version edits `name`."""
        folder = self.tmp / "data"
        db = self.open_db(folder)
        db.add_student(first_name="Ana", last_name="Example")
        db.conn.execute("UPDATE students SET name = 'Beth Other'")
        db.conn.commit()
        db.close()
        self.assertEqual(self.names(self.open_db(folder)), [("Beth Other", "Beth", "Other")])

    def test_upgrade_gives_one_subject_students_sessions_that_subject_once(self):
        """Catches: old sessions of a one-subject student left without it; a student
        with several subjects (or none) getting a guessed one; or the fill-in running
        again later, overwriting a subject the tutor cleared or changed."""
        folder = self.make_old_folder(V10_TABLES, """
            INSERT INTO students (id, name, created_at) VALUES (1, 'One', 'x'), (2, 'Two', 'x'),
                (3, 'None', 'x');
            INSERT INTO subjects (id, name) VALUES (1, 'Subject A'), (2, 'Subject B');
            INSERT INTO student_subjects VALUES (1, 1), (2, 1), (2, 2);
            INSERT INTO meetings (student_id, meeting_at, created_at) VALUES
                (1, '2026-11-01 16:00', 'x'), (1, '2026-11-08 16:00', 'x'),
                (2, '2026-11-01 16:00', 'x'), (3, '2026-11-01 16:00', 'x');
        """)
        db = self.open_db(folder)
        got = [tuple(r) for r in db.conn.execute("SELECT student_id, subject FROM meetings ORDER BY id")]
        self.assertEqual(got, [(1, "Subject A"), (1, "Subject A"), (2, ""), (3, "")])
        db.conn.execute("UPDATE meetings SET subject = '' WHERE id = 1")
        db.conn.commit()
        db.close()
        again = self.open_db(folder)
        self.assertEqual(again.get_meeting(1)["subject"], "")
        self.assertEqual(again.get_meeting(2)["subject"], "Subject A")   # the fill-in was saved

    def test_upgrade_keeps_old_text_and_adds_no_formatting(self):
        """Catches: the upgrade to formatted text changing or losing saved summaries."""
        folder = self.make_old_folder(V8_TABLES, """
            INSERT INTO students (name, created_at) VALUES ('Ana', 'x');
            INSERT INTO meetings (student_id, meeting_at, ai_summary, created_at) VALUES
                (1, '2026-01-15 16:30', 'old summary', 'x');
        """)
        m = self.open_db(folder).list_meetings(1)[0]
        self.assertEqual((m["ai_summary"], m["ai_summary_rich"]), ("old summary", ""))

    def test_upgraded_folder_gets_the_starting_tag_once(self):
        """Catches: data from before tags arriving with no 'Before Software' tag to use."""
        upgraded = self.open_db(self.make_old_folder(V7_TABLES))
        self.assertEqual(upgraded.names("tag"), ["Before Software"])

    def test_old_times_keep_their_text_and_gain_the_zone_they_were_upgraded_in(self):
        """Catches: the upgrade rewriting saved times, using one offset for summer and
        winter, or re-deciding the zone each time the folder is opened elsewhere."""
        folder = self.make_old_folder(V6_TABLES, """
            INSERT INTO students (name, created_at) VALUES ('Ana', 'x');
            INSERT INTO meetings (student_id, meeting_at, created_at) VALUES
                (1, '2026-01-15 16:30', 'x'), (1, '2026-07-15 16:30', 'x');
        """)
        with computer_in(NEW_YORK):
            dbm.Database(folder).close()
        with computer_in(LOS_ANGELES):
            db = self.open_db(folder)
            raw = [tuple(r) for r in db.conn.execute(
                "SELECT meeting_at, utc_offset FROM meetings ORDER BY id")]
            self.assertEqual(raw, [("2026-01-15 16:30", -300), ("2026-07-15 16:30", -240)])
            self.assertEqual([m["meeting_at"] for m in db.list_meetings(1)],
                             ["2026-07-15 13:30", "2026-01-15 13:30"])

    def test_earliest_folder_ends_up_identical_to_a_new_one(self):
        """Catches: an upgrade step being removed from _migrate() while old data
        folders (or old backups) still need it."""
        upgraded = self.open_db(self.make_old_folder(EARLIEST_TABLES))
        self.assertEqual(shape(upgraded.conn), self.fresh_shape())

    def test_schema_version_is_bumped_when_the_tables_change(self):
        """Catches: changing the tables without bumping SCHEMA_VERSION."""
        conn = sqlite3.connect(":memory:")
        self.addCleanup(conn.close)
        conn.executescript(V16_TABLES)
        if shape(conn) != self.fresh_shape():
            self.assertGreater(dbm.SCHEMA_VERSION, 16)
        else:
            self.assertEqual(dbm.SCHEMA_VERSION, 16)

    def test_data_from_a_newer_version_is_refused_untouched(self):
        """Catches: a computer that hasn't been updated opening newer data, where it would
        drop what it doesn't know about and stamp the version back down."""
        self.open_db().close()
        path = self.tmp / "data" / dbm.DB_FILENAME
        conn = sqlite3.connect(path)
        conn.execute(f"PRAGMA user_version = {dbm.SCHEMA_VERSION + 1}")
        conn.close()
        before = path.read_bytes()
        with self.assertRaises(dbm.NewerData):
            dbm.Database(self.tmp / "data")
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse(list((self.tmp / "data" / dbm.BACKUPS_DIR).glob("*")))

    def test_version_number_is_stamped_on_the_file(self):
        """Catches: the database file no longer recording which version wrote it."""
        db = self.open_db()
        stamped = db.conn.execute("PRAGMA user_version").fetchone()[0]
        self.assertEqual(stamped, dbm.SCHEMA_VERSION)

    def test_upgrade_never_loses_existing_rows(self):
        """Catches: a migration that drops or rewrites the tutor's data."""
        folder = self.make_old_folder(V5_TABLES, """
            INSERT INTO students (name, grad_date, notes, created_at)
                VALUES ('Made-up Ana', '2028', 'keep me', '2026-01-01 10:00');
            INSERT INTO meetings (student_id, meeting_at, ai_summary, created_at)
                VALUES (1, '2026-11-15 16:30', 'summary text', '2026-11-15 17:00');
            INSERT INTO subjects (name, position) VALUES ('Only Subject', 1);
        """)
        db = self.open_db(folder)
        student = db.list_students()[0]
        self.assertEqual((student["name"], student["grad_date"], student["notes"]),
                         ("Made-up Ana", "2028", "keep me"))
        self.assertEqual(db.list_meetings(student["id"])[0]["ai_summary"], "summary text")
        # A subject the tutor added is kept, and nothing is added to the list.
        self.assertEqual(db.subject_names(), ["Only Subject"])

    def test_upgrade_leaves_the_subject_list_alone(self):
        """Catches: an upgrade deleting, adding or reordering subjects, or a student losing
        a subject they are down for."""
        folder = self.make_old_folder(V5_TABLES, """
            INSERT INTO students (name, created_at) VALUES ('Ana', 'x');
            INSERT INTO subjects (name, position) VALUES
                ('Subject B', 1), ('Subject A', 2), ('My Own', 3);
            INSERT INTO student_subjects VALUES (1, 1);
        """)
        db = self.open_db(folder)
        self.assertEqual(db.subject_names(), ["Subject B", "Subject A", "My Own"])
        self.assertEqual(db.get_student_subjects(1), ["Subject B"])

    def test_parent_details_become_a_contact_once(self):
        """Catches: existing parents' names, emails or phones vanishing from the app,
        the old columns being wiped, or a deleted contact returning on every open."""
        for label, tables in (("v5", V5_TABLES), ("earliest", EARLIEST_TABLES)):
            with self.subTest(tables=label):
                folder = self.tmp / label
                folder.mkdir()
                conn = sqlite3.connect(folder / "organizer.db")
                conn.executescript(tables + """
                    INSERT INTO students (name, school, parent_name, parent_email,
                                          parent_phone, created_at) VALUES
                        ('Ana', 'North High', 'Pat', 'pat@example.com', '555-0100', 'x'),
                        ('Ben', '', '', 'only@example.com', NULL, 'x'),
                        ('Cy', '', '', '', '', 'x');
                """)
                conn.close()
                db = dbm.Database(folder)
                got = [[(c["relationship"], c["name"], c["email"], c["phone"])
                        for c in db.list_contacts(sid)] for sid in (1, 2, 3)]
                self.assertEqual(got, [[("Parent", "Pat", "pat@example.com", "555-0100")],
                                       [("Parent", "", "only@example.com", "")], []])
                old = db.get_student(1)
                self.assertEqual((old["school"], old["parent_name"]), ("North High", "Pat"))
                db.set_student_contacts(1, [])
                made_up = db.add_subject("Made-up Subject")   # added by the tutor: stays
                db.close()
                again = self.open_db(folder)
                self.assertEqual(again.list_contacts(1), [])
                self.assertEqual(len(again.list_contacts(2)), 1)
                self.assertIn(made_up, [r["id"] for r in again.list_subjects()])

    def test_old_grade_field_becomes_a_graduation_year(self):
        """Catches: the one-time grade -> graduation year conversion being skipped,
        or a grade it can't convert ('College') being thrown away."""
        folder = self.make_old_folder(EARLIEST_TABLES, """
            INSERT INTO students (name, grade, notes, created_at) VALUES
                ('Eleventh Grader', '11', '', 'x'),
                ('College Kid', 'College', 'existing note', 'x');
        """)
        db = self.open_db(folder)
        rows = {r["name"]: r for r in db.list_students()}
        today = date.today()
        school_year_ends = today.year if today.month < 7 else today.year + 1
        self.assertEqual(rows["Eleventh Grader"]["grad_date"], str(school_year_ends + 1))
        self.assertEqual(rows["College Kid"]["grad_date"], "")
        self.assertEqual(rows["College Kid"]["notes"],
                         "existing note\n\n(Old grade setting: College)")

    def test_old_attempts_default_to_homework(self):
        """Catches: attempts logged before 'Homework / In session' existed showing
        up with no setting at all."""
        folder = self.make_old_folder(EARLIEST_TABLES, """
            INSERT INTO students (name, created_at) VALUES ('Ana', 'x');
            INSERT INTO problem_sets (name, created_at) VALUES ('Made-up Set', 'x');
            INSERT INTO problems (set_id, number) VALUES (1, 'Easy 1');
            INSERT INTO attempts (student_id, problem_id, attempted_at, correct)
                VALUES (1, 1, '2026-01-01 10:00', 1);
        """)
        db = self.open_db(folder)
        attempt = db.list_attempts(1)[0]
        self.assertEqual(attempt["context"], "Homework")
        self.assertEqual(db.student_stats(1)["accuracy"], 1.0)
