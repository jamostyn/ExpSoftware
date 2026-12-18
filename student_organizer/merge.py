"""Combining another computer's data with the data here. No window code.

Both databases are in memory (``merge_data.Side``), the other one is worked into ours, and only the
differences are written (``Side.save``). ``merge_check.py`` then checks the result on its own; the
original is only replaced through ``convert.change_data`` (see ``importing.py``).

How it decides (recording.py made the records this rests on):
- A change has a stamp (writer, n). A side KNOWS it if it has seen that much of that writer's work. Where
  the two differ, a side wins silently only if it alone knows the other's stamp: it saw that value and
  changed it. Otherwise the newer one is used and the other text is kept as a question for the person.
- A row from before the records may have several identities, one per computer it was matched with. Its texts without a
  stamp are known only to a side that has ALL of them, as any may be the one the text came with.
- A row deleted on one side goes only if that side had seen everything the other has in it and under it: every
  identity, every change, and every question that still waits (``_seen``).
- Where each side deleted another copy of what is there twice, one copy stays (``_copies``); if they differ in a detail,
  the other's detail waits for the person.
- Rows from before the records have other identities on each computer. They are matched by what they
  were (``_match``); students only if that is certain, else the person is asked. Such a match never deletes.
- Every choice, and the stamp it gets, must come out the same on both computers, whichever imports:
  nothing here may depend on which side is "ours", nor on what may change without the question changing too.
- Joining two rows is never a deletion: the other identity becomes an alias of the first.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, replace

from .db import collapse
from .merge_data import (BY_NAME, DIFFERENT, NAMED_IDS, OLD, SAME, SWAPPED, Question, Rec, Side, Stamp, _hash, blank,
                         fingerprint, now, plain, same_value)

# Changed all the time without meaning much: the newer wins, nobody is asked, and it keeps nothing alive.
QUIET = {"position", "done_attempt_id"}
# What must be the same besides id and time for an edited old row to count as the same one.
ANCHOR = {"students": "name", "meetings": "meeting_at", "messages": "sent_at", "problem_sets": "name",
          "todos": "text", "updates": "pdf_file", "problems": "number", "attempts": "attempted_at"}
# What two entries that are there twice may differ in and still be copies: ONE of these, and the rest the same with a text in it.
DETAILS = {"meetings": {"meeting_at", "duration_min", "title", "subject"},
           "messages": {"sent_at", "channel", "recipient", "cc", "subject"},
           "updates": {"created_at", "recipients", "cc"}, "todos": {"due", "done_at"}, "student_notes": {"written_at", "placed_at"},
           "attempts": {"attempted_at", "context", "num_questions", "num_missed", "time_spent_min"},
           "contacts": {"relationship", "email", "phone", "role"}, "problem_sets": {"name", "subject"},
           "problems": {"section", "number", "topic", "difficulty"}}
# The texts of which one at least must be there, and the same.
MAIN = {"meetings": ("notes", "ai_summary"), "messages": ("body",), "updates": ("body",), "todos": ("text",), "student_notes": ("text",),
        "attempts": ("notes", "student_answer"), "contacts": ("name",), "problem_sets": ("notes", "source_file"),
        "problems": ("prompt", "answer")}
PATHS = {("problem_sets", "source_file"), ("updates", "pdf_file")}


class Clash(Exception):
    """Joined as one student there, but said to be different here. ``pair``: their identities."""

    def __init__(self, names, pair):
        super().__init__(" / ".join(names))
        self.names, self.pair = names, pair


# -- matching rows that have different identities ------------------------------------------------
def _lower(text) -> str:
    """As SQLite's NOCASE: only A-Z."""
    return "".join(chr(ord(c) + 32) if "A" <= c <= "Z" else c for c in str(text or ""))


