"""The session-notes PDF sent with an update: a contents list at the top (each line
links to its session), then each session's AI summary on its own page(s) under a
heading band, keeping the summary's formatting. Layout only; pdf.py writes the file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from . import pdf
from .shared_parts import rich_text
from .sessions import session_label

MARGIN = 54                         # 3/4 inch on every side
TOP = pdf.PAGE_H - MARGIN
BOTTOM = MARGIN + 18                # room for the page footer
WIDTH = pdf.PAGE_W - 2 * MARGIN
BODY_PT = 10.5                      # text with no size of its own
LINE = 1.3                          # line height, as a multiple of the font size
INDENT_PT = 18                      # one list level, as in the app's text box
BAND = "#e8eef7"                    # session heading band
GREY = "#555555"
TOC_ROW = 18                        # height of one contents line
NO_SUMMARY = "(No AI summary saved for this session.)"


# -- turning formatted text into lines --------------------------------------
@dataclass
class Piece:
    text: str
    font: str
    size: float
    colour: str | None = None
    underline: bool = False

    @property
    def width(self) -> float:
        return pdf.text_width(self.text, self.font, self.size)


@dataclass
class Line:
    pieces: list = field(default_factory=list)
    indent: float = 0
    align: str = "left"
    space_before: float = 0
    space_after: float = 0
    size: float = BODY_PT

    @property
    def height(self) -> float:
        return max([p.size for p in self.pieces] + [self.size]) * LINE

    @property
    def width(self) -> float:
        return sum(p.width for p in self.pieces)


def _piece(text: str, style: dict) -> Piece:
    mono = bool(style.get("m")) or (style.get("family") or "").lower() in (
        "courier", "courier new", "consolas", "menlo", "monaco")
    font = pdf.FONTS[("mono" if mono else "sans", bool(style.get("b")), bool(style.get("i")))]
    return Piece(text, font, float(style.get("size") or BODY_PT), style.get("color"),
                 bool(style.get("u")))


def _paragraphs(runs):
    """[(paragraph style, [(text, style), ...]), ...]: runs split at line breaks.
    A paragraph's spacing, indent and alignment come from its first piece."""
    paragraphs, current = [], []
    for text, tags in runs:
        style = rich_text.style_of(tags)
        parts = text.split("\n")
        for i, part in enumerate(parts):
            if i:
                paragraphs.append(current)
                current = []
            if part:
                current.append((part, style))
    paragraphs.append(current)
    return [((p[0][1] if p else {}), p) for p in paragraphs]


def lines_of(runs, width: float = WIDTH) -> list[Line]:
    """Formatted runs wrapped into lines no wider than ``width``."""
    out = []
    for style, pieces in _paragraphs(runs):
        indent = INDENT_PT * (style.get("indent") or 0)
        line = Line(indent=indent, align=style.get("align") or "left",
                    space_before=style.get("before") or 0,
                    size=float((pieces[0][1].get("size") if pieces else None) or BODY_PT))
        first = line
        for text, piece_style in pieces:
            for word in re.findall(r"\S+|\s+", text):
                piece = _piece(word, piece_style)
                if word.isspace() and not line.pieces:
                    continue                    # no spaces at the start of a wrapped line
                if line.pieces and line.width + piece.width > width - indent and not word.isspace():
                    out.append(line)
                    line = Line(indent=indent + (INDENT_PT * 0.55 if style.get("indent") else 0),
                                align=line.align, size=line.size)
                while piece.width > width - line.indent and len(piece.text) > 1:
                    # a single word wider than the page: break it
                    cut = len(piece.text) - 1
                    while cut > 1 and pdf.text_width(piece.text[:cut], piece.font,
                                                     piece.size) > width - line.indent:
                        cut -= 1
                    line.pieces.append(Piece(piece.text[:cut], piece.font, piece.size,
                                             piece.colour, piece.underline))
                    out.append(line)
                    line = Line(indent=line.indent, align=line.align, size=line.size)
                    piece = Piece(piece.text[cut:], piece.font, piece.size, piece.colour,
                                  piece.underline)
                line.pieces.append(piece)
        while line.pieces and line.pieces[-1].text.isspace():
            line.pieces.pop()
        line.space_after = style.get("after") or 0
        out.append(line)
        first.space_before = style.get("before") or 0
    return out


