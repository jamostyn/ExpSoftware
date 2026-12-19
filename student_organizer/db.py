"""SQLite storage layer.

All student data lives in a single SQLite file inside the data folder the user
picks (``<data folder>/organizer.db``). Uploaded problem files are copied into
``<data folder>/problem_files/`` and automatic backups go to
``<data folder>/backups/``. Nothing is ever written next to the program itself.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from . import convert, note_chunks, recording, unfinished
from .convert import ADDED, Intended, NotConverted
from .contact_roles import PARENT, ROLE_COUNSELOR, ROLE_PRIMARY, choose_roles
from .in_use import NOTE, this_computer
from .times import DATE_FMT, local_offset, now_str, to_local, to_utc

DB_FILENAME = "organizer.db"
PROBLEM_FILES_DIR = "problem_files"
BACKUPS_DIR = "backups"
UPDATES_DIR = "updates"                    # <data folder>/updates/<student>/<date> ... .pdf
TEMPLATES_FILENAME = "update_templates.json"  # the update emails' wordings, kept with the data
UPDATE_WORDS_FILENAME = "update_words.json"   # the word used in them for several recipients
SEVERAL_KEY = "several_recipients"
MAX_BACKUPS = 15

SCHEMA_VERSION = 16

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,            -- the whole name: always first_name + ' ' + last_name
    first_name    TEXT DEFAULT '',          -- since version 13
    last_name     TEXT DEFAULT '',          -- since version 13; empty for a one-word name
    preferred_name TEXT DEFAULT '',         -- optional, e.g. a nickname
    grade         TEXT DEFAULT '',          -- legacy; replaced by grad_date
    grad_date     TEXT DEFAULT '',          -- 'YYYY', 'YYYY-MM' or 'YYYY-MM-DD'
    time_zone     TEXT DEFAULT '',          -- optional, e.g. 'America/New_York'
    school        TEXT DEFAULT '',          -- legacy; no longer shown
    parent_name   TEXT DEFAULT '',          -- legacy; replaced by contacts
    parent_email  TEXT DEFAULT '',          -- legacy; replaced by contacts
    parent_phone  TEXT DEFAULT '',          -- legacy; replaced by contacts
    notes         TEXT DEFAULT '',          -- legacy; old notes shown, not editable
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    no_counselor  INTEGER NOT NULL DEFAULT 0, -- since version 14; 1: the student has no counselor
    no_parent     INTEGER NOT NULL DEFAULT 0  -- since version 14; 1: the student has no primary parent
);

-- People to get in touch with about a student (can be the student themself).
CREATE TABLE IF NOT EXISTS contacts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    relationship  TEXT NOT NULL DEFAULT '', -- free text; contacts.py suggests some
    name          TEXT DEFAULT '',          -- may be blank when it is the student
    email         TEXT DEFAULT '',
    phone         TEXT DEFAULT '',
    role          TEXT NOT NULL DEFAULT ''  -- since version 14: '' | 'primary_parent' | 'counselor'
);
CREATE INDEX IF NOT EXISTS idx_contacts_student ON contacts(student_id);

CREATE TABLE IF NOT EXISTS meetings (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    meeting_at    TEXT NOT NULL,            -- 'YYYY-MM-DD HH:MM' as entered
    utc_offset    INTEGER,                  -- minutes, where it was entered
    duration_min  INTEGER,
    title         TEXT DEFAULT '',
    ai_summary    TEXT DEFAULT '',
    notes         TEXT DEFAULT '',
    ai_summary_rich TEXT DEFAULT '',        -- formatting for ai_summary (richtext.dump)
    notes_rich    TEXT DEFAULT '',          -- formatting for notes
    subject       TEXT DEFAULT '',          -- the subject's name (kept if it leaves the list)
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    sent_at       TEXT NOT NULL,            -- 'YYYY-MM-DD HH:MM' as entered
    utc_offset    INTEGER,                  -- minutes, where it was entered
    recipient     TEXT DEFAULT '',          -- who it went to (To)
    channel       TEXT DEFAULT 'Email',
    subject       TEXT DEFAULT '',
    body          TEXT DEFAULT '',
    body_rich     TEXT DEFAULT '',          -- formatting for body (richtext.dump)
    created_at    TEXT NOT NULL,
    cc            TEXT DEFAULT ''           -- since version 14: who was copied
);

-- Practice problems scaffold ------------------------------------------------
-- A problem set usually corresponds to one uploaded file.
CREATE TABLE IF NOT EXISTS problem_sets (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    subject       TEXT DEFAULT '',
    source_file   TEXT DEFAULT '',          -- path relative to data folder
    notes         TEXT DEFAULT '',
    created_at    TEXT NOT NULL,
    notes_rich    TEXT DEFAULT ''           -- since version 16: formatting for notes (rich_text.dump)
);

CREATE TABLE IF NOT EXISTS problems (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    set_id        INTEGER NOT NULL REFERENCES problem_sets(id) ON DELETE CASCADE,
    section       TEXT DEFAULT '',          -- e.g. Math / Reading
    number        TEXT DEFAULT '',          -- assignment name, e.g. 'Hard 2'
    prompt        TEXT DEFAULT '',
    answer        TEXT DEFAULT '',
    topic         TEXT DEFAULT '',
    difficulty    TEXT DEFAULT '',
    prompt_rich   TEXT DEFAULT ''           -- since version 16: formatting for prompt
);

CREATE TABLE IF NOT EXISTS attempts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    problem_id    INTEGER NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
    attempted_at  TEXT NOT NULL,            -- 'YYYY-MM-DD HH:MM' as entered
    utc_offset    INTEGER,                  -- minutes, where it was entered
    context       TEXT DEFAULT 'Homework',  -- 'Homework' or 'Session'
    num_questions INTEGER,                  -- questions in the assignment
    num_missed    INTEGER,                  -- HW: missed; Session: needed review
    correct       INTEGER,                  -- legacy: 1 / 0 / NULL
    score         REAL,                     -- optional 0-100
    time_spent_min REAL,
    student_answer TEXT DEFAULT '',
    notes         TEXT DEFAULT '',
    notes_rich    TEXT DEFAULT ''           -- since version 16: formatting for notes
);

-- Subjects you tutor (editable list) and which ones each student takes.
CREATE TABLE IF NOT EXISTS subjects (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    position  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS student_subjects (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    subject_id INTEGER NOT NULL REFERENCES subjects(id) ON DELETE CASCADE,
    PRIMARY KEY (student_id, subject_id)
);

-- Tags (editable list, e.g. 'Before Software') and which students have them.
CREATE TABLE IF NOT EXISTS tags (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    name      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    position  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS student_tags (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    tag_id     INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (student_id, tag_id)
);

-- Planned work: assignments queued for the next session(s) or given as homework.
-- An item stays "open" until a completion is logged for that assignment.
CREATE TABLE IF NOT EXISTS plan_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id      INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    problem_id      INTEGER NOT NULL REFERENCES problems(id) ON DELETE CASCADE,
    kind            TEXT NOT NULL DEFAULT 'Session',   -- 'Session' or 'Homework'
    position        INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL,
    utc_offset      INTEGER,                  -- minutes, where it was entered
    done_attempt_id INTEGER REFERENCES attempts(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS idx_plan_student ON plan_items(student_id, kind, position);

-- Updates written to a student's contacts (Write update): what was sent, to whom,
-- which sessions' notes went in the PDF, and where the PDF is.
CREATE TABLE IF NOT EXISTS updates (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    utc_offset  INTEGER,                    -- minutes, where it was written
    body        TEXT DEFAULT '',            -- the finished email text
    recipients  TEXT DEFAULT '',            -- the To addresses, as copied into the email
    meeting_ids TEXT DEFAULT '',            -- sessions in the PDF, e.g. '4,7,9'
    pdf_file    TEXT DEFAULT '',            -- path relative to the data folder
    cc          TEXT DEFAULT '',            -- since version 14: the CC addresses
    body_rich   TEXT DEFAULT ''             -- since version 16: formatting for body
);

-- To-dos the tutor adds by hand (the automatic ones are worked out, not stored).
CREATE TABLE IF NOT EXISTS todos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER REFERENCES students(id) ON DELETE CASCADE,  -- empty: not about one student
    text        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    done_at     TEXT DEFAULT '',             -- when it was ticked off; empty = still to do
    due         TEXT DEFAULT ''              -- since version 14: the deadline, 'YYYY-MM-DD'; empty = none
);

-- Notes the tutor types between sessions (version 15; note_chunks.py). placed_at '' = the open
-- draft (the field at the bottom of the Notes page); else the time of the session that closed it.
CREATE TABLE IF NOT EXISTS student_notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id  INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    written_at  TEXT NOT NULL,              -- 'YYYY-MM-DD HH:MM' when the typing began, as entered
    utc_offset  INTEGER,                    -- minutes, where it was entered
    text        TEXT NOT NULL DEFAULT '',
    text_rich   TEXT NOT NULL DEFAULT '',   -- formatting for text (richtext.dump)
    placed_at   TEXT NOT NULL DEFAULT ''    -- the closing session's time, for ordering only
);
CREATE INDEX IF NOT EXISTS idx_student_notes_student ON student_notes(student_id);

CREATE INDEX IF NOT EXISTS idx_meetings_student ON meetings(student_id, meeting_at);
CREATE INDEX IF NOT EXISTS idx_messages_student ON messages(student_id, sent_at);
CREATE INDEX IF NOT EXISTS idx_problems_set ON problems(set_id);
CREATE INDEX IF NOT EXISTS idx_attempts_student ON attempts(student_id, attempted_at);
"""

