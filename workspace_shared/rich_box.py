"""rich_box: a Tk text box that keeps formatting — pasting formatted text and tables,
copying with formatting, bold/italic/underline, bigger/smaller, bullet lists — and the
row of formatting buttons above it.

Moved from Tutoring Software's rich_box.py. What formatting is and how it is
stored: rich_text; tables inside it: rich_tables (pure); the paste question:
paste_choice. The app passes what used to come from its own modules:

    RichText = rich_text_class(base=<the app's ScrolledText>)   (default: ScrolledText here)
    box = RichText(master, font=<app's ui_font>, mod_key=<app's MOD_KEY>,
                   table_copy_format=<callable reading the app's setting at copy time>,
                   on_copied=<callable(ok) showing a "Copied" note>,
                   place_dialog=<callable(win, parent): the app's centring>,
                   ask_paste=<callable(box, table) -> key, replaces the question (tests)>,
                   ask_tables=True)
    toolbar(master, box, paste=True, button_extra=<app's SMALL_BUTTON_EXTRA>)

The base class must make ``self.text`` (a tk.Text), ``self.readonly``, ``get()`` and
``set()``, and take (master, height=, width=, readonly=, **Text options).

Tables: a line tagged ``table:<n>`` is a row; its cells are separated by tabs. The box
lines cells up with tab stops from the widest cell of each column, shades header rows
(``th``) and every second body row (a look-only tag, never stored), and does not wrap
table lines: a wide table runs past the right edge and scrolls sideways with the cursor.
A cell never holds a line break: pasted cells with line breaks are flattened to one line
(breaks become spaces; rich_text does this when reading HTML, rich_tables otherwise).

Copying a selection (also part of a table) writes plain text, HTML, and RTF for a
selection that is exactly one table in the Word/Docs and own-app formats, through the
shared clipboard part, following ``table_copy_format`` (rich_tables.copy_flavours). A
selection without tables or formatting is copied as plain text by Tk. ``on_copied(ok)``
is called after every copy, also when the clipboard could not be written.

Pasting: tables.detect finds a table in the clipboard; the box then asks how to paste it
(paste_choice.ask, or ``ask_paste``); ``ask_tables=False`` (small boxes) never asks and
pastes tab-separated text. Formatted text without a table keeps its format; plain text
takes the format around it.

Decisions live in plain functions tested without a window (tests/test_rich_tables.py,
test_paste_choice.py, test_rich_box.py); the class only draws and wires. Window tests:
tests/test_rich_box_window.py (its docstring says how a project's CI runs them).
"""

from __future__ import annotations

import functools
import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import clipboard, paste_choice, rich_tables, rich_text

INDENT_PT = rich_text.INDENT_PT   # one list / quote level
HANGING_PT = 10                   # wrapped lines of a list item line up after the bullet
# Table shading, for dark text on a light box (text colour is never set by these tags).
HEADER_BG = "#e3e8ef"             # header rows
STRIPE_BG = "#f3f5f8"             # every second body row
READONLY_STRIPE_BG = "#eceff3"    # the same on a read-only box's grey background
STRIPE_TAG = "ws_stripe"          # look only: not a rich_text tag, never stored


def tk_default_font(size: int = 10, *style: str) -> tuple:
    """Stand-in for an app's own font function: Tk's default family at this size
    (needs a Tk window to exist). Apps pass their own (e.g. Tutoring's ui_font)."""
    return (tkfont.nametofont("TkDefaultFont").actual("family"), size, *style)


def mod_key_for(platform: str = sys.platform) -> str:
    """The shortcut key's Tk name: Command on a Mac, Control elsewhere."""
    return "Command" if platform == "darwin" else "Control"


