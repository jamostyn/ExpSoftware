"""Importing another computer's export, step by step, and undoing it. No window code.

``prepare`` unpacks and checks the file and works out what an import would do, without changing
anything. ``carry_out`` does it through ``convert.change_data``: a checked copy of the data is kept for good,
the merge is done on another copy, ``merge_check`` goes over the result, and only then it takes the place
of the data. Files are only ever added. The data must be closed before ``carry_out``, ``undo`` and
``same_student``, and opened again after.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import unicodedata
import uuid
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import convert, exchange, merge, merge_check, merge_data, recording
from .db import (BACKUPS_DIR, DB_FILENAME, RECORDED, TEMPLATES_FILENAME, _needs_conversion,
                 split_name)
from .in_use import this_computer

KINDS = {"students": "Students", "contacts": "Contacts", "meetings": "Sessions", "messages": "Parent messages",
         "updates": "Updates", "todos": "To-dos", "attempts": "Logged assignments", "plan_items": "Up next",
         "problem_sets": "Problem sets", "problems": "Problems", "subjects": "Subjects", "tags": "Tags",
         "student_subjects": "Subjects of students", "student_tags": "Tags of students"}
PARTS = {"ai_summary": "AI summary", "meeting_at": "Date and time", "sent_at": "Date and time",
         "attempted_at": "Date and time", "duration_min": "Length", "grad_date": "Graduation", "active": "Active",
         "cc": "CC", "recipient": "To", "recipients": "To", "body": "Text", "student_id": "Student",
         "problem_id": "Assignment", "set_id": "Problem set", "meeting_ids": "Sessions in the PDF", "pdf_file": "PDF",
         "source_file": "File", "num_questions": "Questions", "num_missed": "Missed", "done_at": "Ticked off",
         "time_spent_min": "Minutes spent", "role": "Primary parent / counselor", "no_parent": "No parent",
         "no_counselor": "No counselor"}


LONGEST_PATH = 220                  # a whole path: Windows stops at 259, and our own names beside it need some
SHORTEST_NAME = 50                  # room a file's name must have left, else its folders are left out
# Names that mean a device on Windows, with any ending.
DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", *(f"{d}{n}" for d in ("COM", "LPT") for n in "0123456789¹²³")}


@dataclass
class Prepared:
    """What an import of this file would do. Call ``close`` when finished with it."""
    data_dir: Path
    folder: Path
    exported: exchange.Exported
    report: merge.Report
    files: dict                     # path in their data -> path here
    new_files: dict                 # path here -> the unpacked file

    def close(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)


@dataclass
class Done:
    kept: Path
    holder: object                  # (convert.change_data) close it with the data
    report: merge.Report
    notes: list = field(default_factory=list)


# -- files ----------------------------------------------------------------------------------------
def _file_places(data_dir: Path, files: dict[str, Path]) -> tuple[dict, dict]:
    """Where each of their files is, or goes, here: ({their path: path here}, {path here: file to add}).
    A file that is here already (same contents, in the same main folder) is used. A new one keeps its name where
    both systems can have it; a name that is taken, also in other capitals, gets a mark made from the contents."""
    here, taken, folders = {}, set(), set()         # (taken, folders: as ``_alike`` writes them)

    def take(name: str) -> None:
        taken.add(_alike(name))
        folders.update(_alike(p.as_posix()) for p in PurePosixPath(name).parents)
    for top in exchange.FOLDERS:
        for p in sorted((data_dir / top).rglob("*")):
            name = p.relative_to(data_dir).as_posix()
            if p.is_dir():
                folders.add(_alike(name))
                continue
            take(name)
            if not p.name.startswith("."):
                with p.open("rb") as f:
                    here.setdefault((top, exchange.digest(f)), name)
    places, new = {}, {}
    for name, source in files.items():
        if name in exchange.WORDS_FILES:
            continue
        with source.open("rb") as f:
            size, sha = exchange.digest(f)
        top = name.split("/")[0]
        found = here.get((top, (size, sha)))
        if found is None:
            for mark in ("", f" ({sha[:6]})", f" ({sha})"):
                found = _fitting(data_dir, name, mark, taken)
                if _alike(found) not in taken | folders:
                    break
            take(found)
            new[found] = source
            here[top, (size, sha)] = found
        places[name] = found
    return places, new


def _alike(name: str) -> str:
    """The same for names that are one file on Windows or a Mac: other capitals, accents stored in another way."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", name).casefold())


