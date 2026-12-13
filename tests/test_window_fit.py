"""How windows get their smallest size: the parts that need no window.

The window checks themselves (every control inside, nothing overlapping, at each window's
smallest size) are in `test_shown_windows.py`; they need real windows and run only on GitHub.
"""

import ast
import unittest

from student_organizer.scroll_body import arrange
from student_organizer.window_fit import SASH_ROOM, paned_need, sash_limits
from tests.helpers import PROJECT_ROOT
from tests.window_checks import FINDINGS_SHOWN, LOOP_RETURNS, SizeChanges, report

PACKAGE = PROJECT_ROOT / "student_organizer"


class DividerLimits(unittest.TestCase):
    def test_a_divider_keeps_room_for_the_panes_on_both_sides(self):
        """Catches: a divider that can be dragged until the pane before it, or the panes after
        it, are smaller than their controls (the button row vanishing)."""
        (low, high), = sash_limits([300, 500], 1000)
        self.assertEqual((low, high), (300, 1000 - 500 - SASH_ROOM))

    def test_each_divider_counts_every_pane_and_divider_around_it(self):
        """Catches: the second of three panes being allowed to squash the first or third."""
        first, second = sash_limits([100, 200, 50], 600)
        self.assertEqual(first, (100, 600 - 250 - 2 * SASH_ROOM))
        self.assertEqual(second, (300 + SASH_ROOM, 600 - 50 - SASH_ROOM))

    def test_when_there_is_not_enough_room_the_earlier_panes_keep_theirs(self):
        """Catches: limits that cross (low above high) in a window too small for everything,
        which would make the divider jump back and forth."""
        (low, high), = sash_limits([400, 400], 500)
        self.assertEqual((low, high), (400, 400))


    def test_a_divided_area_at_its_smallest_size_has_room_for_every_pane(self):
        """Catches: a smallest size that forgets a pane or a divider, so the limits cross and
        the last pane is cut off even though the window is as big as it asked to be."""
        width, height = paned_need([100, 200, 50], [30, 80, 10])
        self.assertEqual(height, 80)
        for low, high in sash_limits([100, 200, 50], width):
            self.assertEqual(low, high)


class ScrollingArea(unittest.TestCase):
    BAR = 15

    def test_content_fills_the_room_and_scrolls_when_it_needs_more(self):
        """Catches: wide content cut off with no bar to reach it, or a bar when all fits."""
        self.assertEqual(arrange((315, 200), (250, 120), self.BAR, self.BAR), (300, 200, False))
        self.assertEqual(arrange((315, 200), (300, 500), self.BAR, self.BAR), (300, 500, False))
        self.assertEqual(arrange((315, 200), (301, 120), self.BAR, self.BAR), (301, 185, True))
        self.assertEqual(arrange((1, 1), (301, 120), self.BAR, self.BAR), (301, 120, False))


class FindingsReport(unittest.TestCase):
    def test_the_cause_comes_before_what_it_causes_on_every_tab(self):
        """Catches: the one row that is too wide being cut from a long list by all the parts
        around it, which are too wide because of it, on every tab."""
        around = [f"Tab {n}: TFrame .!book.!part{i} is 1x1, cut off from the 2x2 it needs"
                  for n in range(4) for i in range(FINDINGS_SHOWN)]
        row = "Tab 3: TFrame .!book.!part0.!row is 1x1, cut off from the 2x2 it needs"
        holder = "Tab 0: TNotebook .!book is 1x1, cut off from the 2x2 it needs"
        size = "Tab 2: its smallest size 9x9 is over the 5x5 a 6x6 screen has room for"
        lines = report([holder, *around, row, size]).splitlines()
        self.assertIn("83 problem(s) found, 23 different", lines[0])
        self.assertEqual(lines[1:3], [size, row])
        self.assertIn("(+3 more)", lines[3])
        self.assertEqual(lines[-1], "... and 3 more")


class LoopOrSlow(unittest.TestCase):
    """The message of a window that never settled (window_checks.settle)."""

    def test_a_loop_and_slow_work_are_told_apart(self):
        """Catches: a freeze (parts going back and forth between sizes) reported as slow work, or
        a long page that only keeps growing reported as a freeze."""
        loop, slow = SizeChanges(), SizeChanges()
        for n in range(LOOP_RETURNS + 2):
            loop.note(".!app.!page.!text", (300, 100 + 15 * (n % 2)))
            slow.note(".!app.!page", (300, 100 + 15 * n))
            slow.note(".!app.!page.!button", (80, 28))      # only moved down
            slow.idle()
        self.assertTrue(loop.summary(5).startswith("LOOP: "), loop.summary(5))
        self.assertIn("most app/page/text", loop.summary(5))
        self.assertTrue(slow.summary(5).startswith("SLOW, no loop seen: "), slow.summary(5))
        self.assertIn(f"{LOOP_RETURNS + 1} rounds", slow.summary(5))


class SizesComeFromOneModule(unittest.TestCase):
    def sources(self):
        return {p.name: p.read_text(encoding="utf-8") for p in PACKAGE.glob("*.py")}

    def test_nothing_else_types_in_a_smallest_size(self):
        """Catches: a window given a typed-in `minsize(...)` again (the old 900 x 560), which
        can be too big for a laptop or too small for the content."""
        offenders = [name for name, text in self.sources().items()
                     if name != "window_fit.py" and ".minsize(" in text]
        self.assertEqual(offenders, [])

    def test_every_window_class_gets_its_size_from_center_on(self):
        """Catches: a new dialog (a tk.Toplevel) that never calls center_on, so it has no
        smallest size and can be shrunk until its buttons hide (center_with_side calls center_on)."""
        missing = []
        for name, text in self.sources().items():
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.ClassDef) and any(
                        ast.unparse(base) == "tk.Toplevel" for base in node.bases):
                    source = ast.get_source_segment(text, node)
                    if "center_on(" not in source and "center_with_side(" not in source:
                        missing.append(f"{name}: {node.name}")
        self.assertEqual(missing, [])

    def test_window_fit_depends_on_no_window_code(self):
        """Catches: window_fit importing widgets or a dialog, which would make a loop
        (widgets and every dialog use window_fit)."""
        imported = {n.module for n in ast.walk(ast.parse(
            (PACKAGE / "window_fit.py").read_text(encoding="utf-8")))
            if isinstance(n, ast.ImportFrom) and n.level}
        self.assertLessEqual(imported, {"compat"})


if __name__ == "__main__":
    unittest.main()