def _match(side: Side, ours: list[Rec], theirs: list[Rec], see) -> list[tuple[Rec, Rec]]:
    """Pairs that are the same row: both lists hold rows of one table with the same parents. ``see(rec,
    column)``: a value as our side would write it. One row of each at most, and only if it is clear which."""
    if not ours or not theirs:
        return []
    table, found = ours[0].tbl, []

    def pair(key):
        left: dict = {}
        right: dict = {}
        for rows, by in ((ours, left), (theirs, right)):
            for r in rows:
                for k in dict.fromkeys(key(r)):     # (several identities of one row often say the same)
                    by.setdefault(k, []).append(r)
        for k, ms in left.items():
            ts = right.get(k, [])
            if len(ms) == 1 and len(ts) == 1 and ms[0] in ours and ts[0] in theirs:
                found.append((ms[0], ts[0]))
                ours.remove(ms[0])
                theirs.remove(ts[0])

    def evidence(r):
        return [e for e in (r.evidence, *r.others.values()) if e and e[2]]
    ours, theirs = list(ours), list(theirs)
    pair(evidence)
    pair(lambda r: [r.evidence[0]] if r.row is None and r.evidence and not r.evidence[2] else [])
    theirs = [r for r in theirs if r.row is not None]       # (a deleted row only counts by its evidence)
    ours = [r for r in ours if r.row is not None]
    anchor = ANCHOR.get(table)
    if anchor:
        def edited(r):
            v = see(r, anchor)
            v = collapse(v).casefold() if table == "students" else v
            return [] if blank(v) else [(e[0], e[1], v) for e in evidence(r)]
        pair(edited)
    if table in BY_NAME:
        pair(lambda r: [_lower(r.row["name"])])
    if table == "contacts":
        pair(lambda r: [(collapse(r.row["name"]).casefold(), collapse(r.row["relationship"]).casefold())]
             if collapse(r.row["name"]) else [])
    if table not in BY_NAME and table != "students":     # (two people can be typed in alike: ask)
        pair(lambda r: [tuple("" if blank(v) else (v, isinstance(v, bytes)) for c in sorted(r.row)
                              if c not in QUIET and c not in side.refs[table] for v in [see(r, c)])])
    return found


# -- one row out of two ---------------------------------------------------------------------------
def _newer(a: Stamp, b: Stamp) -> bool:
    return (a.at, not a.w.startswith(OLD), a.w, a.n) > (b.at, not b.w.startswith(OLD), b.w, b.n)


def _knows(side: Side, rec: Rec, s: Stamp) -> bool:
    """Has ``side`` seen what ``s`` stands for, in ``rec`` of the other side?"""
    return rec.uids <= side.by_uid.keys() if s.w.startswith(OLD) else side.knows(s)


def _seen(side: Side, other: Side, rec: Rec) -> bool:
    """Has ``other`` seen everything ``side`` has in ``rec``? (What is under it has its own say.)"""
    return (rec.uids <= other.by_uid.keys()
            and all(other.knows(s) for part, s in rec.changes.items() if part not in QUIET)
            and {q.uid for q in side.questions if rec in (q.record, q.other) and not q.decided}
            <= {q.uid for q in other.questions})


def _unify(side: Side, m: Rec, t: Rec) -> None:
    """One identity stays, the other becomes an alias: the same on every computer. One from before the records
    first (so a text without a stamp stays one), then the smaller. Who wrote the texts of ``m`` (a row of ``side``) is
    still known after, although its maker may be the other one's now."""
    stamps = {p: m.stamp(p) for p in side.parts[m.tbl]} if m.row is not None else {}
    if t.uid != m.uid and (t.made is not None, t.uid) < (m.made is not None, m.uid):
        m.others[m.uid] = m.evidence
        m.uid, m.made, m.evidence = t.uid, t.made, t.evidence
    elif t.uid != m.uid:
        m.others[t.uid] = t.evidence
    for uid, old in t.others.items():
        m.others.setdefault(uid, old)
    m.others.pop(m.uid, None)
    for part, s in stamps.items():
        side.put(m, part, {}, s)