def _fitting(data_dir: Path, name: str, mark: str, taken: set) -> str:
    """Their path as one that both systems accept, with ``mark`` before the ending. Directly in its main folder where
    the folders between can't be made: too long, or a file has that name."""
    top, *between, last = (_safe(part) for part in name.split("/"))
    folder = PurePosixPath(top, *between)
    if LONGEST_PATH - len(str(data_dir / folder)) < SHORTEST_NAME or any(
            _alike(p.as_posix()) in taken for p in (folder, *folder.parents)):
        folder = PurePosixPath(top)
    stem, ending = PurePosixPath(last).stem, PurePosixPath(last).suffix[:12]
    room = max(LONGEST_PATH - len(str(data_dir / folder)) - 1, SHORTEST_NAME)
    if len(stem) + len(mark) + len(ending) > room:
        stem = stem[:max(room - len(mark) - len(ending), 1)].rstrip(" .") or "_"
    return (folder / f"{stem}{mark}{ending}").as_posix()


def _safe(part: str) -> str:
    """A file or folder name that both Windows and Macs accept."""
    part = "".join("_" if c in '<>:"|?*' or ord(c) < 32 else c for c in part).rstrip(" .") or "_"
    return f"_{part}" if part.split(".")[0].strip().upper() in DEVICES else part


def _add_files(data_dir: Path, new: dict[str, Path]) -> list[Path]:
    """Put new files in place, each whole or not at all. -> the files added."""
    added = []
    try:
        for name, source in new.items():
            to = data_dir / name
            to.parent.mkdir(parents=True, exist_ok=True)
            part = to.with_name(f".{uuid.uuid4().hex}.part")
            try:
                shutil.copyfile(source, part)
                with part.open("rb") as a, source.open("rb") as b:
                    if exchange.digest(a) != exchange.digest(b):
                        raise OSError("the copy did not come out the same")
                convert.save_to_disk(part)
                if to.exists():
                    raise FileExistsError(f"{name} appeared meanwhile")
                os.replace(part, to)
            finally:
                part.unlink(missing_ok=True)
            added.append(to)
    except BaseException:
        _take_away(added)
        raise
    return added


def _take_away(files: list[Path]) -> None:
    for p in files:
        try:
            p.unlink()
        except OSError:
            pass


# -- the email templates ----------------------------------------------------------------------------
def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, data) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _combined_templates(ours, theirs, computer: str):
    """Ours, then those of theirs whose text isn't here; a name that is taken says where it is from."""
    out = [t for t in ours if isinstance(t, dict)]
    for t in theirs if isinstance(theirs, list) else ():
        if not isinstance(t, dict) or any(x.get("text") == t.get("text") for x in out):
            continue
        name = str(t.get("name", ""))
        names = {x.get("name") for x in out}
        if name in names:
            name = f"{name} (from {computer or 'the other computer'})"
            n = 2
            while name in names:
                name, n = f"{t.get('name', '')} (from {computer or 'the other computer'} {n})", n + 1
        out.append({**t, "name": name})
    return out


