"""Converting a stored database without any chance of losing what is in it. No window code, and
nothing about this app's own tables: db.py says what to change and which changes are intended.

``safely`` never changes the original. It
1. locks it, so nothing else can write to it meanwhile,
2. keeps a copy for good, checked to be the same (``before-v14.db``),
3. converts a second copy and compares every table, row and column with the original,
4. puts the converted copy in the original's place in one step, only if everything matches.
Whatever goes wrong before that one step, the original stays as it was (``NotConverted`` says why).

Two rules for anyone changing this: the connection that holds the lock only reads (its journal
would carry the new file's name, and copying *from* it never returns), and the original is never
opened with ``open()`` here (on a Mac, closing it again would drop SQLite's lock).
"""

from __future__ import annotations

import errno
import inspect
import os
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path
from typing import Callable, NamedTuple

from .compat import save_to_disk

BUSY_SECONDS = 5          # how long to wait for another program that is writing to the data
SWAP_SECONDS = 6          # how long to retry the last step while another program has the file open
SIDE_FILES = ("-journal", "-wal", "-shm")      # what SQLite may keep beside a database
JOURNAL_MAGIC = bytes.fromhex("d9d505f920a163d7")       # how a journal that counts begins
WAL_MAGIC = (bytes.fromhex("377f0682"), bytes.fromhex("377f0683"))
UNCHECKED, WORKING = "unchecked-", "converting-"   # our own files until they are done


ADDED = "+"               # see Intended


class NotConverted(Exception):
    """The data was left exactly as it was; the text says why, for the person."""


class Intended(NamedTuple):
    """One change that is meant to happen. ``when`` is SQL about the old row (o) and the new row (n)
    (and the old tables, ``old.<table>``); a changed value it doesn't hold for stops the conversion.
    For a column the old table doesn't have, it must hold for every row; a new column without an
    entry must hold its default in every row. Column ADDED is about whole rows: rows added to this
    table (all of them, if the table is new) are fine if it holds for each."""
    table: str
    column: str
    when: str


# -- opening ----------------------------------------------------------------------------------
def _connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path, timeout=BUSY_SECONDS, isolation_level=None)


def side_files(path: Path) -> list[Path]:
    return [p for end in SIDE_FILES if (p := path.with_name(path.name + end)).exists()]


def harmless(side: Path) -> bool:
    """True if SQLite would not change the data with this file beside it: an index of a -wal file that
    is made anew, an empty file, or one whose header was blanked when its save was finished. (Anything
    else: unfinished.py.)"""
    if side.name.endswith("-shm"):
        return True
    with side.open("rb") as f:
        head = f.read(56)
    if side.name.endswith("-wal"):      # needs a first frame with the header's own two random numbers
        return len(head) < 56 or head[:4] not in WAL_MAGIC or head[16:24] != head[40:48]
    return head[:8] != JOURNAL_MAGIC


# -- comparing --------------------------------------------------------------------------------
def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _objects(conn, schema: str) -> dict:
    return {(r[0], r[1]): r[2] for r in conn.execute(f"SELECT type, name, sql FROM {schema}.sqlite_master")}


def _columns(conn, schema: str, table: str) -> dict:
    return {r[1]: tuple(r[2:6]) for r in conn.execute(f"PRAGMA {schema}.table_xinfo({_q(table)})")}


def _count(conn, sql: str) -> int:
    return conn.execute(f"SELECT COUNT(*) FROM {sql}").fetchone()[0]