def _settle(into: Side, m: Rec, t: Rec, theirs: Side, see, lines: list, paths=None, careful=False) -> bool:
    """Work row ``t`` into ``m`` (both there), part by part. -> True if ``m`` got a new value. ``careful``: every text that
    loses is asked about, also one that was typed over."""
    table, changed, plan = m.tbl, False, []
    for part, columns in into.parts[table].items():
        if any(c not in t.row for c in columns):
            continue                        # (a column another tool added here only)
        sm, st = m.stamp(part), t.stamp(part)
        vm, vt = {c: m.row[c] for c in columns}, {c: see(t, c) for c in columns}
        equal = all(same_value(vm[c], vt[c]) for c in columns if c != "utc_offset") and (
            same_value(vm.get("utc_offset"), vt.get("utc_offset")))
        old = sm.w.startswith(OLD) and st.w.startswith(OLD)
        same = m.uids == t.uids if old else sm.same_as(st)
        if (table, part) in PATHS and (same or old and paths and t.row[part] == m.row[part] and not (
                paths.has(t.row[part]) and paths.here(m.row[part]))):
            # The same file may have another name on each computer. Theirs only counts if ours isn't there.
            if paths and paths.has(t.row[part]) and not paths.here(m.row[part]):
                vm, changed = vt, changed or not equal
            equal = True
        m_knows, t_knows = _knows(into, t, st), _knows(theirs, m, sm)
        if m_knows and sm.w.startswith(OLD) and not st.w.startswith(OLD) or (
                t_knows and st.w.startswith(OLD) and not sm.w.startswith(OLD)):
            # One has seen the other's change, yet still has its text from before the records: it saw it in another row,
            # deleted since, that turned out to be this one. So it didn't change that text: ask.
            m_knows = t_knows = True
        if equal:
            take = t_knows if m_knows != t_knows else _newer(st, sm)
            plan.append((part, vm, st if take else sm, None))
            continue
        first = columns[0]
        refs = any(isinstance(v, (Rec, tuple)) for v in (*vm.values(), *vt.values()))
        words = [c for c in columns if c != "utc_offset"]
        one = into is theirs                # (two entries of one computer: who changed one of them didn't type over the other)
        based = not one and not refs and (table, part) not in PATHS
        over_m = based and st.base and sm.w.startswith(OLD) and st.base == fingerprint([m.row[c] for c in words])
        over_t = based and sm.base and st.w.startswith(OLD) and sm.base == fingerprint([t.row[c] for c in words])
        # It typed over something else than what stands here: a program that doesn't record changed this one since.
        unseen = based and not over_m and not over_t and (
            t_knows and sm.w.startswith(OLD) and bool(st.base) or m_knows and st.w.startswith(OLD) and bool(sm.base))
        sure = None                         # does theirs win without a question?
        if not same and not old and m_knows != t_knows and not unseen:
            sure = t_knows
        elif over_m or over_t:
            sure = bool(over_m)
        if sure is not None and not careful:
            plan.append((part, vt, st, None) if sure else (part, vm, sm, None))
            changed = changed or sure
            continue

        # Changed on both. Undated: the one that says something, then the longer one; never "ours". Only by what the question's
        # identity is made of: a row that is named says nothing with its length, that changes with every edit of it.
        def rank(v, s):
            undated = same or not sm.at and not st.at
            return ((not blank(v[first])) if undated else 0, *((s.at, s.w, s.n) if not undated else ("", "", 0)),
                    0 if refs else len(str(v[first] or "")), _hash([plain(x) for x in v.values()]))
        mine = not sure if sure is not None else rank(vm, sm) > rank(vt, st)
        (win, sw, lose, sl) = (vm, sm, vt, st) if mine else (vt, st, vm, sm)
        question = None
        unused = {c: plain(v) for c, v in lose.items()}
        if part not in QUIET and not blank(lose[first]) and not ((old or unseen or careful) and any(
                q.part == part and q.record in (m, t) and into.text(q.unused) == unused
                for q in (*into.questions, *theirs.questions))):        # (asked already, under another identity)
            name = {m: into, t: theirs}
            question = (_hash("part", part, sorted([sm[:2], st[:2]]),
                              sorted(_hash([plain(x) for x in v.values()]) for v in (vm, vt))),
                        json.dumps(unused, ensure_ascii=False),
                        name[m if mine else t].computer(sw), sw.at, name[t if mine else m].computer(sl), sl.at)
        plan.append((part, win, sw, question))
        changed = changed or not mine
    _unify(into, m, t)
    for part, values, stamp, question in plan:
        into.put(m, part, values, stamp)
        if question:
            uid, unused, *who = question
            if any(x.uid == uid and into.text(x.unused) != json.loads(unused) for x in (*into.questions, *theirs.questions)):
                uid = _hash("again", uid, unused)       # (the same two once more, and now the other text loses)
            q = Question(uid, m, None, part, unused, *who, now())
            if uid not in {x.uid for x in into.questions}:
                lines.append(q)
            into.ask(q)
    return changed


