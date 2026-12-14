"""A text box that keeps formatting: pasting formatted text, bold/italic/underline,
bigger/smaller, bullet lists. Used for the long texts (AI summary, notes, messages).

What formatting is and how it's stored: see richtext.py.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from . import richtext
from .compat import MOD_KEY, SMALL_BUTTON_EXTRA, clipboard_html, ui_font
from .widgets import ScrolledText

INDENT_PT = 18       # one list / quote level
HANGING_PT = 10      # wrapped lines of a list item line up after the bullet


def tag_options(tag: str) -> dict:
    """What a richtext tag looks like in a Tk text box."""
    style = richtext.style_of([tag])
    name = tag.split(":", 1)[0]
    if name == "font":
        size = style.get("size") or richtext.DEFAULT_SIZE
        family = style.get("family") or ("Courier" if style.get("m") else None)
        base = ui_font(size, *[w for f, w in (("b", "bold"), ("i", "italic")) if style.get(f)])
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
    return {}


class RichText(ScrolledText):
    """ScrolledText that also keeps formatting. ``get()`` still gives the plain text;
    ``get_runs()`` / ``set_runs()`` give and take the formatted version."""

    def __init__(self, master, height=6, width=60, readonly=False, **kw):
        super().__init__(master, height=height, width=width, readonly=readonly, **kw)
        self._made: set[str] = set()
        self._typing: tuple[str, dict] | None = None   # (where, style) chosen with nothing selected
        if not readonly:
            self._wrap_insert()
            self.text.bind("<<Paste>>", self._on_paste)
            for key, action in (("b", lambda: self.toggle("b")), ("i", lambda: self.toggle("i")),
                                ("u", lambda: self.toggle("u"))):
                self.text.bind(f"<{MOD_KEY}-{key}>", lambda e, a=action: (a(), "break")[1])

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
            return richtext.tags_of(self._typing[1])
        self._typing = None
        line_start = str(self.tk.call(self._real, "index", f"{index} linestart"))
        if index != line_start:
            source = f"{index} -1c"
        elif str(self.tk.call(self._real, "get", index)) not in ("", "\n"):
            source = index
        else:
            source = f"{index} -1c" if index != "1.0" else index
        tags = self.tk.call(self._real, "tag", "names", source)
        return [t for t in self.tk.splitlist(tags) if richtext.is_style_tag(t)]

    # -- reading and writing runs -------------------------------------------
    def _ensure(self, tags) -> None:
        for tag in tags:
            if tag not in self._made:
                self.text.tag_configure(tag, **tag_options(tag))
                self._made.add(tag)
        self.text.tag_raise("sel")

    def insert_runs(self, index: str, runs) -> None:
        for text, tags in runs:
            self._ensure(tags)
            self.text.insert(index, text, tuple(tags) if tags else "")
            index = "insert" if index == "insert" else self.text.index(f"{index} + {len(text)}c")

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
        runs = richtext.load(stored, plain) or [(plain or "", ())]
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
            elif richtext.is_style_tag(value):
                flush()
                (active.add if key == "tagon" else active.discard)(value)
        flush()
        return richtext.merge(runs)

    def stored(self) -> str:
        """What to save: the formatting as JSON ('' if there is none)."""
        return richtext.dump(richtext.strip(self.get_runs()))

    # -- pasting ---------------------------------------------------------------
    def _on_paste(self, _event=None):
        """Cmd/Ctrl+V: our paste, and not Tk's own plain one as well."""
        self.paste_clipboard()
        return "break"

    def paste_clipboard(self) -> None:
        html = clipboard_html(self)
        runs = richtext.from_html(html) if html else None
        try:
            self.text.delete("sel.first", "sel.last")
        except tk.TclError:
            pass   # nothing selected
        if runs:
            self.insert_runs("insert", runs)
        else:
            try:
                self.text.insert("insert", self.clipboard_get())   # takes the format around it
            except tk.TclError:
                return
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
            new = richtext.tags_of(change(richtext.style_of(tags)))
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
                   else richtext.style_of(self._tags_for_typing(index)))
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
            on = not all(richtext.style_of(tags).get(flag) for _, tags in self.get_runs(*sel)
                         if _.strip())
        else:
            index = self.text.index("insert")
            current = (self._typing[1] if self._typing and self._typing[0] == index
                       else richtext.style_of(self._tags_for_typing(index)))
            on = not current.get(flag)
        self._apply(lambda style: {**style, flag: on})

    def resize(self, step: int) -> None:
        """One size bigger (+1) or smaller (-1), from richtext.SIZE_STEPS."""
        def change(style):
            size = style.get("size") or richtext.DEFAULT_SIZE
            steps = richtext.SIZE_STEPS
            bigger = [s for s in steps if s > size]
            smaller = [s for s in steps if s < size]
            new = (bigger[0] if bigger else size) if step > 0 else (smaller[-1] if smaller else size)
            return {**style, "size": None if new == richtext.DEFAULT_SIZE else new}
        self._apply(change)

    def plain_style(self) -> None:
        """Remove all formatting from the selection."""
        sel = self._selection()
        if sel:
            self._restyle(*sel, lambda style: {})

    def toggle_bullets(self) -> None:
        """Make the selected lines (or the current one) a bullet list, or undo that."""
        sel = self._selection() or (self.text.index("insert"), self.text.index("insert"))
        first = int(sel[0].split(".")[0])
        last = int(self.text.index(f"{sel[1]} -1c" if sel[1] != sel[0] and
                                   sel[1].endswith(".0") else sel[1]).split(".")[0])
        lines = range(first, last + 1)
        bullet = richtext.BULLETS[0]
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


# The buttons above a formatted text box: (label, what it does).
TOOLS = (("B", lambda box: box.toggle("b")), ("I", lambda box: box.toggle("i")),
         ("U", lambda box: box.toggle("u")), ("A+", lambda box: box.resize(+1)),
         ("A−", lambda box: box.resize(-1)), ("• List", lambda box: box.toggle_bullets()),
         ("Plain", lambda box: box.plain_style()))


def toolbar(master, box: RichText, paste: bool = True) -> ttk.Frame:
    """The formatting buttons in a row, under a row with Paste / Clear (if ``paste``): one long
    row is wider than a small screen on a Mac."""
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
        b = ttk.Button(formats, text=label, width=-(len(label) + SMALL_BUTTON_EXTRA), takefocus=False,
                       command=lambda a=action: a(box))
        b.pack(side="left", padx=1)
        bar.buttons[label] = b
    return bar
