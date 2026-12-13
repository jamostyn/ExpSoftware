"""The export file: everything in a data folder, in one file, to carry to another computer. No window code.

A zip file (``SUFFIX``) with ``contents.json`` (what is in it, with each file's size and SHA-256), the
database, the uploaded and written files, and the email templates. Not the backups. ``unpack`` trusts
nothing: a file that is damaged, cut short, from a newer app, or that names a place outside the data
folder is refused (``BadExport``, words for the person) before anything of it is used.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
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
PIECE = 1 << 20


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


def own_folder(data_dir: Path) -> Path:
    """An empty folder of our own in the data folder (student data stays there); leftovers go."""
    for old in Path(data_dir).glob(f"{SCRATCH}*"):
        if old.is_dir():
            shutil.rmtree(old, ignore_errors=True)
    folder = Path(data_dir) / f"{SCRATCH}{uuid.uuid4().hex}"
    folder.mkdir()
    return folder


def digest(stream) -> tuple[int, str]:
    """(size, SHA-256) of an open file."""
    size, h = 0, hashlib.sha256()
    while piece := stream.read(PIECE):
        size += len(piece)
        h.update(piece)
    return size, h.hexdigest()


# -- writing ------------------------------------------------------------------------------------
def _wanted(data_dir: Path) -> dict[str, Path]:
    """{path in the data folder: file} of everything but the database and the backups."""
    found = {name: data_dir / name for name in WORDS_FILES if (data_dir / name).is_file()}
    for top in FOLDERS:
        for p in sorted((data_dir / top).rglob("*")):
            if p.is_file() and not p.name.startswith("."):
                # (A Mac allows \ in a name; everywhere in the app, and on Windows, it stands between folders.)
                found.setdefault(p.relative_to(data_dir).as_posix().replace("\\", "/"), p)
    return found


def missing_files(db: Database) -> list[str]:
    """Files the data names that aren't on this computer (moved, or taken off it by iCloud)."""
    named = [r[0] for t, c in (("problem_sets", "source_file"), ("updates", "pdf_file"))
             for r in db.conn.execute(f"SELECT DISTINCT {c} FROM {t} WHERE COALESCE({c}, '') <> ''")]
    there = _wanted(db.data_dir)
    return sorted(n for n in named if n.replace("\\", "/") not in there and not db.problem_file_path(n).is_file())


def export(db: Database, target: Path) -> None:
    """Write everything in the open data folder to ``target``. It appears only when it is complete and
    has been read back; a file already there is replaced only then. Raises OSError / sqlite3.Error /
    BadExport."""
    target = Path(target)
    if db.data_dir.resolve() in target.resolve().parents:
        raise BadExport("Save the file outside the data folder, for example on the desktop or a USB stick.")
    work = own_folder(db.data_dir)
    part = target.with_name(f"{target.name}.part-{uuid.uuid4().hex[:6]}")
    try:
        copy = work / DB_FILENAME
        with closing(sqlite3.connect(copy)) as to:
            db.conn.backup(to)
        if convert.differences(db.path, copy):
            raise BadExport("The copy of your data did not come out the same as the original.")
        with closing(sqlite3.connect(copy)) as conn:
            conn.execute("VACUUM")          # or what was deleted could still be read in the file
        files = {DB_FILENAME: copy, **_wanted(db.data_dir)}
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
        convert._replace(part, target)
    finally:
        part.unlink(missing_ok=True)
        shutil.rmtree(work, ignore_errors=True)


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
