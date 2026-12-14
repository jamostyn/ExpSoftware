"""Formatted text: reading pasted HTML, storing it, and the clipboard readers
(student_organizer/richtext.py, compat.clipboard_html). All text here is made up."""

import os
import subprocess
import sys
import unittest
from unittest import mock

from student_organizer import compat, richtext
from student_organizer.richtext import dump, from_html, load, plain, style_of, tags_of
from tests.helpers import ON_GITHUB, needs_real_mac_apps


def styles(runs):
    """{text: style dict} for each run, to check what a piece of text looks like. Keys
    leave out the line breaks a run may end with."""
    return {text.strip("\n"): style_of(tags) for text, tags in runs}


# Shapes of HTML that real programs put on the clipboard (text made up).
GOOGLE_DOCS = (
    '<meta charset="utf-8"><b style="font-weight:normal;" id="docs-internal-guid-1">'
    '<p dir="ltr" style="line-height:1.38;margin-top:0pt;margin-bottom:0pt;">'
    '<span style="font-size:11pt;font-family:Arial,sans-serif;color:#000000;font-weight:700;">'
    'Session goals</span></p><br>'
    '<p dir="ltr" style="margin-top:0pt;margin-bottom:0pt;">'
    '<span style="font-size:11pt;font-family:Arial,sans-serif;color:#000000;font-weight:400;">'
    'Worked on </span><span style="font-size:11pt;font-family:Arial;font-style:italic;">'
    'made-up</span><span style="font-size:11pt;font-family:Arial;color:#1155cc;"> topics.'
    '</span></p></b>')
CHAT_ANSWER = ('<h3>Summary</h3>\n<p>We covered <strong>two</strong> things:</p>\n<ul>\n'
               '<li><p>First thing</p></li>\n<li>Second thing<ul><li>Detail</li></ul></li>\n'
               '</ul>\n<p>Next: <code>set 4</code>.</p>')
WORD_ON_WINDOWS = (
    '<html><head><style>p.MsoNormal, li.MsoNormal {margin:0in;margin-bottom:8.0pt;'
    'font-size:11.0pt;font-family:"Calibri",sans-serif;}</style></head><body>'
    'not copied<!--StartFragment--><p class=MsoNormal><b>Bold</b> and '
    '<span style="font-size:14.0pt;color:#C00000">big red</span></p>'
    '<p class=MsoNormal>Two&nbsp;&nbsp;spaces</p><!--EndFragment--></body></html>')
MAC_RTF_AS_HTML = ('<meta name="Generator" content="Cocoa HTML Writer"><style type="text/css">'
                   'p.p1 {margin: 0.0px 0.0px 0.0px 0.0px; font: 14.0px Helvetica}</style>'
                   '<p class="p1"><b>Bold</b> plain</p>\n<p class="p1">Next</p>')