def _keep_gone(side: Side, other: Side, a: Stamp, b: Stamp) -> Stamp:
    """Which of two deletions of the same row to keep."""
    if not a.w or not b.w:
        return a if a.w else b
    if side.knows(b) != other.knows(a):
        return a if side.knows(b) else b
    return a if not _newer(b, a) else b


def join(side: Side, a: Rec, b: Rec, lines: list) -> Rec:
    """Two rows of one database turn out to be one. Everything under either ends up under the one that
    stays; the texts that lose are kept as questions. -> the row that stays."""
    if a is b:
        return a
    if (a.row is None) != (b.row is None):
        keep, lose = (a, b) if b.row is None else (b, a)            # (there wins from deleted)
    else:
        keep, lose = sorted((a, b), key=lambda r: (r.orig is None, r.key is None, r.key if isinstance(r.key, int) else 0,
                                                   r.uid))
    under: dict = {}                    # table -> (rows that were under the one, under the other)
    for r in side.children().get(keep, ()) if any(
            (keep.tbl, True) in side.refs[t].values() for t in side.order) else ():
        under.setdefault(r.tbl, ([], []))[0].append(r)
    naming = {t for t in side.order if any(to == keep.tbl for to, _ in side.refs[t].values())}
    naming |= {t for (t, _), to in NAMED_IDS.items() if to == keep.tbl}
    for r in side.live() if naming else ():
        if r.tbl not in naming or r in (keep, lose):
            continue
        for part, columns in side.parts[r.tbl].items():
            for c in columns:
                v = r.row.get(c)
                if v is lose or (isinstance(v, tuple) and lose in v):
                    new = keep if v is lose else tuple(dict.fromkeys(keep if x is lose else x for x in v))
                    r.row[c] = new          # (the same one under its other identity: nobody changed anything, so no mark)
                    if side.refs[r.tbl].get(c, (0, 0))[1]:
                        under.setdefault(r.tbl, ([], []))[1].append(r)
        for c in side.keys[r.tbl]:
            if c != "id" and r.row[c] is lose:
                r.row[c], r.orig = keep, None       # a link: written as a new row
                under.setdefault(r.tbl, ([], []))[1].append(r)
    keep.revived = keep.revived or lose.revived or keep.row is not None and lose.row is None
    if keep.row is not None and lose.row is not None:
        _settle(side, keep, lose, side, lambda r, c: r.row[c], lines)
    else:
        if keep.gone and lose.gone:
            keep.gone = _keep_gone(side, side, keep.gone, lose.gone)
        _unify(side, keep, lose)
    side.recs.remove(lose)
    for q in side.questions:
        q.record = keep if q.record is lose else q.record
        q.other = keep if q.other is lose else q.other
        if q.other is q.record and not q.part:
            q.decided = SAME
    side.index()
    for table in side.order:
        ours, theirs = under.get(table, ([], []))
        ours, theirs = [r for r in ours if r in side.recs], [r for r in theirs if r in side.recs]
        if len(side.keys[table]) > 1:
            for r in theirs:
                twin = next((x for x in side.live(table) if x is not r
                             and all(x.row[k] is r.row[k] for k in side.keys[table])), None)
                if twin:
                    join(side, twin, r, lines)
        else:
            for m, t in _match(side, ours, theirs, lambda r, c: r.row[c]):
                join(side, m, t, lines)
    return keep


