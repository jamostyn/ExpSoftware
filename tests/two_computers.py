"""Two (or three) made-up computers whose data goes back and forth, with random edits. Knows nothing of merge.py's rules:
every text typed holds a mark of its own ('«17»'), and a mark may only disappear if somebody typed over it
or deleted it where it was seen. All data is made up."""

import random
import re
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from types import SimpleNamespace

from student_organizer import importing, merge, merge_check, merge_data, recording
from student_organizer.db import RECORDED
from tests import test_upgrades as tables

TEXTS = {"students": ["preferred_name", "school"], "contacts": ["name", "email", "phone", "relationship"],
         "meetings": ["title", "notes", "ai_summary", "subject"], "messages": ["subject", "body", "cc"],
         "problem_sets": ["name", "notes"], "problems": ["number", "prompt", "answer"], "attempts": ["notes"],
         "todos": ["text", "due"], "updates": ["body"], "subjects": ["name"], "tags": ["name"]}
NAMES = ["Ana Lee", "Ana  lee", "Ben Ng", "Cy Ode", "Dee Poe"]
MARK = re.compile("«[0-9]+»")


class World:
    def __init__(self, folder: Path, seed: int, start: str):
        self.rng, self.folder, self.n = random.Random(seed), folder, 0
        self.lost_on_purpose: set = set()
        self.removed: Counter = Counter()
        self.opening: dict = {}                         # computer -> the writer, while the app stays open
        self.busy = self.rng.sample(list(TEXTS), 2)     # most of it happens here, or the two computers rarely meet
        folder.mkdir(parents=True, exist_ok=True)
        self.a, self.b, self.c = folder / "a.db", folder / "b.db", folder / "c.db"
        self.log: list = []
        self.seen: Counter = Counter()      # what the imports did, to know that the history had it all
        with closing(sqlite3.connect(self.a)) as conn:
            conn.executescript(tables.V14_TABLES)
            conn.execute("PRAGMA user_version = 14")
            if start != "separate":
                for _ in range(20):
                    self.step(conn)
            conn.commit()
        if start == "copy":
            self.records(self.a)
        shutil.copy(self.a, self.b)
        shutil.copy(self.a, self.c)
        if start in ("drifted", "separate"):
            for path in (self.a, self.b, self.c):
                with closing(sqlite3.connect(path)) as conn:
                    for _ in range(12):
                        self.step(conn)
                    conn.commit()
        for path in (self.a, self.b, self.c):
            self.records(path)

    def records(self, path) -> None:
        """As opening an older folder does."""
        with closing(self.connect(path)) as conn:
            recording.identify(conn, RECORDED, [])
            conn.commit()

    @staticmethod
    def connect(path):
        conn = sqlite3.connect(path)
        conn.executescript("PRAGMA synchronous = OFF; PRAGMA temp_store = MEMORY")
        conn.create_function("fingerprint", -1, recording.fingerprint)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def typed(self, table=None, column=None) -> str:
        self.n += 1
        return self.rng.choice(["{}", "a {}", "{} " * 4]).format(*[f"«{self.n}»"] * 4)

    def edits(self, path, count: int, what=None) -> None:
        with closing(self.connect(path)) as conn:
            recording.start(conn, RECORDED, path.stem)
            if path in self.opening and self.rng.random() < .5:         # still the same opening of the app
                conn.execute("UPDATE this_opening SET uid = ?", (self.opening[path],))
            self.opening[path], = conn.execute("SELECT uid FROM this_opening").fetchone()
            for _ in range(count):
                self.step(conn, what)
            conn.commit()

    def step(self, conn, exactly=None):
        """One thing a person does."""
        before, under, aside = rows_with_marks(conn), students_of(conn), set_aside(conn)
        conn.execute("PRAGMA foreign_keys = ON")
        what = exactly or self.rng.choice(["add"] * 5 + ["type"] * 6 + ["delete", "delete", "move", "link", "role", "number", "tick"])
        try:
            done = exactly(conn) if exactly else getattr(self, f"_{what}")(conn)
            self.log.append((what, done))
        except sqlite3.IntegrityError:
            pass
        after = rows_with_marks(conn)
        self.lost_on_purpose |= aside - set_aside(conn) - after.keys()      # (its entry was deleted here, with the question)
        for mark, count in before.items():
            if after[mark] < count:
                # (There twice, it may go once one was typed over: they may turn out to be one entry. Two computers that each
                # deleted another copy didn't mean to lose both, unless the copies belonged to different students.)
                self.removed[mark] += under.get(mark) != students_of(conn).get(mark)
                if not after[mark] or self.removed[mark] > 1 or what == "type":
                    self.lost_on_purpose.add(mark)

    def table(self, choice) -> str:
        busy = [t for t in choice if t in self.busy]
        return self.rng.choice(busy if busy and self.rng.random() < .6 else choice)

    def pick(self, conn, table):
        """One of its rows, the first ones most often: so that both computers change the same."""
        ids = [r[0] for r in conn.execute(f"SELECT id FROM {table} ORDER BY id")]
        return ids[int(len(ids) * self.rng.random() ** 2)] if ids else None

    def _add(self, conn):
        t = self.table(["students", "contacts", "meetings", "messages", "problem_sets", "problems", "attempts",
                             "todos", "updates", "subjects", "tags", "plan_items"])
        at = f"2026-12-{self.rng.randint(1, 28):02} 10:00"
        values = {c: self.typed() for c in TEXTS.get(t, []) if self.rng.random() < .7}
        if t in ("subjects", "tags", "problem_sets") and "name" not in values:
            values["name"] = self.rng.choice(["Math", "math", "Art"])
        for column, to in (("student_id", "students"), ("set_id", "problem_sets"), ("problem_id", "problems")):
            if any(r[1] == column for r in conn.execute(f"PRAGMA table_info({t})")):
                values[column] = self.pick(conn, to)
                if values[column] is None and t != "todos":
                    return None
        if t == "students":
            values["name"] = self.rng.choice(NAMES)
        if t == "updates":
            values["meeting_ids"] = ",".join(str(r[0]) for r in conn.execute(
                "SELECT id FROM meetings WHERE student_id = ? ORDER BY id", (values["student_id"],)))
        for c in {"students": ["created_at"], "meetings": ["meeting_at", "created_at"], "messages": ["sent_at", "created_at"],
                  "problem_sets": ["created_at"], "attempts": ["attempted_at"], "todos": ["created_at"],
                  "updates": ["created_at"], "plan_items": ["created_at"]}.get(t, []):
            values[c] = at
        conn.execute(f"INSERT INTO {t} ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})", list(values.values()))
        return t

    def _type(self, conn):
        t = self.table(list(TEXTS))
        c, i = TEXTS[t][int(len(TEXTS[t]) * self.rng.random() ** 2)], self.pick(conn, t)
        text = self.typed() if self.rng.random() < .85 or c == "name" else ""
        conn.execute(f"UPDATE {t} SET {c} = ? WHERE id = ?", (text, i))
        return t, c, i, text

    def _delete(self, conn):
        t = self.table(["students", "meetings", "contacts", "todos", "problem_sets", "problems", "subjects", "attempts",
                             "messages", "plan_items"])
        i = self.pick(conn, t)
        conn.execute(f"DELETE FROM {t} WHERE id = ?", (i,))
        return t, i

    def _move(self, conn):
        conn.execute("UPDATE todos SET student_id = ? WHERE id = ?", (self.pick(conn, "students"), self.pick(conn, "todos")))

    def _link(self, conn):
        t, c, to = self.rng.choice([("student_subjects", "subject_id", "subjects"), ("student_tags", "tag_id", "tags")])
        pair = self.pick(conn, "students"), self.pick(conn, to)
        if self.rng.random() < .3:
            conn.execute(f"DELETE FROM {t} WHERE student_id = ? AND {c} = ?", pair)
        else:
            conn.execute(f"INSERT INTO {t} (student_id, {c}) VALUES (?, ?)", pair)

    def _role(self, conn):
        i, role = self.pick(conn, "contacts"), self.rng.choice(["primary_parent", "counselor"])
        conn.execute("UPDATE contacts SET role = '' WHERE role = ? AND student_id = (SELECT student_id FROM contacts WHERE id = ?)",
                     (role, i))
        conn.execute("UPDATE contacts SET role = ? WHERE id = ?", (role, i))

    def _number(self, conn):
        conn.execute("UPDATE attempts SET num_missed = ?, score = ? WHERE id = ?",
                     (self.rng.randint(0, 9), self.rng.random(), self.pick(conn, "attempts")))

    def _tick(self, conn):
        conn.execute("UPDATE plan_items SET done_attempt_id = ?, position = ? WHERE id = ?",
                     (self.pick(conn, "attempts"), self.rng.randint(0, 5), self.pick(conn, "plan_items")))

    # -- deciding and undoing ----------------------------------------------------------------------
    def decide(self, path) -> None:
        """Answer about half of what is left to look at."""
        with closing(self.connect(path)) as conn:
            todo = [(d.uid, d.student) for d in importing.open_questions(path) if self.rng.random() < .5]
            conn.row_factory = sqlite3.Row
            recording.start(conn, RECORDED, path.stem)
            for uid, student in todo:
                db = SimpleNamespace(conn=conn)
                if student and self.rng.random() < .5:
                    importing.two_students(db, uid)
                elif not student and self.rng.random() < .5:
                    importing.keep_used(db, uid)
                elif not student:
                    here = marks(path)
                    try:
                        importing.use_other(db, uid)
                    except (ValueError, sqlite3.IntegrityError):        # (another subject may have that name)
                        conn.rollback()
                    assert here == marks(path), "a text went lost by using the other"
        for uid, student in todo:
            if student and self.rng.random() < .7:
                self.same(path, uid)

    def same(self, path, uid) -> None:
        result = self.folder / "result.db"
        shutil.copy(path, result)
        with closing(sqlite3.connect(result, isolation_level=None)) as conn:
            side = merge_data.Side(conn)
            q = next((q for q in side.questions if q.uid == uid and not q.decided), None)
            if q is None or q.record.row is None or q.other.row is None or q.record is q.other:
                return
            importing.join_students(side, q)
            side.save(conn)
            assert not recording.incomplete(conn, RECORDED), "identities do not fit the rows"
        found = merge_check.problems(path, None, result)
        assert not found, ("joining", found)
        assert marks(path) - marks(result) <= self.lost_on_purpose, "joining lost a text"
        shutil.copy(result, path)

    def delete_what_waits(self, on, at: Path) -> None:
        """``on`` deletes an entry of which a text still waits for a decision at ``at``, or what it belongs to."""
        with closing(sqlite3.connect(at)) as conn:
            waits = {u for u, in conn.execute(
                "SELECT i.uid FROM questions q JOIN identity i ON i.id = q.record WHERE q.decided = '' UNION SELECT a.uid FROM "
                "questions q JOIN aliases a ON a.record = q.record WHERE q.decided = ''")}
        with closing(self.connect(on)) as conn:
            found = sorted((t, k) for u, t, k in conn.execute("SELECT uid, tbl, row_key FROM identity WHERE deleted_at IS NULL")
                           if u in waits)
        if found:
            t, k = self.rng.choice(found)
            self.edits(on, 1, lambda conn: conn.execute(f"DELETE FROM {t} WHERE id = ?", (k,)))

    def undo(self, path, older: Path) -> None:
        self.lost_on_purpose |= marks(path) - marks(older)
        shutil.copy(older, path)
        self.opening.pop(path, None)

    # -- importing -------------------------------------------------------------------------------
    def bring(self, into: Path, other: Path, **choices) -> merge.Report:
        """``into`` imports a copy of ``other``; what comes out is checked by merge_check and by the marks."""
        result = self.folder / "result.db"
        report, what = None, dict(choices)
        while report is None:
            with closing(sqlite3.connect(into)) as c1, closing(sqlite3.connect(other)) as c2:
                m, t = merge_data.Side(c1), merge_data.Side(c2)
            try:
                report = merge.combine(m, t, **what)
            except merge.Clash as clash:
                what.setdefault("agreed", []).append(clash.pair)
        shutil.copy(into, result)
        with closing(sqlite3.connect(result, isolation_level=None)) as conn:
            m = merge_data.Side(conn)
            report = merge.combine(m, t2(other), **what)
            m.save(conn)
            assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert not conn.execute("PRAGMA foreign_key_check").fetchall(), "broken links"
            assert not recording.incomplete(conn, RECORDED), "identities do not fit the rows"
            self.seen.update(added=len(report.added), changed=len(report.changed), deleted=len(report.deleted),
                             kept=len(report.kept), both=len(report.both), asked=len(report.ask), joined=len(report.joined))
        found = merge_check.problems(into, other, result)
        assert not found, found
        missing = (marks(into) | marks(other)) - marks(result) - self.lost_on_purpose
        assert not missing, f"in neither place: {sorted(missing)}"
        shutil.copy(result, into)
        self.opening.pop(into, None)
        return report


    def choices(self) -> dict:
        """What a person might answer in the window before an import."""
        return {"keep_deleted": self.rng.random() < .15}