# -- pure pieces ------------------------------------------------------------------------
def tag_options(tag: str, font=None, header_bg: str = HEADER_BG) -> dict:
    """What a rich_text tag looks like in a Tk text box. `font(size, *styles)` -> a
    Tk font tuple; default tk_default_font (needs a Tk window only for font tags)."""
    font = font or tk_default_font
    style = rich_text.style_of([tag])
    name = tag.split(":", 1)[0]
    if name == "font":
        size = style.get("size") or rich_text.DEFAULT_SIZE
        family = style.get("family") or ("Courier" if style.get("m") else None)
        base = font(size, *[w for f, w in (("b", "bold"), ("i", "italic")) if style.get(f)])
        return {"font": (family or base[0], *base[1:])}
    if tag == "u":
        return {"underline": True}
    if tag == "s":
        return {"overstrike": True}
    if name == "color":
        return {"foreground": style["color"]}
    if name in ("before", "after"):
        return {"spacing1" if name == "before" else "spacing3": f"{style[name]}p"}
    if name == "indent":
        n = style["indent"]
        return {"lmargin1": f"{INDENT_PT * n}p", "lmargin2": f"{INDENT_PT * n + HANGING_PT}p"}
    if name == "align":
        return {"justify": style["align"]}
    if name == "table":
        return {"wrap": "none"}
    if tag == "th":
        return {"background": header_bg}
    return {}


# -- the box ------------------------------------------------------------------------------
class ScrolledText(ttk.Frame):
    """A plain tk.Text with a vertical scrollbar and get/set: the default base of RichText
    for apps without their own."""

    def __init__(self, master, height=6, width=60, readonly=False, **kw):
        super().__init__(master)
        self.text = tk.Text(self, height=height, width=width, wrap="word", undo=True, **kw)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.readonly = readonly
        if readonly:
            self.text.configure(state="disabled")

    def get(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set(self, value: str) -> None:
        if self.readonly:
            self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value or "")
        if self.readonly:
            self.text.configure(state="disabled")