# -- the whole ----------------------------------------------------------------------------------
@dataclass
class Report:
    """What an import does here, for the person."""
    added: list = field(default_factory=list)       # Rec
    changed: list = field(default_factory=list)
    deleted: list = field(default_factory=list)     # (Rec, [what goes with it])
    kept: list = field(default_factory=list)        # deleted there, but stays
    back: list = field(default_factory=list)        # deleted here, but it stays there
    last: list = field(default_factory=list)        # of kept and back: each side had deleted another copy of it
    both: list = field(default_factory=list)        # Question: changed on both computers
    ask: list = field(default_factory=list)         # Question: the same student?
    joined: list = field(default_factory=list)
    known: bool = False                             # everything in the file was here already


def combine(m: Side, t: Side, paths=None, keep_deleted=False, agreed=(), careful=False) -> Report:
    """Work ``t`` into ``m``. ``paths`` (importing.Places): where a file of theirs is here. ``agreed``: pairs of
    identities joined there that may be joined here although this side said different (see ``Clash``). ``careful``: the way
    out when merge_check found something missing: nothing goes, whoever deleted it, and every text that loses waits."""
    report = Report()
    report.known = (all(m.knows(Stamp(w, v[2])) for w, v in t.writers.items())
                    and {u for r in t.recs for u in r.uids} <= m.by_uid.keys()
                    and {(q.uid, q.decided) for q in t.questions}
                    <= {(q.uid, d) for q in m.questions for d in ("", q.decided)})
    moot_here, moot_there = ({q.uid for q in side.questions if _moot(side, q)} for side in (m, t))
    _join_what_the_other_joined(m, t, agreed, report)
    pairs = {r: next(m.by_uid[u] for u in r.uids if u in m.by_uid) for r in t.recs if r.uids & m.by_uid.keys()}

    def translated(v):
        return pairs.get(v) if isinstance(v, Rec) else tuple(pairs.get(x, x) if isinstance(x, Rec) else x for x in v) \
            if isinstance(v, tuple) else v

    def see(r, c):
        if r.row is None:
            return None
        v = r.row[c]
        if r in mine:
            return v
        return paths(v) if paths and v and (r.tbl, c) in PATHS else translated(v)
    mine = set(m.recs)
    # 1. Rows with different identities that are the same row.
    fresh = set()
    back = {v: k for k, v in pairs.items()}
    for table in m.order:
        groups: dict = {}
        if len(m.keys[table]) > 1:
            continue                # links: by their two ends, below
        for k, (side, done) in enumerate(((m, back), (t, pairs))):
            for r in side.recs:
                if r.tbl == table and r not in done and (r.row is not None or r.evidence):
                    over = tuple(translated(p) if k else p for p in side.parents(r)) if r.row is not None else None
                    if over is None or None not in over:
                        groups.setdefault(over, ([], []))[k].append(r)
        gone = groups.pop(None, ([], []))
        for ours, theirs in groups.values():
            for a, b in _match(m, ours, theirs, see):
                pairs[b], back[a] = a, b
                fresh.add(a)
        # A row here that was deleted there (or the other way round) before either side had records of it.
        left = [r for r in m.live(table) if r not in back], [r for r in t.live(table) if r not in pairs]
        for a, b in (*_match(m, left[0], gone[1], see), *_match(m, gone[0], left[1], see), *_match(m, *gone, see)):
            pairs[b], back[a] = a, b
            fresh.add(a)
        if table == "students":
            _doubtful(m, t, pairs, back, report)
    # 2. What is there afterwards.
    stays, kept, last, details = _what_stays(m, t, pairs, back, fresh, keep_deleted, see, careful)
    dead = {r for r in m.live() if r not in stays}
    report.last = [pairs.get(r, r) for r in last]
    under = m.children()
    for r in dead:
        if not any(p in dead for p in m.parents(r)):
            report.deleted.append((r, _below(r, under)))
    # 3. New rows, rows that come back, and rows there on both sides.
    for r in sorted(t.recs, key=lambda r: (m.order.index(r.tbl), r.key if isinstance(r.key, int) else 0)):
        if r not in pairs:
            new = pairs[r] = Rec(r.tbl, r.uid, None, r.made, r.evidence, dict(r.others), r.gone)
            m.recs.append(new)
            mine.add(new)
    for table in m.order:
        for r in [x for x in t.recs if x.tbl == table]:
            a = pairs[r]
            if r.row is not None and a.row is None and r in stays:
                revived = a.gone is not None and a in back
                stamps = {p: r.stamp(p) for p in m.parts[table]}
                if a in back:
                    _unify(m, a, r)
                a.row, a.gone, a.changes = {c: see(r, c) for c in r.row}, None, {}
                for part, s in stamps.items():
                    m.put(a, part, {}, s)
                (report.back if revived else report.added).append(a)
            elif r.row is not None and a.row is not None:
                if _settle(m, a, r, t, see, report.both, paths, careful):
                    report.changed.append(a)
            elif r.row is None and a.row is None:
                if a in back and a.gone is not None and r.gone is not None:
                    a.gone = _keep_gone(m, t, a.gone, r.gone)
                _unify(m, a, r)
            elif r.row is None:
                if a in dead:
                    a.was, a.row, a.changes, a.gone = a.row, None, {}, r.gone
                _unify(m, a, r)
                if a in kept:
                    report.kept.append(a)
            else:                           # deleted here, and that counts
                _unify(m, a, r)
    for name in ("kept", "back"):           # (only the topmost of what belongs together)
        rows = set(getattr(report, name))
        setattr(report, name, [r for r in getattr(report, name) if not rows.intersection(m.parents(r))])
    for uid, (computer, started, last) in t.writers.items():
        old = m.writers.setdefault(uid, [computer, started, last])
        old[2] = max(old[2], last)
    m.index()
    for uid, r, part, unused, sw, sl in details:
        m.ask(Question(uid, pairs.get(r, r), None, part, unused, m.computer(sw), sw.at, m.computer(sl), sl.at, now()))
    asked = {q.uid: q for q in m.questions}
    for q in t.questions:
        ours = asked.get(q.uid)
        q = replace(q, record=pairs[q.record], other=pairs.get(q.other))
        if careful and ours and q.part and q.record.row is not None:
            for x in (ours, q):
                m.ask_again(x, "careful")
        # (Before, or by this import: each side's own decision is looked at in what is there now.)
        here = ours and (q.uid in moot_here or _moot(m, ours) and bool(ours.record.row is not None or q.decided))
        there = q.uid in moot_there or q.record.row is not None and _moot(m, q)
        if ours and there != here:
            # What was decided on one side went with the text it was about. The other side's stands.
            if here:
                ours.decided, ours.unused = q.decided, q.unused
            continue
        m.ask(q)
    for q in report.ask:
        q.other = pairs[q.other]
        m.ask(q)
    # 4. What can't be there twice.
    tidy(m, report.both)
    for r in m.live():                  # (what it named may be gone now)
        for c, (_, goes) in m.refs[r.tbl].items():
            if not goes and isinstance(r.row[c], Rec) and r.row[c].row is None:
                r.row[c] = None
    for name in ("added", "changed", "kept", "back"):
        setattr(report, name, [r for r in getattr(report, name) if r in m.recs])
    return report