def differences(old: Path, new: Path, intended: list[Intended] | None = None,
                functions: dict[str, Callable] | None = None) -> list[str]:
    """What ``new`` lacks or has changed compared with ``old``, in words without any of the
    person's data; [] if nothing. Without ``intended`` the two must be the same in every way; with
    it, new tables, columns and indexes are fine and so are the changes listed."""
    exact = intended is None
    found = []
    with closing(_connect(new)) as conn:
        for name, function in (functions or {}).items():
            any_number = function.__code__.co_flags & inspect.CO_VARARGS
            conn.create_function(name, -1 if any_number else function.__code__.co_argcount, function)
        conn.execute("ATTACH ? AS old", (str(old),))
        before, after = _objects(conn, "old"), _objects(conn, "main")
        if exact:
            if before != after:
                found.append("the tables are not the same")
            if (conn.execute("PRAGMA old.user_version").fetchone()
                    != conn.execute("PRAGMA main.user_version").fetchone()):
                found.append("the version number is not the same")
        for key, sql in before.items():
            kind, name = key
            if key not in after:
                found.append(f"the {kind} {name} is missing")
            elif kind != "table" and after[key] != sql:
                found.append(f"the {kind} {name} is different")
        for table in (name for kind, name in before if kind == "table" and (kind, name) in after):
            found += _table_differences(conn, table, exact, intended or [])
        for table, column, when in intended or []:
            if column == ADDED and ("table", table) not in before:
                wrong = _count(conn, f"main.{_q(table)} n WHERE NOT COALESCE(({when}), 0)")
                if wrong:
                    found.append(f"{table}: {wrong} new row(s) not as they should be")
    return found


def _table_differences(conn, table: str, exact: bool, intended: list[Intended]) -> list[str]:
    found = []
    t = _q(table)
    was, now = _columns(conn, "old", table), _columns(conn, "main", table)
    both = f"old.{t} o JOIN main.{t} n ON n.rowid = o.rowid"
    gone = _count(conn, f"old.{t} o WHERE NOT EXISTS (SELECT 1 FROM main.{t} n WHERE n.rowid = o.rowid)")
    if gone:
        found.append(f"{table}: {gone} row(s) missing")
    # sqlite_sequence is SQLite's own list of the last id used per table: new tables add rows.
    if _count(conn, f"main.{t}") > _count(conn, f"old.{t}") and (exact or table != "sqlite_sequence"):
        fine = next((i.when for i in intended if (i.table, i.column) == (table, ADDED)), "0")
        if _count(conn, f"main.{t} n WHERE NOT EXISTS (SELECT 1 FROM old.{t} o WHERE o.rowid = n.rowid) "
                        f"AND NOT COALESCE(({fine}), 0)"):
            found.append(f"{table}: rows were added")
    for column, kind in was.items():
        if now.get(column) != kind:
            found.append(f"{table}.{column} is missing or of another kind")
            continue
        o, n = f"o.{_q(column)}", f"n.{_q(column)}"
        allowed = " OR ".join(f"({i.when})" for i in intended if (i.table, i.column) == (table, column))
        # BINARY: the column's own rule may call 'A' and 'a' the same.
        changed = _count(conn, f"{both} WHERE (typeof({o}) <> typeof({n}) OR {o} COLLATE BINARY "
                               f"IS NOT {n} COLLATE BINARY) AND NOT COALESCE(({allowed or '0'}), 0)")
        if changed:
            found.append(f"{table}.{column}: {changed} value(s) changed")
    for column in () if exact else [c for c in now if c not in was]:
        rules = [f"({i.when})" for i in intended if (i.table, i.column) == (table, column)]
        right = " OR ".join(rules) or f"n.{_q(column)} IS ({now[column][2] or 'NULL'})"
        wrong = _count(conn, f"{both} WHERE NOT COALESCE(({right}), 0)")
        if wrong:
            found.append(f"{table}.{column}: {wrong} new value(s) not as they should be")
    return found


def _sound(path: Path) -> list[str]:
    """What SQLite's own check finds wrong with the file; [] if nothing."""
    with closing(_connect(path)) as conn:
        rows = [r[0] for r in conn.execute("PRAGMA integrity_check")]
    return [] if rows == ["ok"] else [str(r) for r in rows[:3]]


def _broken_links(path: Path) -> set:
    """Rows that refer to a row that doesn't exist."""
    with closing(_connect(path)) as conn:
        return {tuple(r) for r in conn.execute("PRAGMA foreign_key_check")}


def _same(original: Path, copy: Path) -> bool:
    try:
        return not _sound(copy) and not differences(original, copy)
    except sqlite3.Error:            # not a database, cut short, ...
        return False


