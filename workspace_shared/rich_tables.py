"""rich_tables: tables inside formatted text (rich_text runs), pure logic, no window code.

A table row is one line whose tags include ``table:<n>`` (``th`` too for a header row);
its cells are separated by tabs and never hold a line break (pasted breaks become
spaces). Used by rich_box (the Tk box) and paste_choice; tested without a window.

    lines(runs), blocks(runs), has_table(runs), table_runs(table, number)
    next_table_number(runs)
    column_widths(rows, measure, header_rows), tab_stops(widths), stripe_rows(...)
    copy_format(value), copy_flavours(runs, fmt)
"""
from __future__ import annotations

from . import rich_text, tables

CELL_PAD_PX = 16          # space after the widest text of a column
MIN_COLUMN_PX = 24
DEFAULT_COPY_FORMAT = "document"


def table_no(tags) -> int | None:
    """The table number in a line's tags, or None."""
    for t in tags:
        if t.startswith("table:") and t[6:].isdigit():
            return int(t[6:])
    return None


def has_table(runs) -> bool:
    return any(table_no(tags) is not None for _, tags in runs)


def next_table_number(runs) -> int:
    """A table number not used in `runs` (one more than the largest)."""
    return max((n for _, tags in runs if (n := table_no(tags)) is not None), default=0) + 1


def lines(runs) -> list[tuple[list, tuple]]:
    """Runs -> [(the line's runs, its newline included; the line's tags)]. A line's tags
    are those of its newline (paragraph tags sit there), else of its last piece."""
    out, pieces = [], []
    for text, tags in runs:
        tags = tuple(tags)
        parts = text.split("\n")
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            piece = part if last else part + "\n"
            if piece:
                pieces.append((piece, tags))
            if not last:
                out.append((pieces, tags))
                pieces = []
    if pieces:
        out.append((pieces, pieces[-1][1]))
    return out


def _table_of(rows) -> tables.Table:
    """Table lines -> a Table: cells from the tab-separated text, header rows = leading
    `th` lines, a body cell bold when all its letters are (as rich_text.to_html)."""
    grid = []
    for pieces, _ in rows:
        cells = [[]]
        for text, tags in pieces:
            for i, part in enumerate(text.rstrip("\n").split("\t")):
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
    out = []
    for n, cells in enumerate(grid):
        row = []
        for cell in cells:
            bold = n >= header and any(t.strip() for t, _ in cell) and all(
                rich_text.style_of(tags).get("b") for t, tags in cell if t.strip())
            row.append(tables.Cell("".join(t for t, _ in cell), bool(bold)))
        out.append(row)
    width = max(len(r) for r in out)
    return tables.Table([r + [tables.Cell()] * (width - len(r)) for r in out], header)


def blocks(runs) -> list[tuple[list, tables.Table | None]]:
    """Split runs into stretches: (runs, None) for ordinary text, (runs, Table) for the
    lines of one table (the same table number on neighbouring lines)."""
    groups: list = []
    for pieces, tags in lines(runs):
        no = table_no(tags)
        if groups and groups[-1][0] == no:
            groups[-1][1].append((pieces, tags))
        else:
            groups.append((no, [(pieces, tags)]))
    return [([p for pieces, _ in rows for p in pieces],
             _table_of(rows) if no is not None else None) for no, rows in groups]


def _one_line(text: str) -> str:
    return " ".join(text.replace("\t", " ").splitlines())


def table_runs(table: tables.Table, number: int) -> list[tuple[str, tuple]]:
    """A Table as runs: one line per row ending in a newline, tagged table:<number>,
    header rows also `th` and bold, bold cells bold. Tabs and line breaks inside a cell
    become spaces (a row is one line)."""
    width = max((len(r) for r in table.rows), default=0)
    runs = []
    for i, row in enumerate(table.rows):
        line = [f"table:{number}"] + (["th"] if i < table.header_rows else [])
        cells = list(row) + [tables.Cell()] * (width - len(row))
        for j, cell in enumerate(cells):
            if j:
                runs.append(("\t", tuple(line)))
            text = _one_line(cell.text)
            if text:
                bold = cell.bold or i < table.header_rows
                runs.append((text, tuple(line + (["font:::b"] if bold else []))))
        runs.append(("\n", tuple(line)))
    return runs


# -- how a table looks in the box ----------------------------------------------------------
def column_widths(rows, measure, header_rows: int = 0, pad: int = CELL_PAD_PX,
                  least: int = MIN_COLUMN_PX) -> list[int]:
    """Pixel width of each column: its widest cell (measure(text, bold) -> px; header
    rows measured bold) plus `pad`, at least `least`. Rows may differ in length."""
    widths: list[int] = []
    for i, row in enumerate(rows):
        for j, text in enumerate(row):
            w = max(least, measure(text, i < header_rows) + pad)
            if j == len(widths):
                widths.append(w)
            elif w > widths[j]:
                widths[j] = w
    return widths


def tab_stops(widths) -> list[int]:
    """Where each column after the first starts (pixels from the line's left margin)."""
    stops, x = [], 0
    for w in widths[:-1]:
        x += w
        stops.append(x)
    return stops


def stripe_rows(header_rows: int, row_count: int) -> list[int]:
    """Which rows (0-based) are shaded: every second body row, the first body row plain."""
    return [i for i in range(header_rows, row_count) if (i - header_rows) % 2 == 1]


# -- copying ---------------------------------------------------------------------------
def copy_format(value) -> str:
    """The table copy format in force: `value` is a tables.FORMATS key or a callable
    giving one (read at copy time, so a changed setting counts at once); anything
    unknown, or a callable that fails, means the default."""
    try:
        key = value() if callable(value) else value
    except Exception:
        key = None
    return key if key in dict(tables.FORMATS) else DEFAULT_COPY_FORMAT


def copy_flavours(runs, fmt: str) -> dict:
    """What copying these runs puts on the clipboard: {plain, html, rtf} (None = left out).

    - No table: the plain text, and HTML when anything is formatted.
    - With a table, format 'plain': plain text only (cells tab-separated).
    - Otherwise HTML with tables in the format's style (rich_text.to_html); plain text
      with tables tab-separated, or as a spaced grid for 'email'; RTF only for
      'document' / 'ours' when the runs are exactly one table (RTF here holds tables
      only, so text around a table goes as HTML, which Word, Pages and Docs all read).
    A selection of only some rows or cells of a table still copies as a table.
    """
    text = rich_text.plain(runs)
    parts = blocks(runs)
    found = [t for _, t in parts if t is not None]
    if not found:
        return {"plain": text, "html": rich_text.to_html(runs) if rich_text.has_format(runs)
                else None, "rtf": None}
    if fmt == "plain":
        return {"plain": text, "html": None, "rtf": None}
    if fmt == "email":
        text = "".join(
            rich_text.plain(r) if t is None else
            tables.to_grid_text(t) + ("\n" if rich_text.plain(r).endswith("\n") else "")
            for r, t in parts)
    rtf = tables.to_rtf(found[0]) if fmt in ("document", "ours") and len(parts) == 1 else None
    return {"plain": text, "html": rich_text.to_html(runs, table_style=fmt), "rtf": rtf}