def _bring_words(data_dir: Path, label: str, exported: exchange.Exported) -> list[str]:
    """The email templates and the word for several people. Ours stay; what they have more is added."""
    notes = []
    for name in exchange.WORDS_FILES:
        here, there = data_dir / name, exported.files.get(name)
        kept = data_dir / BACKUPS_DIR / f"{label}-{name}"
        if here.exists():
            shutil.copy2(here, kept)
        else:
            _write_json(kept, None)                     # there was none
        theirs = _read_json(there) if there else None
        if theirs is None:
            continue
        if not here.exists():
            _write_json(here, theirs)
            continue
        ours = _read_json(here)
        if name == TEMPLATES_FILENAME and isinstance(ours, list):
            both = _combined_templates(ours, theirs, exported.computer)
            if both != ours:
                _write_json(here, both)
                notes.append(f"{len(both) - len(ours)} email template(s) were added.")
        elif ours != theirs:
            notes.append("The email templates here could not be read, so they were left as they are."
                         if name == TEMPLATES_FILENAME else
                         "The word for several recipients differs on the other computer; yours here stays.")
    return notes


# -- importing ----------------------------------------------------------------------------------------
def _side(path: Path) -> merge_data.Side:
    with closing(sqlite3.connect(path)) as conn:
        return merge_data.Side(conn)


def _unknown_columns(ours: Path, theirs: Path) -> list[str]:
    with closing(sqlite3.connect(ours)) as a, closing(sqlite3.connect(theirs)) as b:
        return [f"{t}.{r[1]}" for t in RECORDED for r in b.execute(f"PRAGMA table_info({t})")
                if r[1] not in {x[1] for x in a.execute(f"PRAGMA table_info({t})")}]


def prepare(data_dir: Path, file: Path, agreed=()) -> Prepared:
    """Check the file and work out what importing it would do. Changes nothing. Raises
    exchange.BadExport, or merge.Clash (then ask, and call again with the pair in ``agreed``)."""
    folder = exchange.own_folder(data_dir)
    try:
        there = folder / "there"
        there.mkdir()
        exported = exchange.unpack(file, there)
        extra = _unknown_columns(data_dir / DB_FILENAME, exported.database)
        if extra:
            raise exchange.BadExport("Another program has added columns to the data in this file that this computer "
                                     f"doesn't have ({', '.join(extra[:3])}), so importing would lose them.")
        places, new = _file_places(data_dir, exported.files)
        report = merge.combine(_side(data_dir / DB_FILENAME), _side(exported.database), _finder(places), agreed=agreed)
        return Prepared(data_dir, folder, exported, report, places, new)
    except BaseException as exc:
        shutil.rmtree(folder, ignore_errors=True)
        if isinstance(exc, (sqlite3.Error, OSError)):
            raise exchange.BadExport(f"The file could not be imported: {convert.reason(exc)}") from exc
        raise


def _finder(places: dict):
    return lambda path: places.get(path.replace("\\", "/"), path) if isinstance(path, str) else path


def _fresh_label(data_dir: Path, what: str) -> str:
    label = base = f"{what}-{datetime.now():%Y%m%d-%H%M%S}"
    n = 2
    while (data_dir / BACKUPS_DIR / f"{label}.db").exists():
        label, n = f"{base}-{n}", n + 1
    return label


def _words(what: str):
    return lambda exc, keep: (f"{what}, so your data was left exactly as it was.\n\nWhat went wrong: {convert.reason(exc)}"
                              + (f"\n\nA checked copy of your data is also in\n{keep}" if keep else ""))


def _named_files(path: Path) -> set:
    with closing(sqlite3.connect(path)) as conn:
        return {v.replace("\\", "/") for t, c in merge.PATHS for (v,) in conn.execute(f"SELECT {c} FROM {t}") if v}


def _all_well(original: Path, copy: Path, theirs: Path | None, paths, places: dict | None = None) -> None:
    """``places``: where each file of theirs is here."""
    found = convert._sound(copy) or merge_check.problems(original, theirs, copy, paths)
    allowed = len(convert._broken_links(original)) + (len(convert._broken_links(theirs)) if theirs else 0)
    if not found and len(convert._broken_links(copy)) > allowed:
        found = ["some rows no longer belong to anything"]
    if not found and any(not (original.parent / name).is_file() for name in _named_files(copy) & set((places or {}).values())):
        found = ["a file is missing"]
    with closing(sqlite3.connect(copy)) as conn:
        if not found and _needs_conversion(conn):
            found = ["the result is not in today's form"]
    if found:
        raise convert.NotConverted("The combined data did not hold everything it should: " + "; ".join(found[:5]) + ".")


