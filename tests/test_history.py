"""Back and Forward: the history rules, the places, and how a session's texts are worded
(made-up data only). No window is used."""

import unittest
from datetime import datetime

from student_organizer import note_chunks, notes_tab, places, sessions
from student_organizer.shared_parts import rich_text
from student_organizer.history import History
from tests.helpers import TempFolderCase

BOLD = ("font:::b",)


class HistoryRules(unittest.TestCase):
    def walk(self, *places_, exists=lambda p: True):
        history = History(exists)
        for place in places_:
            history.visit(place)
        return history

    def test_back_and_forward_retrace_the_steps(self):
        """Catches: Back or Forward landing on the wrong place, or moving past either end."""
        history = self.walk("a", "b", "c")
        self.assertEqual((history.back(), history.back(), history.back()), ("b", "a", None))
        self.assertEqual((history.forward(), history.forward(), history.forward()), ("b", "c", None))
        self.assertEqual(history.current, "c")

    def test_a_new_step_after_back_drops_the_forward_steps(self):
        """Catches: Forward still offering the old way after going somewhere new (browser rule)."""
        history = self.walk("a", "b", "c")
        history.back()
        history.back()
        history.visit("d")
        self.assertFalse(history.can_forward())
        self.assertEqual(history.back(), "a")
        self.assertEqual(history.forward(), "d")

    def test_the_same_place_is_never_recorded_twice_in_a_row(self):
        """Catches: a late tab event or a reload filling the history with copies, so Back
        seems to do nothing."""
        history = self.walk("a", "a", "b", "b", "b")
        self.assertFalse(history.visit("b"))
        self.assertEqual((history.back(), history.back()), ("a", None))
        self.assertEqual(history.visit("a"), False)       # where we are now: nothing new

    def test_places_that_no_longer_exist_are_skipped_both_ways(self):
        """Catches: Back landing on a deleted student, or a button lit with nowhere to go."""
        gone = {"b"}
        history = self.walk("a", "b", "c", exists=lambda p: p not in gone)
        self.assertEqual(history.back(), "a")
        self.assertEqual(history.forward(), "c")
        gone.update({"a"})
        self.assertFalse(history.can_back())
        self.assertIsNone(history.back())
        self.assertEqual(history.current, "c")

    def test_back_counts_the_place_on_screen_when_it_was_not_recorded(self):
        """Catches: Back greyed (or skipping a place) after the list filter moved the selection
        to a student that was never recorded."""
        history = self.walk("a", "b")
        self.assertTrue(history.can_back("c"))
        self.assertFalse(self.walk("a").can_back())
        self.assertTrue(self.walk("a").can_back("c"))       # Back would go to a
        self.assertFalse(self.walk("a", exists=lambda p: False).can_back("a2"))

    def test_the_oldest_places_are_forgotten_at_the_limit(self):
        """Catches: the history growing without end."""
        history = History(limit=3)
        for place in "abcde":
            history.visit(place)
        self.assertEqual([history.back(), history.back(), history.back()], ["d", "c", None])

    def test_clear_forgets_everything(self):
        """Catches: places of a closed data folder surviving into the next."""
        history = self.walk("a", "b")
        history.clear()
        self.assertEqual((history.current, history.can_back(), history.can_forward()),
                         (None, False, False))


class PlacesExist(TempFolderCase):
    def test_a_place_exists_only_while_its_student_and_session_do(self):
        """Catches: Back returning to a deleted student or session, or to a session of another
        student."""
        db = self.open_db()
        ana, ben = db.add_student(name="Made-up Ana"), db.add_student(name="Made-up Ben")
        mine = db.add_meeting(ana, meeting_at="2026-11-15 16:30")
        p = places.Place("page", ana, "tab", mine)
        self.assertTrue(places.exists(p, db))
        self.assertTrue(places.exists(places.Place("page", ana, "tab"), db))
        self.assertFalse(places.exists(places.Place("page", ben, "tab", mine), db))
        db.delete_meeting(mine)
        self.assertFalse(places.exists(p, db))
        db.delete_student(ana)
        self.assertFalse(places.exists(places.Place("page", ana, "tab"), db))


