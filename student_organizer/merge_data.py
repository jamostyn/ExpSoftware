"""A data folder's database in memory, for combining two (merge.py holds the rules). No window code.

``Side`` reads the rows, who they are and what changed, with the rows themselves (``Rec``) in place of their
ids, and writes back only what is different."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import NamedTuple

from . import recording
from .db import RECORDED

BY_NAME = ("subjects", "tags")         # (unique names, whatever the capitals)
NAMED_IDS = {("updates", "meeting_ids"): "meetings"}        # '4,7,9': ids SQLite doesn't know about
# What can't be there twice, besides ids: table -> (column, all columns that count together).
UNIQUE = {"contacts": ("role", {"student_id", "role"}), **{t: ("name", {"name"}) for t in BY_NAME}}
SAME, DIFFERENT, KEPT, SWAPPED = "same", "different", "kept", "swapped"     # questions.decided
OLD = "old:"


class Stamp(NamedTuple):
    w: str                          # the writer's uid; OLD + identity: from before the records
    n: int
    at: str = ""
    base: str | None = None

    def same_as(self, other) -> bool:
        return self[:2] == other[:2]


NOBODY = Stamp("", 0)               # deleted, but not recorded when or by whom


@dataclass(eq=False)
class Rec:
    """One row, there or deleted. In ``row`` the ids of other rows are the ``Rec``s themselves."""
    tbl: str
    uid: str
    key: object = None
    made: Stamp | None = None
    evidence: tuple | None = None   # of a row older than the records: (id, time made, fingerprint; none: it was gone)
    others: dict = field(default_factory=dict)      # alias -> its evidence
    gone: Stamp | None = None
    row: dict | None = None
    changes: dict = field(default_factory=dict)     # part -> Stamp
    orig: dict | None = None        # the row as it is in the file
    was: dict | None = None         # what a row deleted by an import held (to name it to the person)
    revived: bool = False           # it was deleted on this side, and turned out to be one with a row that is there

    @property
    def uids(self) -> set:
        return {self.uid, *self.others}

    def stamp(self, part: str) -> Stamp:
        return self.changes.get(part) or self.made or Stamp(OLD + self.uid, 0)


@dataclass(eq=False)
class Question:
    uid: str
    record: Rec
    other: Rec | None
    part: str
    unused: str
    used_by: str
    used_at: str
    unused_by: str
    unused_at: str
    made: str
    decided: str = ""


def _hash(*parts) -> str:
    return hashlib.sha256(json.dumps(parts, default=repr).encode()).hexdigest()[:32]


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def blank(value) -> bool:
    return value is None or value == "" or value == ()


def same_value(a, b) -> bool:
    return (blank(a) and blank(b)) or (a == b and isinstance(a, bytes) == isinstance(b, bytes))


def plain(v):
    """A value as it can be kept in a question."""
    if isinstance(v, Rec):
        return {"row": v.uid}
    if isinstance(v, tuple):
        return [plain(x) for x in v]
    return {"hex": v.hex()} if isinstance(v, bytes) else v


def fingerprint(values) -> str:
    """As the database makes it (recording._print_sql)."""
    kinds = {type(None): "null", int: "integer", float: "real", str: "text", bytes: "blob"}
    flat = []
    for v in values:
        flat += [kinds[type(v)], v.encode() if isinstance(v, str) else v]
    return recording.fingerprint(*flat)


class Side:
    """A whole database in memory."""

    def __init__(self, conn):
        conn.row_factory = None
        self.writers = {r[0]: list(r[1:]) for r in conn.execute("SELECT uid, computer, started, last FROM writers")}
        self.refs, self.parts, self.keys = {}, {}, {}
        for t in RECORDED:
            # column -> (table, does the row go with it?)
            self.refs[t] = {r[3]: (r[2], r[6] == "CASCADE") for r in conn.execute(f"PRAGMA foreign_key_list({t})")}
            self.parts[t] = recording.parts_of(conn, t)
            self.keys[t] = recording._columns(conn, t)[0]
        # Tables with what their rows belong to first.
        self.order = []
        while len(self.order) < len(RECORDED):
            self.order += [t for t in RECORDED if t not in self.order
                           and all(to in self.order or to == t for to, _ in self.refs[t].values())
                           and all(to in self.order for (x, _), to in NAMED_IDS.items() if x == t)]
        self.recs: list[Rec] = []
        self.imports = conn.execute("SELECT file_id, computer, exported_at, at, kept, changes FROM imports ORDER BY id"
                                    ).fetchall()
        self.seq = dict(conn.execute("SELECT name, seq FROM sqlite_sequence"))
        self._load(conn)
        self.index()

    def _load(self, conn) -> None:
        writer = {r[0]: r[1] for r in conn.execute("SELECT id, uid FROM writers")}

        def stamp(w, n, at, base=None):
            return None if w is None else Stamp(writer[w], n, at or "", base)
        by_id, by_key = {}, {}
        for (i, uid, tbl, key, w, n, at, dw, dn, dat, okey, oat, oprint) in conn.execute("SELECT * FROM identity"):
            rec = Rec(tbl, uid, key, stamp(w, n, at), (okey, oat, oprint) if w is None else None)
            if dat is not None:
                rec.gone = stamp(dw, dn, dat) or NOBODY
            by_id[i] = rec
            if rec.gone is None or (tbl, key) not in by_key:
                by_key[tbl, key] = rec
            self.recs.append(rec)
        for uid, record, *old in conn.execute("SELECT uid, record, old_key, old_at, old_print FROM aliases"):
            by_id[record].others[uid] = tuple(old) if old[0] is not None else None
        for record, part, w, n, at, base in conn.execute("SELECT record, part, writer, n, at, base FROM field_changes"):
            by_id[record].changes[part] = stamp(w, n, at, base)

        def named(table, key):
            if (table, key) not in by_key:      # a row that belongs to nothing, from an old version
                by_key[table, key] = Rec(table, _hash("nobody", table, key), key, gone=NOBODY)
                self.recs.append(by_key[table, key])
            return by_key[table, key]
        for t in RECORDED:
            cur = conn.execute(f"SELECT * FROM {t}")
            names = [c[0] for c in cur.description]
            for values in cur.fetchall():
                raw = dict(zip(names, values))
                rec = by_key[t, raw["id"] if self.keys[t] == ["id"] else ",".join(str(raw[k]) for k in self.keys[t])]
                rec.orig = raw
                rec.row = dict(raw)
                for column, (table, _) in self.refs[t].items():
                    if raw[column] is not None:
                        rec.row[column] = named(table, raw[column])
                for (table, column), to in NAMED_IDS.items():
                    if table == t:
                        rec.row[column] = tuple(
                            named(to, int(i)) if i.strip().isdigit() and len(i) < 19 else i.strip()
                            for i in str(raw[column] or "").split(",") if i.strip())
                rec.row.pop("id", None)
        self.questions = [Question(q[0], by_id[q[1]], by_id.get(q[2]), *q[3:]) for q in conn.execute(
            "SELECT uid, record, other, part, unused, used_by, used_at, unused_by, unused_at, made, decided FROM questions")]

    def index(self) -> None:
        self.by_uid = {u: r for r in self.recs for u in r.uids}

    def live(self, table: str | None = None):
        return [r for r in self.recs if r.row is not None and table in (None, r.tbl)]

    def knows(self, s: Stamp) -> bool:
        return s.w[len(OLD):] in self.by_uid if s.w.startswith(OLD) else self.writers.get(s.w, (0, 0, 0))[2] >= s.n

    def computer(self, s: Stamp) -> str:
        return "" if s.w not in self.writers else self.writers[s.w][0] or ""

    def parents(self, rec: Rec) -> list[Rec]:
        return [rec.row[c] for c, (_, goes) in self.refs[rec.tbl].items() if goes and isinstance(rec.row[c], Rec)]

    def children(self) -> dict:
        """{row: [the rows that go when it goes]}"""
        out: dict = {}
        for r in self.live():
            for p in self.parents(r):
                out.setdefault(p, []).append(r)
        return out

    def text(self, unused: str) -> dict:
        """The text of a question. A row it names goes by its present identity: it may have been joined since."""
        def now_(v):
            if isinstance(v, list):
                return [now_(x) for x in v]
            if isinstance(v, dict) and "row" in v:
                return {"row": self.by_uid[v["row"]].uid if v["row"] in self.by_uid else v["row"]}
            return v
        return {c: now_(v) for c, v in json.loads(unused).items()}

    def in_use(self, q: Question) -> bool:
        """Is the text that this question says is not in use the one in use?"""
        rec = q.record
        return bool(q.part) and rec.row is not None and self.text(q.unused) == {
            c: plain(rec.row.get(c)) for c in self.parts[rec.tbl].get(q.part, ())}

    def ask_again(self, q: Question, why: str) -> None:
        """Have the text of ``q`` wait in a question of its own (unless it is in use)."""
        text = json.dumps(self.text(q.unused), ensure_ascii=False)
        extra = replace(q, uid=_hash(why, q.uid, text), unused=text, decided="")
        if not self.in_use(q) and extra.uid not in {x.uid for x in self.questions}:
            self.questions.append(extra)

    def ask(self, q: Question) -> None:
        """Add a question. One that is here already keeps its decision, or gets that of the other computer;
        where both decided, the one that changed the data counts."""
        old = next((x for x in self.questions if x.uid == q.uid), None)
        if old is None:
            self.questions.append(q)
            return
        rank = {"": 0, KEPT: 1, DIFFERENT: 1, SWAPPED: 2, SAME: 2}
        ours, theirs = ((rank[x.decided], not self.in_use(x), json.dumps(self.text(x.unused)) if x.part else "")
                        for x in (old, q))
        if ours[0] == theirs[0] == 2 and ours[2] != theirs[2]:
            # Both put the other text in use, in place of different ones: neither of those may be lost.
            for text in (old.unused, q.unused):
                extra = replace(q, uid=_hash("swapped", q.uid, text), record=old.record, unused=text)
                if extra.uid not in {x.uid for x in self.questions}:
                    self.questions.append(extra)
        elif ours[2] != theirs[2] and max(ours, theirs)[0] < 2:
            # Another text waits on each computer: both go on waiting.
            # (Decided on both, each against the other's text: that is open again.)
            for text in (old.unused, q.unused) if ours[0] == theirs[0] == 1 else (
                    [min((ours, old.unused), (theirs, q.unused))[1]] if min(ours, theirs)[0] == 0 else []):
                self.ask_again(replace(q, record=old.record, unused=text), "again")
        if theirs > ours:
            old.decided, old.unused = q.decided, q.unused

    def auto(self, part: str, *inputs: Stamp, values=()) -> Stamp:
        """The stamp of a choice made here: the same wherever the same choice is made."""
        w = _hash("auto", part, sorted(s[:2] for s in inputs), sorted(map(repr, values)))
        at = max(s.at for s in inputs)
        self.writers.setdefault(w, ["", at or now(), 1])
        return Stamp(w, 1, at)

    def put(self, rec: Rec, part: str, values: dict, s: Stamp) -> None:
        rec.row.update(values)
        if s.w.startswith(OLD):             # (no stamp: whatever identity it came with, see merge._knows)
            s = self.auto(part, s) if rec.made else Stamp(OLD + rec.uid, 0)
        if not s.base or s.w.startswith(OLD) or rec.made:
            s = s._replace(base=None)
        rec.changes.pop(part, None)
        if not rec.stamp(part).same_as(s):
            rec.changes[part] = s

    # -- writing ------------------------------------------------------------------------------
    def save(self, conn) -> None:
        """Make the database this was read from say what is in memory."""
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        top = {t: max([self.seq.get(t) or 0, *(r.key for r in self.recs if r.tbl == t and isinstance(r.key, int))])
               for t in RECORDED if self.keys[t] == ["id"]}
        named = {x for r in self.live() for v in r.row.values() for x in (v if isinstance(v, tuple) else (v,))
                 if isinstance(x, Rec)}
        for r in self.recs:
            if r.tbl in top and r.key is None and (r.row is not None or r in named):
                top[r.tbl] += 1
                r.key = top[r.tbl]

        def raw(r: Rec) -> dict:
            out = {}
            for c, v in r.row.items():
                if isinstance(v, tuple):
                    v = ",".join(str(x.key) if isinstance(x, Rec) else x for x in v)
                    was = str((r.orig or {}).get(c) or "")      # '4, 7' stays as it is
                    v = r.orig[c] if r.orig and was.replace(" ", "") == v else v
                out[c] = v.key if isinstance(v, Rec) else v
            return out
        for t in RECORDED:
            stay = {self._key(r) for r in self.live(t) if r.orig}
            for rowid, key in conn.execute(
                    f"SELECT r.rowid, {recording._key('r', self.keys[t])} FROM {t} r").fetchall():
                if key not in stay:
                    conn.execute(f"DELETE FROM {t} WHERE rowid = ?", (rowid,))
        late = []
        for t in self.order:
            for r in sorted(self.live(t), key=lambda r: r.key if isinstance(r.key, int) else 0):
                values = raw(r)
                new = r.orig is None
                changed = values if new else {c: v for c, v in values.items()
                                              if v != r.orig[c] or type(v) is not type(r.orig[c])}
                column, together = UNIQUE.get(t, ("", set()))
                if together & changed.keys():       # first everybody gives up the old one, at the end each gets its own
                    late.append((t, r, column, values[column]))
                    changed = {**changed, column: "" if column == "role" else f"{values[column]} {r.uid}"}
                if new:
                    if t in top:
                        changed = {"id": r.key, **changed}
                    names = ", ".join(map(recording.quoted, changed))
                    conn.execute(f"INSERT INTO {t} ({names}) VALUES ({', '.join('?' * len(changed))})",
                                 list(changed.values()))
                elif changed:
                    conn.execute(f"UPDATE {t} SET {', '.join(f'{recording.quoted(c)} = ?' for c in changed)} WHERE id = ?",
                                 [*changed.values(), r.key])
        for t, r, column, value in late:
            conn.execute(f"UPDATE {t} SET {column} = ? WHERE id = ?", (value, r.key))
        for t, highest in top.items():
            if highest > (conn.execute("SELECT MAX(seq) FROM sqlite_sequence WHERE name = ?", (t,)).fetchone()[0] or 0):
                conn.execute("DELETE FROM sqlite_sequence WHERE name = ?", (t,))
                conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?)", (t, highest))
        self._save_records(conn)
        conn.execute("COMMIT")

    def _key(self, r: Rec):
        return r.key if self.keys[r.tbl] == ["id"] else ",".join(str(r.row[k].key) for k in self.keys[r.tbl])

    def _save_records(self, conn) -> None:
        for t in ("questions", "aliases", "field_changes", "identity", "writers", "imports"):
            conn.execute(f"DELETE FROM {t}")
        writer = {}
        for i, (uid, (computer, started, last)) in enumerate(self.writers.items(), start=1):
            writer[uid] = i
            conn.execute("INSERT INTO writers VALUES (?, ?, ?, ?, ?)", (i, uid, computer, started, last))

        def three(s):
            return (None, None, None) if s is None else (None, None, "") if not s.w else (writer[s.w], s.n, s.at)
        ids = {}
        for i, r in enumerate(self.recs, start=1):
            ids[r] = i
            conn.execute(f"INSERT INTO identity VALUES ({', '.join('?' * 13)})", (
                i, r.uid, r.tbl, self._key(r) if r.row is not None else r.key, *three(r.made), *three(r.gone),
                *(r.evidence or (None, None, None))))
            for uid, old in r.others.items():
                conn.execute("INSERT INTO aliases VALUES (?, ?, ?, ?, ?)", (uid, i, *(old or (None, None, None))))
            for part, s in r.changes.items() if r.row is not None else ():
                conn.execute("INSERT INTO field_changes (record, part, writer, n, at, base) VALUES (?, ?, ?, ?, ?, ?)",
                             (i, part, *three(s), s.base))
        for q in self.questions:
            conn.execute(
                "INSERT INTO questions (uid, record, other, part, unused, used_by, used_at, unused_by, unused_at, made, "
                "decided) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (q.uid, ids[q.record], ids.get(q.other), q.part, q.unused, q.used_by, q.used_at, q.unused_by,
                 q.unused_at, q.made, q.decided))
        conn.executemany("INSERT INTO imports (file_id, computer, exported_at, at, kept, changes) VALUES (?, ?, ?, ?, ?, ?)",
                         self.imports)


