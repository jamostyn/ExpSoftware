"""Back and Forward: the history rules, the places, and how a session's texts are worded
(made-up data only). No window is used."""

import unittest
from datetime import datetime

from student_organizer import notes_tab, places, richtext, sessions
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
        stored = richtext.dump(runs)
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

    def test_the_notes_tab_lists_only_sessions_with_notes_newest_first(self):
        """Catches: sessions without notes taking a box, the wrong order, a wrong count in the
        tab's title or in the line about the ones left out."""
        self.add("2026-11-10 16:30", title="first", notes="note one")
        self.add("2026-11-12 16:30", title="no notes")
        self.add("2026-11-14 16:30", title="blank", notes="  \n ")
        self.add("2026-11-20 16:30", title="last", notes="note last")
        kept, left_out = sessions.with_notes(self.db.list_meetings(self.sid))
        self.assertEqual([s["title"] for s in kept], ["last", "first"])
        self.assertEqual(left_out, 2)
        self.assertEqual(sessions.notes_title(len(kept)), "Notes (2)")
        self.assertEqual(sessions.notes_title(0), "Notes")
        self.assertEqual(sessions.notes_line(4, 2), "2 sessions without notes are not shown.")
        self.assertEqual(sessions.notes_line(3, 1), "1 session without notes is not shown.")
        self.assertEqual(sessions.notes_line(2, 0), "")
        self.assertIn("No session notes yet", sessions.notes_line(2, 2))
        self.assertEqual(sessions.notes_line(0, 0), "No sessions logged yet.")

    def test_the_notes_page_has_a_whole_box_for_each_session(self):
        """Catches: a note cut short or without its formatting, a box without its buttons, the
        buttons of another session, or two boxes running into each other."""
        long = "line\n" * 40 + "the end"
        rows = [self.add("2026-11-20 16:30", title="last", notes=long),
                self.add("2026-11-10 16:30", title="first", notes="bold plain",
                         notes_rich=richtext.dump([("bold", BOLD), (" plain", ())]))]
        page = notes_tab.page_lines(rows, "1 session without notes is not shown.")
        self.assertEqual([kind for kind, _ in page], [
            notes_tab.LINE, *[notes_tab.GAP, notes_tab.HEADING, notes_tab.BUTTONS, notes_tab.NOTE] * 2])
        self.assertEqual([what for kind, what in page if kind == notes_tab.BUTTONS], [r["id"] for r in rows])
        self.assertEqual([what for kind, what in page if kind == notes_tab.NOTE],
                         [[(long, ()), ("\n", ())], [("bold", BOLD), (" plain", ()), ("\n", ())]])
        for kind, what in page:                 # every stretch ends its line
            self.assertTrue(kind == notes_tab.BUTTONS or what[-1][0].endswith("\n"), kind)
        self.assertEqual(notes_tab.page_lines(rows, "")[0][0], notes_tab.HEADING)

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
