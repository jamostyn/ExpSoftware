"""Who is who and what changed: the records that will let two computers' data be combined.

Every row of the data has a permanent random identity (``identity``), because its id is only a
counter of this one file. Every change of a part of a row (``field_changes``) and every deletion is
stamped with a writer and a rising number. A writer is ONE opening of the app, not a computer: so a
copied folder, a restored backup or a second computer can never give out the same stamp twice, and
nobody has to notice that a folder was copied.

The database does the recording itself, by triggers that ``start`` makes from the tables as they are
at every opening: a new column or table is recorded without anyone thinking of it. They are TEMP
triggers (they live in the connection, not in the file), in the same transaction as the change, so
a save that fails leaves no record.

Rules for anyone writing SQL here: no ``INSERT OR REPLACE`` (its hidden deletion fires no trigger),
never delete and re-insert a row that stays, never change an id (refused). No window code; knows
nothing about this app's tables but their names and what belongs together (PARTS).
"""

from __future__ import annotations

import hashlib
import uuid

TABLES = """
-- Who is who, and what changed: see recording.py. Filled by the database itself.
CREATE TABLE IF NOT EXISTS writers (        -- one opening of the app that changed something
    id       INTEGER PRIMARY KEY,
    uid      TEXT NOT NULL UNIQUE,
    computer TEXT DEFAULT '',
    started  TEXT NOT NULL,                 -- its first change (UTC)
    last     INTEGER NOT NULL DEFAULT 0     -- the highest number it has given out
);

CREATE TABLE IF NOT EXISTS identity (       -- every row of the other tables, deleted ones too
    id             INTEGER PRIMARY KEY,
    uid            TEXT NOT NULL UNIQUE,
    tbl            TEXT NOT NULL,
    row_key,                                -- the row's id; 'student,subject' for a link
    writer         INTEGER REFERENCES writers(id),  -- who made it; empty: older than these records
    n              INTEGER,
    at             TEXT,                    -- UTC
    deleted_writer INTEGER REFERENCES writers(id),
    deleted_n      INTEGER,
    deleted_at     TEXT,                    -- empty text: gone before these records began
    old_key,                                -- of a row older than these records: its id then,
    old_at         TEXT,                    --   when it was made (if known),
    old_print      TEXT                     --   and a fingerprint of what it held
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_identity_row ON identity(tbl, row_key) WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS field_changes (  -- the latest change of each part of a row
    id       INTEGER PRIMARY KEY,
    record   INTEGER NOT NULL REFERENCES identity(id),
    part     TEXT NOT NULL,
    writer   INTEGER NOT NULL REFERENCES writers(id),
    n        INTEGER NOT NULL,
    at       TEXT NOT NULL,                 -- UTC
    base     TEXT,                          -- of a row older than these records: what the part held then
    UNIQUE (record, part)
);

CREATE TABLE IF NOT EXISTS aliases (        -- another identity found to be the same row (merge.py)
    uid      TEXT PRIMARY KEY,
    record   INTEGER NOT NULL REFERENCES identity(id),
    old_key,                                -- as in identity: to know the row again in an old backup
    old_at   TEXT,
    old_print TEXT
);

CREATE TABLE IF NOT EXISTS questions (      -- left for the person to decide after an import; kept once decided
    id       INTEGER PRIMARY KEY,
    uid      TEXT NOT NULL UNIQUE,          -- made from what it is about: the same on both computers
    record   INTEGER NOT NULL REFERENCES identity(id),
    other    INTEGER REFERENCES identity(id),   -- the same student? Then the second one
    part     TEXT NOT NULL DEFAULT '',      -- or which part was changed on both computers
    unused   TEXT NOT NULL DEFAULT '',      -- the text that is not in use, {column: value}
    used_by  TEXT NOT NULL DEFAULT '',      -- where and when (UTC) each of the two was saved
    used_at  TEXT NOT NULL DEFAULT '',
    unused_by TEXT NOT NULL DEFAULT '',
    unused_at TEXT NOT NULL DEFAULT '',
    made     TEXT NOT NULL,                 -- UTC
    decided  TEXT NOT NULL DEFAULT ''       -- empty: open; else what was chosen
);

CREATE TABLE IF NOT EXISTS imports (        -- every import that is part of this data
    id       INTEGER PRIMARY KEY,
    file_id  TEXT NOT NULL,                 -- the export file's own id
    computer TEXT NOT NULL DEFAULT '',
    exported_at TEXT NOT NULL DEFAULT '',   -- UTC
    at       TEXT NOT NULL,                 -- UTC
    kept     TEXT NOT NULL DEFAULT '',      -- the copy from just before, in backups/
    changes  INTEGER NOT NULL DEFAULT 0     -- how many changes the records held then
);
"""
OURS = ("writers", "identity", "field_changes", "aliases", "questions", "imports")