# -- pages ---------------------------------------------------------------------
class _Writer:
    """Places lines on pages, starting a new page when one is full."""

    def __init__(self, doc: pdf.Document, footer: str):
        self.doc, self.footer = doc, footer
        self.page, self.y = None, TOP

    def new_page(self) -> int:
        self.page = self.doc.new_page()
        self.y = TOP
        return len(self.doc.pages) - 1

    def room(self, height: float) -> None:
        if self.page is None or self.y - height < BOTTOM:
            self.new_page()

    def write(self, line: Line) -> None:
        if self.y != TOP:
            self.y -= line.space_before
        self.room(line.height)
        self.y -= line.height
        x = MARGIN + line.indent
        if line.align in ("center", "right"):
            spare = WIDTH - line.indent - line.width
            x += spare / 2 if line.align == "center" else spare
        baseline = self.y + line.height * 0.25
        for piece in line.pieces:
            self.page.text(x, baseline, piece.text, piece.font, piece.size, piece.colour,
                           piece.underline)
            x += piece.width
        self.y -= line.space_after

    def finish(self) -> None:
        """Footer on every page: the document's name and 'Page n of N'."""
        total = len(self.doc.pages)
        for n, page in enumerate(self.doc.pages, start=1):
            page.line(MARGIN, MARGIN + 10, pdf.PAGE_W - MARGIN, MARGIN + 10, 0.5, "#bbbbbb")
            page.text(MARGIN, MARGIN, self.footer, "Helvetica", 8, GREY)
            label = f"Page {n} of {total}"
            page.text(pdf.PAGE_W - MARGIN - pdf.text_width(label, "Helvetica", 8), MARGIN,
                      label, "Helvetica", 8, GREY)


def _heading_band(w: _Writer, number: int, total: int, s) -> None:
    """The band at the top of a session: 'Session 2 of 5', date and title."""
    height = 54
    w.y -= height
    w.page.box(MARGIN - 6, w.y, WIDTH + 12, height, BAND)
    w.page.text(MARGIN, w.y + height - 16, f"Session {number} of {total}", "Helvetica-Bold",
                9, GREY)
    w.page.text(MARGIN, w.y + height - 34, session_label(s), "Helvetica-Bold", 15)
    details = " · ".join(x for x in (s["subject"] or "", s["title"] or "",
                                     f"{s['duration_min']} minutes" if s["duration_min"] else "")
                         if x)
    if details:
        w.page.text(MARGIN, w.y + 8, details, "Helvetica", 10, GREY)
    w.y -= 14


def _summary_runs(s):
    return rich_text.load(s["ai_summary_rich"], s["ai_summary"]) or [(s["ai_summary"] or "", ())]


def build(student: str, sessions, written: datetime | None = None) -> pdf.Document:
    """The notes PDF for ``sessions`` (rows with meeting_at, duration_min, subject,
    title, ai_summary, ai_summary_rich), oldest first."""
    sessions = sorted(sessions, key=lambda s: s["meeting_at"] or "")
    written = written or datetime.now()
    title = f"Session notes: {student}"
    doc = pdf.Document(title)
    w = _Writer(doc, f"{title} · written {written:%b} {written.day}, {written:%Y}")

    # Contents: its size depends only on the number of sessions, so the pages it takes
    # are known before the sessions are placed and their page numbers found.
    w.new_page()
    w.page.text(MARGIN, w.y - 22, title, "Helvetica-Bold", 20)
    span = (f"{session_label(sessions[0]).split(',')[0]} to "
            f"{session_label(sessions[-1]).split(',')[0]}" if sessions else "")
    w.page.text(MARGIN, w.y - 42, f"{len(sessions)} session{'s' * (len(sessions) != 1)}"
                + (f", {span}" if len(sessions) > 1 else ""), "Helvetica", 11, GREY)
    w.page.text(MARGIN, w.y - 76, "Contents", "Helvetica-Bold", 13)
    w.page.line(MARGIN, w.y - 82, MARGIN + WIDTH, w.y - 82, 0.75, "#888888")
    w.y -= 90
    toc_rows = []                              # (page, y) of each contents line
    for _ in sessions:
        w.room(TOC_ROW)
        w.y -= TOC_ROW
        toc_rows.append((w.page, w.y))

    starts = []
    for n, s in enumerate(sessions, start=1):
        starts.append(w.new_page())
        _heading_band(w, n, len(sessions), s)
        text = s["ai_summary"] or ""
        if text.strip():
            for line in lines_of(_summary_runs(s)):
                w.write(line)
        else:
            w.write(Line([Piece(NO_SUMMARY, "Helvetica-Oblique", BODY_PT, GREY)]))
        doc.bookmark(f"{n}. {session_label(s)}" + (f" — {s['subject']}" if s["subject"] else ""),
                     starts[-1])

    for n, (s, (page, y), start) in enumerate(zip(sessions, toc_rows, starts), start=1):
        label = f"{n}.  {session_label(s)}" + "".join(
            f"  —  {x}" for x in (s["subject"], s["title"]) if x)
        number = f"page {start + 1}"
        room = WIDTH - pdf.text_width(number, "Helvetica", 11) - 12
        while pdf.text_width(label, "Helvetica", 11) > room and len(label) > 4:
            label = label[:-2].rstrip() + "…"
        page.text(MARGIN, y + 5, label, "Helvetica", 11, "#1a5fb4")
        page.text(MARGIN + WIDTH - pdf.text_width(number, "Helvetica", 11), y + 5, number,
                  "Helvetica", 11, GREY)
        page.link((MARGIN, y, MARGIN + WIDTH, y + TOC_ROW), start)
    w.finish()
    return doc