class PastedHtml(unittest.TestCase):
    def test_google_docs_keeps_font_size_bold_italic_and_blank_line(self):
        """Catches: font, size, bold or italic from a Google Doc being lost; its
        'not bold' wrapper making everything bold; black text kept as a colour; or the
        empty line between paragraphs disappearing."""
        runs = from_html(GOOGLE_DOCS)
        self.assertEqual(plain(runs), "Session goals\n\nWorked on made-up topics.")
        got = styles(runs)
        self.assertEqual(got["Session goals"], {"family": "Arial", "size": 11, "b": True})
        self.assertEqual(got["Worked on "], {"family": "Arial", "size": 11})
        self.assertEqual(got["made-up"], {"family": "Arial", "size": 11, "i": True})
        self.assertEqual(got[" topics."]["color"], "#1155cc")

    def test_chat_answer_keeps_headings_lists_and_paragraph_space(self):
        """Catches: headings not standing out, lists losing their bullets or levels, or
        paragraphs running together (no space) / getting blank lines instead of space."""
        runs = from_html(CHAT_ANSWER)
        self.assertEqual(plain(runs), "Summary\nWe covered two things:\n• First thing\n"
                                      "• Second thing\n◦ Detail\nNext: set 4.")
        got = styles(runs)
        self.assertTrue(got["Summary"]["b"])
        self.assertGreater(got["Summary"]["size"], richtext.DEFAULT_SIZE)
        self.assertGreater(got["Summary"]["after"], 0)
        self.assertTrue(got["two"]["b"])
        self.assertEqual(got["set 4"].get("m"), True)
        item = next(s for t, s in got.items() if "First thing" in t)
        self.assertEqual(item["indent"], 1)
        self.assertEqual(next(s for t, s in got.items() if "Detail" in t)["indent"], 2)

    def test_word_page_uses_its_style_rules_and_only_the_copied_part(self):
        """Catches: Word's font and spacing (kept in a style block, not on the text)
        being lost, text outside the copied part appearing, or non-breaking spaces
        being squeezed together."""
        runs = from_html(WORD_ON_WINDOWS)
        self.assertEqual(plain(runs), "Bold and big red\nTwo  spaces")
        got = styles(runs)
        self.assertEqual(got["Bold"], {"family": "Calibri", "size": 11, "b": True, "after": 8})
        self.assertEqual(got["big red"]["size"], 14)
        self.assertEqual(got["big red"]["color"], "#c00000")

    def test_mac_rtf_sizes_are_points(self):
        """Catches: text copied from Mac apps (RTF, turned into HTML by macOS) coming out
        a quarter smaller, because that converter writes points as 'px'."""
        runs = from_html(MAC_RTF_AS_HTML)
        self.assertEqual(plain(runs), "Bold plain\nNext")
        self.assertEqual(styles(runs)["Bold"], {"family": "Helvetica", "size": 14, "b": True})

    def test_spacing_is_read_like_a_browser(self):
        """Catches: extra spaces and line breaks in the HTML source showing up, real
        line breaks (<br>, code blocks, table rows) being lost, or styles and scripts
        being shown as text."""
        html = ("<style>p {color: red}</style><script>var x = 1;</script>"
                "<p>  one   two\n three  </p><p>a<br>b<br></p>"
                "<pre>x = 1\n  y = 2</pre><table><tr><td>c</td><td>d</td></tr></table>")
        self.assertEqual(plain(from_html(html)), "one two three\na\nb\nx = 1\n  y = 2\nc\td")

    def test_space_between_paragraphs_is_the_larger_margin_not_both(self):
        """Catches: two paragraphs' margins being added together (double gaps)."""
        runs = from_html('<p style="margin:0 0 12pt">a</p><p style="margin:6pt 0 0">b</p>')
        got = styles(runs)
        self.assertEqual(got["a"].get("after"), 12)
        self.assertNotIn("before", got["b"])

    def test_unreadable_colours_are_dropped(self):
        """Catches: white (invisible on the white box), black or transparent being kept."""
        for colour, kept in (("#ffffff", None), ("rgb(0,0,0)", None), ("#c00000", "#c00000"),
                             ("rgba(200,0,0,0)", None), ("rgb(17, 85, 204)", "#1155cc"),
                             ("red", "#ff0000"), ("nonsense", None)):
            with self.subTest(colour=colour):
                self.assertEqual(richtext._colour(colour), kept)


class Storing(unittest.TestCase):
    def test_tags_and_styles_turn_into_each_other(self):
        """Catches: a format saved in a way it can't be read back (it would vanish on
        reopening), including fonts with spaces in their names."""
        style = {"family": "Times New Roman", "size": 14, "b": True, "i": True, "u": True,
                 "s": True, "color": "#1155cc", "before": 6, "after": 10, "indent": 2,
                 "align": "center"}
        self.assertEqual(style_of(tags_of(style)), style)
        self.assertEqual(style_of(["nonsense", "font:x", "color:blue"]), {})

    def test_saved_formatting_comes_back_and_never_shows_stale_text(self):
        """Catches: formatting lost on save, or old formatted text shown after the plain
        text changed (e.g. edited by a copy of the app without formatting)."""
        runs = [("Bold", ("font:::b",)), (" plain", ())]
        stored = dump(runs)
        self.assertEqual(load(stored, "Bold plain"), runs)
        self.assertIsNone(load(stored, "Edited elsewhere"))
        self.assertIsNone(load("{broken", "Bold plain"))
        self.assertIsNone(load("", "Bold plain"))
        self.assertEqual(dump([("No format", ())]), "")


