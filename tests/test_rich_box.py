"""The app's formatted text box (student_organizer/rich_box.py: the shared box with the app's own
pieces), in a hidden window. The shared box's table tests: tests/test_rich_box_window.py."""

import tkinter as tk
import unittest
from unittest import mock

from student_organizer import rich_box
from student_organizer.shared_parts import rich_text
from tests.helpers import new_tk_root


class Box(unittest.TestCase):
    def setUp(self):
        self.root = new_tk_root()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.box = rich_box.RichText(self.root)
        self.text = self.box.text

    def type(self, s, where="insert"):
        """What a key press does: Tk inserts the character with no tags of its own."""
        for ch in s:
            self.text.insert(where, ch)

    def style_at(self, index):
        return rich_text.style_of([t for t in self.text.tag_names(index) if rich_text.is_style_tag(t)])

    def select(self, start, end):
        self.text.tag_remove("sel", "1.0", "end")
        self.text.tag_add("sel", start, end)

    def test_formatting_survives_being_put_in_and_taken_out(self):
        """Catches: formatting lost (or changed) between showing saved text and saving
        it again, including fonts with spaces in their names."""
        runs = [("Title", ("after:6", "font:Times New Roman:14:b")), ("\n", ("after:6",)),
                ("plain ", ()), ("red", ("color:#c00000",))]
        self.box.set_runs(runs)
        self.assertEqual(self.box.get_runs(), rich_text.merge(runs))
        self.assertEqual(self.box.get(), "Title\nplain red")
        self.assertEqual(rich_text.load(self.box.stored(), self.box.get()), rich_text.merge(runs))

    def test_typing_continues_the_format_it_is_typed_into(self):
        """Catches: typed text coming out plain after bold text, or a new line typed at
        the start of a heading losing the heading's look."""
        self.box.set_runs([("Bold", ("font:::b",)), ("\n", ()), ("Head", ("after:6", "font::14:b"))])
        self.text.mark_set("insert", "1.4")
        self.type("er")
        self.assertEqual(self.box.get_runs()[0], ("Bolder", ("font:::b",)))
        self.text.mark_set("insert", "2.0")
        self.type("A ")
        self.assertEqual(self.style_at("2.0"), {"size": 14, "b": True, "after": 6})

    def test_bold_italic_underline_on_a_selection_and_off_again(self):
        """Catches: B / I / U not applying to the selected words, one change undoing
        another (bold then italic must give both), or a second press not undoing it."""
        self.box.set_runs([("one two three", ())])
        self.select("1.4", "1.7")
        self.box.toggle("b")
        self.box.toggle("i")
        self.assertEqual(self.style_at("1.5"), {"b": True, "i": True})
        self.assertEqual(self.style_at("1.0"), {})
        self.box.toggle("b")
        self.assertEqual(self.style_at("1.5"), {"i": True})
        self.box.toggle("u")
        self.assertEqual(self.style_at("1.5"), {"i": True, "u": True})

    def test_bold_with_nothing_selected_applies_to_what_is_typed_next(self):
        """Catches: Cmd/Ctrl+B with nothing selected doing nothing (or bolding the text
        around the cursor)."""
        self.box.set_runs([("plain", ())])
        self.text.mark_set("insert", "end-1c")
        self.box.toggle("b")
        self.type(" loud")
        self.assertEqual(self.box.get_runs(), [("plain", ()), (" loud", ("font:::b",))])

    def test_bigger_smaller_and_plain(self):
        """Catches: A+ / A- skipping sizes or getting stuck, or Plain leaving formatting."""
        self.box.set_runs([("word", ("font:::b", "u"))])
        self.select("1.0", "1.4")
        self.box.resize(+1)
        self.assertEqual(self.style_at("1.0"), {"size": 11, "b": True, "u": True})
        self.box.resize(-1)
        self.box.resize(-1)
        self.assertEqual(self.style_at("1.0")["size"], 9)
        self.box.plain_style()
        self.assertEqual(self.box.get_runs(), [("word", ())])

    def test_bullet_list_on_and_off(self):
        """Catches: the list button missing a selected line, adding a second bullet, or
        leaving the indent behind when switched off."""
        self.box.set_runs([("first\nsecond\nthird", ())])
        self.select("1.2", "2.3")
        self.box.toggle_bullets()
        self.assertEqual(self.box.get(), "• first\n• second\nthird")
        self.assertEqual(self.style_at("2.3").get("indent"), 1)
        self.select("1.0", "2.4")
        self.box.toggle_bullets()
        self.assertEqual(self.box.get(), "first\nsecond\nthird")
        self.assertEqual(self.box.get_runs(), [("first\nsecond\nthird", ())])

    def test_pasting_formatted_text_replaces_the_selection(self):
        """Catches: Paste ignoring the clipboard's formatting, pasting beside the
        selection instead of over it, or the box's own plain paste also running."""
        self.box.set_runs([("keep REPLACE keep", ())])
        self.select("1.5", "1.12")
        self.text.mark_set("insert", "1.12")
        with mock.patch.object(rich_box.shared_box.clipboard, "read_html", return_value="<b>new</b>"):
            self.box.paste_clipboard()
        self.assertEqual(self.box.get_runs(), [("keep ", ()), ("new", ("font:::b",)),
                                               (" keep", ())])

    def test_paste_without_formatting_falls_back_to_plain_text(self):
        """Catches: copying plain text (no HTML on the clipboard) pasting nothing."""
        self.box.set_runs([("Bold", ("font:::b",))])
        self.text.mark_set("insert", "end-1c")
        with mock.patch.object(rich_box.shared_box.clipboard, "read_html", return_value=""), \
                mock.patch.object(type(self.box), "_clipboard_plain", return_value=" too"):
            self.box.paste_clipboard()
        self.assertEqual(self.box.get_runs(), [("Bold too", ("font:::b",))])

    def test_the_paste_key_uses_the_formatted_paste_once(self):
        """Catches: Cmd/Ctrl+V pasting plain text (Tk's own paste) or pasting twice."""
        self.assertIn("_on_paste", self.text.bind("<<Paste>>"))
        with mock.patch.object(rich_box.shared_box.clipboard, "read_html", return_value="<i>x</i>"), \
                mock.patch.object(type(self.box), "_clipboard_plain", return_value="x"):
            self.assertEqual(self.box._on_paste(), "break")   # stops Tk's own paste
        self.assertEqual(self.box.get_runs(), [("x", ("font:::i",))])

    def test_read_only_box_shows_plain_text_when_formatting_is_stale(self):
        """Catches: a preview showing old formatted text after the plain text changed."""
        shown = rich_box.RichText(self.root, readonly=True)
        stored = rich_text.dump([("Old", ("font:::b",))])
        shown.set_stored("New", stored, before=[("Heading\n", ())])
        self.assertEqual(shown.get(), "Heading\nNew")
        shown.set_stored("Old", stored)
        self.assertEqual(shown.get_runs(), [("Old", ("font:::b",))])

    def test_tks_own_quiet_failures_do_not_close_the_app(self):
        """Catches: the app closing when Save is clicked after pasting (2026-12-09). Tk's
        built-in key and focus handling asks the box for a selection that isn't there
        and expects a quiet failure; through a Python stand-in, Python kept that failure
        and raised it from the event loop, which ended the app."""
        w = str(self.text)
        self.assertEqual(self.root.tk.eval(f"catch {{{w} get sel.first sel.last}}"), "1")
        self.root.after(10, self.root.quit)
        self.root.mainloop()       # raised TclError before the fix; window stays hidden

    def test_typing_after_a_font_with_spaces_keeps_it(self):
        """Catches: typed text losing a font whose name has spaces (the tags are passed
        to Tk as a list, so a space must not split one tag in two)."""
        self.box.set_runs([("Serif", ("font:Times New Roman:12:",))])
        self.text.mark_set("insert", "end-1c")
        self.type("!")
        self.assertEqual(self.box.get_runs(), [("Serif!", ("font:Times New Roman:12:",))])

    def test_every_tag_has_a_look(self):
        """Catches: a kind of formatting that is saved but never drawn."""
        for tag in ("font:Arial:14:bim", "u", "s", "color:#c00000", "before:6", "after:6",
                    "indent:2", "align:center"):
            with self.subTest(tag=tag):
                self.assertTrue(rich_box.tag_options(tag))


    def test_copied_note_shows_under_the_text_never_over_it_and_goes_again(self):
        """Catches: copying with no visible answer (also when the clipboard refused), the note laid
        over the text or scrollbar, or a note that never goes away."""
        self.assertIs(self.box._on_copied.__func__, rich_box.RichText.show_copied)
        self.box.show_copied(False)
        note = self.box.copied.label
        self.assertEqual(note.cget("text"), "Couldn't copy")
        self.assertEqual(note.grid_info()["row"], 1)        # the text and scrollbar are row 0
        self.box.show_copied(True)
        self.assertIs(self.box.copied.label, note)          # one note, its words changed
        self.assertEqual(note.cget("text"), "Copied")
        self.box.copied.hide()
        self.assertEqual(note.grid_info(), {})


if __name__ == "__main__":
    unittest.main()