def _moot(side: Side, q: Question) -> bool:
    """A difference whose entry was deleted there. Also if the entry came back since, with the text in use that the
    decision had put out of use."""
    if not q.part or q.record.row is None:
        return bool(q.part)
    return q.decided == SWAPPED and side.in_use(q)


def _join_what_the_other_joined(m: Side, t: Side, agreed, report: Report) -> None:
    agreed = {frozenset(p) for p in agreed}
    again = True
    while again:
        again = False
        for ours, theirs in ((m, t), (t, m)):
            for r in theirs.recs:
                hits = list(dict.fromkeys(ours.by_uid[u] for u in sorted(r.uids) if u in ours.by_uid))
                if len(hits) < 2:
                    continue
                a, b = hits[:2]
                q = next((q for q in ours.questions if q.decided == DIFFERENT and {q.record, q.other} == {a, b}), None)
                if q and not any(p <= a.uids | b.uids for p in agreed):
                    raise Clash([(r.row or {}).get("name") or "?" for r in (a, b)], (a.uid, b.uid))
                kept = join(ours, a, b, [])
                if ours is m and a.tbl == "students":
                    report.joined.append(kept)
                again = True
                break


def _doubtful(m: Side, t: Side, pairs, back, report: Report) -> None:
    """Students that may be the same one: the person is asked."""
    def key(r):
        return collapse(r.row["name"]).casefold()
    for b in [r for r in t.live("students") if r not in pairs]:
        for a in [r for r in m.live("students") if r not in back]:
            alike = key(a) == key(b) and key(a) or (
                a.evidence and b.evidence and a.evidence[:2] == b.evidence[:2] and a.evidence[1])
            if alike:
                uid = _hash("student", sorted((a.uid, b.uid)))
                report.ask.append(Question(uid, a, b, "", "", "", "", "", "", now()))


