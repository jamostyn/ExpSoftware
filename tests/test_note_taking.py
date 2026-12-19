"""Taking notes while reading the student's other sessions: the logic (no window), and the window
(hidden; skipped in the sandbox, runs on the owner's Mac and on GitHub). Made-up data only."""

import unittest
from unittest import mock

from student_organizer import app as appm
from student_organizer import note_taking
from student_organizer.shared_parts import rich_text
from student_organizer.notes_window import NotesWindow
from tests.app_case import AppCase

NOW = None


def session(sid, when, title="", subject="", notes="", summary=""):
    return {"id": sid, "meeting_at": when, "title": title, "subject": subject, "notes": notes,
            "ai_summary": summary, "duration_min": 60}


ROWS = [session(1, "2026-11-01 16:00", "Algebra", "Maths", "likes graphs"),
        session(2, "2026-11-20 16:00", "Geometry", "Maths", "", "triangles summary"),
        session(3, "2026-11-10 16:00", "Essay", "English", "thesis weak"),
        session(4, "2099-01-01 16:00", "Future", "Maths"),
        session(5, None, "Undated", "")]


class Logic(unittest.TestCase):
    def test_other_sessions_newest_first_without_current_and_upcoming(self):
        """Catches: the open session listed among the others, upcoming sessions shown, or the
        order not being newest first (undated last)."""
        got = [s["id"] for s in note_taking.past_sessions(ROWS, current_id=3)]
        self.assertEqual(got, [2, 1, 5])

    def test_search_needs_every_word_in_notes_title_subject_or_summary(self):
        """Catches: a search that looks only at titles, or matches on any one word."""
        ids = lambda q: [s["id"] for s in note_taking.past_sessions(ROWS, None, q)]
        self.assertEqual(ids("graphs"), [1])
        self.assertEqual(ids("TRIANGLES"), [2])
        self.assertEqual(ids("maths algebra"), [1])
        self.assertEqual(ids("english"), [3])
        self.assertEqual(ids("nothing here"), [])

    def test_list_row_and_count_line(self):
        """Catches: a wrong notes mark and a count line that disagrees with the list."""
        self.assertEqual(note_taking.list_values(ROWS[0])[3], "notes")
        self.assertEqual(note_taking.list_values(ROWS[1])[3], "")
        self.assertEqual(note_taking.count_line(2, 4, "x"), "2 of 4 match")
        self.assertEqual(note_taking.count_line(0, 4, "x"), note_taking.NO_MATCH)
        self.assertEqual(note_taking.count_line(0, 0, ""), "No other sessions yet.")

    def test_autosave_saves_only_changes_and_when_flushed(self):
        """Catches: notes lost when switching (no flush), or a save on every look that rewrites
        stored notes that were only viewed."""
        typed, saved = [("a", "")], []
        auto = note_taking.Autosave(lambda: typed[0], lambda *v: saved.append(v), first=("a", ""))
        self.assertFalse(auto.flush())
        self.assertEqual(saved, [])
        typed[0] = ("ab", "")
        self.assertTrue(auto.flush())
        self.assertFalse(auto.flush())
        self.assertEqual(saved, [("ab", "")])

    def test_window_opens_beside_main_or_at_screen_edge(self):
        """Catches: a notes window opening on top of the main window when there is room, or
        off the screen when there is not."""
        area = (0, 0, 2000, 1000)
        self.assertEqual(note_taking.beside(100, 50, 1000, 600, area), (1100, 50))
        self.assertEqual(note_taking.beside(20, 50, 1240, 600, (0, 0, 1280, 720)), (680, 50))


class Window(AppCase):
    @classmethod
    def setUpClass(cls):
        shown = mock.patch.object(appm.App, "deiconify")
        shown.start()
        cls.addClassCleanup(shown.stop)
        super().setUpClass()

    def setUp(self):
        self.mine = self.db.add_meeting(self.sid, meeting_at="2026-11-25 16:30", title="Today",
                                        notes="first", notes_rich="")
        self.old = self.db.add_meeting(self.sid, meeting_at="2026-11-21 16:30", title="Older",
                                       notes="old words")
        self.other = self.db.add_student(name="Made-up Ben", active=1)
        self.foreign = self.db.add_meeting(self.other, meeting_at="2026-11-22 16:30",
                                           title="Not ours", notes="secret")
        self.saves = []
        self.win = NotesWindow(self.app, self.db, self.mine, on_saved=lambda: self.saves.append(1))
        self.addCleanup(self.clean_up)

    def clean_up(self):
        if self.win.winfo_exists():
            self.win.close()
        self.db.delete_meeting(self.mine)
        self.db.delete_meeting(self.old)
        self.db.delete_meeting(self.foreign)
        self.db.delete_student(self.other)

    def test_does_not_grab_input(self):
        """Catches: the notes window taking the grab, so the main window can't be used."""
        self.assertEqual(self.win.grab_current(), None)

    def test_lists_only_this_students_other_sessions_newest_first(self):
        """Catches: another student's session in the list, or the open session among them."""
        ids = [int(i) for i in self.win.table.tree.get_children()]
        self.assertNotIn(self.foreign, ids)
        self.assertNotIn(self.mine, ids)
        self.assertIn(self.old, ids)
        dates = [self.db.get_meeting(i)["meeting_at"] for i in ids]
        self.assertEqual(dates, sorted(dates, reverse=True))

    def test_typing_is_saved_on_switching_and_on_closing_with_formatting(self):
        """Catches: notes lost when another session is clicked or the window is closed."""
        self.win.editor.set_runs([("bold", ("font:::b",)), (" plain", ())])
        self.win.table.select(self.old)
        self.win._picked()
        row = self.db.get_meeting(self.mine)
        self.assertEqual(row["notes"], "bold plain")
        self.assertEqual(rich_text.load(row["notes_rich"], row["notes"])[0][1], ("font:::b",))
        self.assertTrue(self.saves)
        self.win.editor.set("changed again")
        self.win.close()
        self.assertEqual(self.db.get_meeting(self.mine)["notes"], "changed again")

    def test_only_looking_changes_nothing_stored(self):
        """Catches: opening and closing rewriting the stored notes."""
        self.win.close()
        self.assertEqual(self.saves, [])
        self.assertEqual(self.db.get_meeting(self.mine)["notes"], "first")

    def test_search_narrows_the_list(self):
        """Catches: the search box not changing the list."""
        self.win.query.set("old words")
        self.assertEqual([int(i) for i in self.win.table.tree.get_children()], [self.old])


if __name__ == "__main__":
    unittest.main()
