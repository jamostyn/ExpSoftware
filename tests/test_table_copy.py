"""Copying the app's lists as tables and pasting tables into plain boxes (student_organizer/table_copy.py).
No window: the Tk side (widgets.Table, ScrolledText) only hands rows and clipboard text to these."""

import unittest
from unittest import mock

from student_organizer import table_copy, widgets
from tests.helpers import new_tk_root


class TableCopy(unittest.TestCase):
    def tearDown(self):
        table_copy.use_table_format(None)

    def test_rows_copy_as_a_table_with_bold_headings_for_a_document(self):
        """Catches: a copied list pasting into Word or Docs as loose text, headings that don't
        stand out, empty cells (None) pasted as the word None, or a spreadsheet's paste not
        landing one value per cell."""
        copy = table_copy.flavours(["Name", "Year"], [["Ana", None], ["Ben", 2027]])
        self.assertEqual(copy["plain"], "Name\tYear\nAna\t\nBen\t2027")
        self.assertIn("<table", copy["html"])
        self.assertIn("Name", copy["rtf"])
        self.assertTrue(table_copy.table_of(["Name"], [["Ana"]]).rows[0][0].bold)
        self.assertEqual(table_copy.table_of(None, [["Ana"]]).header_rows, 0)

    def test_copied_rows_follow_the_dev_setting_and_a_bad_one_means_a_document(self):
        """Catches: lists ignoring the table format chosen in dev mode, or a broken setting
        stopping the copy."""
        table_copy.use_table_format(lambda: "spreadsheet")
        self.assertIsNone(table_copy.flavours(None, [["a", "b"]])["rtf"])
        table_copy.use_table_format(lambda: 1 / 0)
        self.assertEqual(table_copy.table_copy_format(), table_copy.DEFAULT_COPY_FORMAT)

    def test_a_table_pasted_into_a_plain_box_becomes_tab_separated_text(self):
        """Catches: a table from a web page or Word pasted into a small plain box as one cell per
        line (or lost), or ordinary text changed on the way in."""
        html = "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
        self.assertEqual(table_copy.plain_paste(html, "A\nB\n1\n2"), "A\tB\n1\t2")
        self.assertEqual(table_copy.plain_paste(None, "A | B\n|---|---|\n1 | 2"), "A\tB\n1\t2")
        self.assertEqual(table_copy.plain_paste("<p>Just <b>words</b></p>", "Just words\twith a tab"),
                         "Just words\twith a tab")
        self.assertEqual(table_copy.plain_paste(None, None), "")


class InTheWindow(unittest.TestCase):
    """The Tk side, hidden (never shown, so no events are sent: the handlers are called)."""

    def setUp(self):
        self.root = new_tk_root()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_lists_copy_the_selected_row_or_the_whole_table_with_headings(self):
        """Catches: Cmd/Ctrl+C on a list copying nothing, Copy whole table leaving out the
        headings, the formatted versions not handed to the clipboard, or a refused formatted
        copy leaving the clipboard empty instead of the plain text."""
        table = widgets.Table(self.root, [("a", "Name", 60), ("b", "Year", 60)])
        table.load([(1, ("Ana", "")), (2, ("Ben", 2027))])
        self.assertIn("<<Copy>>", table.tree.bind())
        self.assertEqual([table.copy_menu.entrycget(i, "label") for i in (0, 1)],
                         ["Copy row", "Copy whole table"])
        with mock.patch.object(widgets, "write_clipboard") as put:
            table.select(2)
            table.copy_rows(table.tree.selection())
            table.copy_menu.invoke(1)
        (_, row), first = put.call_args_list[0].args, put.call_args_list[0].kwargs
        self.assertEqual(row, "Ben\t2027")
        self.assertIn("<table", first["html"])
        self.assertEqual(put.call_args_list[1].args[1], "Name\tYear\nAna\t\nBen\t2027")
        with mock.patch.object(table, "clipboard_clear"), mock.patch.object(table, "clipboard_append") as plain:
            first["on_done"](False)
        plain.assert_called_once_with("Ben\t2027")
        self.assertEqual(table.copied.label.cget("text"), "Copied")
        self.assertEqual(table.copied.label.grid_info()["row"], 2)     # under the table and its bars

    def test_a_table_pasted_into_a_plain_box_goes_in_tab_separated(self):
        """Catches: Cmd/Ctrl+V or the Paste button in a small plain box pasting a table as one
        cell per line, or a read-only box taking pastes."""
        box = widgets.ScrolledText(self.root)
        self.assertIn("<<Paste>>", box.text.bind())
        self.assertNotIn("<<Paste>>", widgets.ScrolledText(self.root, readonly=True).text.bind())
        html = "<table><tr><td>A</td><td>B</td></tr><tr><td>1</td><td>2</td></tr></table>"
        with mock.patch.object(widgets, "read_clipboard_html", return_value=html), \
                mock.patch.object(box, "clipboard_get", return_value="A\nB\n1\n2"):
            box.paste_clipboard()
        self.assertEqual(box.get(), "A\tB\n1\t2")


if __name__ == "__main__":
    unittest.main()