def _below(r: Rec, under: dict) -> list[Rec]:
    out, seen = [], set()
    todo = list(under.get(r, []))
    while todo:
        x = todo.pop()
        if x not in seen:
            seen.add(x)
            out.append(x)
            todo += under.get(x, [])
    return out


def _what_stays(m: Side, t: Side, pairs: dict, back: dict, fresh: set, keep_deleted: bool, see, careful=False):
    """-> (rows of either side that are there afterwards, those that stay although the other side deleted
    them, those of them that are the last copy, and what to ask about those: (uid, row, part, unused, the stamps of both))."""
    sides = {**dict.fromkeys(m.recs, (m, t, back)), **dict.fromkeys(t.recs, (t, m, pairs))}
    under = {**m.children(), **t.children()}
    stays, kept, last, details = set(), set(), [], []

    def uid(r):
        p = sides[r][2].get(r)
        return min(r.uids | p.uids if p else r.uids)

    def stay(rows) -> None:
        todo = list(rows)
        stays.update(todo)
        while todo:
            r = todo.pop()
            own, _, partner = sides[r]
            more = own.parents(r)                   # what it belongs to stays too
            p = partner.get(r)
            # It stays against a deletion (or that of another one there, that it turns out to be): so does all that went with it.
            if p is not None and (p.row is None or p.revived):
                more = more + under.get(r, [])
            for x in more:
                if x.row is not None and x not in stays:
                    stays.add(x)
                    kept.add(x)
                    todo.append(x)
    first = []
    for r, (own, other, partner) in sides.items():
        if r.row is None:
            continue
        p = partner.get(r)
        if p is None or p.row is not None:
            first.append(r)
        elif p.gone.w and own.knows(p.gone):        # put back after that deletion
            first.append(r)
        elif not p.gone.w or r in fresh or p in fresh or not _seen(own, other, r) or (keep_deleted and own is m) or careful:
            first.append(r)
            kept.add(r)
    stay(first)
    for copies in _copies(m, t, pairs, stays, see):
        # Each side deleted another one, and left the rest: so nobody meant to lose them all.
        if not stays.intersection(copies) and {sides[r][0] is m for r in copies} == {True, False}:
            one = min(copies, key=lambda r: (not stays.issuperset(sides[r][0].parents(r)), uid(r)))
            kept.add(one)
            last.append(one)
            stay([one])
            for r in copies:
                for part in sorted(DETAILS.get(r.tbl, set()) & m.parts[r.tbl].keys()) if uid(r) != uid(one) else ():
                    used, other = ({c: plain(see(x, c)) for c in m.parts[r.tbl][part]} for x in (one, r))
                    if not all(same_value(used[c], other[c]) for c in used):
                        details.append((_hash("copy", part, sorted((uid(r), uid(one))), sorted(map(_hash, (used, other)))), one, part,
                                        json.dumps(other, ensure_ascii=False), one.stamp(part), r.stamp(part)))
    return stays, kept, last, details


