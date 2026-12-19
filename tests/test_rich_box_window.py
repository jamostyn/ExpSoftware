"""rich_box and paste_choice.ask with a real (hidden) Tk window.

Skipped unless the environment variable WS_WINDOW_TESTS=1 is set, and always in the
agent sandbox (SANDBOX_RUNTIME), which can't start Tk. Nothing is ever shown: the root is
withdrawn, the paste question stays hidden under it, the clipboard reading and writing
of the shared part are replaced (the real clipboard is test_clipboard's job), and no
events are sent to unshown widgets (Tk 9 on a Mac drops them): methods are called.

A project that uses rich_box copies this file next to its own tests (with the shared
parts, like test_clipboard.py) and turns it on in its GitHub workflow's macos-latest and
windows-latest jobs:

    - name: Shared rich text box window tests
      env:
        WS_WINDOW_TESTS: "1"
      run: python -m unittest tests.test_rich_box_window -v

Its import line is the only one to change if the project keeps the parts elsewhere.
"""
import gc
import os
import unittest
from unittest import mock

from workspace_shared import paste_choice, rich_box, rich_text, tables

HTML = ("<p>Before</p><table><tr><th>Name</th><th>Score</th></tr><tr><td>Ann</td>"
        "<td>12</td></tr><tr><td>Bo</td><td>7</td></tr><tr><td>Cy</td><td>3</td></tr>"
        "</table><p>After</p>")
ON = os.environ.get("WS_WINDOW_TESTS") == "1" and not os.environ.get("SANDBOX_RUNTIME")


def new_root():
    import tkinter as tk
    try:
        root = tk.Tk()
    except tk.TclError as err:
        raise unittest.SkipTest(f"no Tk here: {err}")
    root.withdraw()
    return root


def destroy_on_main_thread(case, root):
    """End a test's root window and free its leftovers on this (the main) thread. Left alone, a
    background thread started by a later test can end up freeing them, and Tcl aborts the whole run
    ("async handler deleted by the wrong thread", exit 134 on a Mac). Cleanups run last-in
    first-out, so the collection is added first and runs last."""
    case.addCleanup(gc.collect)
    case.addCleanup(root.destroy)