# Columns that only make sense together count as one part, named after the first. Every other
# column is a part of its own.
PARTS = {
    "students": [("name", "first_name", "last_name")],
    "meetings": [("meeting_at", "utc_offset"), ("ai_summary", "ai_summary_rich"), ("notes", "notes_rich")],
    "messages": [("sent_at", "utc_offset"), ("body", "body_rich")],
    "attempts": [("attempted_at", "utc_offset"), ("notes", "notes_rich")],
    "problem_sets": [("notes", "notes_rich")],
    "problems": [("prompt", "prompt_rich")],
    "plan_items": [("created_at", "utc_offset")],
    "updates": [("created_at", "utc_offset"), ("body", "body_rich")],
    "student_notes": [("written_at", "utc_offset"), ("text", "text_rich")]}

# What the fingerprint of an old row is made of. FROZEN: two computers convert at different times, with
# different versions, and must get the same for the same row. So no column that came after version 13,
# and none that a conversion fills in by itself (zone, role, first and last name, graduation date).
PRINTED = {
    "students": ("name", "preferred_name", "grade", "time_zone", "school", "parent_name", "parent_email",
                 "parent_phone", "notes", "active", "created_at"),
    "contacts": ("relationship", "name", "email", "phone"),
    "meetings": ("meeting_at", "duration_min", "title", "ai_summary", "notes", "ai_summary_rich", "notes_rich",
                 "subject", "created_at"),
    "messages": ("sent_at", "recipient", "channel", "subject", "body", "body_rich", "created_at"),
    "problem_sets": ("name", "subject", "source_file", "notes", "created_at"),
    "problems": ("section", "number", "prompt", "answer", "topic", "difficulty"),
    "attempts": ("attempted_at", "context", "num_questions", "num_missed", "correct", "score", "time_spent_min",
                 "student_answer", "notes"),
    "subjects": ("name",), "tags": ("name",), "student_subjects": (), "student_tags": (),
    "plan_items": ("kind", "created_at"),
    "updates": ("created_at", "body", "recipients", "meeting_ids", "pdf_file"),
    "todos": ("text", "created_at", "done_at")}
MADE_AT = {t: "created_at" for t, columns in PRINTED.items() if "created_at" in columns}

NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"
ME = "(SELECT uid FROM this_opening)"


def fingerprint(*values) -> str:
    """Of (kind, value) pairs, text as bytes: the same on every computer and Python version."""
    h = hashlib.sha256()
    for kind, value in zip(values[::2], values[1::2]):
        raw = value if isinstance(value, bytes) else repr(value).encode()
        h.update(f"{kind}:{len(raw)}:".encode() + raw)
    return h.hexdigest()[:32]


def quoted(name: str) -> str:
    """A column's name in SQL. Another tool may have added one called 'order' or 'shoe size'."""
    return '"' + name.replace('"', '""') + '"'


def _print_sql(row: str, columns) -> str:
    """``fingerprint`` of these columns of a row, in SQL."""
    return "fingerprint({})".format(", ".join(
        f"typeof({v}), CASE typeof({v}) WHEN 'text' THEN CAST({v} AS BLOB) ELSE {v} END"
        for v in (f"{row}.{quoted(c)}" for c in columns)))


def _columns(conn, table: str) -> tuple[list[str], list[str]]:
    """(the columns that say which row it is, the others)."""
    info = conn.execute(f"PRAGMA table_info({table})").fetchall()
    names = [r[1] for r in info]
    keys = ["id"] if "id" in names else [r[1] for r in sorted(info, key=lambda r: r[5]) if r[5]]
    if not keys:
        raise ValueError(f"{table} has nothing that says which row is which")
    return keys, [c for c in names if c not in keys]