class SessionTexts(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Made-up Ana")

    def add(self, when, **fields):
        mid = self.db.add_meeting(self.sid, meeting_at=when, **fields)
        return self.db.get_meeting(mid)

    def test_texts_keep_their_formatting(self):
        """Catches: the panel or Notes tab showing plain text where the session form kept
        bold, or formatting that no longer matches the text being shown."""
        runs = [("bold", BOLD), (" plain", ())]
        stored = rich_text.dump(runs)
        s = self.add("2026-11-15 16:30", ai_summary="bold plain", ai_summary_rich=stored,
                     notes="bold plain", notes_rich=stored)
        self.assertEqual(sessions.summary_runs(s), runs)
        self.assertEqual(sessions.notes_runs(s), runs)
        stale = self.add("2026-11-16 16:30", notes="changed text", notes_rich=stored)
        self.assertEqual(sessions.notes_runs(stale), [("changed text", ())])

    def test_missing_texts_say_so_plainly(self):
        """Catches: an empty box with no word about why, or a wrong word for an upcoming session."""
        old = self.add("2026-11-15 16:30")
        later = datetime(2026, 12, 1)
        self.assertEqual(sessions.summary_runs(old, later), [("(no AI summary yet)", ())])
        self.assertIn("double-click", sessions.summary_runs(old, later, "double-click it")[0][0])
        self.assertEqual(sessions.notes_runs(old), [])
        upcoming = self.add("2030-01-01 10:00")
        self.assertEqual(sessions.summary_runs(upcoming), [("(upcoming session)", ())])

    def test_the_notes_page_orders_sessions_and_typed_notes_oldest_first(self):
        """Catches: sessions with nothing recorded taking a chunk, a typed note not sitting right
        above the session that closed it, the wrong order, or a wrong line about those left out."""
        self.add("2026-11-10 16:30", title="first", notes="note one")
        self.add("2026-11-12 16:30", title="no notes")
        self.add("2026-11-14 16:30", title="summary only", ai_summary="a summary")
        self.add("2026-11-20 16:30", title="last", notes="note last")
        rows = self.db.list_meetings(self.sid)
        typed = [{"id": 1, "written_at": "2026-11-16 09:00", "text": "between", "text_rich": "",
                  "placed_at": "2026-11-20 16:30"},
                 {"id": 2, "written_at": "2026-11-22 09:00", "text": "still open", "text_rich": "", "placed_at": ""}]
        order = note_chunks.page_order(typed, rows, field=typed[1])
        self.assertEqual([(k, r["title"] if k == "session" else r["text"]) for k, r in order],
                         [("session", "first"), ("session", "summary only"), ("typed", "between"),
                          ("session", "last")])
        self.assertEqual(sessions.notes_title(len(order)), "Notes (4)")
        self.assertEqual(sessions.notes_title(0), "Notes")
        self.assertEqual(note_chunks.top_line(4, 2), "2 sessions without an AI summary or notes are not shown.")
        self.assertEqual(note_chunks.top_line(3, 1), "1 session without an AI summary or notes is not shown.")
        self.assertEqual(note_chunks.top_line(2, 0), "")
        self.assertEqual(note_chunks.top_line(0, 0), "No sessions logged yet.")
        # a second open draft (two computers) is shown read-only by its day, not the field's one
        other = [typed[1]]
        self.assertEqual(note_chunks.page_order(other, [], field={"id": 99})[0][0], "typed")
        self.assertEqual(note_chunks.field_draft([typed[0], typed[1]])["id"], 2)

    def test_a_typed_text_closes_before_the_first_session_recorded_on_or_after_its_day(self):
        """Catches: old sessions closing a new draft, a session with nothing recorded closing it, or
        the text closing before the wrong session."""
        self.add("2026-11-10 16:30", notes="old")
        self.add("2026-11-18 16:30", title="nothing")
        late = self.add("2026-11-25 16:30", notes="late")
        later = self.add("2026-11-27 16:30", ai_summary="s")
        rows = self.db.list_meetings(self.sid)
        self.assertEqual(note_chunks.closes_before("2026-11-15 09:00", rows), late["meeting_at"])
        self.assertEqual(note_chunks.closes_before("2026-11-26 09:00", rows), later["meeting_at"])
        self.assertIsNone(note_chunks.closes_before("2026-11-28 09:00", rows))

    def test_the_notes_page_has_a_whole_chunk_for_each_session_and_typed_note(self):
        """Catches: a note cut short or without its formatting, a chunk without its buttons, the
        buttons of another session, a missing label, or two chunks running into each other."""
        long = "line\n" * 40 + "the end"
        rows = [self.add("2026-11-10 16:30", title="first", notes="bold plain", ai_summary="sum",
                         notes_rich=rich_text.dump([("bold", BOLD), (" plain", ())])),
                self.add("2026-11-20 16:30", title="last", notes=long)]
        typed = {"id": 1, "written_at": "2026-11-15 09:00", "text": "typed", "text_rich": "",
                 "placed_at": "2026-11-20 16:30"}
        chunks = note_chunks.page_order([typed], rows)
        page = notes_tab.page_lines(chunks, "1 session without notes is not shown.")
        kinds = notes_tab.LINE, *[notes_tab.GAP, notes_tab.HEADING, notes_tab.BUTTONS, notes_tab.SUB, notes_tab.NOTE,
                                  notes_tab.SUB, notes_tab.NOTE], notes_tab.GAP, notes_tab.HEADING, notes_tab.NOTE, \
            notes_tab.GAP, notes_tab.HEADING, notes_tab.BUTTONS, notes_tab.SUB, notes_tab.NOTE
        self.assertEqual([kind for kind, _ in page], list(kinds))
        self.assertEqual([what for kind, what in page if kind == notes_tab.BUTTONS], [r["id"] for r in rows])
        self.assertEqual([what for kind, what in page if kind == notes_tab.NOTE],
                         [[("sum", ()), ("\n", ())], [("bold", BOLD), (" plain", ()), ("\n", ())],
                          [("typed", ()), ("\n", ())], [(long, ()), ("\n", ())]])
        for kind, what in page:                 # every stretch ends its line
            self.assertTrue(kind == notes_tab.BUTTONS or what[-1][0].endswith("\n"), kind)
        self.assertEqual(notes_tab.page_lines(chunks, "")[0][0], notes_tab.HEADING)

    def test_the_notes_page_stays_where_it_was_when_made_again(self):
        """Catches: the page jumping to the top after a session was edited, or another student's
        notes opening in the middle."""
        before = {7: 3, 5: 20, 2: 41}
        self.assertEqual(notes_tab.line_to_show(25, before, {7: 3, 5: 30, 2: 51}), 35)
        self.assertEqual(notes_tab.line_to_show(1, before, before), 1)
        self.assertEqual(notes_tab.line_to_show(25, before, {7: 3, 2: 20}), 1)     # that box is gone
        self.assertEqual(notes_tab.line_to_show(25, before, {}), 1)

    def test_the_heading_has_date_time_subject_and_title(self):
        """Catches: a box heading missing the time, subject or title."""
        s = self.add("2026-12-09 17:00", subject="Subject A", title="Algebra")
        self.assertEqual(sessions.title_line(s), "Wed 9 Dec 2026, 5:00 PM — Subject A — Algebra")
        self.assertEqual(sessions.title_line(self.add("2026-12-10 09:05")), "Thu 10 Dec 2026, 9:05 AM")

    def test_stepping_through_sessions_stops_at_the_ends(self):
        """Catches: Previous or Next wrapping round or leaving the list."""
        ids = [3, 5, 9]
        self.assertEqual([sessions.neighbour(ids, 5, -1), sessions.neighbour(ids, 5, 1)], [3, 9])
        self.assertIsNone(sessions.neighbour(ids, 3, -1))
        self.assertIsNone(sessions.neighbour(ids, 9, 1))
        self.assertIsNone(sessions.neighbour(ids, 4, 1))
        self.assertIsNone(sessions.neighbour([], None, 1))


if __name__ == "__main__":
    unittest.main()