class Clipboard(unittest.TestCase):
    def test_windows_html_format_is_cut_at_byte_positions(self):
        """Catches: the copied HTML being cut in the wrong place when it holds accented
        letters (the positions Windows gives count bytes, not letters)."""
        page = "<html><body><!--StartFragment-->café<!--EndFragment--></body></html>"
        header = "Version:0.9\r\nStartHTML:{:010d}\r\nEndHTML:{:010d}\r\n"
        start = len(header.format(0, 0))
        data = (header.format(start, start + len(page.encode())) + page).encode()
        self.assertEqual(compat.cf_html_document(data + b"junk"), page)
        self.assertEqual(plain(from_html(compat.cf_html_document(data))), "café")

    def test_a_clipboard_that_cant_be_read_means_plain_paste(self):
        """Catches: a failing clipboard reader crashing the paste instead of falling
        back to plain text."""
        with mock.patch.object(compat, "_mac_clipboard_html", side_effect=OSError), \
                mock.patch.object(compat, "_win_clipboard_html", side_effect=OSError), \
                mock.patch.object(compat, "IS_MAC", True):
            self.assertEqual(compat.clipboard_html(None), "")

    @needs_real_mac_apps
    @unittest.skipUnless(sys.platform == "darwin", "the Mac pasteboard")
    def test_mac_reads_html_and_rtf_from_a_pasteboard(self):
        """Catches: the Mac reader not finding HTML, or not turning RTF (what Mac apps
        such as TextEdit copy) into HTML. Uses a private pasteboard, never the real
        clipboard."""
        name = f"student-organizer-test-{os.getpid()}"
        write = """
        ObjC.import('AppKit');
        function run(argv) {
          var pb = $.NSPasteboard.pasteboardWithName($(argv[0]));
          pb.clearContents;
          pb.setStringForType($(argv[2]), $(argv[1]));
        }"""

        def put(kind, data):
            subprocess.run(["osascript", "-l", "JavaScript", "-e", write, name, kind, data],
                           check=True, capture_output=True, timeout=10)
        self.addCleanup(subprocess.run, ["osascript", "-l", "JavaScript", "-e",
                        "ObjC.import('AppKit'); $.NSPasteboard.pasteboardWithName"
                        f"($('{name}')).releaseGlobally"], capture_output=True)
        put("public.html", "<p><b>Hi</b></p>")
        self.assertEqual(compat._mac_clipboard_html(name), "<p><b>Hi</b></p>")
        put("public.rtf", r"{\rtf1\ansi{\fonttbl\f0 Helvetica;}\f0\fs28 \b Bold\b0  plain\par}")
        runs = from_html(compat._mac_clipboard_html(name))
        self.assertEqual(styles(runs)["Bold"], {"family": "Helvetica", "size": 14, "b": True})

    @unittest.skipUnless(sys.platform == "win32" and ON_GITHUB,
                         "uses the real clipboard: only on GitHub's Windows machines")
    def test_windows_reads_html_from_the_real_clipboard(self):
        """Catches: the Windows clipboard reader failing (it talks to Windows directly)."""
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
        # Handles are 64-bit: without these, ctypes passes them as 32-bit numbers.
        kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.SetClipboardData.restype = wintypes.HANDLE
        user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
        page = "<html><body><!--StartFragment--><b>Bold</b><!--EndFragment--></body></html>"
        header = "Version:0.9\r\nStartHTML:{:010d}\r\nEndHTML:{:010d}\r\n"
        start = len(header.format(0, 0))
        data = (header.format(start, start + len(page)) + page).encode() + b"\0"
        handle = kernel32.GlobalAlloc(0x0002, len(data))
        ctypes.memmove(kernel32.GlobalLock(handle), data, len(data))
        kernel32.GlobalUnlock(handle)
        self.assertTrue(user32.OpenClipboard(None))
        user32.EmptyClipboard()
        user32.SetClipboardData(user32.RegisterClipboardFormatW("HTML Format"), handle)
        user32.CloseClipboard()
        self.assertEqual(styles(from_html(compat._win_clipboard_html())),
                         {"Bold": {"b": True}})


if __name__ == "__main__":
    unittest.main()