def _key(row: str, keys: list[str]) -> str:
    # The + keeps SQLite from treating the stored key as a number, which would bypass the index.
    return f"+{row}.id" if keys == ["id"] else " || ',' || ".join(f"{row}.{k}" for k in keys)


def parts_of(conn, table: str) -> dict[str, tuple]:
    """{part: its columns}: every column that isn't the key, each exactly once."""
    _, columns = _columns(conn, table)
    together = [tuple(c for c in group if c in columns) for group in PARTS.get(table, [])]
    grouped = {c for group in together for c in group}
    return {g[0]: g for g in (*together, *((c,) for c in columns if c not in grouped)) if g}


def start(conn, tables, computer: str = "") -> None:
    """Record every change made through this connection from now on, as a new writer."""
    conn.execute("CREATE TEMP TABLE this_opening (uid TEXT, computer TEXT)")
    conn.execute("INSERT INTO this_opening VALUES (?, ?)", (uuid.uuid4().hex, computer))
    stamp = (f"INSERT INTO writers (uid, computer, started) SELECT uid, computer, {NOW} FROM this_opening "
             f"WHERE NOT EXISTS (SELECT 1 FROM writers WHERE uid = {ME}); "
             f"UPDATE writers SET last = last + 1 WHERE uid = {ME}; ")
    for t in tables:
        keys, _ = _columns(conn, t)
        this = f"tbl = '{t}' AND row_key = {{}} AND deleted_at IS NULL"
        old, new = this.format(_key("old", keys)), this.format(_key("new", keys))
        conn.execute(
            f"CREATE TEMP TRIGGER record_new_{t} AFTER INSERT ON main.{t} BEGIN {stamp}"
            f"INSERT INTO identity (uid, tbl, row_key, writer, n, at) SELECT lower(hex(randomblob(16))), '{t}', "
            f"{_key('new', keys)}, w.id, w.last, {NOW} FROM writers w WHERE w.uid = {ME}; END")
        conn.execute(
            f"CREATE TEMP TRIGGER record_gone_{t} AFTER DELETE ON main.{t} BEGIN {stamp}"
            f"DELETE FROM field_changes WHERE record = (SELECT id FROM identity WHERE {old}); "
            f"UPDATE identity SET deleted_at = {NOW}, deleted_writer = (SELECT id FROM writers WHERE uid = {ME}), "
            f"deleted_n = (SELECT last FROM writers WHERE uid = {ME}) WHERE {old}; END")
        moved = " OR ".join(f"old.{k} IS NOT new.{k}" for k in keys)
        conn.execute(
            f"CREATE TEMP TRIGGER record_key_{t} BEFORE UPDATE OF {', '.join(keys)} ON main.{t} WHEN {moved} "
            f"BEGIN SELECT RAISE(ABORT, 'the id of a row must not change'); END")
        for part, columns in parts_of(conn, t).items():
            changed = " OR ".join(f"old.{quoted(c)} IS NOT new.{quoted(c)} COLLATE BINARY" for c in columns)
            named = part.replace("'", "''")
            base = _print_sql("old", [c for c in columns if c != "utc_offset"])
            conn.execute(
                f"CREATE TEMP TRIGGER {quoted(f'record_{t}_{part}')} AFTER UPDATE OF {', '.join(map(quoted, columns))} ON main.{t} "
                f"WHEN {changed} BEGIN {stamp}"
                f"INSERT INTO field_changes (record, part, writer, n, at, base) SELECT i.id, '{named}', w.id, w.last, "
                f"{NOW}, CASE WHEN i.writer IS NULL THEN {base} END FROM identity i, writers w "
                f"WHERE i.{new.replace(' AND ', ' AND i.')} AND w.uid = {ME} "
                "ON CONFLICT (record, part) DO UPDATE SET writer = excluded.writer, n = excluded.n, at = excluded.at; "
                "END")
    conn.commit()       # (a save that is undone later must not undo this)


