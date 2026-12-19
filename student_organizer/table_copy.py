"""Copying tables out of the app and pasting tables into plain boxes: what goes on the clipboard and
what a paste inserts. No window code (widgets.Table and rich_box do the copying and pasting).

Also the one home of the copy-format setting: where copied tables are meant to be pasted (a
tables.FORMATS key). Released copies always copy for a document; dev mode passes its setting in
through ``use_table_format``.
"""

from __future__ import annotations

from .shared_parts import rich_tables, tables

DEFAULT_COPY_FORMAT = rich_tables.DEFAULT_COPY_FORMAT
_copy_format = None                       # dev mode's setting reader; released: always the default


def use_table_format(read) -> None:
    """Dev mode: copied tables follow ``read()`` (a tables.FORMATS key), read at each copy."""
    global _copy_format
    _copy_format = read


def table_copy_format() -> str:
    """The format a copied table is written in now: the setting's key, or the default when there
    is none or it is unknown or fails."""
    return rich_tables.copy_format(_copy_format or DEFAULT_COPY_FORMAT)


def table_of(headings, rows) -> "tables.Table":
    """Rows (headings first, bold, when given) as the shared table model."""
    head = [[tables.Cell(str(h), True) for h in headings]] if headings else []
    body = [[tables.Cell("" if v is None else str(v)) for v in row] for row in rows]
    return tables.Table(head + body, len(head))


def flavours(headings, rows, fmt: str | None = None) -> dict:
    """What copying these rows puts on the clipboard: {plain, html, rtf} (None = left out), in
    ``fmt`` or the current format."""
    return tables.flavours(table_of(headings, rows), fmt or table_copy_format())


def plain_paste(html: str | None, plain: str | None) -> str:
    """What a paste puts into a plain (small) text box: a table on the clipboard becomes
    tab-separated text (one line per row); anything else is the plain text as it is."""
    found = tables.detect(html, plain)
    return tables.to_tsv(found) if found is not None else (plain or "")