# -- the steps --------------------------------------------------------------------------------
def _copy(original: Path, to: Path) -> None:
    with closing(_connect(original)) as src, closing(_connect(to)) as dst:
        src.backup(dst)
    save_to_disk(to)


def _lock(path: Path) -> sqlite3.Connection:
    """A connection that keeps every other program from writing to the data. Only ever reads."""
    before = path.stat().st_ino
    holder = _connect(path)
    try:
        if holder.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
            # Its last changes are in a second file, which must not be left beside the new data.
            if holder.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                raise NotConverted("Another program is using the data.")
        holder.execute("BEGIN IMMEDIATE")
        holder.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        if path.stat().st_ino != before:
            raise NotConverted("The data was replaced by another program while it was being opened.")
    except BaseException:
        holder.close()
        raise
    return holder


def _remove(*files: Path) -> None:
    for f in files:
        for p in (f, *side_files(f)):
            try:
                p.unlink()
            except OSError:
                pass


def _keep(path: Path, backups: Path, label: str) -> Path:
    """The kept copy: checked against the original, then given a name nothing else has. An earlier
    one is used again only if it is the same; otherwise it stays and the new one is numbered. (An
    empty file is a name taken just before the app was stopped, and holds nothing.)"""
    backups.mkdir(exist_ok=True)
    n, keep = 1, backups / f"{label}.db"
    while keep.exists() and keep.stat().st_size:
        if _same(path, keep):
            return keep
        n += 1
        keep = backups / f"{label}-{n}.db"
    fresh = backups / f"{UNCHECKED}{uuid.uuid4().hex}.db"
    try:
        _copy(path, fresh)
        if not _same(path, fresh):
            raise NotConverted("The copy of your data did not come out the same as the original.")
        if not keep.exists():
            keep.open("x").close()      # takes the name; fails if one appeared this moment
        _replace(fresh, keep)
        save_to_disk(backups)
    finally:
        _remove(fresh)
    return keep


def _replace(src: Path, dst: Path) -> None:
    """Rename over ``dst``. Windows refuses while a virus scanner or sync app looks at the file."""
    until = time.monotonic() + SWAP_SECONDS
    while True:
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if time.monotonic() > until:
                raise
            time.sleep(0.1)


def _check(path: Path, work: Path, intended, functions) -> None:
    """Raise NotConverted unless the converted copy has everything the original has."""
    found = _sound(work) or differences(path, work, intended, functions)
    if not found and _broken_links(work) - _broken_links(path):
        found = ["some rows no longer belong to anything"]
    if found:
        raise NotConverted("The converted copy did not match your data: " + "; ".join(found[:5]) + ".")


def stamp(path: Path) -> tuple:
    s = path.stat()
    return s.st_ino, s.st_size, s.st_mtime_ns


def _swap(work: Path, path: Path, keep: Path, holder, before: tuple) -> None:
    """Put the converted copy in the original's place: one rename, so the file is always either
    the old one or the new one. ``holder`` keeps the lock throughout where the system allows that
    (Mac); Windows refuses while anything has the file open, us included, so there the lock is let
    go and the original is compared with the kept copy again just before."""
    until = time.monotonic() + SWAP_SECONDS
    locked = True
    while True:
        if not locked and not _same(path, keep):
            raise NotConverted("The data was changed by another program meanwhile.")
        if side_files(path) or stamp(path) != before:
            raise NotConverted("The data was changed by another program meanwhile.")
        try:
            os.replace(work, path)
            return
        except PermissionError:
            if time.monotonic() > until:
                raise
            if locked:
                holder.close()
                locked = False
            else:
                time.sleep(0.2)


