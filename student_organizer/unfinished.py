"""An unfinished save found beside the data, settled before anything opens the data. No window code.

A program that stops while saving leaves ``organizer.db-journal`` (or ``-wal``) behind. SQLite uses
it, without asking, to repair whatever data file it finds beside it. If that file is not the one
it belongs to (the folder was copied or synced in between), the repair puts old contents over newer
ones. So ``settle`` keeps both files as they are, tries on copies what the data is with and without
the repair, and then repairs, leaves the leftover out, or (``Unsettled``) has the person asked.
"""

from __future__ import annotations

import shutil
import sqlite3
import struct
import time
import uuid
from contextlib import closing
from pathlib import Path

from . import convert
from .compat import save_to_disk
from .convert import JOURNAL_MAGIC, UNCHECKED, NotConverted, harmless, side_files

KEPT = "unfinished-"                # backups/unfinished-<when>-<random>/
REPAIR, LEAVE_OUT = "repair", "leave out"
WAIT_SECONDS = 1                    # another program may be in the middle of saving right now


class Unsettled(NotConverted):
    """Both the data as it is and the data repaired are whole, and they differ: ask the person, then
    call ``settle`` with REPAIR or LEAVE_OUT."""


def waiting(path: Path) -> list[Path]:
    """The files beside the data that opening it would change it with."""
    return [p for p in side_files(path) if not harmless(p)]


def settle(path: Path, backups: Path, choice: str = "") -> str:
    """Leave nothing beside the data that would change it. Returns what was done, for the person
    ('' if there was nothing to do). Raises NotConverted with the data untouched."""
    if path.is_symlink():
        path = path.resolve()
    try:
        if not (path.exists() and path.stat().st_size and waiting(path)):
            return ""
        until = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < until:
            time.sleep(0.1)
            if not waiting(path):
                return ""
        return _settle(path, backups, choice)
    except (OSError, sqlite3.Error) as exc:
        raise NotConverted("An unfinished save was found beside your data and could not be dealt with, "
                           f"so nothing was opened or changed.\n\n{convert.reason(exc)}") from exc


def _settle(path: Path, backups: Path, choice: str) -> str:
    files = [path, *waiting(path)]
    was = [convert.stamp(p) for p in files]
    folder = _keep(files, backups)
    trial = backups / f"{UNCHECKED}{uuid.uuid4().hex}"
    try:
        alone, repaired = trial / "alone" / path.name, trial / "repaired" / path.name
        for p in (alone, repaired):
            p.parent.mkdir(parents=True)
            shutil.copyfile(folder / path.name, p)      # (not a write protection, which would
        for p in files[1:]:                             # look as if the repair didn't work)
            shutil.copyfile(folder / p.name, repaired.parent / p.name)
        alone_whole, repaired_whole = _whole(alone), _whole(repaired)
        same = alone_whole and repaired_whole and not convert.differences(alone, repaired)
        one_journal = len(files) == 2 and files[1].name.endswith("-journal")
        ours = _belongs(folder / path.name, folder / files[1].name) if one_journal else None
        if ours is not False and alone_whole and repaired_whole and not same:
            seen = _same_openings(alone, repaired, _pages(folder / files[1].name) if one_journal else [])
            ours = seen if not seen or ours else None       # (proof needs both; one can rule it out)
    finally:
        shutil.rmtree(trial, ignore_errors=True)
    copies = f"A copy of both, as they were, is in\n{folder}"
    if same:
        do = REPAIR
    elif repaired_whole and ours is not False and (ours or not alone_whole):
        do = REPAIR
    elif alone_whole and (ours is False or not repaired_whole):
        do = LEAVE_OUT
    elif alone_whole and repaired_whole and choice:
        do = choice
    elif alone_whole and repaired_whole:
        raise Unsettled("Beside your data is a file with an unfinished save. The app can't tell whether it "
                        "belongs to this data or to another copy of it, and using the wrong one could bring "
                        f"back older contents.\n\nNothing was opened or changed. {copies}")
    else:
        raise NotConverted("The data file is damaged, and the unfinished save beside it can't repair it. "
                           f"Nothing was opened or changed. {copies}\n\nEarlier copies are in\n{backups}")
    if [convert.stamp(p) if p.exists() else None for p in files] != was:
        raise NotConverted("Another program is changing the data right now. Nothing was opened. Close it, "
                           "then open the app again.")
    if do == REPAIR:
        with closing(convert._connect(path)) as conn:       # SQLite repairs it on the first look
            conn.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
            if conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                conn.execute("PRAGMA journal_mode = DELETE").fetchone()
    else:
        for p in files[1:]:
            p.unlink()
    if waiting(path):
        raise NotConverted("The unfinished save beside your data could not be dealt with: another program "
                           f"is using it. Close it, then open the app again. {copies}")
    if same:
        return ""
    if do == REPAIR and not ours and alone_whole:
        return f"The unfinished save beside your data was used, as you chose.\n\n{copies}"
    if do == REPAIR:
        return ("The app, or the computer, stopped while your data was being saved last time. That last "
                f"save was not complete, so the data was repaired.\n\n{copies}")
    why = ("that belongs to another copy of it. It was not used" if ours is False else
           "that would have damaged it. It was not used" if not repaired_whole else "that you chose to leave out")
    return f"Beside your data was an unfinished save {why}, and your data was left as it is.\n\n{copies}"


