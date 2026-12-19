"""rich_text: formatted text — what it is made of, how it is stored, how pasted HTML
becomes it, and how it becomes HTML again (to_html).

Moved from Tutoring Software's richtext.py; what it stores for text without the
newer tags is byte-identical (tests/test_rich_text.py). No window code here.

Formatted text is a list of runs: ``[(text, tags), ...]``. Each tag is a short name that
says everything about one piece of formatting, so the tags of a run *are* its format:

    font:<family>:<size>:<flags>   one per run at most; family '' = the app's font, size ''
                                   = normal size (points, written as on Windows, like
                                   compat.ui_font), flags any of b (bold), i (italic),
                                   m (fixed width)
    u, s                           underline, strike-through
    color:#rrggbb                  text colour
    before:<pt>, after:<pt>        space above / below the paragraph
    indent:<n>                     paragraph indented n steps (lists, quotes)
    align:center | align:right
    link:<url>                     a link (http, https or mailto); links also keep the
                                   old look (u + color), which is all older versions see
    table:<n>                      the line is a row of the n-th table in the text (1, 2 ...);
                                   its cells are separated by tabs in the plain text
    th                             the row is a header row (only with table:<n>)

Paragraph tags (before, after, indent, align, table, th) are on every character of the
paragraph, including the newline that ends it. A cell's own text never holds a tab or a
line break (both become spaces), so the plain text stays a tab-separated grid.

Stored as JSON next to the plain text (see ``dump`` / ``load``). Versions before 2026-12-18
ignore link, table and th (text all kept; re-saved there, those three are dropped).
"""

from __future__ import annotations

import html as _html
import json
import re
from html.parser import HTMLParser

from . import tables as _tables

DEFAULT_SIZE = 10          # the app's normal text size (points, as on Windows)
MIN_SIZE, MAX_SIZE = 6, 72
SIZE_STEPS = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 40, 48]
MAX_SPACE = 72             # points; more space than this above/below a paragraph is a mistake
BULLETS = ("• ", "◦ ")     # list markers for the first and deeper list levels
FORMAT_VERSION = 1

INDENT_PT = 18             # one indent step (list level, quote) in points
CHAR_KEYS = ("family", "size", "b", "i", "m", "u", "s", "color", "link")
PARA_KEYS = ("before", "after", "indent", "align", "table", "th")
_LINK_SCHEMES = ("http://", "https://", "mailto:")


def safe_link(url) -> str | None:
    """The address if it is a plain http, https or mailto link, else None. Checked on
    reading too, because stored text can be edited by hand."""
    url = (url or "").strip()
    if not url.lower().startswith(_LINK_SCHEMES) or re.search(r"[\s\x00-\x1f\x7f<>\"]", url):
        return None
    return url


# -- tags <-> style ------------------------------------------------------------
def char_tags(style: dict) -> list[str]:
    """The character tags for a style dict (see the module docstring)."""
    tags = []
    flags = "".join(f for f in "bim" if style.get(f))
    family = (style.get("family") or "").replace(":", " ").strip()
    size = style.get("size")
    if family or size or flags:
        tags.append(f"font:{family}:{size or ''}:{flags}")
    tags += [t for t in ("u", "s") if style.get(t)]
    if style.get("color"):
        tags.append(f"color:{style['color']}")
    if link := safe_link(style.get("link")):
        tags.append(f"link:{link}")
    return tags


def para_tags(style: dict) -> list[str]:
    tags = []
    for key in ("before", "after", "indent"):
        if style.get(key):
            tags.append(f"{key}:{int(style[key])}")
    if style.get("align") in ("center", "right"):
        tags.append(f"align:{style['align']}")
    if style.get("table"):
        tags.append(f"table:{int(style['table'])}")
        if style.get("th"):
            tags.append("th")
    return tags


