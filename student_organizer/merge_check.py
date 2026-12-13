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


class _Read:
    """A database as plain dicts, rows known by identity."""

    def __init__(self, path: Path, paths=None):
        with closing(sqlite3.connect(path)) as conn:
            self.writers = dict(conn.execute("SELECT uid, last FROM writers"))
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
            self.questions = {}
            for uid, record, part, unused, decided in conn.execute(
                    "SELECT uid, record, part, unused, decided FROM questions"):
                self.questions[uid] = decided
                if part:
                    self.kept.setdefault((by_id[record], part), []).append(json.loads(unused))
            self.rows, self.parts, self.under, self.links = {}, {}, {}, 0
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
                        if row.get(c) and paths:
                            row[c] = paths(row[c])
                    row.pop("id", None)
                    self.rows[uid] = (t, row)
            self.seq = dict(conn.execute("SELECT name, seq FROM sqlite_sequence"))

    def knows(self, s) -> bool:
        return s[1] in self.main if s[0] == "old" else self.writers.get(s[0], 0) >= s[1]

    def stamp(self, uid: str, part: str):
        return self.changes.get((uid, part)) or self.made[uid]

    def partner(self, uids: set):
        return next((self.main[u] for u in uids if u in self.main), None)


def _blank(v) -> bool:
    return v in (None, "", ())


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
    for k, x in enumerate(sides):
        y = sides[1 - k] if len(sides) == 2 else None
        for uid in x.main:
            if uid not in r.main:
                say(f"an entry of {x.key[x.main[uid]][0]} is not known any more")
        for w, last in x.writers.items():
            if r.writers.get(w, -1) < last:
                say("a change record is missing")
        for q, decided in x.questions.items():
            if q not in r.questions or (decided and not r.questions[q]):
                say("a difference left to look at is missing")
        if found:
            return found
        twin = {r.main[u]: u for u in y.rows} if y else {}      # (also what this import found to be the same)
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
                if all(was[c] == is_[c] or (_blank(was[c]) and _blank(is_[c])) for c in columns) \
                        or _blank(was[columns[0]]) or part in QUIET:
                    continue
                if any(all(_stored(q[c], r) == was[c] or _blank(was[c]) for c in columns) for q in r.kept.get((now, part), ())):
                    continue
                p = twin.get(now)
                if p is not None:
                    mine, other = x.stamp(uid, part), y.stamp(p, part)
                    if mine == other and part in FILES:
                        continue            # (one file, named differently here; importing.py checks it is there)
                    if mine != other and y.knows(mine) and not x.knows(other):
                        continue            # they had seen this value, and changed it
                    if y.base.get((p, part)) and y.base[p, part] == _print(row[c] for c in columns if c != "utc_offset"):
                        continue            # (the same, for a row from before the records)
                say(f"{t}.{part}: a value is missing")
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
    for t, seq in sides[0].seq.items():
        if r.seq.get(t, 0) < seq:
            say(f"{t}: a number could be given out again")
    for t, key in r.key.values():
        if isinstance(key, int) and r.seq.get(t, 0) < key:
            say(f"{t}: a number could be given out again")
    return found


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
    p = y.partner(x.uids[uid])
    if p is None or p in y.rows or not y.gone.get(p) or x.knows(y.gone[p]):
        return False
    todo, seen = [uid], set()
    while todo:
        u = todo.pop()
        if u in seen:
            continue
        seen.add(u)
        there = y.partner(x.uids[u])
        if there is None or not (x.made[u][0] == "old" or y.knows(x.made[u])):
            return False                    # (an older row: y has it under one of its identities, that is enough)
        if any(not y.knows(s) for (r, part), s in x.changes.items() if r == u and part not in QUIET):
            return False
        todo += x.under.get(u, [])
    return True
