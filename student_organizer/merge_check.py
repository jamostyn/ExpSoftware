"""Checks a finished import before it takes the place of the data. No window code.

Does not use merge.py: it reads the three databases again (ours before, theirs, the result) and asks
of every row and every value of both whether it is in the result, or why not. ``problems`` returns what it
finds, in words without any of the person's data; [] means nothing is missing.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import recording
from .db import RECORDED

FILES = {"source_file", "pdf_file"}
QUIET = {"position", "done_attempt_id"}         # (the newer wins without a word, on purpose)
# Entries there twice: what they may differ in (one of it), and the texts of which one must be there. Written out here as well,
# on purpose: if merge.py's list loses a line, the check notices.
NEARLY = {"meetings": (("meeting_at utc_offset", "duration_min", "title", "subject"), ("notes", "ai_summary")),
          "messages": (("sent_at utc_offset", "channel", "recipient", "cc", "subject"), ("body",)),
          "updates": (("created_at utc_offset", "recipients", "cc"), ("body",)), "todos": (("due", "done_at"), ("text",)),
          "student_notes": (("written_at utc_offset", "placed_at"), ("text",)),
          "attempts": (("attempted_at utc_offset", "context", "num_questions", "num_missed", "time_spent_min"),
                       ("notes", "student_answer")),
          "contacts": (("relationship", "email", "phone", "role"), ("name",)),
          "problem_sets": (("name", "subject"), ("notes", "source_file")),
          "problems": (("section", "number", "topic", "difficulty"), ("prompt", "answer"))}


class _Read:
    """A database as plain dicts, rows known by identity."""

    def __init__(self, path: Path, paths=None):
        with closing(sqlite3.connect(path)) as conn:
            self.writers = dict(conn.execute("SELECT uid, last FROM writers"))
            self.chosen = {u for u, in conn.execute("SELECT uid FROM writers WHERE computer = '' AND last = 1")}
            stamp_of = {r[0]: r[1] for r in conn.execute("SELECT id, uid FROM writers")}
            self.main, self.gone, self.made, self.where, self.key, by_id = {}, {}, {}, {}, {}, {}
            for i, uid, t, key, w, n, dw, dn, dat in conn.execute(
                    "SELECT id, uid, tbl, row_key, writer, n, deleted_writer, deleted_n, deleted_at FROM identity"):
                by_id[i] = self.main[uid] = uid
                self.made[uid] = (stamp_of[w], n) if w else ("old", uid)
                self.key[uid] = (t, key)
                if dat is None:
                    self.where[t, key] = uid
                else:
                    self.gone[uid] = (stamp_of[dw], dn) if dw else None
                    self.where.setdefault((t, key), uid)
            self.uids = {u: {u} for u in by_id.values()}
            for uid, record in conn.execute("SELECT uid, record FROM aliases"):
                self.main[uid] = by_id[record]
                self.uids[by_id[record]].add(uid)
            self.changes, self.base = {}, {}
            for record, part, w, n, base in conn.execute("SELECT record, part, writer, n, base FROM field_changes"):
                self.changes[by_id[record], part] = (stamp_of[w], n)
                self.base[by_id[record], part] = base
            self.kept: dict = {}
            self.questions, self.waiting, self.asked = {}, {}, {}
            for uid, record, other, part, unused, decided in conn.execute(
                    "SELECT uid, record, other, part, unused, decided FROM questions"):
                self.questions[uid] = decided
                if not decided:
                    for end in {record, other} & by_id.keys():      # (either may be named first)
                        self.waiting.setdefault(by_id[end], set()).add(uid)
                self.asked[uid] = (by_id[record], by_id.get(other), part, unused)
                if part:
                    self.kept.setdefault((by_id[record], part), []).append(json.loads(unused))
            self.rows, self.parts, self.under, self.named = {}, {}, {}, {}     # (named: files, as written there)
            for t in RECORDED:
                self.parts[t] = recording.parts_of(conn, t)
                keys = recording._columns(conn, t)[0]
                refs = {r[3]: (r[2], r[6]) for r in conn.execute(f"PRAGMA foreign_key_list({t})")}
                cur = conn.execute(f"SELECT * FROM {t}")
                names = [c[0] for c in cur.description]
                for values in cur.fetchall():
                    row = dict(zip(names, values))
                    uid = self.where[t, row["id"] if keys == ["id"] else ",".join(str(row[k]) for k in keys)]
                    for c, (to, action) in refs.items():
                        if row[c] is not None:
                            row[c] = ("row", self.where.get((to, row[c]), f"nobody {to} {row[c]}"))
                            if action == "CASCADE":
                                self.under.setdefault(row[c][1], []).append(uid)
                    if t == "updates":
                        ids = [i.strip() for i in str(row["meeting_ids"] or "").split(",") if i.strip()]
                        row["meeting_ids"] = tuple(
                            ("row", self.where.get(("meetings", int(i)), f"nobody {i}")) if i.isdigit() else i for i in ids)
                    for c in FILES:
                        self.named[uid, c] = row.get(c)
                        if row.get(c) and paths:
                            row[c] = paths(row[c])
                    row.pop("id", None)
                    self.rows[uid] = (t, row)
            self.seq = dict(conn.execute("SELECT name, seq FROM sqlite_sequence"))

    def knows(self, s, x: "_Read", uid: str) -> bool:
        """Has this side seen change ``s`` of row ``uid`` of ``x``? (A text from before the records may have come
        with any of the row's identities: each must be known here.)"""
        return x.uids[uid] <= self.main.keys() if s[0] == "old" else self.writers.get(s[0], 0) >= s[1]

    def undone(self, q: str) -> bool:
        """Was the text that this decision put out of use in use again? (The entry was deleted, and came back.)"""
        uid, _, part, unused = self.asked[q]
        return uid in self.rows and bool(part) and all(
            _stored(v, self) == _plain(self.rows[uid][1].get(c), self) for c, v in json.loads(unused).items())

    def text(self, q: str, r: "_Read") -> dict:
        """The text of this question, with rows named as ``r`` names them."""
        return {c: _stored(v, r) for c, v in json.loads(self.asked[q][3]).items()}

    def uses(self, uid: str, part: str, text: dict) -> bool:
        """Is this the text in use?"""
        return uid in self.rows and all(_plain(self.rows[uid][1].get(c), self) == v for c, v in text.items())

    def stamp(self, uid: str, part: str):
        return self.changes.get((uid, part)) or self.made[uid]

    def partners(self, uids: set) -> set:
        return {self.main[u] for u in uids if u in self.main}


def _blank(v) -> bool:
    return v in (None, "", ())


def _same(a: dict, b: dict) -> bool:
    return all(a[c] == b[c] or (_blank(a[c]) and _blank(b[c])) for c in b)


def _plain(v, result: _Read):
    """A value with rows named the way the result names them; all that were gone before the records are alike."""
    if isinstance(v, tuple) and len(v) == 2 and v[0] == "row":
        uid = result.main.get(v[1])
        return ("row", uid if uid and (uid in result.rows or result.gone.get(uid)) else "nobody")
    return tuple(dict.fromkeys(_plain(x, result) for x in v)) if isinstance(v, tuple) else v


def _stored(v, result: _Read):
    """A value out of a question."""
    if isinstance(v, dict):
        return _plain(("row", v["row"]), result) if "row" in v else bytes.fromhex(v["hex"])
    return tuple(_stored(x, result) for x in v) if isinstance(v, list) else v


def problems(ours: Path, theirs: Path | None, result: Path, paths=None) -> list[str]:
    """``paths``: where a file of theirs is here. ``theirs`` None: only a join within our own data."""
    r = _Read(result)
    sides = [_Read(ours)] + ([_Read(theirs, paths)] if theirs else [])
    found: list[str] = []

    def say(text):
        if text not in found:
            found.append(text)
    here: dict = {}                     # row of the result -> every row of both sides that became it
    for x in sides:
        for uid in x.rows:
            here.setdefault(r.main.get(uid), []).append((x, uid))
    for k, x in enumerate(sides):
        y = sides[1 - k] if len(sides) == 2 else None
        for uid in x.main:
            if uid not in r.main:
                say(f"an entry of {x.key[x.main[uid]][0]} is not known any more")
        for w, last in x.writers.items():
            if r.writers.get(w, -1) < last:
                say("a change record is missing")
        for q, decided in x.questions.items():
            if q not in r.questions or (decided and not r.questions[q] and x.asked[q][0] in x.rows and not x.undone(q) and not (
                    decided == "swapped" and r.uses(r.main.get(x.asked[q][0]), x.asked[q][2], x.text(q, r)))):     # (overtaken by this)
                say("a difference left to look at is missing")
        if found:
            return found
        for uid, (t, row) in x.rows.items():
            now = r.main[uid]
            if now not in r.rows:
                if y is None or not _rightly_gone(x, y, uid):
                    say(f"{t}: an entry is missing")
                continue
            if k == 0 and "," not in str(x.key[uid][1]) and r.key[now] != x.key[uid] and not any(
                    r.main[u] == now and u != uid and v[0] == t for u, v in x.rows.items()):
                say(f"{t}: an entry has another number")
            for part, columns in x.parts[t].items():
                was = {c: _plain(row[c], r) for c in columns}
                is_ = {c: _plain(r.rows[now][1][c], r) for c in columns}
                if _same(was, is_) or _blank(was[columns[0]]) or part in QUIET:
                    continue
                kept = [{c: _stored(q[c], r) for c in columns} for q in r.kept.get((now, part), ())]
                if any(all(q[c] == was[c] or _blank(was[c]) for c in columns) for q in kept):
                    continue
                mine, print_ = x.stamp(uid, part), _print(row[c] for c in columns if c != "utc_offset")
                twins = [p for side, p in here[now] if side is y]
                if part in FILES and any(_one_file(x, uid, y, p, part, paths, k) and is_[part] in (row[part], y.rows[p][1][part])
                                         for p in twins) and not (paths and paths.here(row[part]) and not paths.here(is_[part])):
                    continue                # (one file, named differently here: the result must name it, and it must be there)
                def over_another(p):        # (y typed over something else than this text, which nobody recorded)
                    return mine[0] == "old" and print_ and part not in FILES and y.base.get((p, part)) not in (None, print_)
                if y and y.knows(mine, x, uid) and any(
                        not over_another(p) and
                        not x.knows(y.stamp(p, part), y, p) and y.stamp(p, part)[0] != "old" and any(
                            _same({c: _plain(y.rows[p][1].get(c), r) for c in columns}, v) for v in (is_, *kept))
                        for p in twins):
                    continue                # they had seen this value, and changed it to what is there now (or asked about)
                if print_ and any(side.base.get((p, part)) == print_ for side, p in here[now] if side is not x):
                    continue                # (exactly this was typed over there; in a second entry here it would not count)
                say(f"{t}.{part}: a value is missing")
    if y:
        found += _last_copies(*sides, r)
    origin: dict = {}
    for x in sides:
        for uid, (t, row) in x.rows.items():
            origin.setdefault(r.main[uid], []).append(row)
    for uid, (t, row) in r.rows.items():
        if uid not in origin:
            say(f"{t}: an entry came from nowhere")
            continue
        for part, columns in r.parts[t].items():
            now = [_plain(row[c], r) for c in columns]          # (a column only we have: its default)
            if not any(all(a == b or (_blank(a) and _blank(b)) for a, b in zip(
                    now, (_plain(o.get(c, row[c]), r) for c in columns))) for o in origin[uid]) and not all(map(_blank, now)):
                say(f"{t}.{part}: a value came from nowhere")
        for v in row.values():
            if isinstance(v, tuple) and len(v) == 2 and v[0] == "row" and v[1] not in r.rows and not any(
                    _plain(v, r) == _plain(x, r) for o in origin[uid] for x in o.values()):
                say(f"{t}: an entry belongs to nothing")
    found += _questions(sides, r) + _records(sides, r)
    for t, seq in sides[0].seq.items():
        if r.seq.get(t, 0) < seq:
            say(f"{t}: a number could be given out again")
    for t, key in r.key.values():
        if isinstance(key, int) and r.seq.get(t, 0) < key:
            say(f"{t}: a number could be given out again")
    return found


def _one_file(x: _Read, uid: str, y: _Read, p: str, part: str, paths, k: int) -> bool:
    """Do two entries name the same file, although its name differs?"""
    a, b = x.stamp(uid, part), y.stamp(p, part)
    if a == b:
        return True
    ours, theirs = ((x, uid), (y, p)) if k == 0 else ((y, p), (x, uid))
    named = theirs[0].named[theirs[1], part]        # (of the same name, and both there: two files, unless they hold the same)
    return a[0] == b[0] == "old" and ours[0].named[ours[1], part] == named and not (
        paths and paths.has(named) and paths.here(ours[0].rows[ours[1]][1][part]))


def _last_copies(x: _Read, y: _Read, r: _Read) -> list[str]:
    """Where each side had deleted another copy of what was there twice: is one left?"""
    def held(side, rows):
        out = {}
        for uid in rows:
            t, row = side.rows[uid]
            if t != "students":         # (those have their question, below)
                out.setdefault((t, *(_plain(row[c], r) or "" for c in sorted(row) if c not in QUIET)), []).append(uid)
        return out
    gone = [[uid for uid in side.rows if r.main[uid] not in r.rows] for side in (x, y)]
    if all(gone):
        both = held(x, gone[0]).keys() & held(y, gone[1]).keys()
        if both - held(r, r.rows).keys():
            return [f"{next(iter(both))[0]}: the last copy of an entry is missing"]
        alike: dict = {}                # (differing in a detail: chains of them, over the rows of both sides)
        for k, side in enumerate((x, y)):
            for uid, (t, row) in side.rows.items():
                details, texts = NEARLY.get(t, ((), ()))
                if any(not _blank(row.get(c)) for c in texts):
                    inside = {c for d in details for c in d.split()}
                    same = (t, *(_plain(row[c], r) or "" for c in sorted(row) if c not in QUIET | inside | {"created_at"}))
                    alike.setdefault(same, []).append(
                        (k, r.main[uid] in r.rows, [tuple(_plain(row.get(c), r) or "" for c in d.split()) for d in details]))
        for (t, *_), rows in alike.items():
            while rows:
                chain = [rows.pop()]
                for _, _, has in chain:     # (grows while it is gone through)
                    near = [z for z in rows if sum(a != b for a, b in zip(has, z[2])) < 2]
                    rows = [z for z in rows if not any(z is n for n in near)]
                    chain += near
                if not any(left for _, left, _ in chain) and {k for k, *_ in chain} == {0, 1}:
                    return [f"{t}: the last of two entries that are nearly the same is missing"]
    open_ = [{r.main[one], r.main[other]} for side in (x, y) for q, (one, other, part, _) in side.asked.items()
             if not part and not side.questions[q]]
    there = [{r.main[u] for u in side.rows} for side in (x, y)]
    for first in there[0] - r.rows.keys():      # (a chain of students that may be the same: is one of them left?)
        chain, more = set(), {first}
        while more > chain:
            chain = more
            more = chain.union(*(pair for pair in open_ if pair & chain and pair <= there[0] | there[1]))
        if not chain & r.rows.keys() and chain & there[1]:
            return ["students: the last of two that may be the same is missing"]
    return []


def _questions(sides: list, r: _Read) -> list[str]:
    """Is every difference about the same entry and text as before, and decided only if somebody decided it?"""
    def said(asked):                    # (a row named in a text may have got another of its identities)
        record, other, part, unused = asked
        if not part:                    # (the same student? Either may be named first)
            return {r.main[record], r.main[other]}
        return r.main[record], part, {c: _stored(v, r) for c, v in json.loads(unused).items()}
    for uid, decided in r.questions.items():
        before = [x for x in sides if uid in x.questions]
        record, other, part, unused = r.asked[uid]
        joined = decided == "same" and record == other          # (the two were joined now)
        again = [(x.asked[q][2:], x.questions[q]) for x in sides for q in x.questions]
        if decided and not joined and decided not in {x.questions[uid] for x in before} and (
                before or ((part, unused), decided) not in again):     # (both chose, each another text: kept twice)
            return ["a difference is marked as decided, but nobody did"]
        if part and record not in r.rows:
            continue                    # (the entry is gone, so it is about nothing)
        # (Not of an entry deleted there, nor a decision that no longer holds.)
        there = [said(x.asked[uid]) for x in before if x.asked[uid][0] in x.rows and not x.undone(uid)
                 and not (part and r.uses(record, part, x.text(uid, r)))]        # (nor one that is in use now)
        if there and said(r.asked[uid]) not in there:
            return ["a difference left to look at is about something else"]
    for k, x in enumerate(sides):       # Can every text that waits still be had?
        y = sides[1 - k] if len(sides) == 2 else None
        for uid, (record, _, part, _) in x.asked.items():
            row = r.main[record]
            if not part or x.questions[uid] or record not in x.rows or row not in r.rows:
                continue
            text = x.text(uid, r)
            if y and y.questions.get(uid) and (y.questions[uid] == "swapped" or y.text(uid, r) == text):
                continue                # (decided there)
            if not r.uses(row, part, text) and not any(
                    r.main[a[0]] == row and a[2] == part and r.text(q, r) == text for q, a in r.asked.items()):
                return [f"{r.rows[row][0]}.{part}: a text that waits for a decision is missing"]
    return []


def _records(sides: list, r: _Read) -> list[str]:
    """Does every entry, text and deletion still say who made it? Else a later import could take it for seen."""
    merged: dict = {}                   # row of the result -> all that became it, deleted ones too
    for x in sides:
        for uid in x.uids:
            merged.setdefault(r.main[uid], []).append((x, uid))

    def by(s):
        return "old" if s[0] == "old" else s
    for uid, became in merged.items():
        if by(r.made[uid]) not in {by(x.made[u]) for x, u in became}:
            return ["an entry no longer says who made it"]
        if uid in r.gone and r.gone[uid] not in [x.gone[u] for x, u in became if u in x.gone]:
            return ["a deletion no longer says who made it"]
    for uid, (t, row) in r.rows.items():
        for part, columns in r.parts[t].items():
            s = r.stamp(uid, part)
            if by(s) != "old" and s[0] in r.chosen:
                continue                # (a choice made by an import: its mark is nobody's)
            held = [(x, u) for x, u in merged.get(uid, ()) if u in x.rows and part in x.parts[t] and (part in FILES or _same(
                {c: _plain(x.rows[u][1][c], r) for c in columns if c in x.rows[u][1]},
                {c: _plain(row[c], r) for c in columns if c in x.rows[u][1]}))]
            if held and by(s) not in {by(x.stamp(u, part)) for x, u in held}:
                return [f"{t}.{part}: a change record is missing or not right"]
            base = r.base.get((uid, part))
            if base and base not in [x.base.get((u, part)) for x, u in held]:
                return [f"{t}.{part}: a change record is not right"]
    return []


def _print(values) -> str:
    kinds = {type(None): "null", int: "integer", float: "real", str: "text", bytes: "blob"}
    flat = []
    for v in values:
        if isinstance(v, tuple):
            return ""
        flat += [kinds[type(v)], v.encode() if isinstance(v, str) else v]
    return recording.fingerprint(*flat)


def _rightly_gone(x: _Read, y: _Read, uid: str) -> bool:
    """Deleted by y, who had seen everything x has in this row and under it?"""
    there = y.partners(x.uids[uid])         # (several, if only x knows that they are one)
    if any(p in y.rows for p in there) or not any(y.gone.get(p) and not x.knows(y.gone[p], y, p) for p in there):
        return False
    todo, seen = [uid], set()
    while todo:
        u = todo.pop()
        if u in seen:
            continue
        seen.add(u)
        if not x.uids[u] <= y.main.keys():
            return False                    # (y may never have seen the text that came with that identity)
        if not x.waiting.get(u, set()) <= y.questions.keys():
            return False                    # (nor the text that waits there for a decision)
        if any(not y.knows(s, x, u) for (r, part), s in x.changes.items() if r == u and part not in QUIET):
            return False
        todo += x.under.get(u, [])
    return True