def carry_out(prepared: Prepared, keep_deleted=False, agreed=()) -> Done:
    """Import. Raises convert.NotConverted with everything as it was."""
    data_dir, exported = prepared.data_dir, prepared.exported
    path, label = data_dir / DB_FILENAME, _fresh_label(data_dir, "before-import")
    paths, done = _finder(prepared.files), []
    words = _words("The import could not be finished")

    def change(copy: Path) -> None:
        with closing(sqlite3.connect(copy, isolation_level=None)) as conn:
            side = merge_data.Side(conn)
            report = merge.combine(side, _side(exported.database), paths, keep_deleted, agreed)
            side.imports.append((exported.id, exported.computer, exported.at, merge_data.now(), f"{label}.db",
                                 sum(w[2] for w in side.writers.values())))
            side.save(conn)
            done.append(report)
    added = []
    try:
        added = _add_files(data_dir, prepared.new_files)
        kept, holder = convert.change_data(
            path, data_dir / BACKUPS_DIR, label, change,
            lambda original, copy, _: _all_well(original, copy, exported.database, paths, prepared.files), words)
    except BaseException as exc:
        _take_away(added)
        if isinstance(exc, OSError):
            raise convert.NotConverted(words(exc, None)) from exc
        raise
    try:
        notes = _bring_words(data_dir, label, exported)
    except OSError as exc:
        notes = [f"The email templates could not be brought over: {convert.reason(exc)}"]
    return Done(kept, holder, done[-1], notes)


# -- undoing --------------------------------------------------------------------------------------------
@dataclass
class Last:
    computer: str
    at: str                         # UTC
    kept: Path
    since: int                      # changes made here after it


def last_import(conn, data_dir: Path) -> Last | None:
    """The latest import, if the copy from before it is still there."""
    row = conn.execute("SELECT computer, at, kept, changes FROM imports ORDER BY id DESC LIMIT 1").fetchone()
    if not row or not row[2] or not (data_dir / BACKUPS_DIR / row[2]).is_file():
        return None
    total = conn.execute("SELECT COALESCE(SUM(last), 0) FROM writers").fetchone()[0]
    return Last(row[0], row[1], data_dir / BACKUPS_DIR / row[2], max(0, total - row[3]))


def undo(data_dir: Path) -> Done:
    """Put the data back as it was before the latest import; the data as it is now is kept too. Files that
    were added stay."""
    path, label = data_dir / DB_FILENAME, _fresh_label(data_dir, "before-undo")
    with closing(sqlite3.connect(path)) as conn:
        last = last_import(conn, data_dir)
    if last is None:
        raise convert.NotConverted("The copy from before the latest import is no longer in the backups folder.")

    def check(original, copy, _):
        if convert._sound(copy) or convert.differences(last.kept, copy):
            raise convert.NotConverted("The copy from before the import is damaged.")
    kept, holder = convert.change_data(path, data_dir / BACKUPS_DIR, label, lambda copy: convert._copy(last.kept, copy),
                                       check, _words("The import could not be undone"))
    notes = []
    for name in exchange.WORDS_FILES:
        here, before = data_dir / name, last.kept.with_name(f"{last.kept.stem}-{name}")
        try:
            if here.exists():
                shutil.copy2(here, data_dir / BACKUPS_DIR / f"{label}-{name}")
            if before.exists() and before.read_text(encoding="utf-8").strip() == "null":
                here.unlink(missing_ok=True)
            elif before.exists():
                shutil.copy2(before, here)
        except OSError as exc:
            notes.append(f"The email templates could not be put back: {convert.reason(exc)}")
    return Done(kept, holder, merge.Report(), notes)


# -- what an import does, in words -----------------------------------------------------------------------
SHOWN = 30                          # lines of one kind; the rest is counted