def _copies(m: Side, t: Side, pairs: dict, stays: set, see) -> list[list[Rec]]:
    """Rows of either side that are copies of each other: the same in every detail, under parents that are copies too. Students
    if it is open whether they are the same one. What others belong to comes first. Then those that differ in one detail."""
    def one(v):
        return pairs.get(v, v)
    if any(all(r in stays for r in side.live()) for side in (m, t)):
        return []                                           # (the usual case: at most one side deleted anything)
    live = [r for side in (m, t) for r in side.live()]
    group = {one(r): {one(r)} for r in live if r.tbl == "students"}
    for q in (*m.questions, *t.questions):
        a, b = one(q.record), one(q.other)
        if not q.part and not q.decided and a in group and b in group and group[a] is not group[b]:
            group[a] |= group[b]
            for r in group[b]:
                group[r] = group[a]
    alike: dict = {}                    # row -> the same for all copies

    def value(r, c):
        v = r.row[c]
        if isinstance(v, (Rec, tuple)):
            return tuple(alike.get(x, one(x)) for x in (v if isinstance(v, tuple) else (v,)))
        v = see(r, c)
        return "" if blank(v) else (v, isinstance(v, bytes))
    found: dict = {}
    for table in (t_ for t_ in m.order if len(m.keys[t_]) == 1):
        for r in live:
            if r.tbl == table:
                alike[r] = (table, id(group[one(r)]) if table == "students" else tuple(
                    value(r, c) for c in sorted(r.row) if c not in QUIET))
                found.setdefault(alike[r], []).append(r)
    nearly: dict = {}                   # what must be the same -> the rows
    for r in live:
        if r.tbl in DETAILS and any(not blank(r.row.get(c)) for c in MAIN[r.tbl]):
            inside = {c for p in DETAILS[r.tbl] for c in m.parts[r.tbl].get(p, ())}
            nearly.setdefault((r.tbl, *(value(r, c) for c in sorted(r.row) if c not in QUIET | inside | {"created_at"})), []).append(r)

    def detail(r):
        return [tuple(value(r, c) for c in m.parts[r.tbl][p]) for p in sorted(DETAILS[r.tbl] & m.parts[r.tbl].keys())]
    chains = []
    for rows in nearly.values():
        if stays.issuperset(rows):
            continue
        rest = {r: detail(r) for r in rows}
        while rest:
            chain = [rest.popitem()]
            for _, has in chain:            # (grows while it is gone through)
                for r in [r for r, d in rest.items() if sum(a != b for a, b in zip(has, d)) < 2]:
                    chain.append((r, rest.pop(r)))
            chains.append([r for r, _ in chain])
    return [rows for rows in (*found.values(), *chains) if len(rows) > 1]


def tidy(m: Side, lines: list) -> None:
    """One link between two rows, one subject of a name, one primary parent and one counselor."""
    again = True
    while again:
        again = False
        for table in m.order:
            if len(m.keys[table]) > 1:
                def key(r):
                    return tuple(r.row[k] for k in m.keys[table])
            elif table in BY_NAME:
                def key(r):
                    return _lower(r.row["name"])
            else:
                continue
            seen: dict = {}
            for r in m.live(table):
                if key(r) in seen:
                    join(m, seen[key(r)], r, lines)
                    again = True
                    break
                seen[key(r)] = r
    roles: dict = {}
    for r in m.live("contacts"):
        if not blank(r.row["role"]):
            roles.setdefault((r.row["student_id"], r.row["role"]), []).append(r)
    for (_, role), people in roles.items():
        if len(people) < 2:
            continue
        first, *rest = sorted(people, key=lambda r: ((s := r.stamp("role")).at, s.w if s.at else "", r.uid), reverse=True)
        for r in rest:
            sw, sl = first.stamp("role"), r.stamp("role")
            q = Question(_hash("part", "role", sorted([sw[:2], sl[:2]]), sorted((first.uid, r.uid))), r, None, "role",
                         json.dumps({"role": role}), m.computer(sw), sw.at, m.computer(sl), sl.at, now())
            m.put(r, "role", {"role": ""}, m.auto("role", sw, sl))
            m.ask(q)
            lines.append(q)
