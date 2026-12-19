"""Mouse wheel and Mac trackpad scrolling: every list, text box and scrolling area goes through the shared
scroll part (Tk 9 on a Mac sends two-finger scrolling as <TouchpadScroll>, which a wheel-only binding
ignores), and the scrolling area keeps leaving the wheel to what scrolls by itself.

The window tests show a small window, so they run on GitHub's machines only.
"""

import os
import re
import tkinter
import unittest
from pathlib import Path
from tkinter import ttk
from unittest import mock

from student_organizer import scroll_body, shared_parts
from student_organizer.scroll_body import ScrollBody, keeps_own_wheel
from tests.helpers import ON_GITHUB

PACKAGE = Path(__file__).resolve().parent.parent / "student_organizer"
# What makes a widget that scrolls; each needs its own scroll.add (an area of its own, so the innermost wins).
SCROLLERS = re.compile(r"\b(?:tk\.Text|tk\.Listbox|ttk\.Treeview|tk\.Canvas)\(")
OWN_BINDINGS = ("<MouseWheel>", "<TouchpadScroll>", "<Button-4>", "<Button-5>")


class EveryAreaUsesTheSharedPart(unittest.TestCase):
    def test_no_file_binds_the_wheel_itself(self):
        """Catches: a list or box given its own wheel binding again, which Mac trackpad gestures never reach."""
        for path in sorted(PACKAGE.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            for event in OWN_BINDINGS:
                with self.subTest(file=path.name, event=event):
                    self.assertNotIn(f'"{event}"', text)

    def test_every_scrolling_widget_is_added(self):
        """Catches: a new list, text box or canvas that scrolls with the wheel bar but not with a trackpad
        (or, inside a scrolling form, scrolls the form as well)."""
        for path in sorted(PACKAGE.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            made = len(SCROLLERS.findall(text))
            with self.subTest(file=path.name):
                self.assertGreaterEqual(text.count("scroll.add("), made, "a scrolling widget without scroll.add")

    def test_the_app_uses_its_shipped_copy(self):
        """Catches: the part loaded from somewhere the built app doesn't have."""
        self.assertEqual(shared_parts.scroll.__name__, "workspace_shared.scroll")


class ScrollBodyLeavesTheWheel(unittest.TestCase):
    def test_what_scrolls_by_itself_keeps_the_wheel(self):
        """Catches: the form scrolling as well as the list, text or drop-down under the pointer, or the
        form not scrolling over its own background, a label or an entry."""
        for own in ("Text", "Treeview", "Listbox", "TCombobox", "Canvas"):
            self.assertTrue(keeps_own_wheel(own, False), own)
        self.assertFalse(keeps_own_wheel("Canvas", True))       # the area's own canvas
        for other in ("TEntry", "TLabel", "TFrame", "TCheckbutton", None):
            self.assertFalse(keeps_own_wheel(other, False), other)


def _touchpad(dy: int) -> int:
    """%D of a <TouchpadScroll> with no sideways move (y in the low 16 bits, as Tk packs it)."""
    return dy & 0xFFFF


@unittest.skipUnless(ON_GITHUB, "GitHub only: shows a real window")
class RealScrolling(unittest.TestCase):
    def setUp(self):
        from workspace_shared import tk_test_support
        with mock.patch.dict(os.environ, {tk_test_support.GATE: "1"}):
            self.root = tk_test_support.new_root(self, shown=True)
        self.tk9 = self.root.tk.call("info", "patchlevel").startswith("9")

    def show(self):
        from tests import window_checks as wc
        self.assertTrue(wc.resize_to(self.root, 320, 200), f"the window did not settle: {wc.why(self.root)}")

    def scroll_over(self, widget, event="<MouseWheel>", delta=-120, body=None):
        """Send one wheel or trackpad event as if the pointer were over widget's top-left corner.

        What is under the pointer is pinned: the shown root is see-through (alpha 0) and Windows' own
        lookup skips see-through windows, so a real lookup would find nothing there."""
        rx, ry = widget.winfo_rootx() + 4, widget.winfo_rooty() + 4
        under = mock.patch.object(tkinter.Misc, "winfo_containing", lambda *_a, **_k: widget)
        with under:
            widget.event_generate(event, delta=delta, x=4, y=4, rootx=rx, rooty=ry, when="now")
            self.root.update_idletasks()

    def form(self):
        body = ScrollBody(self.root, ask_height=150)
        body.pack(fill="both", expand=True)
        combo = ttk.Combobox(body.inner, values=["one", "two"])
        combo.grid(row=0, column=0, sticky="w")
        entries = [ttk.Entry(body.inner) for _ in range(40)]
        for row, entry in enumerate(entries, start=1):
            entry.grid(row=row, column=0, sticky="w")
        self.show()
        return body, combo, entries

    def test_wheel_and_trackpad_scroll_a_form(self):
        """Catches: the form's wheel lost in the move to the shared part, or trackpad gestures not reaching it."""
        body, _combo, entries = self.form()
        self.scroll_over(entries[1], body=body)
        self.assertGreater(body.canvas.yview()[0], 0, "the wheel did not scroll the form")
        if self.tk9:
            body.canvas.yview_moveto(0)
            self.scroll_over(entries[1], "<TouchpadScroll>", _touchpad(-3 * scroll_body.LINE_PIXELS), body=body)
            self.assertGreater(body.canvas.yview()[0], 0, "a trackpad gesture did not scroll the form")

    def test_a_drop_down_in_a_form_keeps_the_wheel(self):
        """Catches: the form scrolling away while the pointer is over a drop-down (the old rule)."""
        body, combo, _entries = self.form()
        self.scroll_over(combo, body=body)
        self.assertEqual(body.canvas.yview()[0], 0)
        self.scroll_over(_entries[1], body=body)      # the same event beside it does scroll
        self.assertGreater(body.canvas.yview()[0], 0)

    def test_a_text_box_in_a_form_scrolls_alone(self):
        """Catches: the text box and the form around it both scrolling (the innermost area must win)."""
        from student_organizer.widgets import ScrolledText
        body = ScrollBody(self.root, ask_height=150)
        body.pack(fill="both", expand=True)
        box = ScrolledText(body.inner, height=4, width=20)
        box.grid(row=0, column=0)
        box.set("\n".join(f"line {n}" for n in range(60)))
        for row in range(1, 30):
            ttk.Label(body.inner, text=f"label {row}").grid(row=row, column=0)
        self.show()
        self.scroll_over(box.text, body=body)
        self.assertGreater(box.text.yview()[0], 0, "the text box did not scroll")
        self.assertEqual(body.canvas.yview()[0], 0, "the form scrolled too")

    def test_a_button_set_in_a_page_scrolls_the_page(self):
        """Catches: the Notes page stopping under the pointer when it comes over a session's buttons."""
        from student_organizer.widgets import ScrolledText
        page = ScrolledText(self.root, height=6, width=30)
        page.pack(fill="both", expand=True)
        button = ttk.Button(page.text, text="Edit session")
        page.text.window_create("1.0", window=button)
        page.text.insert("end", "\n" + "\n".join(f"line {n}" for n in range(80)))
        self.show()
        self.scroll_over(button)
        self.assertGreater(page.text.yview()[0], 0, "the wheel over a button did not scroll the page")
        if self.tk9:
            page.text.yview_moveto(0)
            self.root.update_idletasks()
            self.scroll_over(button, "<TouchpadScroll>", _touchpad(-60))
            self.assertGreater(page.text.yview()[0], 0, "a gesture over a button did not scroll the page")


if __name__ == "__main__":
    unittest.main()
