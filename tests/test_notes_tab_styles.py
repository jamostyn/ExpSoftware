"""The Notes page's tag set-up, run against a fake text box (no Tk): every tag is configured
with each option once. Made-up data only."""

import unittest
from unittest import mock

from student_organizer import notes_tab


class FakeText:
    def __init__(self):
        self.tags = {}

    def configure(self, **kw):
        pass

    def tag_configure(self, tag, **kw):    # a name given twice is a TypeError here, as in Tk
        self.tags[tag] = kw

    def tag_raise(self, *a):
        pass

    def bind(self, *a, **kw):
        pass


class Styles(unittest.TestCase):
    def test_style_page_configures_every_tag_without_repeating_an_option(self):
        """Catches: a tag given the same option twice (the sub-heading's foreground),
        which only failed in a really shown window."""
        text = FakeText()
        fake_self = mock.MagicMock()
        fake_self.page.text = text
        with mock.patch.object(notes_tab.ttk, "Style") as style:
            style.return_value.lookup.return_value = "#eeeeee"
            notes_tab.NotesTab._style_page(fake_self)
        self.assertEqual(text.tags[notes_tab.SUB]["foreground"], notes_tab.MUTED)
        self.assertEqual(text.tags[notes_tab.NOTE]["foreground"], notes_tab.TEXT_FG)

    def test_cursor_in_field_is_zero_at_the_start_and_counts_typed_characters(self):
        """Catches: a page made again while the cursor sits at the start of the field crashing
        (Tk's count gives None, not 0, there)."""
        class Box:
            def __init__(self, inside, typed):
                self.inside, self.typed = inside, typed

            def compare(self, *a):
                return self.inside

            def get(self, *a):
                return self.typed

            def count(self, *a):
                return None

        self.assertEqual(notes_tab.cursor_in_field(Box(True, "")), 0)
        self.assertEqual(notes_tab.cursor_in_field(Box(True, "abc")), 3)
        self.assertIsNone(notes_tab.cursor_in_field(Box(False, "")))


if __name__ == "__main__":
    unittest.main()