# Every table above is recorded (who is who, what changed): recording.py, whose own tables follow.
RECORDED = tuple(re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", SCHEMA))
SCHEMA += recording.TABLES

# The time each table is about. It is stored as entered, next to the UTC offset it was
# entered in (utc_offset); see times.py.
TIMES = {"meetings": "meeting_at", "messages": "sent_at", "attempts": "attempted_at",
         "plan_items": "created_at", "updates": "created_at", "student_notes": "written_at"}


def _shown(table: str, alias: str = "") -> str:
    """SQL: the table's time in the user's current zone, under its own name. Put it
    BEFORE '*' -- a row looked up by name gives the first match."""
    col = TIMES[table]
    return f"to_local({alias}{col}, {alias}utc_offset) AS {col}"


def _stored_date(day: str | None) -> str:
    """A date as it is saved ('YYYY-MM-DD') or '' for none; anything else is refused, so a
    to-do can't be saved with a deadline the lists can't read. Typed forms are read by
    todos.parse_due first."""
    if not day:
        return ""
    try:
        return datetime.strptime(day, DATE_FMT).strftime(DATE_FMT)
    except ValueError:
        raise ValueError(f"Not a date as 'YYYY-MM-DD': {day!r}") from None


def _moment(table: str, alias: str = "") -> str:
    """SQL: the table's time as an exact moment, for sorting and comparing."""
    return f"to_utc({alias}{TIMES[table]}, {alias}utc_offset)"


# Starting tag list, added once to every data folder (new or upgraded).
DEFAULT_TAGS = ["Before Software"]

# The two editable name lists: kind -> (list table, link table, link column).
LISTS = {"subject": ("subjects", "student_subjects", "subject_id"),
         "tag": ("tags", "student_tags", "tag_id")}

# The order contacts are listed in: the primary parent, the counselor, then everyone else
# in the order they were added.
CONTACT_ORDER = (f"CASE role WHEN '{ROLE_PRIMARY}' THEN 0 WHEN '{ROLE_COUNSELOR}' THEN 1 "
                 "ELSE 2 END, id")

# How many questions an attempt covers, and how many were right. Older rows that
# only have correct=1/0 count as a single question.
QUESTIONS_EXPR = ("CASE WHEN a.num_questions > 0 THEN a.num_questions "
                  "WHEN a.correct IS NOT NULL THEN 1 END")
RIGHT_EXPR = ("CASE WHEN a.num_questions > 0 THEN a.num_questions - COALESCE(a.num_missed, 0) "
              "WHEN a.correct IS NOT NULL THEN a.correct END")


def collapse(text: str | None) -> str:
    """The text with every run of spaces made one and the ends trimmed."""
    return " ".join((text or "").split())


def split_name(full: str | None) -> tuple[str, str]:
    """('first', 'last') of a whole name: the first word, and the rest (empty for a one-word
    name). The rule the update email slots always used."""
    first, _, last = collapse(full).partition(" ")
    return first, last


def first_last(student) -> tuple[str, str]:
    """A student's saved first and last name; worked out from `name` if they are not saved."""
    keys = student.keys()
    first = (student["first_name"] if "first_name" in keys else "") or ""
    last = (student["last_name"] if "last_name" in keys else "") or ""
    return (first, last) if first or last else split_name(student["name"])


class NewerData(Exception):
    """The data folder was last used by a newer version of the app."""


# -- is a stored database in today's form? ----------------------------------------------------
def _shape(conn) -> set:
    """Every (table, column) and (index,)."""
    out = {(r[0],) for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index' "
                                         "AND sql IS NOT NULL")}
    for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        out |= {(table, r[1]) for r in conn.execute(f"PRAGMA table_info({table!r})")}
    return out


@lru_cache(maxsize=1)
def _today() -> tuple[frozenset, list[Intended]]:
    """What a new data folder gets, from the same code that converts an old one: its shape, and what
    rows a conversion may add to (or mark in) the records of who is who."""
    new = Database.__new__(Database)
    new._connect(":memory:")
    new._upgrade()
    rules = [Intended("identity", ADDED, recording.right_when_added(new.conn, RECORDED)),
             Intended("identity", "deleted_at", recording.right_when_marked_gone(new.conn, RECORDED)),
             *(Intended(t, ADDED, "0") for t in recording.OURS if t != "identity")]
    shape = frozenset(_shape(new.conn))
    new.close()
    return shape, rules


def _todays_shape() -> frozenset:
    return _today()[0]


def _gone_ids(conn) -> list[tuple[str, int]]:
    """[(table, id)] of deleted rows that other rows still name."""
    out = set()
    for table in RECORDED:
        for key in conn.execute(f"PRAGMA foreign_key_list({table})").fetchall():
            out |= {(key[2], r[0]) for r in conn.execute(
                f"SELECT DISTINCT {key[3]} FROM {table} WHERE {key[3]} IS NOT NULL "
                f"AND {key[3]} NOT IN (SELECT id FROM {key[2]})")}
    sessions = {r[0] for r in conn.execute("SELECT id FROM meetings")}
    for (ids,) in conn.execute("SELECT CAST(meeting_ids AS BLOB) FROM updates WHERE meeting_ids <> ''"):
        named = {int(i) for i in ids.split(b",") if i.strip().isdigit() and len(i) < 19}
        out |= {("meetings", i) for i in named - sessions}
    return sorted(out, key=str)


def _names_to_fill(conn) -> list[tuple[int, str, str]]:
    """[(id, first, last)] of the students whose first and last name don't say what `name` says."""
    out = []
    for sid, name, first, last in conn.execute("SELECT id, name, first_name, last_name FROM students"):
        first, last = first or "", last or ""
        if collapse(f"{first} {last}") != collapse(name) or not (first or last):
            new = split_name(name)
            if new != (first, last):
                out.append((sid, *new))
    return out


def _version(conn) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _needs_conversion(conn) -> bool:
    """True if opening the data would have to change anything in it: an older version, a missing
    table, column or index, a time or a name saved by an older copy of the app, or a row nobody
    recorded."""
    return (_version(conn) < SCHEMA_VERSION or not _todays_shape() <= _shape(conn)
            or any(conn.execute(f"SELECT 1 FROM {t} WHERE utc_offset IS NULL LIMIT 1").fetchone()
                   for t in TIMES)
            or bool(_names_to_fill(conn)) or recording.incomplete(conn, RECORDED))