# -- rows that are older than the records ---------------------------------------------------------
def incomplete(conn, tables) -> bool:
    """True if a row has no identity, or an identity that isn't marked deleted has no row."""
    for t in tables:
        key = _key("r", _columns(conn, t)[0])
        if conn.execute(f"SELECT 1 FROM {t} r WHERE NOT EXISTS (SELECT 1 FROM identity i WHERE i.tbl = '{t}' "
                        f"AND i.row_key = {key} AND i.deleted_at IS NULL) LIMIT 1").fetchone():
            return True
        known = "SELECT COUNT(*) FROM identity WHERE tbl = ? AND deleted_at IS NULL"
        if conn.execute(known, (t,)).fetchone()[0] != conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]:
            return True                     # (no two can stand for the same row: idx_identity_row)
    return False


def identify(conn, tables, gone: list[tuple[str, int]]) -> None:
    """Give every row without one an identity. ``gone``: (table, id) of rows other rows still name but
    that were deleted earlier; they get one too, marked deleted, so that their id can't be taken for
    another computer's row."""
    for t in tables:
        key = _key("r", _columns(conn, t)[0])
        conn.execute(
            f"UPDATE identity SET deleted_at = '' WHERE tbl = '{t}' AND deleted_at IS NULL AND NOT EXISTS "
            f"(SELECT 1 FROM {t} r WHERE {_is_row('identity', conn, t)})")
        made = f"r.{MADE_AT[t]}" if t in MADE_AT else "NULL"
        conn.execute(
            "INSERT INTO identity (uid, tbl, row_key, old_key, old_at, old_print) "
            f"SELECT lower(hex(randomblob(16))), '{t}', {key}, {key}, {made}, {_print_sql('r', PRINTED.get(t, ()))} "
            f"FROM {t} r WHERE NOT EXISTS (SELECT 1 FROM identity i WHERE i.tbl = '{t}' AND i.row_key = {key} "
            "AND i.deleted_at IS NULL) ORDER BY r.rowid")
    for t, row_id in gone:
        conn.execute("INSERT INTO identity (uid, tbl, row_key, old_key, deleted_at) "
                     "SELECT lower(hex(randomblob(16))), ?1, ?2, ?2, '' WHERE NOT EXISTS "
                     "(SELECT 1 FROM identity WHERE tbl = ?1 AND row_key = ?2)", (t, row_id))


def _is_row(identity: str, conn, table: str) -> str:
    """SQL: ``r`` is the row this identity stands for."""
    keys, _ = _columns(conn, table)
    return f"r.id = {identity}.row_key" if keys == ["id"] else f"{_key('r', keys)} = {identity}.row_key"


def right_when_added(conn, tables) -> str:
    """SQL about a row ``n`` that ``identify`` added to ``identity``: is it what it should be?
    (For the comparison in convert.py; ``conn`` has today's tables.)"""
    there, gone = [], []
    for t in tables:
        is_row = _is_row("n", conn, t)
        made = f"r.{MADE_AT[t]}" if t in MADE_AT else "NULL"
        there.append(f"(n.tbl = '{t}' AND EXISTS (SELECT 1 FROM main.{t} r WHERE {is_row} AND n.old_at IS {made} "
                     f"AND n.old_print = {_print_sql('r', PRINTED.get(t, ()))}))")
        gone.append(f"(n.tbl = '{t}' AND NOT EXISTS (SELECT 1 FROM main.{t} r WHERE {is_row}))")
    return ("length(n.uid) = 32 AND n.old_key = n.row_key AND n.writer IS NULL AND n.n IS NULL AND n.at IS NULL AND "
            "n.deleted_writer IS NULL AND n.deleted_n IS NULL AND CASE WHEN n.deleted_at IS NULL THEN "
            f"({' OR '.join(there)}) ELSE n.deleted_at = '' AND ({' OR '.join(gone)}) END")


def right_when_marked_gone(conn, tables) -> str:
    """SQL about an identity (``o`` before, ``n`` after) that ``identify`` marked deleted."""
    gone = " OR ".join(f"(n.tbl = '{t}' AND NOT EXISTS (SELECT 1 FROM main.{t} r WHERE {_is_row('n', conn, t)}))"
                       for t in tables)
    return f"o.deleted_at IS NULL AND n.deleted_at = '' AND ({gone})"
