"""The export file: everything in a data folder, in one file, to carry to another computer. No window code.

A zip file (``SUFFIX``) with ``contents.json`` (what is in it, with each file's size and SHA-256), the
database, the uploaded and written files, and the email templates. Not the backups. ``unpack`` trusts
nothing: a file that is damaged, cut short, from a newer app, or that names a place outside the data
folder is refused (``BadExport``, words for the person) before anything of it is used.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import unicodedata
import uuid
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from . import __version__, convert
from .compat import save_to_disk
from .db import (BACKUPS_DIR, DB_FILENAME, PROBLEM_FILES_DIR, SCHEMA_VERSION, TEMPLATES_FILENAME,
                 UPDATE_WORDS_FILENAME, UPDATES_DIR, Database)
from .in_use import this_computer

SUFFIX = ".expsoftware"
FORMAT = 1                          # raised when an older app could not read the file properly
KIND = "ExpSoftware data"
CONTENTS = "contents.json"
FOLDERS = (PROBLEM_FILES_DIR, UPDATES_DIR)
WORDS_FILES = (TEMPLATES_FILENAME, UPDATE_WORDS_FILENAME)
SCRATCH = "exchange-"               # our own folder in the data folder until we are done
IN_USE = "in-use.db"                # locked in it as long as we are busy
EMPTY_FOR = 60                      # seconds a folder of ours must have been empty before it counts as left behind
HALF = "half-written.txt"           # names the unfinished export file, which is outside the data folder
PIECE = 1 << 20
JUNK = {".DS_Store", "Thumbs.db", "desktop.ini"}                # what the systems themselves put in a folder
HALF_COPIED = re.compile(r"\.[0-9a-f]{32}\.part")               # (importing.py's, if it was stopped)


class BadExport(Exception):
    """The file can't be used; the text says why, for the person. Nothing was changed."""


class Exported(NamedTuple):
    """An unpacked export file."""
    id: str
    computer: str
    at: str                         # UTC, ISO 8601
    database: Path
    files: dict[str, Path]          # path in the data folder it came from -> the file here


def suggested_name() -> str:
    return f"ExpSoftware data {datetime.now():%Y-%m-%d}{SUFFIX}"


class OwnFolder:
    """A folder of our own in the data folder (student data stays there). Holds a lock in it until ``close``, so
    that ``clean_up`` can tell a folder that is in use from one that was left behind, on any system."""

    def __init__(self, data_dir: Path):
        clean_up(data_dir)
        self.path = Path(data_dir) / f"{SCRATCH}{uuid.uuid4().hex}"
        self.path.mkdir()
        try:
            self._lock = _locked(self.path)
        except BaseException:
            shutil.rmtree(self.path, ignore_errors=True)    # (ours, made a moment ago)
            raise

    def close(self) -> None:
        self._lock.close()
        shutil.rmtree(self.path, ignore_errors=True)