def _keep(files: list[Path], backups: Path) -> Path:
    """Copy the files as they are into a folder of their own; one that already holds exactly these is
    used again, so trying again and again doesn't fill the disk."""
    names = {p.name for p in files}
    for folder in backups.glob(f"{KEPT}*"):
        if folder.is_dir() and {p.name for p in folder.iterdir()} == names and all(
                _same_bytes(p, folder / p.name) for p in files):
            return folder
    folder = backups / f"{KEPT}{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
    folder.mkdir(parents=True)
    for p in files:
        shutil.copy2(p, folder / p.name)
        save_to_disk(folder / p.name)
        if not _same_bytes(p, folder / p.name):
            raise OSError("the copy did not come out the same")
    return folder


def _same_bytes(a: Path, b: Path) -> bool:
    """Read, not asked for the size first (as filecmp does): while a virus scanner has a new file
    open, Windows can still give an old size for it."""
    with a.open("rb") as one, b.open("rb") as other:
        while True:
            x, y = one.read(1 << 20), other.read(1 << 20)
            if x != y:
                return False
            if not x:
                return True


def _whole(path: Path) -> bool:
    try:
        return not convert._sound(path)
    except sqlite3.OperationalError:    # a full disk, no access: says nothing about the data
        raise
    except sqlite3.DatabaseError:       # damaged
        return False


def _pages(journal: Path) -> list[tuple[int, bytes]]:
    """(number, contents) of the pages a journal holds, as they were before the save it belongs to."""
    old, out, at = journal.read_bytes(), [], 0
    while old[at:at + 8] == JOURNAL_MAGIC and len(old) >= at + 28:
        count, _, _, sector, page = struct.unpack(">5I", old[at + 8:at + 28])
        if page < 512 or sector < 28:
            break
        record = page + 8
        if count == 0xFFFFFFFF:
            count = (len(old) - at - sector) // record
        for n in range(count):
            start = at + sector + n * record
            if start + 4 + page > len(old):
                break
            out.append((struct.unpack(">I", old[start:start + 4])[0], old[start + 4:start + 4 + page]))
        at += sector + count * record
        at += -at % sector
    return out


def _belongs(data: Path, journal: Path) -> bool | None:
    """Could this journal belong to this data file, going by the counter on page 1 that every save raises
    by one? False: surely not. True: nothing speaks against it, but another copy of the data with as many
    saves looks the same (see ``_same_openings``). None: can't tell; with one more than the journal's
    the save may have been finished, here or in another copy."""
    with data.open("rb") as f:
        head = f.read(100)
        with journal.open("rb") as j:
            begin = j.read(28)
        if len(begin) == 28 and begin[:8] == JOURNAL_MAGIC:
            count, _, pages, sector, page = struct.unpack(">5I", begin[8:])
            if count == 0 and page >= 512 and sector >= 28:     # stopped before the data was touched
                return data.stat().st_size == pages * page
        first = next((p for n, p in _pages(journal) if n == 1), b"")
        if len(first) < 100:
            return None
        now, was = struct.unpack(">I", head[24:28])[0], struct.unpack(">I", first[24:28])[0]
        if now == was:
            f.seek(0)
            return True if f.read(len(first)) == first else None
        return None if now == (was + 1) & 0xFFFFFFFF else False


def _same_openings(alone: Path, repaired: Path, pages: list) -> bool | None:
    """Every opening of the app that saves leaves its own random mark in the data (recording.py), so two
    copies that were both used since they were the same hold different ones. False: the journal comes from
    data with another history than this file. True: it was made from data with this file's newest opening
    in it. None: the marks can't tell (data from before them, or the journal doesn't have them)."""
    found = []
    for path in (alone, repaired):
        with closing(convert._connect(path)) as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'writers'").fetchone():
                return None
            found.append(dict(conn.execute("SELECT uid, last FROM writers ORDER BY id").fetchall()))
    now, before = found
    if any(last > now.get(uid, -1) for uid, last in before.items()) \
            or sum(before.get(uid) != last for uid, last in now.items()) > 1:
        return False                        # (a save only ever adds, and to one opening)
    if not before:
        return None
    newest = list(before)[-1].encode()
    return True if any(newest in p for _, p in pages) else None