def history(folder: Path, seed: int, start: str, rounds: int = 4) -> World:
    """Edits on both computers, with imports in either direction, one way only, crossed, repeated and
    undone. Both must hold everything, and the same, whenever each has imported the other."""
    w = World(folder, seed, start)
    older = folder / "older.db"
    for _ in range(rounds):
        for path in (w.a, w.b):
            w.edits(path, w.rng.randint(0, 8))
            w.decide(path)
        x, y = (w.a, w.b) if w.rng.random() < .5 else (w.b, w.a)
        shutil.copy(x, older)
        w.bring(x, y, **w.choices())
        if w.rng.random() < .15:
            w.edits(x, w.rng.randint(0, 3))
            w.undo(x, older)
            continue
        if w.rng.random() < .2:
            continue                        # only one way this time
        if w.rng.random() < .3:             # the other imports what was exported before
            w.bring(y, older, **w.choices())
            if w.rng.random() < .5:
                continue
            w.bring(x, y)
        w.bring(y, x)
        one, two = meaning(x), meaning(y)
        assert one == two, f"not the same on both: {unlike(one, two)}"
        w.bring(x, y)
        assert meaning(x) == one, "importing it again changed something"
    return w


def three(folder: Path, seed: int, start: str, steps: int = 8) -> World:
    """Three computers: any imports any other, and entries are deleted while a text of them waits elsewhere. In
    the end everybody has imported everybody, and all must hold the same."""
    w = World(folder, seed, start)
    all_three = [w.a, w.b, w.c]
    for _ in range(steps):
        into, other = w.rng.sample(all_three, 2)
        w.edits(w.rng.choice(all_three), w.rng.randint(0, 4))
        if w.rng.random() < .3:
            w.decide(w.rng.choice(all_three))
        w.bring(into, other, **w.choices())
        if w.rng.random() < .5:
            w.delete_what_waits(other, at=into)
            w.bring(into, other)
    for _ in range(3):                  # (one entry deleted on two of them can need a second time round)
        for into, other in ((w.a, w.b), (w.a, w.c), (w.b, w.a), (w.c, w.a)):
            w.bring(into, other)
        ends = [meaning(p) for p in all_three]
        if ends[0] == ends[1] == ends[2]:
            return w
    raise AssertionError(f"not the same on all: {unlike(ends[0], ends[1]) or unlike(ends[0], ends[2])}")


