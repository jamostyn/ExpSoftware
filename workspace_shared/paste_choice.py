"""paste_choice: what to do with a table that is being pasted into a formatted text box.

    options(table) -> [(key, label), ...]   first = the default, last = Cancel
    prompt(table) -> str                    the question above the buttons
    apply(key, table, runs=None, first_number=1) -> runs, or None for Cancel
    what_to_paste(html, plain, ask, first_number, ask_tables) -> (runs, plain text)
    ask(parent, table, place=None) -> key   the small window that asks (Tk)

Choices: Keep as a table (default) / Tab-separated text / Plain text (cells spaced) /
Cancel. Everything except `ask` is pure and tested without a window; `ask` only draws
the options and returns the key that was clicked. tkinter is imported inside `ask`.
Plain small fields never ask: they paste the clipboard's plain text, which for a copied
table is already tab-separated (rich_box: ask_tables=False does the same).
"""
from __future__ import annotations

from . import rich_tables, rich_text, tables

TABLE, TSV, SPACED, CANCEL = "table", "tsv", "spaced", "cancel"
_LABELS = {TABLE: "Keep as a table", TSV: "Tab-separated text",
           SPACED: "Plain text (cells spaced)", CANCEL: "Cancel"}
DEFAULT = TABLE


def options(table: tables.Table) -> list[tuple[str, str]]:
    """The choices, default first, Cancel last."""
    return [(k, _LABELS[k]) for k in (TABLE, TSV, SPACED, CANCEL)]


def size_words(table: tables.Table) -> str:
    rows = len(table.rows)
    cols = max((len(r) for r in table.rows), default=0)
    return f"{rows} row{'s' * (rows != 1)}, {cols} column{'s' * (cols != 1)}"


def prompt(table: tables.Table) -> str:
    return f"The clipboard holds a table ({size_words(table)}). Paste it as:"


def _without_table_tags(runs):
    return [(t, tuple(x for x in tags if x != "th" and not x.startswith("table:")))
            for t, tags in runs]


def _renumbered(runs, first_number: int):
    """Tables get numbers from first_number on, in order, so they can't join a table
    already in the box."""
    seen: dict[int, int] = {}
    out = []
    for text, tags in runs:
        new = []
        for t in tags:
            no = rich_tables.table_no([t])
            if no is not None:
                seen.setdefault(no, first_number + len(seen))
                t = f"table:{seen[no]}"
            new.append(t)
        out.append((text, tuple(new)))
    return out


def _ends_lines(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def apply(key: str, table: tables.Table, runs=None, first_number: int = 1):
    """The runs to insert for the chosen key, or None for Cancel.

    `runs`: what the clipboard's HTML reads as (rich_text.from_html) when it holds the
    table; text around the table is then kept. Without it the runs are built from
    `table`. `first_number`: the first table number free in the box.
    """
    if key == CANCEL:
        return None
    if key not in _LABELS:
        raise ValueError(f"unknown paste choice {key!r}")
    if runs is None:
        if key == TABLE:
            return rich_tables.table_runs(table, first_number)
        text = tables.to_tsv(table) if key == TSV else tables.to_grid_text(table)
        return [(_ends_lines(text), ())]
    runs = list(runs)
    if key == TABLE:
        return _renumbered(runs, first_number)
    if key == TSV:
        return _without_table_tags(runs)
    out = []
    for part, found in rich_tables.blocks(runs):
        out += [(_ends_lines(tables.to_grid_text(found)), ())] if found else part
    return out


def what_to_paste(html: str | None, plain: str | None, ask, first_number: int = 1,
                  ask_tables: bool = True) -> tuple[list | None, str | None]:
    """The whole paste decision: (runs to insert, or None; else plain text to insert, or
    None). Both None = paste nothing (cancelled, or an empty clipboard).

    A table (tables.detect) is pasted as `ask(table)` says (`ask_tables=False`: as
    tab-separated text without asking); text around a table in the HTML is kept.
    Formatted text keeps its format; otherwise the plain text is pasted as it is.
    """
    table = tables.detect(html, plain)
    runs = rich_text.from_html(html) if html else None
    if table is not None:
        key = ask(table) if ask_tables else TSV
        with_text = runs if runs and rich_tables.has_table(runs) else None
        return apply(key, table, with_text, first_number), None
    if runs:
        return runs, None
    return None, plain or None


def ask(parent, table: tables.Table, place=None) -> str:
    """Ask how to paste `table`: a small fixed-size window over `parent`, one button per
    option. The default has focus; Enter presses the focused button; Escape or closing
    the window = Cancel. `place(win, parent)` positions it (the app's own centring);
    without it, it is centred on the parent's window. Returns the key."""
    import tkinter as tk
    from tkinter import ttk

    top = parent.winfo_toplevel()
    win = tk.Toplevel(parent)
    win.withdraw()
    win.title("Paste table")
    chosen = [CANCEL]

    def choose(key):
        chosen[0] = key
        win.destroy()

    ttk.Label(win, text=prompt(table), wraplength=360, justify="left").pack(
        anchor="w", padx=12, pady=(12, 8))
    buttons = {}
    for key, label in options(table):
        b = ttk.Button(win, text=label, command=lambda k=key: choose(k),
                       default="active" if key == DEFAULT else "normal")
        b.pack(fill="x", padx=12, pady=2)
        b.bind("<Return>", lambda e, k=key: choose(k))
        buttons[key] = b
    ttk.Frame(win, height=10).pack()
    win.bind("<Escape>", lambda e: choose(CANCEL))
    win.protocol("WM_DELETE_WINDOW", lambda: choose(CANCEL))
    win.resizable(False, False)
    win.buttons = buttons
    shown = bool(top.winfo_viewable())
    if shown:
        win.transient(top)
    if place is not None:
        place(win, parent)
    else:
        win.update_idletasks()
        x = top.winfo_rootx() + max(0, (top.winfo_width() - win.winfo_reqwidth()) // 2)
        y = top.winfo_rooty() + max(0, (top.winfo_height() - win.winfo_reqheight()) // 3)
        win.geometry(f"+{x}+{y}")
    if shown:
        win.deiconify()
        win.wait_visibility()
        win.grab_set()
    buttons[DEFAULT].focus_set()
    parent.wait_window(win)
    return chosen[0]