@unittest.skipUnless(ON, "window test: set WS_WINDOW_TESTS=1 (never in the sandbox)")
class BoxTest(unittest.TestCase):
    def setUp(self):
        self.root = new_root()
        destroy_on_main_thread(self, self.root)
        self.asked = []
        self.copied = []
        self.answer = paste_choice.TABLE

    def box(self, **kw):
        def ask(box, table):
            self.asked.append(table)
            return self.answer
        kw.setdefault("ask_paste", ask)
        b = rich_box.RichText(self.root, on_copied=self.copied.append, **kw)
        b.pack()
        return b

    def paste(self, box, html=HTML, plain="x"):
        with mock.patch.object(rich_box.clipboard, "read_html", return_value=html), \
                mock.patch.object(type(box), "_clipboard_plain", return_value=plain):
            box.paste_clipboard()

    def test_table_paste_asks_once_and_keeps_text_and_table(self):
        b = self.box()
        self.paste(b)
        self.assertEqual(len(self.asked), 1)
        runs = b.get_runs()
        self.assertTrue(any("table:1" in tags for _, tags in runs))
        self.assertIn("Before", b.get())
        self.assertIn("Name\tScore", b.get())

    def test_table_lines_get_tab_stops_no_wrap_header_shade_and_stripes(self):
        b = self.box()
        self.paste(b)
        self.assertNotEqual(str(b.text.tag_cget("table:1", "tabs")), "")
        self.assertEqual(str(b.text.tag_cget("table:1", "wrap")), "none")
        self.assertEqual(str(b.text.tag_cget("th", "background")), rich_box.HEADER_BG)
        self.assertTrue(b.text.tag_ranges(rich_box.STRIPE_TAG))
        self.assertNotIn(rich_box.STRIPE_TAG, b.stored())

    def test_a_longer_cell_moves_the_tab_stop(self):
        b = self.box()
        b.set_runs(paste_choice.apply("table", tables.from_tsv("a\tb\nc\td")))
        before = b.text.tag_cget("table:1", "tabs")
        b.text.insert("1.1", "a much longer first cell")   # typed text takes the row's tags
        b.layout_tables()
        self.assertTrue(any(t.startswith("table:") for t in b.text.tag_names("1.5")))
        self.assertNotEqual(str(b.text.tag_cget("table:1", "tabs")), str(before))

    def test_cancel_pastes_nothing(self):
        self.answer = paste_choice.CANCEL
        b = self.box()
        self.paste(b)
        self.assertEqual(b.get(), "")

    def test_small_box_never_asks_and_gets_tab_text(self):
        b = self.box(ask_tables=False)
        self.paste(b, html="", plain="a\tb\nc\td")
        self.assertEqual(self.asked, [])
        self.assertIn("a\tb", b.get())
        self.assertFalse(any(t.startswith("table:") for _, tags in b.get_runs() for t in tags))

    def test_second_table_gets_its_own_number(self):
        b = self.box()
        self.paste(b, html="", plain="a\tb\nc\td")
        b.text.mark_set("insert", "end")
        self.paste(b, html="", plain="e\tf\ng\th")
        numbers = {t for _, tags in b.get_runs() for t in tags if t.startswith("table:")}
        self.assertEqual(numbers, {"table:1", "table:2"})

    def test_copy_writes_html_through_shared_clipboard_with_format(self):
        b = self.box(table_copy_format=lambda: "email")
        self.paste(b)
        b.text.tag_add("sel", "1.0", "end-1c")
        calls = []
        with mock.patch.object(rich_box.clipboard, "write",
                               side_effect=lambda w, plain, html, rtf, on_done: (
                                   calls.append((plain, html, rtf)), on_done(True))):
            self.assertTrue(b.copy_selection())
        plain, html, rtf = calls[0]
        self.assertIn("<table", html)
        self.assertIn("background-color:#f2f2f2", html)   # the email table style
        self.assertIn("Name  Score", plain)
        self.assertIsNone(rtf)
        self.assertEqual(self.copied, [True])

    def test_plain_selection_copied_by_tk_and_reported(self):
        b = self.box()
        b.set("hello")
        b.text.tag_add("sel", "1.0", "1.5")
        with mock.patch.object(rich_box.clipboard, "write") as write:
            self.assertTrue(b.copy_selection())
        write.assert_not_called()
        self.assertEqual(self.root.clipboard_get(), "hello")
        self.assertEqual(self.copied, [True])

    def test_nothing_selected_copies_nothing(self):
        b = self.box()
        b.set("hello")
        self.assertFalse(b.copy_selection())

    def test_readonly_box_shows_tables_and_copies(self):
        b = self.box(readonly=True)
        b.set_runs(rich_text.from_html(HTML))
        self.assertEqual(str(b.text.tag_cget(rich_box.STRIPE_TAG, "background")),
                         rich_box.READONLY_STRIPE_BG)
        b.text.tag_add("sel", "1.0", "end-1c")
        with mock.patch.object(rich_box.clipboard, "write",
                               side_effect=lambda *a, on_done: on_done(True)):
            self.assertTrue(b.copy_selection())

    def test_toolbar_builds_with_the_apps_button_extra(self):
        b = self.box()
        bar = rich_box.toolbar(self.root, b, button_extra=2)
        self.assertEqual(int(str(bar.buttons["B"].cget("width"))), -3)


def win_bool(win, value) -> bool:
    return bool(win.tk.getboolean(value))


def close_all(root):
    import tkinter as tk
    for w in root.winfo_children():
        if isinstance(w, tk.Toplevel):
            w.destroy()


@unittest.skipUnless(ON, "window test: set WS_WINDOW_TESTS=1 (never in the sandbox)")
class AskTest(unittest.TestCase):
    def test_hidden_parent_returns_the_clicked_key(self):
        import tkinter as tk
        root = new_root()
        destroy_on_main_thread(self, root)
        seen = {}

        def click():
            wins = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]
            try:
                seen["labels"] = [str(b.cget("text")) for b in wins[0].buttons.values()]
                seen["resizable"] = [win_bool(wins[0], x) for x in
                                     wins[0].tk.splitlist(wins[0].resizable())]
                wins[0].buttons["spaced"].invoke()
            finally:
                close_all(root)   # a failure above must end the wait, not hang it
        root.after(50, click)
        key = paste_choice.ask(root, tables.from_tsv("a\tb\nc\td"))
        self.assertEqual(key, "spaced")
        self.assertEqual(seen["labels"], [label for _, label in paste_choice.options(None)])
        self.assertEqual(seen["resizable"], [False, False])

    def test_closing_without_a_click_is_cancel(self):
        import tkinter as tk
        root = new_root()
        destroy_on_main_thread(self, root)

        def close():
            try:
                win = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][0]
                win.tk.call(win.protocol("WM_DELETE_WINDOW"))
            finally:
                close_all(root)
        root.after(50, close)
        self.assertEqual(paste_choice.ask(root, tables.from_tsv("a\tb\nc\td")), "cancel")


if __name__ == "__main__":
    unittest.main()