class RichTextMixin:
    """Formatting on top of a ScrolledText-like base (see the module docstring).
    ``get()`` still gives the plain text; ``get_runs()`` / ``set_runs()`` the formatted."""

    def __init__(self, master, height=6, width=60, readonly=False, *, font=None,
                 mod_key=None, table_copy_format=rich_tables.DEFAULT_COPY_FORMAT,
                 on_copied=None, ask_paste=None, ask_tables=True, place_dialog=None,
                 header_bg=HEADER_BG, stripe_bg=None, **kw):
        super().__init__(master, height=height, width=width, readonly=readonly, **kw)
        self._font = font or tk_default_font
        self._copy_format = table_copy_format
        self._on_copied = on_copied
        self._ask_paste = ask_paste or (
            lambda box, table: paste_choice.ask(box, table, place=place_dialog))
        self._ask_tables = ask_tables
        self._header_bg = header_bg
        self._stripe_bg = stripe_bg or (READONLY_STRIPE_BG if readonly else STRIPE_BG)
        self._made: set[str] = set()
        self._measure_fonts: dict[bool, tkfont.Font] = {}
        self._layout_due = False
        self._typing: tuple[str, dict] | None = None   # (where, style) chosen with nothing selected
        self.text.bind("<<Copy>>", lambda e: "break" if self.copy_selection() else None)
        if not readonly:
            mod = mod_key or mod_key_for()
            self._wrap_insert()
            self.text.bind("<<Paste>>", self._on_paste)
            self.text.bind("<<Cut>>", lambda e: "break" if self.cut_selection() else None)
            self.text.bind("<KeyRelease>", self._after_key, add="+")
            for key, action in (("b", lambda: self.toggle("b")), ("i", lambda: self.toggle("i")),
                                ("u", lambda: self.toggle("u"))):
                self.text.bind(f"<{mod}-{key}>", lambda e, a=action: (a(), "break")[1])

    # -- typed text takes on the format around it ------------------------------
    def _wrap_insert(self):
        """Route the box's own 'insert' through us, so typed text (which Tk inserts with
        no tags) takes the tags of the text just before it, as in a word processor.

        The stand-in is a Tcl procedure, not a Python one: Tk's own key bindings send
        commands that are meant to fail quietly (e.g. 'get sel.first' with nothing
        selected). Through a Python stand-in such a failure is remembered by Python and
        ends the app at the next event. Python is only asked which tags typed text
        gets, and that never fails (_safe_typing_tags)."""
        widget = str(self.text)
        self._real = widget + "_real"
        helper = self.register(self._safe_typing_tags)
        self.tk.call("rename", widget, self._real)
        self.tk.eval(
            f"proc {widget} {{args}} {{\n"
            f"  if {{[llength $args] == 3 && [lindex $args 0] eq {{insert}}}} {{\n"
            f"    set i [{self._real} index [lindex $args 1]]\n"
            f"    return [{self._real} insert $i [lindex $args 2] [{helper} $i]]\n"
            f"  }}\n"
            f"  return [{self._real} {{*}}$args]\n"
            f"}}")
        self.text.bind("<Destroy>", lambda e: self.tk.eval(f"catch {{rename {widget} {{}}}}"),
                       add="+")

    def _safe_typing_tags(self, index: str):
        try:
            return tuple(self._tags_for_typing(str(index)))   # a Tcl list
        except Exception:      # never let an error out to Tk (see _wrap_insert)
            return ()

    def _tags_for_typing(self, index: str) -> list[str]:
        if self._typing and self._typing[0] == index:
            return rich_text.tags_of(self._typing[1])
        self._typing = None
        line_start = str(self.tk.call(self._real, "index", f"{index} linestart"))
        if index != line_start:
            source = f"{index} -1c"
        elif str(self.tk.call(self._real, "get", index)) not in ("", "\n"):
            source = index
        else:
            source = f"{index} -1c" if index != "1.0" else index
        tags = self.tk.call(self._real, "tag", "names", source)
        return [t for t in self.tk.splitlist(tags) if rich_text.is_style_tag(t)]

    # -- reading and writing runs -------------------------------------------
    def _ensure(self, tags) -> None:
        for tag in tags:
            if tag not in self._made:
                self.text.tag_configure(tag, **tag_options(tag, self._font, self._header_bg))
                self._made.add(tag)
        self.text.tag_raise("sel")

    def insert_runs(self, index: str, runs) -> None:
        for text, tags in runs:
            self._ensure(tags)
            self.text.insert(index, text, tuple(tags) if tags else "")
            index = "insert" if index == "insert" else self.text.index(f"{index} + {len(text)}c")
        self.layout_tables()

    def set_runs(self, runs) -> None:
        if self.readonly:
            self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.insert_runs("end", runs)
        self.text.edit_reset()
        if self.readonly:
            self.text.configure(state="disabled")

    def set_stored(self, plain: str | None, stored: str | None, before=()) -> None:
        """Show stored formatted text, or the plain text if the formatting doesn't match
        it. ``before``: runs to show first (e.g. a heading line)."""
        runs = rich_text.load(stored, plain) or [(plain or "", ())]
        self.set_runs([*before, *runs])

    def get_runs(self, start="1.0", end="end-1c") -> list[tuple[str, tuple]]:
        runs, active, text = [], set(), []

        def flush():
            if text:
                runs.append(("".join(text), tuple(sorted(active))))
                text.clear()
        for key, value, _index in self.text.dump(start, end, text=True, tag=True):
            if key == "text":
                text.append(value)
            elif rich_text.is_style_tag(value):
                flush()
                (active.add if key == "tagon" else active.discard)(value)
        flush()
        return rich_text.merge(runs)

    def stored(self) -> str:
        """What to save: the formatting as JSON ('' if there is none)."""
        return rich_text.dump(rich_text.strip(self.get_runs()))

    # -- tables: columns, shading ------------------------------------------------
    def _measure(self, text: str, bold: bool) -> int:
        if bold not in self._measure_fonts:
            self._measure_fonts[bold] = tkfont.Font(
                root=self, font=self._font(rich_text.DEFAULT_SIZE, *(["bold"] if bold else [])))
        return self._measure_fonts[bold].measure(text)

    def layout_tables(self) -> None:
        """Tab stops and stripes for every table in the box, from its current cells."""
        self._layout_due = False
        self.text.tag_remove(STRIPE_TAG, "1.0", "end")
        for tag in self.text.tag_names():
            if not tag.startswith("table:"):
                continue
            ranges = self.text.tag_ranges(tag)
            starts = sorted({int(str(r).split(".")[0])
                             for a, b in zip(ranges[::2], ranges[1::2])
                             for r in self._lines_between(a, b)})
            rows, header = [], 0
            for n in starts:
                rows.append(self.text.get(f"{n}.0", f"{n}.0 lineend").split("\t"))
                if header == len(rows) - 1 and "th" in self.text.tag_names(f"{n}.0"):
                    header += 1
            if not rows:
                continue
            widths = rich_tables.column_widths(rows, self._measure, header)
            self.text.tag_configure(tag, tabs=rich_tables.tab_stops(widths) or "", wrap="none")
            for i in rich_tables.stripe_rows(header, len(rows)):
                self.text.tag_add(STRIPE_TAG, f"{starts[i]}.0", f"{starts[i]}.0 lineend +1c")
        if STRIPE_TAG not in self._made:
            self.text.tag_configure(STRIPE_TAG, background=self._stripe_bg)
            self.text.tag_lower(STRIPE_TAG)
            self._made.add(STRIPE_TAG)

    def _lines_between(self, a, b) -> list[str]:
        first = int(str(self.text.index(a)).split(".")[0])
        last = int(str(self.text.index(f"{b} -1c")).split(".")[0])
        return [f"{n}.0" for n in range(first, max(first, last) + 1)]

    def _after_key(self, _event=None):
        if self._layout_due:
            return
        if any(t.startswith("table:") for t in self.text.tag_names("insert linestart")) or \
                any(t.startswith("table:") for t in self.text.tag_names("insert -1c")):
            self._layout_due = True
            self.after_idle(self.layout_tables)

    # -- copying -------------------------------------------------------------------
    def copy_selection(self) -> bool:
        """Copy the selection with its formatting; False when nothing is selected."""
        sel = self._selection()
        if not sel:
            return False
        found = rich_tables.copy_flavours(self.get_runs(*sel),
                                          rich_tables.copy_format(self._copy_format))
        if found["html"] is None and found["rtf"] is None:
            self.clipboard_clear()
            self.clipboard_append(found["plain"])
            if self._on_copied:
                self._on_copied(True)
            return True
        clipboard.write(self, found["plain"], found["html"], found["rtf"],
                        on_done=self._on_copied)
        return True

    def cut_selection(self) -> bool:
        sel = self._selection()
        if not sel or not self.copy_selection():
            return False
        self.text.edit_separator()
        self.text.delete(*sel)
        self.text.edit_separator()
        self.layout_tables()
        return True

    # -- pasting ---------------------------------------------------------------
    def _on_paste(self, _event=None):
        """Cmd/Ctrl+V: our paste, and not Tk's own plain one as well."""
        self.paste_clipboard()
        return "break"

    def _clipboard_plain(self) -> str | None:
        try:
            return self.clipboard_get()
        except tk.TclError:
            return None

    def paste_clipboard(self) -> None:
        """Paste (paste_choice.what_to_paste decides): a table asks how; formatted text
        keeps its format; plain text takes the format around it."""
        runs, plain = paste_choice.what_to_paste(
            clipboard.read_html(self), self._clipboard_plain(),
            lambda table: self._ask_paste(self, table),
            rich_tables.next_table_number(self.get_runs()), self._ask_tables)
        if runs is None and plain is None:
            return
        try:
            self.text.delete("sel.first", "sel.last")
        except tk.TclError:
            pass   # nothing selected
        if runs:
            if rich_tables.has_table(runs) and self.text.compare("insert", "!=", "insert linestart"):
                self.text.insert("insert", "\n")   # a table starts on its own line
            self.insert_runs("insert", runs)
        else:
            self.text.insert("insert", plain)   # takes the format around it
        self.text.see("insert")

    # -- formatting the selection -----------------------------------------------
    def _selection(self):
        try:
            return self.text.index("sel.first"), self.text.index("sel.last")
        except tk.TclError:
            return None

    def _restyle(self, start, end, change) -> None:
        """Give every piece of start..end a new style: change(style) -> style."""
        pos = start
        for text, tags in self.get_runs(start, end):
            stop = self.text.index(f"{pos} + {len(text)}c")
            new = rich_text.tags_of(change(rich_text.style_of(tags)))
            for tag in tags:
                self.text.tag_remove(tag, pos, stop)
            self._ensure(new)
            for tag in new:
                self.text.tag_add(tag, pos, stop)
            pos = stop

    def _typing_style(self, change) -> None:
        """Nothing selected: the next thing typed here gets the changed style."""
        index = self.text.index("insert")
        current = (self._typing[1] if self._typing and self._typing[0] == index
                   else rich_text.style_of(self._tags_for_typing(index)))
        self._typing = (index, change(dict(current)))

    def _apply(self, change) -> None:
        sel = self._selection()
        if sel:
            self.text.edit_separator()
            self._restyle(*sel, change)
            self.text.edit_separator()
        else:
            self._typing_style(change)
        self.text.focus_set()

    def toggle(self, flag: str) -> None:
        """Bold ('b'), italic ('i') or underline ('u'): on unless all of it already has it."""
        sel = self._selection()
        if sel:
            on = not all(rich_text.style_of(tags).get(flag) for _, tags in self.get_runs(*sel)
                         if _.strip())
        else:
            index = self.text.index("insert")
            current = (self._typing[1] if self._typing and self._typing[0] == index
                       else rich_text.style_of(self._tags_for_typing(index)))
            on = not current.get(flag)
        self._apply(lambda style: {**style, flag: on})

    def resize(self, step: int) -> None:
        """One size bigger (+1) or smaller (-1), from rich_text.SIZE_STEPS."""
        def change(style):
            size = style.get("size") or rich_text.DEFAULT_SIZE
            steps = rich_text.SIZE_STEPS
            bigger = [s for s in steps if s > size]
            smaller = [s for s in steps if s < size]
            new = (bigger[0] if bigger else size) if step > 0 else (smaller[-1] if smaller else size)
            return {**style, "size": None if new == rich_text.DEFAULT_SIZE else new}
        self._apply(change)

    def plain_style(self) -> None:
        """Remove all formatting from the selection."""
        sel = self._selection()
        if sel:
            self._restyle(*sel, lambda style: {})
            self.layout_tables()

    def toggle_bullets(self) -> None:
        """Make the selected lines (or the current one) a bullet list, or undo that."""
        sel = self._selection() or (self.text.index("insert"), self.text.index("insert"))
        first = int(sel[0].split(".")[0])
        last = int(self.text.index(f"{sel[1]} -1c" if sel[1] != sel[0] and
                                   sel[1].endswith(".0") else sel[1]).split(".")[0])
        lines = range(first, last + 1)
        bullet = rich_text.BULLETS[0]
        on = not all(self.text.get(f"{n}.0", f"{n}.{len(bullet)}") == bullet for n in lines)
        self.text.edit_separator()
        for n in lines:
            has = self.text.get(f"{n}.0", f"{n}.{len(bullet)}") == bullet
            if on and not has:
                self.text.insert(f"{n}.0", bullet)
            elif not on and has:
                self.text.delete(f"{n}.0", f"{n}.{len(bullet)}")
            change_indent = (lambda s: {**s, "indent": max(1, s.get("indent") or 0)}) if on else \
                (lambda s: {**s, "indent": 0})
            self._restyle(f"{n}.0", f"{n}.0 lineend +1c", change_indent)
        self.text.edit_separator()