def unlike(one: dict, two: dict) -> list:
    out = []
    for k in sorted(one.keys() | two.keys()):
        a, b = one.get(k) or {}, two.get(k) or {}
        if a != b:
            out.append((k, {c: (a.get(c), b.get(c)) for c in a.keys() | b.keys() if a.get(c) != b.get(c)}))
    return out[:3]


def t2(path):
    with closing(sqlite3.connect(path)) as conn:
        return merge_data.Side(conn)


def rows_with_marks(conn) -> Counter:
    """{mark: in how many places it is}"""
    return Counter(m for t in TEXTS for row in conn.execute(f"SELECT {', '.join(TEXTS[t])} FROM {t}") for v in row if v
                   for m in set(MARK.findall(v)))


def set_aside(conn) -> set:
    """The marks in the differences of entries that are there."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'questions'").fetchone():
        return set()                    # (before the records)
    return {m for v, in conn.execute("SELECT q.unused FROM questions q JOIN identity i ON i.id = q.record WHERE i.deleted_at IS NULL")
            for m in MARK.findall(v)}


def students_of(conn) -> dict:
    """{mark: the students it is under}"""
    out: dict = {}
    for t in TEXTS:
        if any(r[1] == "student_id" for r in conn.execute(f"PRAGMA table_info({t})")):
            for sid, *row in conn.execute(f"SELECT student_id, {', '.join(TEXTS[t])} FROM {t}"):
                for m in {m for v in row if v for m in MARK.findall(v)}:
                    out.setdefault(m, set()).add(sid)
    return out


def marks(path) -> set:
    with closing(sqlite3.connect(path)) as conn:
        return set(rows_with_marks(conn)) | {m for (v,) in conn.execute("SELECT unused FROM questions") for m in MARK.findall(v)}


def meaning(path) -> dict:
    """Everything in the data, without what may differ between two computers: the numbers of rows."""
    with closing(sqlite3.connect(path)) as conn:
        who = {(t, k): u for u, t, k in conn.execute("SELECT uid, tbl, row_key FROM identity WHERE deleted_at IS NULL")}
        main = dict(conn.execute("SELECT uid, uid FROM identity"))
        main.update(conn.execute("SELECT a.uid, i.uid FROM aliases a JOIN identity i ON i.id = a.record"))
        out = {"who": main}
        for t in RECORDED:
            keys = recording._columns(conn, t)[0]
            refs = {r[3]: r[2] for r in conn.execute(f"PRAGMA foreign_key_list({t})")}
            cur = conn.execute(f"SELECT * FROM {t}")
            names = [c[0] for c in cur.description]
            for values in cur.fetchall():
                row = dict(zip(names, values))
                uid = who[t, row["id"] if keys == ["id"] else ",".join(str(row[k]) for k in keys)]
                row.pop("id", None)
                for c, to in refs.items():
                    row[c] = who.get((to, row[c]))
                if t == "updates":
                    row["meeting_ids"] = sorted(who.get(("meetings", int(i)), "gone") for i in (row["meeting_ids"] or "").split(",") if i)
                out[uid] = {"table": t, **{c: None if v == "" else v for c, v in row.items()}}
        for rec, part, *stamp in conn.execute("SELECT i.uid, f.part, w.uid, f.n FROM field_changes f JOIN identity i ON i.id = "
                                              "f.record JOIN writers w ON w.id = f.writer"):
            out[rec][f"changed {part}"] = stamp
        for uid, decided, rec, part in conn.execute("SELECT q.uid, q.decided, i.uid, q.part FROM questions q JOIN identity i ON i.id = q.record"):
            out["q" + uid] = {"decided": decided, "part": part}
        return out