def _intended_changes(conn) -> tuple[list[Intended], dict]:
    """THE list of changes a conversion makes (``conn``: the data before it): which values already
    there may change and to what, and what a column the old data doesn't have must hold. Everything
    else must come out exactly the same; convert.py checks that on the person's own data. A new step
    in ``_upgrade`` needs a line here. Also returns the functions these lines use."""
    from .school import grad_from_grade
    shape = _shape(conn)
    under_notes = ("n.notes = COALESCE(o.notes, '') || CASE WHEN COALESCE(o.notes, '') = '' THEN '' "
                   "ELSE char(10, 10) END || ")
    changes = []
    for table, at in TIMES.items():
        known = "o.utc_offset IS NULL AND " if (table, "utc_offset") in shape else ""
        changes.append(Intended(table, "utc_offset", f"{known}n.utc_offset IS local_offset(o.{at})"))
    # First and last name follow `name` (which never changes) where they did not say the same. What
    # they said before goes under the notes.
    right = "n.first_name = first_of(o.name) AND n.last_name = last_of(o.name)"
    if ("students", "first_name") in shape:
        was = "COALESCE(o.first_name, '') || ' ' || COALESCE(o.last_name, '')"
        right += f" AND (collapse({was}) <> collapse(o.name) OR collapse({was}) = '')"
        changes.append(Intended("students", "notes", (
            f"collapse({was}) NOT IN ('', collapse(o.name)) AND {under_notes}"
            "'(First and last name before: ' || COALESCE(o.first_name, '') || ' / ' || "
            "COALESCE(o.last_name, '') || ')'")))
    changes += [Intended("students", c, right) for c in ("first_name", "last_name")]
    roles = _roles_to_mark(conn)
    if _version(conn) < 14:
        known = "COALESCE(o.role, '') = '' AND " if ("contacts", "role") in shape else ""
        changes.append(Intended("contacts", "role", f"{known}n.role = role_for(o.id)"))
    if ("students", "grad_date") not in shape:
        changes.append(Intended("students", "grad_date", "n.grad_date = year_for(o.grade)"))
        # An old grade that isn't a school year is written under the notes, which stay whole.
        changes.append(Intended("students", "notes", "year_for(o.grade) = '' AND o.grade <> '' AND "
                                f"{under_notes}'(Old grade setting: ' || o.grade || ')'"))
    if ("meetings", "subject") not in shape:
        only = ("CASE WHEN (SELECT COUNT(*) FROM old.student_subjects l WHERE l.student_id = o.student_id) = 1 "
                "THEN (SELECT s.name FROM old.student_subjects l JOIN old.subjects s ON s.id = l.subject_id "
                "WHERE l.student_id = o.student_id) ELSE '' END")
        changes.append(Intended("meetings", "subject", "n.subject IS "
                                + (only if ("student_subjects", "student_id") in shape else "''")))
    # SQLite's own list of the last id used in each table. It may rise, never fall: saved updates
    # name sessions by id, so an id must never be given out again.
    changes.append(Intended("sqlite_sequence", "seq", "n.seq >= o.seq"))
    return changes + _today()[1], {
        "fingerprint": recording.fingerprint,
        "collapse": collapse, "local_offset": lambda at: local_offset(at),
        "first_of": lambda name: split_name(name)[0], "last_of": lambda name: split_name(name)[1],
        "role_for": lambda contact: roles.get(contact, ""),
        "year_for": lambda grade: grad_from_grade(grade) or ""}


def _roles_to_mark(conn) -> dict[int, str]:
    """{contact id: role} the version 14 upgrade gives (``contact_roles.choose_roles``), for the
    students who have no mark yet."""
    if ("contacts", "id") not in _shape(conn):
        return {}
    rows: dict = {}
    cursor = conn.cursor()
    cursor.row_factory = sqlite3.Row
    marked = set()
    for c in cursor.execute("SELECT * FROM contacts ORDER BY id"):
        rows.setdefault(c["student_id"], []).append(c)
        if "role" in c.keys() and c["role"]:
            marked.add(c["student_id"])
    return {c["id"]: role for sid, people in rows.items() if sid not in marked
            for c, role in zip(people, choose_roles(people)) if role}


def settle_unfinished(folder: Path, choice: str = "") -> str:
    """Call before anything else opens the data: see unfinished.settle."""
    return unfinished.settle(Path(folder) / DB_FILENAME, Path(folder) / BACKUPS_DIR, choice)


def _is_sign_of_data(name: str) -> bool:
    """Would the app (or iCloud, which leaves '.<name>.icloud' for a file it has taken away) have left
    a file or folder of this name in a data folder?"""
    name = name.lower()
    return name != DB_FILENAME and (
        name in (BACKUPS_DIR, UPDATES_DIR, PROBLEM_FILES_DIR, TEMPLATES_FILENAME, UPDATE_WORDS_FILENAME, NOTE)
        or name.endswith(".icloud") or name.startswith(("organizer", convert.WORKING)))


def must_convert(folder: Path) -> bool:
    """True if the data in this folder is from an older version and would be converted on opening.
    False also when there is none or it is from a newer version (``Database`` then says so). Raises
    NotConverted if that can't be found out: data nobody could look at must not be opened."""
    path = Path(folder) / DB_FILENAME
    try:
        if not path.exists() or not path.stat().st_size:
            return False
        if unfinished.waiting(path.resolve()):
            raise NotConverted("An unfinished save is beside the data.")
        with closing(sqlite3.connect(path)) as conn:
            return _version(conn) <= SCHEMA_VERSION and _needs_conversion(conn)
    except Exception as exc:
        raise NotConverted("Your data could not be read, so it was not opened, and nothing was changed."
                           f"\n\nWhat went wrong: {convert.reason(exc)}") from exc