def safely(path: Path, backups: Path, label: str, needed: Callable, change: Callable[[Path], None],
           intended: Callable[..., tuple[list[Intended], dict[str, Callable]]]):
    """Convert the database at ``path``. ``needed(conn)`` is asked again once nobody else can write, and
    of the converted copy (then it must be False); ``change(file)`` converts a copy; ``intended(conn)``
    lists the changes that are meant to happen, and the functions their SQL uses. Returns what
    ``change_data`` does."""
    def check(original, copy, holder):
        _check(original, copy, *intended(holder))
        with closing(_connect(copy)) as done:
            if needed(done):
                raise NotConverted("The conversion did not do everything it should.")
    return change_data(path, backups, label, change, check, _message, needed)


def change_data(path: Path, backups: Path, label: str, change: Callable[[Path], None],
                check: Callable[[Path, Path, sqlite3.Connection], None],
                words: Callable[[BaseException, Path | None], str], needed: Callable = lambda conn: True):
    """The steps at the top of this file, for any change of a whole database. ``check(original, changed
    copy, locked connection)`` raises NotConverted unless all is well; ``words(error, kept copy)`` is what
    the person reads if anything fails. Returns (kept copy, connection): keep the connection until the
    data is closed. It holds the lock on the replaced file, so another copy of the app that still has that
    file open is told the data is locked instead of saving into a file that is gone."""
    if path.is_symlink():
        path = path.resolve()           # replace the data, not the shortcut to it
    work = path.with_name(f"{WORKING}{uuid.uuid4().hex}.db")
    keep = holder = None
    try:
        holder = _lock(path)
        if not needed(holder):          # another copy of the app has just done it
            holder.close()
            return None, None
        _remove(*path.parent.glob(f"{WORKING}*.db"), *backups.glob(f"{UNCHECKED}*.db"))
        for trial in backups.glob(f"{UNCHECKED}*"):     # (unfinished.py's, if it was stopped)
            shutil.rmtree(trial, ignore_errors=True)
        for side in side_files(path):   # left by a program that has finished (nobody can write now)
            if not harmless(side):
                raise NotConverted("The data was changed by another program meanwhile.")
            side.unlink()
        before = stamp(path)
        problems = _sound(path)
        if problems:
            raise NotConverted(f"{DAMAGED} (Technical detail: {'; '.join(problems)})")
        keep = _keep(path, backups, label)
        _copy(path, work)
        change(work)
        shutil.copymode(path, work)
        check(path, work, holder)
        save_to_disk(work)
        _swap(work, path, keep, holder, before)
    except BaseException as exc:
        if holder is not None:
            holder.close()
        _remove(work)
        if isinstance(exc, Exception):
            raise NotConverted(words(exc, keep)) from exc
        raise
    try:
        save_to_disk(path.parent)
    except OSError:
        pass                            # already in place; this only makes it last through a power cut
    return keep, holder


# -- words for the person ---------------------------------------------------------------------
DAMAGED = "The data file is damaged."


def reason(exc: BaseException) -> str:
    """What went wrong, in plain words; the technical text only at the end, for whoever helps."""
    text = str(exc)
    if isinstance(exc, (NotConverted, RuntimeError)):       # our own words already
        return text
    if getattr(exc, "errno", None) == errno.ENOSPC or "disk is full" in text:
        return "There is not enough free space on the disk."
    if "locked" in text:
        return ("Another copy of the app, or another program, is using the data. Close it, then "
                "open the app again.")
    if isinstance(exc, PermissionError) or getattr(exc, "errno", None) == errno.EROFS \
            or "readonly" in text or "unable to open" in text:
        return ("A file in the data folder can't be written: the folder is read-only, or another "
                "program has the file open.")
    detail = f" (Technical detail: {text or type(exc).__name__})"
    if "malformed" in text or "not a database" in text:
        return DAMAGED + detail
    if isinstance(exc, sqlite3.IntegrityError):
        return ("Two entries in the data can't go together, for example two primary parents for one "
                "student." + detail)
    return "Something in the data folder could not be read or written as expected." + detail


def _message(exc: BaseException, keep: Path | None) -> str:
    return ("Your data is from an older version of the app and could not be converted, so it was "
            f"left exactly as it was.\n\nWhat went wrong: {reason(exc)}"
            + (f"\n\nA checked copy of your data is also in\n{keep}" if keep else ""))