def _locked(folder: Path):
    conn = sqlite3.connect(folder / IN_USE, timeout=0, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode = MEMORY")
        conn.execute("BEGIN EXCLUSIVE")
        return conn
    except BaseException:
        conn.close()
        raise


def clean_up(data_dir: Path) -> None:
    """Remove what a stopped export or import left. Only folders with a name of ours that have our lock in them, free."""
    for old in Path(data_dir).glob(f"{SCRATCH}*"):
        if not re.fullmatch(SCRATCH + "[0-9a-f]{32}", old.name) or old.is_symlink():
            continue
        if not (old / IN_USE).is_file():
            _remove_if_empty(old)           # (stopped between making the folder and locking it)
            continue
        try:
            _locked(old).close()
            half = Path((old / HALF).read_text(encoding="utf-8")) if (old / HALF).exists() else None
            if half and re.search(r"\.part-[0-9a-f]{32}$", half.name):
                half.unlink(missing_ok=True)
        except (OSError, ValueError, sqlite3.Error):
            continue                        # in use, or its other half is on a disk that isn't connected
        shutil.rmtree(old, ignore_errors=True)


def _remove_if_empty(folder: Path) -> None:
    """A folder of ours with nothing in it that has been so for a minute: a copy of the app that has only just made one
    is about to lock it. ``rmdir`` itself refuses anything that holds a file."""
    try:
        if folder.is_dir() and time.time() - folder.stat().st_mtime > EMPTY_FOR and not any(folder.iterdir()):
            folder.rmdir()
    except OSError:
        pass


def digest(stream) -> tuple[int, str]:
    """(size, SHA-256) of an open file."""
    size, h = 0, hashlib.sha256()
    while piece := stream.read(PIECE):
        size += len(piece)
        h.update(piece)
    return size, h.hexdigest()


# -- writing ------------------------------------------------------------------------------------
def _wanted(data_dir: Path) -> tuple[dict[str, Path], list[str]]:
    """({path in the data folder: file} of everything but the database and the backups, [what can't be taken along,
    and why]). Links are not followed out of the data folder."""
    found = {name: data_dir / name for name in WORDS_FILES if (data_dir / name).is_file()}
    out, files, root = [], [], data_dir.resolve()

    def leave(path, why) -> None:
        out.append(f"{Path(path).relative_to(data_dir).as_posix()} ({why})")

    def elsewhere(p: Path) -> bool:
        return root not in p.resolve().parents
    for top in FOLDERS:
        if elsewhere(data_dir / top):
            leave(data_dir / top, "a link to another place")
            continue
        for folder, inner, names in os.walk(data_dir / top, onerror=lambda exc: leave(exc.filename, "can't be read")
                                            if not isinstance(exc, FileNotFoundError) else None):
            for name in list(inner):
                p = Path(folder, name)
                if p.is_symlink() or elsewhere(p):
                    inner.remove(name)
                    leave(p, "a link to another folder")
            files += [Path(folder, n) for n in names if n not in JUNK and not HALF_COPIED.fullmatch(n)]
    # (A Mac allows \ in a name; everywhere in the app, and on Windows, it stands between folders. Real ones first.)
    for p in sorted(files, key=lambda p: ("\\" in str(p), p)):
        name = p.relative_to(data_dir).as_posix().replace("\\", "/")
        if not p.is_file() or (p.is_symlink() and elsewhere(p)):
            leave(p, "a link to another place")
        elif name in found or not _allowed(name):
            leave(p, "its name can't be used on Windows")
        else:
            found[name] = p
    return found, out


def alike(name: str) -> str:
    """The same for names that are one file on Windows or a Mac: other capitals, accents stored in another way."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def find(path: str, names) -> str | None:
    """Which of ``names`` a path written in the data means: that one, or the only one like it."""
    path = path.replace("\\", "/")
    if path in names:
        return path
    like = [n for n in names if alike(n) == alike(path)]
    return like[0] if len(like) == 1 else None


def missing_files(db: Database, found=None) -> list[str]:
    """Files the data names that can't be taken along, as they aren't here (moved, or taken off this computer by iCloud)."""
    named = {r[0] for t, c in (("problem_sets", "source_file"), ("updates", "pdf_file"))
             for r in db.conn.execute(f"SELECT DISTINCT {c} FROM {t} WHERE COALESCE({c}, '') <> ''")}
    found = _wanted(db.data_dir)[0] if found is None else found
    return sorted(n for n in named if not find(n, found))


def export(db: Database, target: Path) -> list[str]:
    """Write everything in the open data folder to ``target``. It appears only when it is complete and
    has been read back; a file already there is replaced only then. -> the files that are not in it, each with
    the reason. Raises OSError / sqlite3.Error / BadExport."""
    target = Path(target)
    if db.data_dir.resolve() in target.resolve().parents:
        raise BadExport("Save the file outside the data folder, for example on the desktop or a USB stick.")
    own = OwnFolder(db.data_dir)
    part = target.with_name(f"{target.name}.part-{uuid.uuid4().hex}")
    try:
        (own.path / HALF).write_text(str(part.absolute()), encoding="utf-8")
        copy = own.path / DB_FILENAME
        with closing(sqlite3.connect(copy)) as to:
            db.conn.backup(to)
        if convert.differences(db.path, copy):
            raise BadExport("The copy of your data did not come out the same as the original.")
        with closing(sqlite3.connect(copy)) as conn:
            conn.execute("VACUUM")          # or what was deleted could still be read in the file
        found, out = _wanted(db.data_dir)
        files = {DB_FILENAME: copy, **found}
        listed = []
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            for name, path in files.items():
                with path.open("rb") as f:
                    size, sha = digest(f)
                z.write(path, name)
                listed.append({"name": name, "size": size, "sha256": sha})
            z.writestr(CONTENTS, json.dumps({
                "kind": KIND, "format": FORMAT, "app": __version__, "data_version": SCHEMA_VERSION,
                "id": uuid.uuid4().hex, "computer": this_computer(),
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "files": listed},
                ensure_ascii=False, indent=1))
        _read(part, None)
        save_to_disk(part)
        missing = [f"{n} (not on this computer)" for n in missing_files(db, found)]
        convert._replace(part, target)
        return out + missing
    finally:
        part.unlink(missing_ok=True)
        own.close()


# -- reading ------------------------------------------------------------------------------------
def _allowed(name) -> bool:
    if not isinstance(name, str) or "\\" in name or "\0" in name:
        return False
    if name in (DB_FILENAME, *WORDS_FILES):
        return True
    parts = name.split("/")
    return (len(parts) > 1 and parts[0] in FOLDERS and not {"", ".", ".."} & set(parts)
            and PurePosixPath(name).as_posix() == name)


def _read(path: Path, to: Path | None) -> Exported:
    """Check all of the file; with ``to`` also unpack it there, under names of our own (what is allowed
    in a file name differs between Windows and Macs)."""
    damaged = BadExport("The file is damaged or not complete. Export again on the other computer, and copy the "
                        "new file here.")
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if CONTENTS not in names:
                raise BadExport("This is not a file made by Export data.")
            about = json.loads(z.read(CONTENTS).decode("utf-8"))
            if not isinstance(about, dict) or about.get("kind") != KIND:
                raise BadExport("This is not a file made by Export data.")
            if about["format"] > FORMAT or about["data_version"] > SCHEMA_VERSION:
                raise BadExport("This file was made by a newer version of the app. Update the app on this "
                                "computer, then import it again.")
            listed = {f["name"]: (f["size"], f["sha256"]) for f in about["files"]}
            if len(set(names)) != len(names) or set(names) != {CONTENTS, *listed} or DB_FILENAME not in listed \
                    or len(listed) != len(about["files"]) or not all(map(_allowed, listed)):
                raise damaged
            files = {}
            for n, (name, expected) in enumerate(listed.items()):
                with z.open(name) as f:
                    if to is None:
                        found = digest(f)
                    else:
                        out = to / (DB_FILENAME if name == DB_FILENAME else f"file-{n}")
                        with out.open("xb") as g:
                            shutil.copyfileobj(f, g, PIECE)
                        with out.open("rb") as g:
                            found = digest(g)
                        files[name] = out
                if found != expected:
                    raise damaged
            at = datetime.fromisoformat(about["exported_at"])
            return Exported(str(about["id"]), str(about["computer"]), at.isoformat(),
                            files.pop(DB_FILENAME, Path()), files)
    except BadExport:
        raise
    except zipfile.BadZipFile as exc:
        if path.suffix.lower() != SUFFIX:
            raise BadExport("This is not a file made by Export data.") from exc
        raise damaged from exc
    except (KeyError, TypeError, ValueError, EOFError, NotImplementedError, RuntimeError, zipfile.zlib.error) as exc:
        raise damaged from exc


def unpack(path: Path, to: Path) -> Exported:
    """Check the file, unpack it into the empty folder ``to`` and bring its database to today's form."""
    got = _read(Path(path), Path(to))
    try:
        problems = convert._sound(got.database)
        with closing(sqlite3.connect(got.database)) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        if problems or not 0 < version <= SCHEMA_VERSION:
            raise BadExport("The data in this file is damaged. Export again on the other computer.")
        (to / BACKUPS_DIR).mkdir()
        Database(to).close()                # (converts it, if it is from an older version, with every check)
    except (sqlite3.DatabaseError, convert.NotConverted) as exc:
        raise BadExport(f"The data in this file could not be used: {convert.reason(exc)}") from exc
    return got
