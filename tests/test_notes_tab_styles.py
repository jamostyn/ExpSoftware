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


if __name__ == "__main__":
    unittest.main()
