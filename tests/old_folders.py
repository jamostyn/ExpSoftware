"""Made-up data folders of every version the app has had, every table filled with awkward values.

The tables come from the frozen copies in test_upgrades.py. On 2026-12-13 those of version 5 and of
8 to 14 (three shapes of 14) were compared with the SCHEMA of the commits that made them: the
same. Versions 6 and 7 and the earliest shape have no commit of their own; their copies were written
while (or just after) those versions were in use.
"""

import sqlite3
from pathlib import Path

from tests import test_upgrades as t
from tests.helpers import all_tables

# name -> (tables, the version number such a folder is stamped with)
VERSIONS = {
    "earliest": (t.EARLIEST_TABLES, 0), "5": (t.V5_TABLES, 5), "6": (t.V6_TABLES, 6),
    "7": (t.V7_TABLES, 7), "8": (t.V8_TABLES, 8), "9": (t.V9_TABLES, 9), "10": (t.V10_TABLES, 10),
    "11": (t.V11_TABLES, 11), "12": (t.V12_TABLES, 12), "13": (t.V13_TABLES, 13),
    # What the app left behind before 2026-12-13 when it was stopped while converting 13 to 14.
    "half converted": (t.V14_EARLY_TABLES, 13),
    "early 14": (t.V14_EARLY_TABLES, 14), "mid 14": (t.V14_MID_TABLES, 14),
    "late 14": (t.V14_LATE_TABLES, 14)}

# (the long text, 7 KB, is long enough to cross a database page; at 100 KB every folder was slow to copy and check)
AWKWARD = ["", None, "  two  spaces  ", "Zoë 🎓 日本", "it's \"quoted\" \\ %s {x}; DROP TABLE students",
           "line one\r\nline two\n\n\ttab \n", "long " * 1500, "a\x00b", "ÉCOLE", "école", "007"]
PHONES = ["555-0100", "(555) 123-4567 x12", "+44 20 7946 0958", "call after 5", "", None]
NAMES = ["Sam Lee", "Sam Lee", "Madonna", "Mary  Ann   Van Dyke", "  Spaced   Out  ", "Zoë O'Neil 🎓", ""]
GRADES = ["11", "College", "", None, "Gap year", "K", "12"]
RELATIONSHIPS = ["Mother", "father", "Guardian", "School counselor", "Counsellor", "Student themself", "Tía"]
RICH = '{"v": 1, "runs": [["Zoë ", ["font:::b"]], ["plain", []]]}'
ODD = {"meeting_at": ["2026-01-15 16:30", "2026-07-15 16:30", "", "not a date", "2026-03-08 02:30"],
       "sent_at": ["2026-01-15 16:30", "2025-12-31 23:59", ""],
       "attempted_at": ["2026-01-15 16:30", "x"], "created_at": ["2026-01-01 10:00", "x"],
       "phone": PHONES, "parent_phone": PHONES, "grade": GRADES, "grad_date": ["2028", "", "2027-06"],
       "relationship": RELATIONSHIPS, "email": ["pat@example.com", "PAT@example.com", "", None, " x "],
       "parent_email": ["pat@example.com", "", None], "time_zone": ["America/New_York", "", "Made/Up"],
       "ai_summary_rich": [RICH, ""], "notes_rich": [RICH, ""], "body_rich": ["", RICH],
       "done_at": ["", "2026-12-02 10:00"], "meeting_ids": ["1,2,9", ""],
       "source_file": ["problem_files/Zoë sheet.csv", "problem_files\\old.csv"],
       "pdf_file": ["updates/Sam Lee/2026-12-01 update.pdf"], "kind": ["Session", "Homework"],
       "context": ["Homework", "Session"], "score": [91.5, 0.1 + 0.2, None, 1e300], "correct": [1, 0, None],
       "active": [1, 0], "duration_min": [60, None, 0], "utc_offset": [-300, None, 330],
       "no_counselor": [0, 1], "no_parent": [0, 0, 1]}
ROWS = 12


def make(folder: Path, version: str) -> Path:
    """A data folder of this version, with every table filled, and the other files one has."""
    tables, number = VERSIONS[version]
    folder.mkdir(parents=True)
    conn = sqlite3.connect(folder / "organizer.db")
    conn.executescript(tables)
    for table in sorted(all_tables(conn)):
        fill(conn, table)
    conn.execute(f"PRAGMA user_version = {number}")
    conn.commit()
    conn.close()
    for name, data in {"problem_files/Zoë sheet.csv": b"MATH,\n", "updates/Sam Lee/2026-12-01 update.pdf": b"%PDF-x",
                       "update_templates.json": b'[{"name": "A", "text": "Hi"}]',
                       "update_words.json": b'{"several_recipients": "All"}',
                       "backups/organizer-20260101-000000.db": b"an older copy", "my own.txt": b"mine"}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    return folder


def fill(conn, table: str) -> None:
    info = conn.execute(f"PRAGMA table_info({table})").fetchall()
    columns = [r[1] for r in info]
    needs_value = {r[1] for r in info if r[3]}
    for n in range(1, ROWS + 1):
        values = [value(table, c, n, c in needs_value) for c in columns]
        marks = ", ".join("?" * len(columns))
        conn.execute(f"INSERT OR IGNORE INTO {table} ({', '.join(columns)}) VALUES ({marks})", values)


def value(table: str, column: str, n: int, needed: bool):
    if column == "id":
        return n * 3                                        # ids with gaps, as after deletions
    if column == "student_id":                              # the last one has no student any more
        return 999 if n == ROWS else None if table == "todos" and n == 2 else (n % 8 + 1) * 3
    if column.endswith("_id"):
        return None if column == "done_attempt_id" and n % 2 else (n % 8 + 1) * 3
    if column == "role":
        return "primary_parent" if n == 1 else "counselor" if n == 2 else ""
    if column in ("position", "num_questions", "num_missed", "time_spent_min"):
        return n
    if table in ("subjects", "tags") and column == "name":
        return f"Made-up {n} Ü"                             # unique
    if table == "students" and column == "name":
        return NAMES[n % len(NAMES)]
    if table == "students" and column in ("first_name", "last_name"):   # some split, some not yet
        first, _, last = " ".join(NAMES[n % len(NAMES)].split()).partition(" ")
        return "" if n % 4 == 0 else first if column == "first_name" else last
    choices = ODD.get(column, AWKWARD)
    got = choices[n % len(choices)]
    return ("x" if column in ("created_at", "attempted_at") else "") if got is None and needed else got
