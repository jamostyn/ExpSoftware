"""Notes typed between sessions: the open draft, its closing, and how it is stored (made-up data only).
No window is used."""

from student_organizer import note_chunks
from tests.helpers import TempFolderCase


class TypedNotes(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db(self.tmp / "data")
        self.sid = self.db.add_student(name="Made-up Student")

    def notes(self):
        return [(n["text"], n["placed_at"]) for n in self.db.list_student_notes(self.sid)]

    def test_typing_keeps_one_open_draft_and_an_emptied_one_is_reused_not_deleted(self):
        """Catches: a second row for every save, a draft deleted and added again (an import could
        then lose or double it), or a reused draft keeping its old first-typed day."""
        self.db.save_typed_note(self.sid, "a", "")
        self.db.save_typed_note(self.sid, "a b", "")
        self.assertEqual(self.notes(), [("a b", "")])
        first = self.db.list_student_notes(self.sid)[0]
        self.db.save_typed_note(self.sid, "", "")
        self.assertEqual(self.notes(), [("", "")])
        self.db.conn.execute("UPDATE student_notes SET written_at = '2020-01-01 10:00'")
        self.db.save_typed_note(self.sid, "again", "")
        again = self.db.list_student_notes(self.sid)
        self.assertEqual((len(again), again[0]["id"]), (1, first["id"]))
        self.assertNotEqual(again[0]["written_at"][:4], "2020")

    def test_the_draft_closes_above_the_next_recorded_session_and_a_new_one_begins(self):
        """Catches: the text staying in the field after its session was recorded, closing for a
        session with nothing recorded, closing twice, or the next typing landing in the closed chunk."""
        self.db.save_typed_note(self.sid, "typed before", "")
        self.db.add_meeting(self.sid, meeting_at="2999-02-01 16:30")       # nothing recorded yet
        self.assertFalse(self.db.settle_student_notes(self.sid))
        mid = self.db.add_meeting(self.sid, meeting_at="2999-02-03 16:30", notes="the session")
        self.assertTrue(self.db.settle_student_notes(self.sid))
        self.assertEqual(self.notes(), [("typed before", "2999-02-03 16:30")])
        self.assertFalse(self.db.settle_student_notes(self.sid))
        self.db.save_typed_note(self.sid, "typed after", "")
        self.assertEqual(self.notes(), [("typed before", "2999-02-03 16:30"), ("typed after", "")])
        self.db.delete_meeting(mid)                    # the chunk stays where it was put
        self.assertEqual(self.notes()[0], ("typed before", "2999-02-03 16:30"))

    def test_the_field_shows_the_same_draft_whatever_the_order_two_computers_made_them_in(self):
        """Catches: the shown draft depending on row ids (the two computers would disagree)."""
        a = {"id": 1, "written_at": "2026-12-01 10:00", "text": "b", "placed_at": ""}
        b = {"id": 2, "written_at": "2026-12-01 10:00", "text": "a", "placed_at": ""}
        c = {"id": 3, "written_at": "2026-11-01 10:00", "text": "z", "placed_at": ""}
        self.assertEqual(note_chunks.field_draft([a, b, c])["text"], "b")
        self.assertEqual(note_chunks.field_draft([c, b, a])["text"], "b")
        self.assertIsNone(note_chunks.field_draft([]))

    def test_deleting_a_student_deletes_their_typed_notes_and_nobody_elses(self):
        """Catches: typed notes left behind for a student who is gone, or taken with another's."""
        other = self.db.add_student(name="Made-up Other")
        self.db.save_typed_note(self.sid, "mine", "")
        self.db.save_typed_note(other, "theirs", "")
        self.db.delete_student(self.sid)
        self.assertEqual([n["text"] for n in self.db.list_student_notes(other)], ["theirs"])
        self.assertEqual(self.db.conn.execute("SELECT COUNT(*) FROM student_notes").fetchone()[0], 1)

    def test_the_dated_titles_and_the_line_above_the_field(self):
        """Catches: a chunk heading without its day, or a field line that does not say since when."""
        self.assertEqual(note_chunks.typed_title({"written_at": "2026-12-09 17:00"}), "Notes written Wed 9 Dec 2026")
        self.assertIn("Wed 9 Dec 2026", note_chunks.field_title("2026-12-09 17:00"))
        self.assertIn("just type", note_chunks.field_title(None))