def preview(prepared: Prepared, newest: str = "") -> list[tuple[str, list[str]]]:
    """[(heading, lines)] for the person, before anything is changed. ``newest``: when the latest file
    that was imported here had been exported (UTC)."""
    report, them = prepared.report, prepared.exported.computer or "the other computer"
    out = []
    notes = []
    if newest and prepared.exported.at < newest:
        notes.append("This file is older than the last one you imported here. Nothing newer is undone by it.")
    if prepared.exported.computer == this_computer():
        notes.append("This file was made on this computer.")
    if notes:
        out.append(("Note", notes))
    if report.deleted:
        out.append((f"Will be deleted here, because it was deleted on {them} ({len(report.deleted)})",
                    _lines([f"{KINDS[r.tbl]}: {describe(r)}" + _with(below) for r, below in report.deleted], None)))
    for heading, recs in (("Will be added here", report.added), ("Will be changed here", report.changed),
                          (f"Stays here, although it was deleted on {them}: something is new in it, or it is not certain "
                           "that it is the same", report.kept),
                          (f"Comes back here, although you deleted it: on {them} something was added or changed in it",
                           report.back)):
        if recs:
            out.append((f"{heading} ({len(recs)})", _by_kind(recs)))
    if prepared.new_files:
        out.append((f"Files that will be added ({len(prepared.new_files)})", _lines(list(prepared.new_files), SHOWN)))
    if report.both:
        out.append((f"Changed on both computers ({len(report.both)})", [
            "The one saved later is used, going by each computer's clock. The other text is kept, and you can look at "
            "both afterwards.",
            *_lines([f"{KINDS[q.record.tbl]}: {describe(q.record)}: {part_name(q.part)}" for q in report.both], SHOWN)]))
    if report.joined:
        out.append((f"Will become one student, as you said on {them} ({len(report.joined)})",
                    _lines([describe(r) for r in report.joined], None)))
    if report.ask:
        out.append((f"Maybe the same student ({len(report.ask)})", [
            "Both stay for now. Afterwards you can say whether they are the same.",
            *_lines([f"{describe(q.record)} / {describe(q.other)}" for q in report.ask], SHOWN)]))
    return out


def _lines(lines: list[str], most: int | None) -> list[str]:
    return lines if most is None or len(lines) <= most else [*lines[:most], f"and {len(lines) - most} more"]


def _by_kind(recs: list) -> list[str]:
    out = []
    for table, kind in KINDS.items():
        some = [describe(r) for r in recs if r.tbl == table]
        if some:
            out.append(f"{kind} ({len(some)}): " + "; ".join(_lines(some, 6)))
    return out


def _with(below: list) -> str:
    counts = [f"{KINDS[t].lower()}: {n}" for t in KINDS if (n := sum(r.tbl == t for r in below))]
    return f" (and what belongs to it: {', '.join(counts)})" if counts else ""


def newest_import(conn) -> str:
    return conn.execute("SELECT COALESCE(MAX(exported_at), '') FROM imports").fetchone()[0]


# -- what is left to look at ----------------------------------------------------------------------------
OPEN = ("SELECT {} FROM questions q JOIN identity i ON i.id = q.record LEFT JOIN identity o ON o.id = q.other "
        "WHERE q.decided = '' AND i.deleted_at IS NULL AND o.deleted_at IS NULL")


def count_open(conn) -> int:
    return conn.execute(OPEN.format("COUNT(*)")).fetchone()[0]


@dataclass
class Difference:
    """One thing to look at. For the same student?: ``a`` and ``b`` describe the two."""
    uid: str
    what: str                       # 'Sessions: Ana Lee, 2026-12-01 10:00'
    where: str                      # 'Notes', or 'The same student?'
    a: str                          # the text in use
    b: str                          # the other
    a_from: tuple = ("", "")        # (computer, UTC)
    b_from: tuple = ("", "")
    student: bool = False


def maybe_the_same(conn, sid: int) -> bool:
    """Is it still open whether this student is the same as another one?"""
    return conn.execute(OPEN.format("COUNT(*)") + " AND q.part = '' AND i.tbl = 'students' AND ? IN (i.row_key, o.row_key)",
                        (sid,)).fetchone()[0] > 0