def style_of(tags) -> dict:
    """Read tags back into a style dict. Unknown tags are ignored."""
    style: dict = {}
    for tag in tags:
        name, _, rest = tag.partition(":")
        if name == "font" and rest.count(":") == 2:
            family, _, rest = rest.partition(":")
            size, _, flags = rest.partition(":")
            if family:
                style["family"] = family
            if size.isdigit():
                style["size"] = int(size)
            for f in flags:
                if f in "bim":
                    style[f] = True
        elif tag in ("u", "s"):
            style[tag] = True
        elif name == "color" and re.fullmatch(r"#[0-9a-f]{6}", rest):
            style["color"] = rest
        elif name in ("before", "after", "indent") and rest.isdigit():
            style[name] = int(rest)
        elif name == "align" and rest in ("center", "right"):
            style["align"] = rest
        elif name == "link" and safe_link(rest):
            style["link"] = safe_link(rest)
        elif name == "table" and rest.isdigit() and int(rest) > 0:
            style["table"] = int(rest)
        elif tag == "th":
            style["th"] = True
    return style


def tags_of(style: dict) -> list[str]:
    return char_tags(style) + para_tags(style)


def is_style_tag(tag: str) -> bool:
    """True for tags this module makes (the text box also has its own, such as 'sel')."""
    return tag in ("u", "s", "th") or tag.split(":", 1)[0] in (
        "font", "color", "before", "after", "indent", "align", "link", "table")


# -- runs ---------------------------------------------------------------------
def plain(runs) -> str:
    return "".join(text for text, _ in runs)


def merge(runs) -> list[tuple[str, tuple]]:
    """Join neighbouring runs with the same tags; drop empty ones."""
    out: list[tuple[str, tuple]] = []
    for text, tags in runs:
        tags = tuple(sorted(set(tags)))
        if not text:
            continue
        if out and out[-1][1] == tags:
            out[-1] = (out[-1][0] + text, tags)
        else:
            out.append((text, tags))
    return out


def strip(runs) -> list[tuple[str, tuple]]:
    """Remove spaces and blank lines from the start and end, like str.strip(). Table
    rows are left whole (their tabs are empty cells)."""
    runs = merge(runs)
    while runs and not _in_table(runs[0][1]) and not runs[0][0].lstrip():
        runs.pop(0)
    while runs and not _in_table(runs[-1][1]) and not runs[-1][0].rstrip():
        runs.pop()
    if runs and not _in_table(runs[0][1]):
        runs[0] = (runs[0][0].lstrip(), runs[0][1])
    if runs and not _in_table(runs[-1][1]):
        runs[-1] = (runs[-1][0].rstrip(), runs[-1][1])
    return merge(runs)


def _in_table(tags) -> bool:
    return any(t.startswith("table:") for t in tags)


def has_format(runs) -> bool:
    return any(tags for _, tags in runs)


def dump(runs) -> str:
    """JSON to store next to the plain text; '' when there is no formatting to keep."""
    runs = merge(runs)
    if not has_format(runs):
        return ""
    return json.dumps({"v": FORMAT_VERSION, "runs": [[t, list(tags)] for t, tags in runs]},
                      ensure_ascii=False, separators=(",", ":"))


def load(stored: str | None, plain_text: str | None):
    """Runs from stored JSON, or None to show the plain text instead: when there is
    none, it can't be read, or it no longer matches the plain text (which is what the
    rest of the app reads, so it wins)."""
    if not stored:
        return None
    try:
        data = json.loads(stored)
        runs = [(str(text), tuple(str(t) for t in tags)) for text, tags in data["runs"]]
    except (ValueError, KeyError, TypeError):
        return None
    return runs if plain(runs) == (plain_text or "") else None


# -- pasted HTML --------------------------------------------------------------
_BLOCKS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "blockquote",
           "pre", "tr", "table", "section", "article", "header", "footer", "dl", "dt", "dd",
           "address", "figure", "figcaption", "hr", "main", "nav", "aside"}