@functools.cache
def rich_text_class(base: type = None) -> type:
    """The RichText class built on `base` (the app's ScrolledText; default the one here).
    The same base always gives the same class, so isinstance checks agree."""
    if base is None:
        return rich_text_class(ScrolledText)
    return type("RichText", (RichTextMixin, base), {"__module__": __name__})


RichText = rich_text_class()


# The buttons above a formatted text box: (label, what it does).
TOOLS = (("B", lambda box: box.toggle("b")), ("I", lambda box: box.toggle("i")),
         ("U", lambda box: box.toggle("u")), ("A+", lambda box: box.resize(+1)),
         ("A−", lambda box: box.resize(-1)), ("• List", lambda box: box.toggle_bullets()),
         ("Plain", lambda box: box.plain_style()))


def toolbar(master, box, paste: bool = True, button_extra: int = 0) -> ttk.Frame:
    """The formatting buttons in a row, under a row with Paste / Clear (if ``paste``): one long
    row is wider than a small screen on a Mac. ``button_extra``: characters added to each
    small button's least width (the app's own platform value)."""
    bar = ttk.Frame(master)
    if paste:
        first = ttk.Frame(bar)
        first.pack(anchor="w", pady=(0, 2))
        ttk.Button(first, text="Paste from clipboard", command=box.paste_clipboard).pack(side="left")
        ttk.Button(first, text="Clear", command=lambda: box.set("")).pack(side="left", padx=4)
    formats = ttk.Frame(bar)
    formats.pack(anchor="w")
    bar.buttons = {}
    for label, action in TOOLS:
        # A negative width is the least it may be: the label is never cut off.
        b = ttk.Button(formats, text=label, width=-(len(label) + button_extra), takefocus=False,
                       command=lambda a=action: a(box))
        b.pack(side="left", padx=1)
        bar.buttons[label] = b
    return bar
