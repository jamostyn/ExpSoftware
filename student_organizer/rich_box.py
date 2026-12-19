"""The app's formatted text box: the shared box (workspace_shared/rich_box.py) built on this app's
ScrolledText, with the app's font, shortcut key, window placing and a "Copied" note.

What the box does (typing, formatting, pasting and copying formatted text and tables) lives in the
shared part; what formatting is and how it is stored: rich_text (shared_parts.py). This file only
passes the app's own pieces in, so every box in the app gets the same ones.
"""

from __future__ import annotations

from workspace_shared import use_part

from .compat import MOD_KEY, SMALL_BUTTON_EXTRA, ui_font
from .table_copy import table_copy_format
from .widgets import CopiedNote, ScrolledText, center_on

shared_box = use_part("rich_box", "student_organizer")


def tag_options(tag: str) -> dict:
    """What a rich_text tag looks like in a box of this app."""
    return shared_box.tag_options(tag, ui_font)


class RichText(shared_box.rich_text_class(ScrolledText)):
    """ScrolledText that also keeps formatting. ``get()`` still gives the plain text;
    ``get_runs()`` / ``set_runs()`` give and take the formatted version."""

    def __init__(self, master, height=6, width=60, readonly=False, **kw):
        self.copied = CopiedNote(self, row=1)   # row 0: the text and its scrollbar
        kw.setdefault("font", ui_font)
        kw.setdefault("mod_key", MOD_KEY)
        kw.setdefault("table_copy_format", table_copy_format)
        kw.setdefault("on_copied", self.show_copied)
        kw.setdefault("place_dialog", center_on)
        super().__init__(master, height=height, width=width, readonly=readonly, **kw)

    def show_copied(self, ok: bool) -> None:
        """"Copied" (or "Couldn't copy") under the text for a moment (widgets.CopiedNote)."""
        self.copied.show(ok)


def toolbar(master, box: RichText, paste: bool = True):
    """The formatting buttons (and Paste / Clear when ``paste``) for a box."""
    return shared_box.toolbar(master, box, paste=paste, button_extra=SMALL_BUTTON_EXTRA)