_VOID = {"br", "img", "hr", "meta", "link", "input", "col", "wbr", "area", "base", "source"}
_SKIP = {"style", "script", "head", "title", "template", "noscript"}
_HEADINGS = {"h1": (2.0, 0.67), "h2": (1.5, 0.83), "h3": (1.17, 1.0), "h4": (1.0, 1.33),
             "h5": (0.83, 1.67), "h6": (0.67, 2.33)}   # (size, margin) in em, as browsers do
_KEYWORD_SIZES = {"xx-small": 7, "x-small": 7.5, "small": 10, "medium": None, "large": 13.5,
                  "x-large": 18, "xx-large": 24, "xxx-large": 36}
_NAMED_COLOURS = {"red": "#ff0000", "green": "#008000", "blue": "#0000ff", "navy": "#000080",
                  "purple": "#800080", "teal": "#008080", "maroon": "#800000",
                  "olive": "#808000", "orange": "#ffa500", "gray": "#808080", "grey": "#808080",
                  "black": "#000000", "white": "#ffffff"}
_UNITS_PT = {"pt": 1.0, "px": 0.75, "in": 72.0, "cm": 28.35, "mm": 2.835, "pc": 12.0}
_LINK_COLOUR = "#1a5fb4"


def _length_pt(value: str, em_pt: float, px_pt: float = 0.75) -> float | None:
    """'12pt', '16px', '1.5em', '0' ... -> points. None if it can't be read. ``px_pt`` is
    points per px: 0.75 in web pages, 1 in HTML made by the Mac (see from_html)."""
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(pt|px|em|rem|in|cm|mm|pc|%)?\s*", value or "")
    if not m:
        return None
    try:
        number = float(m[1])
    except ValueError:
        return None
    unit = m[2] or ("px" if number else "pt")
    if unit in ("em", "rem"):
        return number * em_pt
    if unit == "%":
        return number / 100 * em_pt
    return number * (px_pt if unit == "px" else _UNITS_PT[unit])


def _colour(value: str) -> str | None:
    """A CSS colour as '#rrggbb', or None for one that would be unreadable here (near
    black is the normal text colour anyway; near white is invisible on the white box)."""
    value = (value or "").strip().lower()
    rgb = None
    if value in _NAMED_COLOURS:
        value = _NAMED_COLOURS[value]
    if m := re.fullmatch(r"#([0-9a-f]{3})", value):
        rgb = [int(c * 2, 16) for c in m[1]]
    elif m := re.fullmatch(r"#([0-9a-f]{6})", value):
        rgb = [int(m[1][i:i + 2], 16) for i in (0, 2, 4)]
    elif m := re.fullmatch(r"rgba?\(([^)]*)\)", value):
        parts = [p.strip() for p in m[1].replace("/", ",").split(",")]
        try:
            rgb = [round(float(p[:-1]) * 2.55) if p.endswith("%") else int(float(p))
                   for p in parts[:3]]
            if len(parts) > 3 and float(parts[3].rstrip("%")) == 0:
                return None   # fully transparent
        except ValueError:
            return None
    if not rgb or len(rgb) != 3:
        return None
    if max(rgb) < 0x50 or min(rgb) > 0xd8:
        return None
    return "#" + "".join(f"{max(0, min(255, c)):02x}" for c in rgb)


def _family(value: str) -> tuple[str | None, bool]:
    """First font family from a CSS list -> (family or None for the app's own, fixed width?)."""
    first = (value or "").split(",")[0].strip().strip("'\"").strip()
    low = first.lower()
    if low in ("monospace", "ui-monospace"):
        return None, True
    if low in ("", "inherit", "initial", "sans-serif", "system-ui", "-apple-system",
               "blinkmacsystemfont", "ui-sans-serif"):
        return None, False
    if low in ("serif", "ui-serif"):
        return "Times", False
    return first, False


def _declarations(text: str) -> list[tuple[str, str]]:
    out = []
    for part in (text or "").split(";"):
        name, _, value = part.partition(":")
        name, value = name.strip().lower(), value.strip()
        if name and value:
            out.append((name, re.sub(r"\s*!important\s*$", "", value, flags=re.I)))
    return out