def open_questions(conn_path: Path) -> list[Difference]:
    side = _side(conn_path)
    out = []
    for q in side.questions:
        if q.decided or q.record.row is None or (q.other and q.other.row is None):
            continue
        if not q.part:
            out.append(Difference(q.uid, describe(q.record), "The same student?", about_student(side, q.record),
                                  about_student(side, q.other), student=True))
            continue
        columns = side.parts[q.record.tbl].get(q.part, (q.part,))
        lost = json.loads(q.unused)
        out.append(Difference(
            q.uid, f"{KINDS[q.record.tbl]}: {describe(q.record)}", part_name(q.part), _shown(side, q.record.row.get(columns[0])),
            _shown(side, lost.get(columns[0])), (q.used_by, q.used_at), (q.unused_by, q.unused_at)))
    return out


def part_name(part: str) -> str:
    return PARTS.get(part) or part.replace("_", " ").capitalize()


def _shown(side: merge_data.Side, value) -> str:
    if isinstance(value, dict):
        value = side.by_uid.get(value.get("row"), value.get("hex"))
    if isinstance(value, (tuple, list)):
        return "\n".join(_shown(side, side.by_uid.get(v["row"], "?") if isinstance(v, dict) else v) for v in value)
    if isinstance(value, merge_data.Rec):
        return describe(value)
    return "" if value is None else str(value)


def about_student(side: merge_data.Side, rec: merge_data.Rec) -> str:
    """The lines that help to tell whether two students are the same person."""
    under = side.children().get(rec, [])
    people = [", ".join(x for x in (r.row["relationship"], r.row["name"], r.row["email"], r.row["phone"]) if x)
              for r in under if r.tbl == "contacts"]
    sessions = sorted(r.row["meeting_at"] or "" for r in under if r.tbl == "meetings")
    lines = [rec.row["name"], f"Added {str(rec.row['created_at'])[:10]}",
             f"Graduation: {rec.row['grad_date']}" if rec.row["grad_date"] else "",
             f"Sessions: {len(sessions)}" + (f", {sessions[0][:10]} to {sessions[-1][:10]}" if sessions else ""), *people]
    return "\n".join(x for x in lines if x)


def describe(rec: merge_data.Rec) -> str:
    """One entry in a few words, for the person."""
    row = rec.row or rec.was or {}

    def of(column):
        return describe(row[column]) if isinstance(row.get(column), merge_data.Rec) else ""

    def day(column):
        return str(row.get(column) or "")[:10]
    t = rec.tbl
    said = {"students": [row.get("name")], "subjects": [row.get("name")], "tags": [row.get("name")],
            "problem_sets": [row.get("name")],
            "contacts": [row.get("name") or row.get("email") or row.get("relationship"), of("student_id")],
            "meetings": [of("student_id"), str(row.get("meeting_at") or ""), row.get("title")],
            "messages": [of("student_id"), day("sent_at"), row.get("subject")],
            "updates": [of("student_id"), day("created_at")],
            "todos": [(row.get("text") or "")[:60], of("student_id")],
            "problems": [of("set_id"), row.get("section"), row.get("number") or (row.get("prompt") or "")[:40]],
            "attempts": [of("student_id"), of("problem_id"), day("attempted_at")],
            "plan_items": [of("student_id"), of("problem_id")],
            "student_subjects": [of("student_id"), of("subject_id")],
            "student_tags": [of("student_id"), of("tag_id")]}.get(t, [t])
    return ", ".join(str(x) for x in said if x) or "(no name)"


# -- deciding -------------------------------------------------------------------------------------------
def keep_used(db, uid: str) -> None:
    db.conn.execute("UPDATE questions SET decided = ? WHERE uid = ?", (merge_data.KEPT, uid))
    db.conn.commit()


def two_students(db, uid: str) -> None:
    db.conn.execute("UPDATE questions SET decided = ? WHERE uid = ?", (merge_data.DIFFERENT, uid))
    db.conn.commit()