class Database:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / DB_FILENAME
        self._replaced = kept = None      # convert.safely's lock on the file it replaced
        self.settled = settle_unfinished(self.data_dir)     # before any opening
        self._refuse_lost()
        if self.path.exists() and self.path.stat().st_size:
            converts = must_convert(self.data_dir)
            self._refuse_newer()
            if converts:
                # Its kept copy takes the place of the usual one, so that trying again and again
                # can't push out the older backups.
                kept, self._replaced = convert.safely(
                    self.path, self.data_dir / BACKUPS_DIR, f"before-v{SCHEMA_VERSION}",
                    _needs_conversion, self._convert, _intended_changes)
            else:
                self._backup()
        try:
            self._connect(self.path)
            if not _shape(self.conn):           # nothing in it: a new data folder
                self._upgrade()
            recording.start(self.conn, RECORDED, this_computer())
        except Exception as exc:
            self.close()
            if kept:
                raise RuntimeError("Your data was converted to this version and checked, but could "
                                   f"not be opened after that:\n{convert.reason(exc)}\n\nOpen the app again. Your data "
                                   f"as it was before is in\n{kept}") from exc
            raise
        (self.data_dir / PROBLEM_FILES_DIR).mkdir(exist_ok=True)

    def _connect(self, path) -> None:
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.create_function("to_local", 2, to_local)
        self.conn.create_function("to_utc", 2, to_utc)
        self.conn.create_function("local_offset", 1, local_offset)
        self.conn.create_function("collapse", 1, collapse)
        self.conn.create_function("fingerprint", -1, recording.fingerprint)
        self.conn.execute("PRAGMA foreign_keys = ON")

    def _convert(self, copy: Path) -> None:
        """Bring a copy of the data to today's form (convert.safely calls this)."""
        self._connect(copy)
        try:
            self._upgrade()
        finally:
            self.conn.close()

    def _upgrade(self) -> None:
        """Every step from any older version to today's. Only ever run on a new database or on a
        copy (``_convert``), so it may stop anywhere."""
        had_contacts = self._has_table("contacts")
        had_tags = self._has_table("tags")
        stored_version = _version(self.conn)
        self.conn.executescript(f"BEGIN; {SCHEMA}")     # all in one save: each flush is slow on Windows
        self._migrate()
        self._fill_names()
        self._fill_offsets()
        if not had_tags:
            self.conn.executemany("INSERT OR IGNORE INTO tags (name, position) VALUES (?, ?)",
                                  [(n, i) for i, n in enumerate(DEFAULT_TAGS, start=1)])
        if not had_contacts:  # data folder from before version 6 (no-op on a new one)
            self._convert_parents()
        if stored_version < 14:
            self._mark_contact_roles()
        recording.identify(self.conn, RECORDED, _gone_ids(self.conn))      # last: of the finished rows
        self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        self.conn.commit()

    # -- housekeeping -----------------------------------------------------
    def _has_table(self, name: str) -> bool:
        return self.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                                 (name,)).fetchone() is not None

    def _refuse_newer(self) -> None:
        """An older app would quietly drop what it doesn't know about, so don't open it."""
        with closing(sqlite3.connect(self.path)) as conn:
            version = _version(conn)
        if version > SCHEMA_VERSION:
            raise NewerData("This data was last used by a newer version of the app. Update the "
                            "app on this computer, then open it again.\n\n"
                            "Nothing was changed.")

    def _refuse_lost(self) -> None:
        """No data where there are signs of some: moved, or not downloaded by a sync app. Starting an
        empty database here would take the place of the real one."""
        signs = sorted(p.name for p in self.data_dir.iterdir() if _is_sign_of_data(p.name))
        if not signs:
            return
        if self.path.exists() and self.path.stat().st_size:
            try:
                with closing(sqlite3.connect(self.path)) as conn:
                    if _shape(conn) & {("students", "name")}:
                        return
            except sqlite3.Error:
                return                      # there is something: must_convert says what is wrong
        raise NotConverted(
            f"There is no student data in {self.path}, but there was some here before (found: "
            f"{', '.join(signs[:4])}). If you copied the folder from another computer, close the app there "
            "and copy the whole folder again. If the file was moved, put it back. If iCloud or a "
            "similar service has taken it off this computer, download it again. Then open the app "
            "again.\n\nNothing was changed. To start with no data, choose an empty folder "
            "(File > Change data folder).")

    def _backup(self) -> None:
        """Copy the database to backups/ each time it's opened; keep the newest few."""
        backups = self.data_dir / BACKUPS_DIR
        backups.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        copy = backups / f"organizer-{stamp}.db"
        try:
            with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
        except sqlite3.Error:
            copy.unlink(missing_ok=True)        # half a copy must not count as one of the newest
            return
        old = sorted(backups.glob("organizer-*.db"))
        for f in old[:-MAX_BACKUPS]:
            try:
                f.unlink()
            except OSError:
                pass

    def _migrate(self) -> None:
        """Add columns introduced after a data folder was first created."""
        wanted = {
            "students": [("grad_date", "TEXT DEFAULT ''"),
                         ("preferred_name", "TEXT DEFAULT ''"),
                         ("time_zone", "TEXT DEFAULT ''"),
                         ("first_name", "TEXT DEFAULT ''"),
                         ("last_name", "TEXT DEFAULT ''"),
                         ("no_counselor", "INTEGER NOT NULL DEFAULT 0"),
                         ("no_parent", "INTEGER NOT NULL DEFAULT 0")],
            "contacts": [("role", "TEXT NOT NULL DEFAULT ''")],
            "todos": [("due", "TEXT DEFAULT ''")],
            "updates": [("cc", "TEXT DEFAULT ''"), ("body_rich", "TEXT DEFAULT ''")],
            "meetings": [("utc_offset", "INTEGER"), ("ai_summary_rich", "TEXT DEFAULT ''"),
                         ("notes_rich", "TEXT DEFAULT ''"), ("subject", "TEXT DEFAULT ''")],
            "messages": [("utc_offset", "INTEGER"), ("body_rich", "TEXT DEFAULT ''"),
                         ("cc", "TEXT DEFAULT ''")],
            "plan_items": [("utc_offset", "INTEGER")],
            "problem_sets": [("notes_rich", "TEXT DEFAULT ''")],
            "problems": [("section", "TEXT DEFAULT ''"), ("prompt_rich", "TEXT DEFAULT ''")],
            "attempts": [("context", "TEXT DEFAULT 'Homework'"),
                         ("num_questions", "INTEGER"), ("num_missed", "INTEGER"),
                         ("utc_offset", "INTEGER"), ("notes_rich", "TEXT DEFAULT ''")],
        }
        for table, cols in wanted.items():
            have = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            for name, decl in cols:
                if name not in have:
                    self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
                    if (table, name) == ("students", "grad_date"):
                        self._convert_grades()
                    if (table, name) == ("meetings", "subject"):
                        self._fill_session_subjects()
        # A student has at most one primary parent and one counselor. After the column exists.
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_role "
                          "ON contacts(student_id, role) WHERE role != ''")

    def _fill_names(self) -> None:
        """Give every student a first and last name worked out from `name` (version 13), and
        do it again for a student whose `name` an older copy of the app changed since. `name`
        itself is never changed here. Names are compared with spaces collapsed, so a name
        stored with double spaces, or a split the tutor corrected by hand, is left alone.
        A first and last name that were filled in are kept under the notes (Earlier notes)."""
        for sid, first, last in _names_to_fill(self.conn):
            self.conn.execute(
                "UPDATE students SET notes = COALESCE(notes, '') || CASE WHEN COALESCE(notes, '') = '' "
                "THEN '' ELSE char(10, 10) END || '(First and last name before: ' || "
                "COALESCE(first_name, '') || ' / ' || COALESCE(last_name, '') || ')' WHERE id = ? "
                "AND collapse(COALESCE(first_name, '') || COALESCE(last_name, '')) <> ''", (sid,))
            self.conn.execute("UPDATE students SET first_name = ?, last_name = ? WHERE id = ?",
                              (first, last, sid))

    def _fill_offsets(self) -> None:
        """Times saved before version 7 (or since, by an older copy of the app) don't say
        which zone they were entered in: take it to be this computer's."""
        for table, col in TIMES.items():
            self.conn.execute(f"UPDATE {table} SET utc_offset = local_offset({col}) "
                              "WHERE utc_offset IS NULL")

    def _fill_session_subjects(self) -> None:
        """One-time upgrade (version 11): sessions logged before they had a subject get
        the student's subject when the student has exactly one. Others stay blank (the
        app can't know which of several it was)."""
        self.conn.execute(
            "UPDATE meetings SET subject = (SELECT s.name FROM student_subjects l "
            "JOIN subjects s ON s.id = l.subject_id WHERE l.student_id = meetings.student_id) "
            "WHERE COALESCE(subject, '') = '' AND (SELECT COUNT(*) FROM student_subjects l "
            "WHERE l.student_id = meetings.student_id) = 1")

    def _convert_grades(self) -> None:
        """One-time upgrade: turn the old 'grade' field into a graduation year."""
        from .school import grad_from_grade
        rows = self.conn.execute(
            "SELECT id, grade, notes FROM students WHERE COALESCE(grade, '') != ''").fetchall()
        for r in rows:
            grad = grad_from_grade(r["grade"])
            if grad:
                self.conn.execute("UPDATE students SET grad_date = ? WHERE id = ?", (grad, r["id"]))
            else:  # e.g. 'Gap year' / 'College' -- keep it in the notes so nothing is lost
                note = r["notes"] or ""         # whole, spaces at the end too
                note = (note + "\n\n" if note else "") + f"(Old grade setting: {r['grade']})"
                self.conn.execute("UPDATE students SET notes = ? WHERE id = ?", (note, r["id"]))

    def _convert_parents(self) -> None:
        """One-time upgrade: copy the old parent fields into a contact. The old
        columns are left as they were."""
        self.conn.execute(
            "INSERT INTO contacts (student_id, relationship, name, email, phone) "
            "SELECT id, ?, COALESCE(parent_name, ''), COALESCE(parent_email, ''), "
            "COALESCE(parent_phone, '') FROM students WHERE COALESCE(parent_name, '') || "
            "COALESCE(parent_email, '') || COALESCE(parent_phone, '') != ''", (PARENT,))

    def _mark_contact_roles(self) -> None:
        """One-time upgrade (version 14): mark each student's primary parent and counselor
        among the contacts they already have (``contact_roles.choose_roles``). Nothing is
        changed except the new ``role`` column. A student who already has a mark is skipped,
        so running this again changes nothing."""
        marked = {r[0] for r in self.conn.execute(
            "SELECT DISTINCT student_id FROM contacts WHERE role != ''")}
        for sid, rows in self.contacts_by_student().items():
            if sid in marked:
                continue
            for row, role in zip(rows, choose_roles(rows)):
                if role:
                    self.conn.execute("UPDATE contacts SET role = ? WHERE id = ?", (role, row["id"]))

    def close(self) -> None:
        for conn in (getattr(self, "conn", None), getattr(self, "_replaced", None)):
            if conn is not None:
                conn.close()

    def hold(self, lock) -> None:
        """Keep the lock on a file that was just replaced by this one until the data is closed (convert.change_data)."""
        self._replaced = lock

    @staticmethod
    def _with_offset(table: str, values: dict) -> dict:
        """Record the zone along with a time entered now."""
        col = TIMES.get(table)
        return {**values, "utc_offset": local_offset(values[col])} if col in values else values

    def _insert(self, table: str, values: dict) -> int:
        values = self._with_offset(table, values)
        cols = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        cur = self.conn.execute(
            f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(values.values())
        )
        self.conn.commit()
        return cur.lastrowid

    def _update(self, table: str, row_id: int, values: dict) -> None:
        values = self._with_offset(table, values)
        sets = ", ".join(f"{k} = ?" for k in values)
        self.conn.execute(
            f"UPDATE {table} SET {sets} WHERE id = ?", [*values.values(), row_id]
        )
        self.conn.commit()

    def _delete(self, table: str, row_id: int) -> None:
        self.conn.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))
        self.conn.commit()

    def _get(self, table: str, row_id: int):
        cols = f"{_shown(table)}, *" if table in TIMES else "*"
        return self.conn.execute(f"SELECT {cols} FROM {table} WHERE id = ?", (row_id,)).fetchone()

    # -- students ---------------------------------------------------------
    STUDENT_FIELDS = ("name", "first_name", "last_name", "preferred_name", "grad_date",
                      "time_zone", "active", "no_counselor", "no_parent")

    @staticmethod
    def _name_fields(fields: dict) -> dict:
        """The one place `name` is written. Given first_name/last_name, `name` is rebuilt
        from them; given only `name`, first and last are worked out from it."""
        data = {k: fields[k] for k in Database.STUDENT_FIELDS if k in fields}
        if "first_name" in data or "last_name" in data:
            data["first_name"] = collapse(data.get("first_name") or "")
            data["last_name"] = collapse(data.get("last_name") or "")
            data["name"] = collapse(f"{data['first_name']} {data['last_name']}")
        elif "name" in data:
            data["first_name"], data["last_name"] = split_name(data["name"])
        return data

    def list_students(self, include_inactive: bool = False, search: str = "",
                      subject: str = "", tag: str = ""):
        sql = "SELECT * FROM students WHERE 1=1"
        args: list = []
        for kind, name in (("subject", subject), ("tag", tag)):
            if name:
                table, link, col = LISTS[kind]
                sql += (f" AND id IN (SELECT l.student_id FROM {link} l "
                        f"JOIN {table} t ON t.id = l.{col} WHERE t.name = ?)")
                args.append(name)
        if not include_inactive:
            sql += " AND active = 1"
        if search:
            sql += (" AND (name LIKE ? OR preferred_name LIKE ? OR id IN "
                    "(SELECT student_id FROM contacts WHERE name LIKE ?))")
            args += [f"%{search}%"] * 3
        sql += " ORDER BY name COLLATE NOCASE"
        return self.conn.execute(sql, args).fetchall()

    def get_student(self, sid: int):
        return self._get("students", sid)

    def add_student(self, **fields) -> int:
        data = self._name_fields(fields)
        data["created_at"] = now_str()
        return self._insert("students", data)

    def update_student(self, sid: int, **fields) -> None:
        self._update("students", sid, self._name_fields(fields))

    def delete_student(self, sid: int) -> None:
        self._delete("students", sid)

    def student_stats(self, sid: int) -> dict:
        q = self.conn.execute
        meetings = q(f"SELECT COUNT(*), to_local(MAX({_moment('meetings')}), 0), COALESCE(SUM(duration_min),0) "
                     "FROM meetings WHERE student_id = ?", (sid,)).fetchone()
        msgs = q(f"SELECT COUNT(*), to_local(MAX({_moment('messages')}), 0) "
                 "FROM messages WHERE student_id = ?",
                 (sid,)).fetchone()
        att = q(f"SELECT COUNT(*), SUM({RIGHT_EXPR}), SUM({QUESTIONS_EXPR}) "
                "FROM attempts a WHERE a.student_id = ?", (sid,)).fetchone()
        graded = att[2] or 0
        return {
            "meeting_count": meetings[0],
            "last_meeting": meetings[1],
            "total_minutes": meetings[2],
            "message_count": msgs[0],
            "last_message": msgs[1],
            "attempt_count": att[0],
            "accuracy": (att[1] or 0) / graded if graded else None,
        }

    # -- contacts ---------------------------------------------------------
    CONTACT_FIELDS = ("relationship", "name", "email", "phone")   # what a person types
    CONTACT_COLUMNS = (*CONTACT_FIELDS, "role")                   # what is stored

    def list_contacts(self, sid: int):
        return self.conn.execute(
            f"SELECT * FROM contacts WHERE student_id = ? ORDER BY {CONTACT_ORDER}",
            (sid,)).fetchall()

    def set_student_contacts(self, sid: int, contacts: list[dict]) -> None:
        """Make this list the student's contacts. A contact with the ``id`` of one of them is that
        one, changed; one without an id but with the same details is too; any other is new, and those
        not in the list are deleted. Only differences are written: a contact must stay the same row
        (recording.py), and never becomes another person's because the role or the wording fits. A
        contact without a ``role`` key has no role."""
        cols = self.CONTACT_COLUMNS
        stored = {r["id"]: tuple(r[k] or "" for k in cols) for r in self.conn.execute(
            "SELECT * FROM contacts WHERE student_id = ? ORDER BY id", (sid,))}
        wanted = [(c.get("id"), tuple(c.get(k) or "" for k in cols)) for c in contacts]
        free, rows = set(stored), []
        for given, values in wanted:
            rows.append(given if given in free else None)
            free.discard(given)
        for i, (_, values) in enumerate(wanted):
            if rows[i] is None:
                rows[i] = next((r for r in sorted(free) if stored[r] == values), None)
                free.discard(rows[i])
        role = cols.index("role")
        with self.conn:     # all or nothing: a refused row (two primary parents) loses no contact
            self.conn.executemany("DELETE FROM contacts WHERE id = ?", [(r,) for r in sorted(free)])
            # A role moving to another contact must be given up first: there can't be two of one.
            self.conn.executemany("UPDATE contacts SET role = '' WHERE id = ?", [
                (r,) for r, (_, values) in zip(rows, wanted)
                if r and stored[r][role] and stored[r][role] != values[role]])
            for r, (_, values) in zip(rows, wanted):
                if r is None:
                    self.conn.execute(f"INSERT INTO contacts (student_id, {', '.join(cols)}) "
                                      f"VALUES (?, {', '.join('?' for _ in cols)})", (sid, *values))
                elif stored[r] != values:
                    new = {k: v for k, v, was in zip(cols, values, stored[r]) if v != was}
                    self.conn.execute(f"UPDATE contacts SET {', '.join(f'{k} = ?' for k in new)} WHERE id = ?",
                                      (*new.values(), r))

    # -- meetings ---------------------------------------------------------
    MEETING_FIELDS = ("meeting_at", "duration_min", "subject", "title", "ai_summary", "notes",
                      "ai_summary_rich", "notes_rich")

    def list_meetings(self, sid: int):
        return self.conn.execute(
            f"SELECT {_shown('meetings')}, * FROM meetings WHERE student_id = ? "
            f"ORDER BY {_moment('meetings')} DESC", (sid,)).fetchall()

    def contacts_by_student(self) -> dict:
        """{student_id: [contact rows]} for every student with contacts."""
        out: dict = {}
        for c in self.conn.execute(f"SELECT * FROM contacts ORDER BY {CONTACT_ORDER}"):
            out.setdefault(c["student_id"], []).append(c)
        return out

    def last_messages(self) -> dict:
        """{student_id: when the last parent message was sent}"""
        return dict(self.conn.execute(
            f"SELECT student_id, to_local(MAX({_moment('messages')}), 0) FROM messages "
            "GROUP BY student_id").fetchall())

    def updates_by_student(self) -> dict:
        """{student_id: (when the last update was written, {ids of the sessions in any update})}"""
        out: dict = {}
        for r in self.conn.execute(f"SELECT {_shown('updates')}, student_id, meeting_ids FROM updates "
                                   f"ORDER BY {_moment('updates')}"):
            ids = out[r["student_id"]][1] if r["student_id"] in out else set()
            ids.update(int(i) for i in (r["meeting_ids"] or "").split(",") if i.strip().isdecimal())
            out[r["student_id"]] = (r["created_at"], ids)
        return out

    # -- notes typed between sessions (note_chunks.py) -----------------------
    def list_student_notes(self, sid: int):
        """Every typed note of a student, the open draft(s) too, in the order they were made."""
        return self.conn.execute(
            f"SELECT {_shown('student_notes')}, * FROM student_notes WHERE student_id = ? ORDER BY id",
            (sid,)).fetchall()

    def save_typed_note(self, sid: int, text: str, rich: str) -> None:
        """Store what is typed in the field: into the open draft (made when there is none). A
        draft emptied and typed in again begins a new day of writing, so its row is reused, never
        deleted and added again."""
        draft = note_chunks.field_draft(self.list_student_notes(sid))
        if draft is None:
            self._insert("student_notes", {"student_id": sid, "written_at": now_str(), "text": text,
                                           "text_rich": rich, "placed_at": ""})
            return
        values = {"text": text, "text_rich": rich}
        if not (draft["text"] or "").strip() and text.strip():
            values["written_at"] = now_str()
        self._update("student_notes", draft["id"], values)

    def settle_student_notes(self, sid: int) -> bool:
        """Close each open draft whose next session has been recorded (note_chunks.closes_before).
        It only ever fills in ``placed_at``, so running it again changes nothing; True if any closed."""
        sessions = None
        closed = False
        for note in self.list_student_notes(sid):
            if note["placed_at"] or not (note["text"] or "").strip():
                continue
            sessions = self.list_meetings(sid) if sessions is None else sessions
            at = note_chunks.closes_before(note["written_at"], sessions)
            if at:
                self._update("student_notes", note["id"], {"placed_at": at})
                closed = True
        return closed

    # -- to-dos added by hand -----------------------------------------------
    def list_todos(self, include_done: bool = False):
        sql = "SELECT * FROM todos" + ("" if include_done else " WHERE COALESCE(done_at, '') = ''")
        return self.conn.execute(sql + " ORDER BY done_at != '', id").fetchall()

    def add_todo(self, text: str, student_id: int | None = None, due: str = "") -> int:
        return self._insert("todos", {"text": text.strip(), "student_id": student_id,
                                      "created_at": now_str(), "due": _stored_date(due)})

    def update_todo(self, tid: int, text: str, student_id: int | None, due: str) -> None:
        """``due`` has no default: leaving it out would quietly wipe the deadline."""
        self._update("todos", tid, {"text": text.strip(), "student_id": student_id,
                                    "due": _stored_date(due)})

    def set_todo_done(self, tid: int, done: bool) -> None:
        self._update("todos", tid, {"done_at": now_str() if done else ""})

    def delete_todo(self, tid: int) -> None:
        self._delete("todos", tid)

    def last_meetings(self) -> dict:
        """{student_id: when they last met}"""
        return dict(self.conn.execute(
            f"SELECT student_id, to_local(MAX({_moment('meetings')}), 0) FROM meetings "
            "GROUP BY student_id").fetchall())

    def get_meeting(self, mid: int):
        return self._get("meetings", mid)

    def add_meeting(self, sid: int, **fields) -> int:
        data = {k: fields[k] for k in self.MEETING_FIELDS if k in fields}
        data.update(student_id=sid, created_at=now_str())
        return self._insert("meetings", data)

    def update_meeting(self, mid: int, **fields) -> None:
        self._update("meetings", mid, {k: fields[k] for k in self.MEETING_FIELDS if k in fields})

    def delete_meeting(self, mid: int) -> None:
        self._delete("meetings", mid)

    # -- updates to contacts ----------------------------------------------
    def list_updates(self, sid: int):
        return self.conn.execute(
            f"SELECT {_shown('updates')}, * FROM updates WHERE student_id = ? "
            f"ORDER BY {_moment('updates')} DESC", (sid,)).fetchall()

    def last_update_at(self, sid: int) -> str | None:
        """When the student's last update was written (current zone), or None."""
        rows = self.list_updates(sid)
        return rows[0]["created_at"] if rows else None

    def add_update(self, sid: int, body: str, recipients: str, meeting_ids, pdf_file: str,
                   cc: str = "", body_rich: str = "") -> int:
        """``recipients`` is the To addresses, ``cc`` the CC addresses (both as copied);
        ``body_rich`` the email's formatting (rich_text.dump)."""
        return self._insert("updates", {
            "student_id": sid, "created_at": now_str(), "body": body, "body_rich": body_rich,
            "recipients": recipients, "cc": cc, "meeting_ids": ",".join(str(i) for i in meeting_ids),
            "pdf_file": pdf_file})

    def updates_folder(self, student_name: str) -> Path:
        """<data folder>/updates/<student>/, made if missing. Characters that are not
        allowed in a folder name on Windows or macOS become '_'."""
        safe = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c
                       for c in collapse(student_name)).strip(" .") or "Student"
        root = self.data_dir / UPDATES_DIR
        # A folder made before names were saved with single spaces keeps being used.
        existing = [d for d in root.iterdir() if d.is_dir()] if root.is_dir() else []
        folder = next((d for d in sorted(existing) if d.name == safe), None) or next(
            (d for d in sorted(existing) if collapse(d.name) == safe), None) or root / safe
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def relative(self, path: Path) -> str:
        """A path inside the data folder as stored: relative, forward slashes."""
        return Path(path).relative_to(self.data_dir).as_posix()

    def get_templates(self) -> list[dict]:
        """The update email templates, [{"name": ..., "text": ...}, ...] in the tutor's
        order; [] if none saved yet. Raises ValueError if the file can't be read, so a
        damaged file is reported instead of being replaced by an empty list."""
        path = self.data_dir / TEMPLATES_FILENAME
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as exc:
            raise ValueError(f"{path.name} can't be read: {exc}") from exc
        if not isinstance(data, list):
            raise ValueError(f"{path.name} is not a list of templates")
        return [{"name": str(t.get("name", "")), "text": str(t.get("text", "")),
                 "text_rich": str(t.get("text_rich", "") or "")}
                for t in data if isinstance(t, dict)]

    def set_templates(self, templates: list[dict]) -> None:
        """Each template as {"name", "text", "text_rich"}: ``text_rich`` (its formatting, rich_text.dump)
        is a key older versions ignore; they re-save without it, and formatting whose text no longer
        matches is not used (rich_text.load), so the words always win. Written only when there is
        formatting, so a file without any stays exactly as older versions wrote it."""
        self._write_json(TEMPLATES_FILENAME,
                         [{"name": t["name"], "text": t["text"],
                           **({"text_rich": t["text_rich"]} if t.get("text_rich") else {})}
                          for t in templates])

    def get_several_word(self) -> str:
        """The tutor's word for several recipients ([Recipients] in a template), '' if none is
        saved. In a file of its own, so every version reads the templates file. Raises
        ValueError if the file can't be read, as ``get_templates`` does."""
        path = self.data_dir / UPDATE_WORDS_FILENAME
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return ""
        except (OSError, ValueError) as exc:
            raise ValueError(f"{path.name} can't be read: {exc}") from exc
        word = data.get(SEVERAL_KEY, "") if isinstance(data, dict) else None
        if not isinstance(word, str):
            raise ValueError(f"{path.name} does not hold the word for several recipients")
        return word.strip()

    def set_several_word(self, word: str) -> None:
        self._write_json(UPDATE_WORDS_FILENAME, {SEVERAL_KEY: word.strip()})

    def _write_json(self, filename: str, data) -> None:
        path = self.data_dir / filename
        temp = path.with_suffix(".tmp")         # write whole, then swap: never half a file
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)

    # -- parent messages --------------------------------------------------
    MESSAGE_FIELDS = ("sent_at", "recipient", "cc", "channel", "subject", "body", "body_rich")

    def list_messages(self, sid: int):
        return self.conn.execute(
            f"SELECT {_shown('messages')}, * FROM messages WHERE student_id = ? "
            f"ORDER BY {_moment('messages')} DESC", (sid,)).fetchall()

    def get_message(self, mid: int):
        return self._get("messages", mid)

    def add_message(self, sid: int, **fields) -> int:
        data = {k: fields[k] for k in self.MESSAGE_FIELDS if k in fields}
        data.update(student_id=sid, created_at=now_str())
        return self._insert("messages", data)

    def update_message(self, mid: int, **fields) -> None:
        self._update("messages", mid, {k: fields[k] for k in self.MESSAGE_FIELDS if k in fields})

    def delete_message(self, mid: int) -> None:
        self._delete("messages", mid)

    # -- practice: problem sets & problems --------------------------------
    def list_problem_sets(self):
        return self.conn.execute(
            "SELECT ps.*, COUNT(p.id) AS problem_count FROM problem_sets ps "
            "LEFT JOIN problems p ON p.set_id = ps.id GROUP BY ps.id ORDER BY ps.name COLLATE NOCASE"
        ).fetchall()

    def get_problem_set(self, set_id: int):
        return self._get("problem_sets", set_id)

    def add_problem_set(self, name: str, subject: str = "", source_file: str = "",
                        notes: str = "", notes_rich: str = "") -> int:
        return self._insert("problem_sets", dict(name=name, subject=subject,
                                                 source_file=source_file, notes=notes,
                                                 notes_rich=notes_rich, created_at=now_str()))

    def update_problem_set(self, set_id: int, **fields) -> None:
        allowed = ("name", "subject", "source_file", "notes", "notes_rich")
        self._update("problem_sets", set_id, {k: fields[k] for k in allowed if k in fields})

    def delete_problem_set(self, set_id: int) -> None:
        self._delete("problem_sets", set_id)

    def copy_problem_file(self, src: Path) -> str:
        """Copy an uploaded file into the data folder; return its relative path."""
        src = Path(src)
        dest_dir = self.data_dir / PROBLEM_FILES_DIR
        dest = dest_dir / src.name
        # (Not a name an entry has whose file is missing: that entry would show this file.)
        named = {(r[0] or "").replace("\\", "/").casefold() for r in self.conn.execute("SELECT source_file FROM problem_sets")}
        i = 1
        while dest.exists() or self.relative(dest).casefold() in named:
            dest = dest_dir / f"{src.stem} ({i}){src.suffix}"
            i += 1
        shutil.copy2(src, dest)
        return self.relative(dest)

    def problem_file_path(self, relative: str) -> Path:
        """Full path of an uploaded file. Paths saved by older Windows versions
        used backslashes, so normalise them -- the data folder must work on any OS."""
        return self.data_dir / (relative or "").replace("\\", "/")

    def list_problems(self, set_id: int):
        return self.conn.execute(
            "SELECT * FROM problems WHERE set_id = ? ORDER BY id", (set_id,)
        ).fetchall()

    PROBLEM_FIELDS = ("section", "topic", "number", "difficulty", "prompt", "answer", "prompt_rich")

    def add_problem(self, set_id: int, **fields) -> int:
        data = {k: fields[k] for k in self.PROBLEM_FIELDS if k in fields}
        data["set_id"] = set_id
        return self._insert("problems", data)

    def add_problems_bulk(self, set_id: int, rows: list[dict]) -> int:
        cols = self.PROBLEM_FIELDS
        self.conn.executemany(
            f"INSERT INTO problems (set_id, {', '.join(cols)}) "
            f"VALUES (?, {', '.join('?' for _ in cols)})",
            [(set_id, *(str(r.get(c, "") or "") for c in cols)) for r in rows],
        )
        self.conn.commit()
        return len(rows)

    def update_problem(self, pid: int, **fields) -> None:
        self._update("problems", pid,
                     {k: fields[k] for k in self.PROBLEM_FIELDS if k in fields})

    def delete_problem(self, pid: int) -> None:
        self._delete("problems", pid)

    # -- practice: attempts ----------------------------------------------
    ATTEMPT_FIELDS = ("problem_id", "attempted_at", "context", "num_questions", "num_missed",
                      "correct", "score", "time_spent_min", "student_answer", "notes", "notes_rich")

    def list_attempts(self, sid: int):
        return self.conn.execute(
            f"SELECT {_shown('attempts', 'a.')}, a.*, p.number AS problem_number, p.topic AS topic, "
            "ps.name AS set_name, ps.id AS set_id "
            "FROM attempts a JOIN problems p ON p.id = a.problem_id "
            "JOIN problem_sets ps ON ps.id = p.set_id "
            f"WHERE a.student_id = ? ORDER BY {_moment('attempts', 'a.')} DESC, a.id DESC", (sid,)
        ).fetchall()

    def get_attempt(self, aid: int):
        return self._get("attempts", aid)

    def add_attempt(self, sid: int, **fields) -> int:
        data = {k: fields[k] for k in self.ATTEMPT_FIELDS if k in fields}
        data["student_id"] = sid
        return self._insert("attempts", data)

    def update_attempt(self, aid: int, **fields) -> None:
        self._update("attempts", aid, {k: fields[k] for k in self.ATTEMPT_FIELDS if k in fields})

    def delete_attempt(self, aid: int) -> None:
        self._delete("attempts", aid)

    def list_attempts_for_problem(self, sid: int, pid: int):
        return self.conn.execute(
            f"SELECT {_shown('attempts')}, * FROM attempts WHERE student_id = ? AND problem_id = ? "
            f"ORDER BY {_moment('attempts')} DESC, id DESC", (sid, pid)).fetchall()

    def latest_attempts_in_set(self, sid: int, set_id: int) -> dict:
        """{problem_id: most recent attempt row} for one student in one set."""
        rows = self.conn.execute(
            f"SELECT {_shown('attempts', 'a.')}, a.* FROM attempts a JOIN problems p ON p.id = a.problem_id "
            "WHERE a.student_id = ? AND p.set_id = ? "
            f"ORDER BY {_moment('attempts', 'a.')} ASC, a.id ASC", (sid, set_id)).fetchall()
        return {r["problem_id"]: r for r in rows}  # later rows overwrite earlier ones

    def attempt_counts_in_set(self, sid: int, set_id: int) -> dict:
        rows = self.conn.execute(
            "SELECT a.problem_id, COUNT(*) FROM attempts a JOIN problems p ON p.id = a.problem_id "
            "WHERE a.student_id = ? AND p.set_id = ? GROUP BY a.problem_id",
            (sid, set_id)).fetchall()
        return {r[0]: r[1] for r in rows}

    def usual_question_count(self, pid: int):
        """Question count used the last time anyone logged this assignment (for defaults)."""
        row = self.conn.execute(
            "SELECT num_questions FROM attempts WHERE problem_id = ? AND num_questions > 0 "
            f"ORDER BY {_moment('attempts')} DESC, id DESC LIMIT 1", (pid,)).fetchone()
        return row[0] if row else None

    # -- planning -----------------------------------------------------------
    PLAN_KINDS = ("Session", "Homework")

    def list_plan(self, sid: int):
        """Open plan items, Session first then Homework, in their planned order."""
        return self.conn.execute(
            f"SELECT {_shown('plan_items', 'pi.')}, pi.*, p.section, p.topic, p.number, p.set_id FROM plan_items pi "
            "JOIN problems p ON p.id = pi.problem_id "
            "WHERE pi.student_id = ? AND pi.done_attempt_id IS NULL "
            "ORDER BY CASE pi.kind WHEN 'Session' THEN 0 ELSE 1 END, pi.position, pi.id",
            (sid,)).fetchall()

    def get_plan_item(self, item_id: int):
        return self._get("plan_items", item_id)

    def open_plan_by_problem(self, sid: int) -> dict:
        """{problem_id: 'Session #2'} for open items (position shown 1-based in order)."""
        out: dict = {}
        counters = {k: 0 for k in self.PLAN_KINDS}
        for item in self.list_plan(sid):
            counters[item["kind"]] = counters.get(item["kind"], 0) + 1
            label = ("Session" if item["kind"] == "Session" else "HW") + f" #{counters[item['kind']]}"
            out[item["problem_id"]] = (out[item["problem_id"]] + ", " + label
                                       if item["problem_id"] in out else label)
        return out

    def add_plan_item(self, sid: int, pid: int, kind: str) -> int:
        existing = self.conn.execute(
            "SELECT id FROM plan_items WHERE student_id = ? AND problem_id = ? AND kind = ? "
            "AND done_attempt_id IS NULL", (sid, pid, kind)).fetchone()
        if existing:
            return existing[0]
        pos = self.conn.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 FROM plan_items "
            "WHERE student_id = ? AND kind = ? AND done_attempt_id IS NULL",
            (sid, kind)).fetchone()[0]
        return self._insert("plan_items", dict(student_id=sid, problem_id=pid, kind=kind,
                                               position=pos, created_at=now_str()))

    def remove_plan_item(self, item_id: int) -> None:
        self._delete("plan_items", item_id)

    def remove_plan_for_problem(self, sid: int, pid: int) -> None:
        self.conn.execute("DELETE FROM plan_items WHERE student_id = ? AND problem_id = ? "
                          "AND done_attempt_id IS NULL", (sid, pid))
        self.conn.commit()

    def move_plan_item(self, item_id: int, delta: int) -> None:
        """Move an open item up (-1) or down (+1) within its list."""
        item = self.get_plan_item(item_id)
        if not item:
            return
        siblings = [r["id"] for r in self.list_plan(item["student_id"])
                    if r["kind"] == item["kind"]]
        i = siblings.index(item_id)
        j = i + delta
        if not 0 <= j < len(siblings):
            return
        siblings[i], siblings[j] = siblings[j], siblings[i]
        self.conn.executemany("UPDATE plan_items SET position = ? WHERE id = ?",
                              [(n, iid) for n, iid in enumerate(siblings, start=1)])
        self.conn.commit()

    def complete_plan_items(self, sid: int, pid: int, attempt_id: int) -> int:
        """Mark open plan items for this assignment as done by the given attempt."""
        cur = self.conn.execute(
            "UPDATE plan_items SET done_attempt_id = ? WHERE student_id = ? AND problem_id = ? "
            "AND done_attempt_id IS NULL", (attempt_id, sid, pid))
        self.conn.commit()
        return cur.rowcount

    # -- subjects and tags ------------------------------------------------------
    # Two editable lists of names a student can have any number of. They work the same
    # way; LISTS says where each is stored.
    def list_names(self, kind: str):
        """Rows of the subject or tag list, with how many students have each."""
        table, link, col = LISTS[kind]
        return self.conn.execute(
            f"SELECT t.*, (SELECT COUNT(*) FROM {link} l WHERE l.{col} = t.id) "
            f"AS student_count FROM {table} t ORDER BY t.position, t.name COLLATE NOCASE"
        ).fetchall()

    def add_name(self, kind: str, name: str) -> int:
        table = LISTS[kind][0]
        name = name.strip()
        if not name:
            raise ValueError(f"Enter a {kind} name.")
        if self.conn.execute(f"SELECT 1 FROM {table} WHERE name = ?", (name,)).fetchone():
            raise ValueError(f"'{name}' is already on the list.")
        pos = self.conn.execute(f"SELECT COALESCE(MAX(position), 0) + 1 FROM {table}").fetchone()[0]
        return self._insert(table, {"name": name, "position": pos})

    def rename_name(self, kind: str, row_id: int, name: str) -> None:
        table = LISTS[kind][0]
        name = name.strip()
        if not name:
            raise ValueError(f"Enter a {kind} name.")
        clash = self.conn.execute(f"SELECT id FROM {table} WHERE name = ? AND id != ?",
                                  (name, row_id)).fetchone()
        if clash:
            raise ValueError(f"'{name}' is already on the list.")
        if kind == "subject":       # sessions keep the subject by name: rename them too
            old = self.conn.execute(f"SELECT name FROM {table} WHERE id = ?", (row_id,)).fetchone()
            if old:
                self.conn.execute("UPDATE meetings SET subject = ? WHERE subject = ?",
                                  (name, old[0]))
        self._update(table, row_id, {"name": name})

    def move_name(self, kind: str, row_id: int, delta: int) -> None:
        ids = [r["id"] for r in self.list_names(kind)]
        i = ids.index(row_id)
        j = i + delta
        if not 0 <= j < len(ids):
            return
        ids[i], ids[j] = ids[j], ids[i]
        self.conn.executemany(f"UPDATE {LISTS[kind][0]} SET position = ? WHERE id = ?",
                              [(n, rid) for n, rid in enumerate(ids, start=1)])
        self.conn.commit()

    def get_student_names(self, kind: str, sid: int) -> list[str]:
        table, link, col = LISTS[kind]
        return [r[0] for r in self.conn.execute(
            f"SELECT t.name FROM {link} l JOIN {table} t ON t.id = l.{col} "
            "WHERE l.student_id = ? ORDER BY t.position, t.name COLLATE NOCASE", (sid,))]

    def set_student_names(self, kind: str, sid: int, names: list[str]) -> None:
        table, link, col = LISTS[kind]
        ids = [r[0] for r in self.conn.execute(
            f"SELECT id FROM {table} WHERE name IN ({','.join('?' for _ in names)})",
            names)] if names else []
        have = {r[0] for r in self.conn.execute(f"SELECT {col} FROM {link} WHERE student_id = ?", (sid,))}
        self.conn.executemany(f"DELETE FROM {link} WHERE student_id = ? AND {col} = ?",
                              [(sid, i) for i in sorted(have - set(ids))])
        self.conn.executemany(f"INSERT INTO {link} (student_id, {col}) VALUES (?, ?)",
                              [(sid, i) for i in sorted(set(ids) - have)])
        self.conn.commit()

    # The subject spellings used across the app.
    def list_subjects(self):
        return self.list_names("subject")

    def subject_names(self) -> list[str]:
        return self.names("subject")

    def add_subject(self, name: str) -> int:
        return self.add_name("subject", name)

    def rename_subject(self, subject_id: int, name: str) -> None:
        self.rename_name("subject", subject_id, name)

    def delete_subject(self, subject_id: int) -> None:
        self.delete_name("subject", subject_id)

    def move_subject(self, subject_id: int, delta: int) -> None:
        self.move_name("subject", subject_id, delta)

    def get_student_subjects(self, sid: int) -> list[str]:
        return self.get_student_names("subject", sid)

    def set_student_subjects(self, sid: int, names: list[str]) -> None:
        self.set_student_names("subject", sid, names)

    def names(self, kind: str) -> list[str]:
        return [r["name"] for r in self.list_names(kind)]

    def delete_name(self, kind: str, row_id: int) -> None:
        self._delete(LISTS[kind][0], row_id)

    def get_student_tags(self, sid: int) -> list[str]:
        return self.get_student_names("tag", sid)

    def set_student_tags(self, sid: int, names: list[str]) -> None:
        self.set_student_names("tag", sid, names)