def _stylesheet(css: str) -> dict[str, list[tuple[str, str]]]:
    """Simple rules from <style>: selectors 'tag', '.class' and 'tag.class' only."""
    rules: dict[str, list[tuple[str, str]]] = {}
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    css = re.sub(r"@[a-z-]+[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css, flags=re.I)
    for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        decls = _declarations(body)
        for sel in selectors.split(","):
            sel = sel.strip().lower()
            if re.fullmatch(r"[a-z0-9]*(\.[\w-]+)?", sel) and sel:
                rules.setdefault(sel, []).extend(decls)
    return rules


class _Frame:
    """One open element: its tag, the character style inside it, and paragraph settings."""

    def __init__(self, tag, char, indent, align, pre, list_kind=None, margin_bottom=0.0):
        self.tag, self.char, self.indent, self.align, self.pre = tag, char, indent, align, pre
        self.list_kind, self.counter, self.margin_bottom = list_kind, 0, margin_bottom
        self.link = False
        self.table = 0        # number of the (outermost) table this element is in, 0 = none
        self.head = False     # inside <thead>
        self.cell = False     # inside a cell of that table: everything here is one line
        self.outer_cell = False   # the <td>/<th> of that table itself


class _Reader(HTMLParser):
    def __init__(self, css: str = "", px_pt: float = 0.75):
        super().__init__(convert_charrefs=True)
        self.rules = _stylesheet(css)
        self.px_pt = px_pt
        root = _Frame("", {}, 0, None, False)
        self.stack = [root]
        self.paras: list[dict] = []
        self.pending_before = 0.0
        self.skip = 0
        self.tables = 0
        self._new_para()

    # paragraphs
    def _new_para(self):
        top = self.stack[-1]
        self.cur = {"runs": [], "indent": top.indent, "align": top.align, "prefix": None,
                    "after_break": False, "table": top.table, "cells": 0, "span": 0,
                    "th": True, "gap": False}

    def _trim_space(self):
        runs = self.cur["runs"]
        if runs and runs[-1][0].endswith(" "):
            runs[-1] = (runs[-1][0].rstrip(" "), runs[-1][1])

    def _flush(self, keep_empty=False):
        """End the current paragraph. Empty ones are dropped unless keep_empty (a table
        row is always kept: its cells may all be empty)."""
        cur = self.cur
        if cur["runs"] and cur["runs"][-1][0].endswith(" ") and not self.stack[-1].pre:
            text, style = cur["runs"][-1]
            cur["runs"][-1] = (text.rstrip(" "), style)
        if cur["cells"] and cur["span"]:
            cur["runs"].append(("\t" * cur["span"], {}))
        if cur["runs"] or keep_empty or cur["cells"]:
            row = bool(cur["cells"] and cur["table"])
            self.paras.append({"runs": cur["runs"], "before": self.pending_before, "after": 0.0,
                               "indent": cur["indent"], "align": cur["align"],
                               "table": cur["table"] if row else 0, "th": row and cur["th"]})
            self.pending_before = 0.0
        self._new_para()

    def _start_cell(self, tag, attrs, parent):
        """A <td> or <th> of the outermost table: a tab before every cell but the first
        (one more per column a cell before it spanned)."""
        cur = self.cur
        if cur["cells"]:
            self._trim_space()
            cur["runs"].append(("\t" * (1 + cur["span"]), {}))
        m = re.match(r"\d+", attrs.get("colspan") or "")
        cur["span"] = min(int(m.group()), 50) - 1 if m and int(m.group()) > 1 else 0
        cur["cells"] += 1
        cur["th"] = cur["th"] and (tag == "th" or parent.head)
        cur["gap"] = False

    def _cell_of(self):
        """The open cell of the outermost table, unless a table inside it is open."""
        for frame in reversed(self.stack):
            if frame.outer_cell:
                return frame
            if frame.tag == "table":
                return None
        return None

    def _add_text(self, text, style):
        cur = self.cur
        if cur["prefix"]:
            cur["runs"].append((cur["prefix"], dict(style)))
            cur["prefix"] = None
        cur["runs"].append((text, dict(style)))

    # styles
    def _rules_for(self, tag, attrs) -> list[tuple[str, str]]:
        decls = list(self.rules.get(tag, []))
        for cls in (attrs.get("class") or "").split():
            cls = cls.lower()
            decls += self.rules.get("." + cls, []) + self.rules.get(f"{tag}.{cls}", [])
        return decls + _declarations(attrs.get("style") or "")

    def _apply(self, frame, decls, margins):
        char = frame.char
        size_pt = char.get("size") or DEFAULT_SIZE
        for name, value in decls:
            low = value.lower()
            if name == "font-weight":
                char["b"] = low in ("bold", "bolder") or (low.isdigit() and int(low) >= 600)
            elif name == "font-style":
                char["i"] = low in ("italic", "oblique")
            elif name in ("text-decoration", "text-decoration-line"):
                char["u"] = "underline" in low
                char["s"] = "line-through" in low
            elif name == "font-size":
                if low in _KEYWORD_SIZES:
                    char["size"] = _KEYWORD_SIZES[low] and round(_KEYWORD_SIZES[low])
                elif (pt := _length_pt(low, size_pt, self.px_pt)) is not None and pt > 0:
                    char["size"] = round(pt)
                size_pt = char.get("size") or DEFAULT_SIZE
            elif name == "font-family":
                char["family"], mono = _family(value)
                char["m"] = mono or (char.get("m") and char["family"] is None)
            elif name == "font":
                self._apply_font_shorthand(char, value, size_pt)
                size_pt = char.get("size") or DEFAULT_SIZE
            elif name == "color":
                char["color"] = _colour(value)
            elif name == "text-align" and low in ("center", "right", "left", "justify", "start"):
                frame.align = low if low in ("center", "right") else None
            elif name == "white-space":
                frame.pre = low.startswith("pre") or low == "break-spaces"
            elif name in ("margin", "margin-top", "margin-bottom"):
                parts = value.split()
                if name == "margin":
                    top = parts[0] if parts else ""
                    bottom = parts[2] if len(parts) > 2 else top
                    pairs = [("top", top), ("bottom", bottom)]
                else:
                    pairs = [(name.split("-")[1], value)]
                for side, length in pairs:
                    pt = _length_pt(length, size_pt, self.px_pt)
                    if pt is not None:
                        margins[side] = max(0.0, pt)
        if char.get("size") is not None:
            char["size"] = min(MAX_SIZE, max(MIN_SIZE, char["size"]))

    def _apply_font_shorthand(self, char, value, size_pt):
        tokens = value.split()
        for i, tok in enumerate(tokens):
            size_part = tok.split("/")[0]
            pt = _length_pt(size_part, size_pt, self.px_pt)
            if pt is not None and re.search(r"[a-z%]", size_part.lower()):
                for word in tokens[:i]:
                    low = word.lower()
                    if low in ("italic", "oblique"):
                        char["i"] = True
                    elif low in ("bold", "bolder") or (low.isdigit() and int(low) >= 600):
                        char["b"] = True
                char["size"] = round(pt)
                family, mono = _family(" ".join(tokens[i + 1:]))
                char["family"], char["m"] = family, mono
                return

    # parser callbacks
    def handle_starttag(self, tag, attrs_list):
        attrs = {k: v or "" for k, v in attrs_list}
        if tag in _SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        cell = self._cell_of()
        if cell and tag in ("td", "th", "tr", "thead", "tbody", "tfoot"):
            self.handle_endtag(cell.tag)  # the cell was left open (allowed in HTML)
            cell = None
        if tag == "tr" and self.stack[-1].tag == "tr":
            self.handle_endtag("tr")
        parent = self.stack[-1]
        if parent.cell:
            if tag in _BLOCKS or tag in ("br", "td", "th"):
                # Inside a cell, line breaks, paragraphs and tables inside it are spaces.
                self.cur["gap"] = True
                if tag in _VOID:
                    return
                frame = self._child(tag, parent, attrs, {})
                frame.pre = False
                self.stack.append(frame)
                return
        elif parent.table and tag in ("td", "th"):
            self._start_cell(tag, attrs, parent)
            frame = self._child(tag, parent, attrs, {})
            frame.cell = frame.outer_cell = True
            frame.pre = False
            self.stack.append(frame)
            return
        if tag == "br":
            self._flush(keep_empty=self.cur["after_break"] or not self.cur["runs"])
            self.cur["after_break"] = True
            return
        if tag in _VOID and tag != "hr":
            return
        if tag in ("p", "li", "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd") and \
                self.stack[-1].tag == "p":
            self.handle_endtag("p")       # <p> can't hold another paragraph: close it
        if tag == "li":
            while self.stack[-1].tag == "li":
                self.handle_endtag("li")
        parent = self.stack[-1]
        margins: dict = {}
        frame = self._child(tag, parent, attrs, margins)
        if tag == "table" and not parent.table:
            self.tables += 1
            frame.table = self.tables
        if tag in _BLOCKS:
            in_empty_item = parent.tag == "li" and not self.cur["runs"]
            if not in_empty_item:
                self._flush()
            self.pending_before = max(self.pending_before, margins.get("top", 0.0))
            frame.margin_bottom = margins.get("bottom", 0.0)
            if tag == "li":
                frame.indent = parent.indent + 1
                self.stack.append(frame)
                self._new_para()
                kind = parent.list_kind or "ul"
                parent.counter += 1
                level = sum(1 for f in self.stack if f.list_kind == "ul")
                self.cur["prefix"] = (f"{parent.counter}. " if kind == "ol"
                                      else BULLETS[min(level, 2) - 1 if level else 0])
                return
            self.stack.append(frame)
            if in_empty_item:
                self.cur["align"] = frame.align
            else:
                self._new_para()
            if tag == "hr":
                self._add_text("―" * 12, {})
                self.handle_endtag("hr")
            return
        self.stack.append(frame)

    def _child(self, tag, parent, attrs, margins) -> _Frame:
        """A new open element inside ``parent``, with its own and inherited style."""
        frame = _Frame(tag, dict(parent.char), parent.indent, parent.align, parent.pre)
        frame.link = parent.link
        frame.table, frame.cell = parent.table, parent.cell
        frame.head = parent.head or tag == "thead"
        self._tag_defaults(tag, frame, margins, attrs)
        self._apply(frame, self._rules_for(tag, attrs), margins)
        return frame

    def _tag_defaults(self, tag, frame, margins, attrs):
        char = frame.char
        em = char.get("size") or DEFAULT_SIZE
        if tag in ("b", "strong"):
            char["b"] = True
        elif tag in ("i", "em", "cite", "var", "dfn"):
            char["i"] = True
        elif tag in ("u", "ins"):
            char["u"] = True
        elif tag in ("s", "strike", "del"):
            char["s"] = True
        elif tag in ("code", "kbd", "samp", "tt", "pre"):
            char["m"] = True
            if tag == "pre":
                frame.pre = True
                margins["top"] = margins["bottom"] = em
        elif tag == "a" and attrs.get("href"):
            char["u"], char["color"] = True, _LINK_COLOUR
            char["link"] = safe_link(attrs["href"])
            frame.link = True
        elif tag in _HEADINGS:
            size, margin = _HEADINGS[tag]
            char["size"] = round(em * size)
            char["b"] = True
            margins["top"] = margins["bottom"] = round(em * size) * margin
        elif tag == "p":
            in_item = any(f.tag == "li" for f in self.stack)
            margins["top"] = margins["bottom"] = 0.0 if in_item else em
        elif tag in ("ul", "ol"):
            frame.list_kind = tag
            nested = any(f.list_kind for f in self.stack)
            margins["top"] = margins["bottom"] = 0.0 if nested else em
            if tag == "ol":
                try:
                    frame.counter = int(attrs.get("start") or 1) - 1
                except ValueError:
                    pass
        elif tag == "blockquote":
            frame.indent += 1
            margins["top"] = margins["bottom"] = em
        elif tag == "center":
            frame.align = "center"
        elif tag in ("td", "th"):
            if tag == "th":
                char["b"] = True

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag in _VOID or not any(f.tag == tag for f in self.stack[1:]):
            return
        while True:
            frame = self.stack.pop()
            if frame.cell:
                if frame.tag in _BLOCKS:
                    self.cur["gap"] = True
            elif frame.tag in _BLOCKS:
                self._flush()
                if self.paras and frame.margin_bottom:
                    last = self.paras[-1]
                    last["after"] = max(last["after"], frame.margin_bottom)
                self._new_para()
            if frame.tag == tag:
                break

    def handle_data(self, data):
        if self.skip:
            return
        frame = self.stack[-1]
        style = {k: v for k, v in frame.char.items() if v}
        if frame.cell:
            self._cell_text(data, style)
            return
        if frame.table and not data.strip():
            return                    # spaces between rows and cells of a table
        if frame.pre:
            lines = data.replace("\r\n", "\n").replace("\r", "\n").split("\n")
            for i, line in enumerate(lines):
                if i:
                    self._flush(keep_empty=True)
                if line:
                    self._add_text(line.replace("\xa0", " "), style)
            return
        text = re.sub(r"[ \t\n\r\f]+", " ", data)
        runs = self.cur["runs"]
        if not runs or runs[-1][0].endswith((" ", "\t")):
            text = text.lstrip(" ")
        if text:
            self.cur["after_break"] = False
            self._add_text(text.replace("\xa0", " "), style)

    def _cell_text(self, data, style):
        """Text in a table cell: one line, no tabs (they would split the cell)."""
        text = re.sub(r"[ \t\n\r\f]+", " ", data)
        cur = self.cur
        runs = cur["runs"]
        ends_open = not runs or runs[-1][0].endswith((" ", "\t"))
        if cur["gap"] and text.strip() and not ends_open:
            text = " " + text.lstrip(" ")
        elif ends_open:
            text = text.lstrip(" ")
        if text:
            if text.strip():
                cur["gap"] = False
            self._add_text(text.replace("\xa0", " "), style)

    def close(self):
        super().close()
        self._flush()


def _fragment(html: str) -> tuple[str, str]:
    """(stylesheet text, the part of the page that was copied)."""
    css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", html, flags=re.S | re.I))
    m = re.search(r"<!--\s*StartFragment\s*-->(.*?)<!--\s*EndFragment\s*-->", html,
                  flags=re.S | re.I)
    return css, (m[1] if m else html)


def from_html(html: str) -> list[tuple[str, tuple]]:
    """Pasted HTML -> runs, keeping bold, italic, underline, size, font, colour, links,
    headings, lists, tables (one line per row, cells split by tabs) and the space
    between paragraphs."""
    css, body = _fragment(html or "")
    # The Mac's own converter (used for RTF) writes point sizes as px.
    reader = _Reader(css, px_pt=1.0 if "Cocoa HTML Writer" in (html or "") else 0.75)
    reader.feed(body)
    reader.close()
    paras = reader.paras
    # Space between two paragraphs is the larger of the two margins, as in a browser.
    for prev, nxt in zip(paras, paras[1:]):
        prev["after"] = max(prev["after"], nxt["before"])
        nxt["before"] = 0.0
    if paras:
        paras[0]["before"] = 0.0
        paras[-1]["after"] = 0.0
    runs = []
    for n, para in enumerate(paras):
        ptags = para_tags({"before": min(MAX_SPACE, round(para["before"])),
                           "after": min(MAX_SPACE, round(para["after"])),
                           "indent": para["indent"], "align": para["align"],
                           "table": para["table"], "th": para["th"]})
        for text, style in para["runs"]:
            runs.append((text, char_tags(style) + ptags))
        if n < len(paras) - 1:
            runs.append(("\n", ptags))
    return strip(runs)


# -- HTML out -----------------------------------------------------------------
def _lines(runs) -> list[tuple[list, tuple]]:
    """Runs -> [(pieces of the line, the line's tags)], one per paragraph. A line's tags
    are those of the newline that ends it (or of its last piece)."""
    lines, pieces = [], []
    for text, tags in merge(runs):
        parts = text.split("\n")
        for i, part in enumerate(parts):
            if i:
                lines.append((pieces, tuple(tags)))
                pieces = []
            if part:
                pieces.append((part, tuple(tags)))
    if pieces:
        lines.append((pieces, pieces[-1][1]))
    return lines


def _css(style: dict) -> str:
    css = []
    if style.get("family"):
        css.append(f"font-family:'{style['family']}'")
    elif style.get("m"):
        css.append("font-family:monospace")
    if style.get("size"):
        css.append(f"font-size:{style['size']}pt")
    if style.get("b"):
        css.append("font-weight:bold")
    if style.get("i"):
        css.append("font-style:italic")
    lines = [w for k, w in (("u", "underline"), ("s", "line-through")) if style.get(k)]
    if lines:
        css.append("text-decoration:" + " ".join(lines))
    if style.get("color"):
        css.append(f"color:{style['color']}")
    return ";".join(css)


def _spans(pieces) -> str:
    """A <span> per formatted piece; neighbouring pieces of one link share one <a>."""
    out, link = [], None
    for text, tags in pieces:
        style = style_of(tags)
        if style.get("link") != link:
            if link:
                out.append("</a>")
            link = style.get("link")
            if link:
                out.append(f'<a href="{_html.escape(link)}">')
        css = _css(style)
        out.append(f'<span style="{css}">{_html.escape(text)}</span>' if css
                   else _html.escape(text))
    if link:
        out.append("</a>")
    return "".join(out)


def _table(rows: list[tuple[list, tuple]]) -> _tables.Table:
    """Lines of one table -> a shared Table. A cell is bold when all its letters are;
    leading header rows (th) are its header rows."""
    grid = []
    for pieces, _ in rows:
        cells = [[]]
        for text, tags in pieces:
            for i, part in enumerate(text.split("\t")):
                if i:
                    cells.append([])
                if part:
                    cells[-1].append((part, tags))
        grid.append(cells)
    header = 0
    for _, tags in rows:
        if "th" not in tags:
            break
        header += 1
    table_rows = []
    for n, cells in enumerate(grid):
        row = []
        for cell in cells:
            text = "".join(t for t, _ in cell)
            bold = n >= header and any(t.strip() for t, _ in cell) and all(
                style_of(tags).get("b") for t, tags in cell if t.strip())
            row.append(_tables.Cell(text, bool(bold)))
        table_rows.append(row)
    return _tables.Table(table_rows, header)


def to_html(runs, table_style: str = "document") -> str:
    """Runs -> HTML with every style inline (email programs drop style blocks): one <p>
    per paragraph, a <span> per formatted piece, <a> for links, and each table written by
    the shared tables part in ``table_style`` (see tables.HTML_STYLES)."""
    out, lines = [], _lines(runs)
    i = 0
    while i < len(lines):
        pieces, tags = lines[i]
        style = style_of(tags)
        if style.get("table"):
            j = i
            while j < len(lines) and style_of(lines[j][1]).get("table") == style["table"]:
                j += 1
            out.append(_tables.to_html(_table(lines[i:j]), table_style))
            i = j
            continue
        css = [f"margin:{style.get('before', 0)}pt 0 {style.get('after', 0)}pt "
               f"{INDENT_PT * style.get('indent', 0)}pt"]
        if style.get("align"):
            css.append(f"text-align:{style['align']}")
        text = "".join(t for t, _ in pieces)
        if "\t" in text or "  " in text or text.startswith(" "):
            css.append("white-space:pre-wrap")
        body = _spans(pieces) or "<br>"
        out.append(f'<p style="{";".join(css)}">{body}</p>')
        i += 1
    return "".join(out)