def use_other(db, uid: str) -> None:
    """Put the other text in use, as an ordinary (recorded) change. The one that was in use is kept in
    its place in ``questions``. Raises ValueError if it can't be done any more."""
    q = db.conn.execute("SELECT q.part, q.unused, i.tbl, i.row_key FROM questions q JOIN identity i ON i.id = q.record "
                        "WHERE q.uid = ? AND i.deleted_at IS NULL", (uid,)).fetchone()
    if q is None:
        raise ValueError("This entry is no longer there.")
    part, table, key = q["part"], q["tbl"], q["row_key"]
    columns = recording.parts_of(db.conn, table)[part]
    row = db.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (key,)).fetchone()
    refs = {r[3]: r[2] for r in db.conn.execute(f"PRAGMA foreign_key_list({table})")}

    def uid_of(to, i):
        return db.conn.execute("SELECT uid FROM identity WHERE tbl = ? AND row_key = ? ORDER BY deleted_at IS NOT NULL",
                               (to, i)).fetchone()[0]

    def stored(column, value):
        if isinstance(value, dict) and "hex" in value:
            return bytes.fromhex(value["hex"])
        if isinstance(value, list):
            return ",".join(str(stored(column, v)) for v in value)
        if not isinstance(value, dict):
            return value
        found = db.conn.execute(
            "SELECT row_key, deleted_at FROM identity WHERE uid = ?1 OR id = (SELECT record FROM aliases WHERE uid = ?1)",
            (value["row"],)).fetchone()
        if found is None or (column in refs and found[1] is not None):
            raise ValueError("What the other text belongs to is no longer there.")
        return found[0]

    def plain(column, value):
        if column in refs and value is not None:
            return {"row": uid_of(refs[column], value)}
        if (table, column) in merge_data.NAMED_IDS:
            return [{"row": uid_of(merge_data.NAMED_IDS[table, column], int(i))} if i.strip().isdigit() else i
                    for i in str(value or "").split(",") if i.strip()]
        return {"hex": value.hex()} if isinstance(value, bytes) else value
    lost = json.loads(q["unused"])
    new = {c: stored(c, lost[c]) for c in columns if c in lost}
    if table == "students" and part == "name" and "first_name" not in new:
        new["first_name"], new["last_name"] = split_name(new["name"])
    with db.conn:
        if part == "role" and new["role"]:
            db.conn.execute("UPDATE contacts SET role = '' WHERE student_id = ? AND role = ?",
                            (row["student_id"], new["role"]))
        db.conn.execute(f"UPDATE {table} SET {', '.join(f'{recording.quoted(c)} = ?' for c in new)} WHERE id = ?",
                        (*new.values(), key))
        db.conn.execute("UPDATE questions SET decided = ?, unused = ? WHERE uid = ?", (
            merge_data.SWAPPED, json.dumps({c: plain(c, row[c]) for c in columns}, ensure_ascii=False), uid))


def join_students(side: merge_data.Side, question: merge_data.Question) -> None:
    merge.join(side, question.record, question.other, [])
    merge.tidy(side, [])


def same_student(data_dir: Path, uid: str) -> Done:
    """Join the two students of a question. The data must be closed (see the top)."""
    def change(copy: Path) -> None:
        with closing(sqlite3.connect(copy, isolation_level=None)) as conn:
            side = merge_data.Side(conn)
            q = next((q for q in side.questions if q.uid == uid and not q.decided), None)
            if q is None or q.record.row is None or q.other is None or q.other.row is None:
                raise convert.NotConverted("One of the two students is no longer there.")
            join_students(side, q)
            side.save(conn)
    kept, holder = convert.change_data(
        data_dir / DB_FILENAME, data_dir / BACKUPS_DIR, _fresh_label(data_dir, "before-joining"), change,
        lambda original, copy, _: _all_well(original, copy, None, None), _words("The two students could not be joined"))
    return Done(kept, holder, merge.Report())
