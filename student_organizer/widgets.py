"""Reusable Tkinter pieces: scrolled text, sortable tables, and a generic form dialog."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from . import table_copy
from .compat import (ACCENT, MOD_KEY, MUTED, RIGHT_CLICK_EVENTS, TEXT_BG, TEXT_BG_READONLY, TEXT_FG,
                     read_clipboard_html, ui_font, write_clipboard)
from .scroll_body import ScrollBody
from .shared_parts import scroll
from .window_fit import (MIN_TABLE_WIDTH, MIN_TEXT_COLS, MIN_TEXT_ROWS, SIDE_PANEL_WANTS, ask_small,
                         comfortable, fit, limit_panes, monitor_work_area, place_divider, refit,
                         screen_limit)

NOTE_MS = 1500                            # how long the "Copied" note stays under a box or table
NOTE_BG = "#fff6bf"                       # a light yellow, like a sticky note (text colour: TEXT_FG)


def copied_words(ok: bool) -> str:
    """What the note under a box or table says after a copy."""
    return "Copied" if ok else "Couldn't copy"


class CopiedNote:
    """"Copied" (or "Couldn't copy") for a moment on a line of its own under a box or table (grid row
    ``row`` of ``frame``), at the right. The line exists only while the note shows: a line kept free
    under every box would make the main window taller than a small screen allows. Never laid over
    the content."""

    def __init__(self, frame: tk.Misc, row: int):
        self.frame, self.row = frame, row
        self.label = self._job = None

    def show(self, ok: bool) -> None:
        try:
            if self.label is None:
                self.label = tk.Label(self.frame, background=NOTE_BG, foreground=TEXT_FG,
                                      font=ui_font(9), padx=6, pady=1)
            self.label.configure(text=copied_words(ok))
            self.label.grid(row=self.row, column=0, columnspan=2, sticky="e", pady=(2, 0))
            if self._job is not None:
                self.frame.after_cancel(self._job)
            self._job = self.frame.after(NOTE_MS, self.hide)
        except tk.TclError:
            pass   # closed in the meantime

    def hide(self) -> None:
        self._job = None
        try:
            self.label.grid_remove()
        except (tk.TclError, AttributeError):
            pass


class ScrolledText(ttk.Frame):
    """A tk.Text with a vertical scrollbar and a get/set API. ``height`` and ``width`` are the
    size it is wanted at when there is room; it only asks for a few rows and columns, so the
    window it sits in can shrink (the text scrolls) and still show every button."""

    def __init__(self, master, height=6, width=60, readonly=False, **kw):
        super().__init__(master)
        self.wanted = (width, height)
        self.text = tk.Text(self, height=min(height, MIN_TEXT_ROWS),
                            width=min(width, MIN_TEXT_COLS), wrap="word", undo=True,
                            relief="solid", borderwidth=1, padx=6, pady=4,
                            font=ui_font(10), background=TEXT_BG, foreground=TEXT_FG,
                            insertbackground=TEXT_FG, **kw)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        scroll.add(self.text)       # wheel and trackpad, also over anything set inside the text
        self.text.grid(row=0, column=0, sticky="nsew")
        sb.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.readonly = readonly
        if readonly:
            self.text.configure(state="disabled", background=TEXT_BG_READONLY)
        elif type(self) is ScrolledText:    # a plain box (the formatted one pastes for itself)
            self.text.bind("<<Paste>>", lambda e: self.paste_clipboard() or "break")

    def extra_size(self) -> tuple[int, int]:
        """Pixels (wide, tall) this box is wanted beyond what it asks for; a new window opens
        that much bigger than its smallest size (``window_fit.comfortable``)."""
        font = tkfont.Font(root=self, font=self.text.cget("font"))
        return (max(0, self.wanted[0] - int(self.text.cget("width"))) * font.measure("0"),
                max(0, self.wanted[1] - int(self.text.cget("height"))) * font.metrics("linespace"))

    def get(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set(self, value: str) -> None:
        if self.readonly:
            self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", value or "")
        if self.readonly:
            self.text.configure(state="disabled")

    def paste_clipboard(self) -> None:
        """Paste as plain text; a table on the clipboard goes in as tab-separated text."""
        try:
            clip = self.clipboard_get()
        except tk.TclError:
            clip = ""
        text = table_copy.plain_paste(read_clipboard_html(self), clip)
        if not text:
            return
        try:
            self.text.delete("sel.first", "sel.last")
        except tk.TclError:
            pass    # nothing selected
        self.text.insert("insert", text)
        self.text.see("insert")


def rows_height(widget: tk.Misc, rows: int) -> int:
    """Pixels a table showing this many rows (plus its heading line) needs."""
    row = int(ttk.Style(widget).lookup("Treeview", "rowheight") or 20)
    return (rows + 1) * row + 4


class Table(ttk.Frame):
    """A Treeview with scrollbars, click-to-sort headers, and row ids = database ids.
    ``columns`` widths are what each column is wanted at; the table itself asks for only
    ``height`` rows and a narrow width, and scrolls sideways when the room is smaller than
    the columns (so a table never forces its window wide)."""

    def __init__(self, master, columns: list[tuple[str, str, int]], height=10, stretch_col=None):
        super().__init__(master)
        keys = [c[0] for c in columns]
        self.tree = ttk.Treeview(self, columns=keys, show="headings", height=height,
                                 selectmode="browse")
        for key, heading, width in columns:
            self.tree.heading(key, text=heading, command=lambda k=key: self._sort(k))
            self.tree.column(key, width=width, stretch=(key == stretch_col), anchor="w")
        vsb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(self, orient="horizontal", command=self.tree.xview)

        def sideways(first, last):      # the sideways bar shows only when columns don't fit
            hsb.set(first, last)
            if float(first) <= 0.0 and float(last) >= 1.0:
                hsb.grid_remove()
            else:
                hsb.grid()

        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=sideways)
        scroll.add(self.tree)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="we")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        # What the table asks for: its rows and a narrow width, not the sum of its columns.
        ask_small(self, MIN_TABLE_WIDTH, rows_height(self, height) + hsb.winfo_reqheight())
        self._sort_state: dict[str, bool] = {}
        self.copied = CopiedNote(self, row=2)
        self._copy_menu()

    # -- copying: Cmd/Ctrl+C copies the selected row; right-click: this row or the whole table --
    def _copy_menu(self) -> None:
        self.tree.bind("<<Copy>>", lambda e: self.copy_rows(self.tree.selection()) or "break")
        menu = self.copy_menu = tk.Menu(self.tree, tearoff=False)
        under = {}
        menu.add_command(label="Copy row", command=lambda: under.get("row") and self.copy_rows(
            [under["row"]]))
        menu.add_command(label="Copy whole table", command=lambda: self.copy_rows(
            self.tree.get_children(""), headings=True))

        def show(event):
            under["row"] = self.tree.identify_row(event.y) or (self.tree.selection() or [None])[0]
            menu.entryconfigure(0, state="normal" if under["row"] else "disabled")
            menu.tk_popup(event.x_root, event.y_root)
            return "break"
        for click in RIGHT_CLICK_EVENTS:
            self.tree.bind(click, show, add="+")

    def headings(self) -> list[str]:
        return [self.tree.heading(c, "text") for c in self.tree["columns"]]

    def copy_rows(self, items, headings: bool = False) -> None:
        """Put these rows (with the headings when asked) on the clipboard as a table: plain text
        and the formatted versions the copy format asks for (table_copy). If the formatted copy
        fails, the plain text goes on through Tk."""
        rows = [list(self.tree.item(i, "values")) for i in items]
        if not rows:
            return
        copy = table_copy.flavours(self.headings() if headings else None, rows)

        def done(ok):
            if not ok:
                try:
                    self.clipboard_clear()
                    self.clipboard_append(copy["plain"])
                    ok = True
                except tk.TclError:
                    return   # the table is gone (the window closed)
            self.copied.show(ok)
        write_clipboard(self, copy["plain"], html=copy["html"], rtf=copy["rtf"], on_done=done)

    def load(self, rows: list[tuple[int, tuple]]) -> None:
        """rows: [(db_id, (col values...)), ...]"""
        selected = self.selected_id()
        self.tree.delete(*self.tree.get_children())
        for row_id, values in rows:
            self.tree.insert("", "end", iid=str(row_id),
                             values=["" if v is None else v for v in values])
        if selected is not None and self.tree.exists(str(selected)):
            self.tree.selection_set(str(selected))

    def selected_id(self) -> int | None:
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def select(self, row_id) -> None:
        if row_id is not None and self.tree.exists(str(row_id)):
            self.tree.selection_set(str(row_id))
            self.tree.see(str(row_id))

    def bind_select(self, fn) -> None:
        self.tree.bind("<<TreeviewSelect>>", lambda e: fn())

    def bind_activate(self, fn) -> None:
        self.tree.bind("<Double-1>", lambda e: fn() if self.tree.identify_row(e.y) else None)
        self.tree.bind("<Return>", lambda e: fn())

    def _sort(self, key: str) -> None:
        desc = not self._sort_state.get(key, False)
        self._sort_state = {key: desc}
        items = [(self.tree.set(i, key), i) for i in self.tree.get_children("")]

        def sort_key(pair):
            val = pair[0]
            try:
                return (0, float(val.rstrip("%")), "")
            except ValueError:
                return (1, 0.0, val.lower())

        items.sort(key=sort_key, reverse=desc)
        for idx, (_, iid) in enumerate(items):
            self.tree.move(iid, "", idx)


def center_on(win: tk.Toplevel, parent: tk.Misc, size: tuple[int, int] | None = None) -> None:
    """Place a new window over its parent, on the same monitor as the parent. Also gives it its
    smallest size, measured from its content (window_fit.fit): build the window first, then call this.

    Coordinates on a monitor left of / above the primary one are negative, so
    they must not be clamped to 0 -- that's what used to push dialogs onto the
    primary screen. Instead keep the window inside the parent's monitor.
    """
    show = False
    try:
        show = bool(parent.winfo_toplevel().winfo_viewable())
    except tk.TclError:
        pass
    win.withdraw()  # position first, then show -- no flash on the wrong screen
    opening = fit(win, size or comfortable(win))  # smallest size from the content; never opens smaller
    try:
        top = parent.winfo_toplevel()
        px, py = top.winfo_rootx(), top.winfo_rooty()
        pw, ph = top.winfo_width(), top.winfo_height()
    except tk.TclError:
        if show:
            win.deiconify()
        return
    w, h = opening
    x = px + (pw - w) // 2
    y = py + (ph - h) // 3
    area = monitor_work_area(top)
    if area:
        left, top_edge, right, bottom = area
        x = max(left, min(x, right - w))
        y = max(top_edge, min(y, bottom - h))
    if size:
        win.geometry(f"{w}x{h}+{x}+{y}")
    else:
        win.geometry(f"+{x}+{y}")
    if show:
        win.deiconify()


def center_with_side(win: tk.Toplevel, parent: tk.Misc, paned: ttk.PanedWindow) -> None:
    """``center_on`` for a window whose ``paned`` (two panes, side by side) has a read-only side
    panel at the right: it opens wider by the room the panel is wanted to have (as far as the
    screen allows), with the divider there. Dividers stay movable, within ``limit_panes``."""
    win.withdraw()      # measured before it is shown (center_on shows it again)
    width, height = comfortable(win)
    width = min(width + SIDE_PANEL_WANTS, screen_limit(win)[0])
    place_divider(paned, 0, width - SIDE_PANEL_WANTS)
    center_on(win, parent, (width, height))


class FieldError(ValueError):
    """A validate() refusal about one box: the form says why, then puts the cursor in that box
    (and scrolls to it when the form scrolls)."""

    def __init__(self, key: str, message: str):
        super().__init__(message)
        self.key = key


class FormDialog(tk.Toplevel):
    """Modal form built from a field list.

    fields: list of dicts with keys
        key, label, kind ('entry' | 'text' | 'combo' | 'check' | 'checklist' | 'records' |
            'custom'),
        'custom' needs make(master) -> a widget with set(value) (value may be None) and
            get() -> a string, or any other value (a dict) that is handed back as it is;
            optional focus_set() for where the cursor goes. With ``section`` (a title) the
            widget fills a titled frame across the whole width, with no label beside it.
        optional: options (combo), height (text), width, readonly_combo, paste (bool)
    validate(values) -> values  (may raise ValueError, or FieldError for one box, with a
        user-facing message)
    scroll=True: the form scrolls (scroll_body.py) while Save and Cancel stay in view.
    side(master) -> widget: a read-only panel shown at the right of the form, behind a divider
        (see ``center_with_side``); it never changes what the form holds.
    After the dialog closes, ``self.result`` is the dict of values or None.
    """

    def __init__(self, parent, title: str, fields: list[dict], initial: dict | None = None,
                 validate=None, save_label="Save", extra_save_label: str | None = None,
                 scroll: bool = False, side=None):
        super().__init__(parent)
        self.title(title)
        self.transient(parent)
        self.resizable(True, True)
        self.result: dict | None = None
        self.save_and_new = False
        self._validate = validate
        self._widgets: dict[str, tuple[str, object]] = {}
        self._focus: dict[str, tk.Misc] = {}      # where the cursor goes for a box, by key
        initial = initial or {}

        holder, paned = self, None
        if side:
            paned = ttk.PanedWindow(self, orient="horizontal")
            paned.grid(row=0, column=0, sticky="nsew")
            holder = ttk.Frame(paned)
            holder.columnconfigure(0, weight=1)
            holder.rowconfigure(0, weight=1)
            paned.add(holder, weight=3)
            beside = ttk.Frame(paned, padding=(4, 12, 12, 12))
            paned.add(beside, weight=1)
            side(beside).pack(fill="both", expand=True)
            limit_panes(paned)
        if scroll:
            scrolling = ScrollBody(holder)
            scrolling.grid(row=0, column=0, sticky="nsew")
            body = ttk.Frame(scrolling.inner, padding=12)
            body.pack(fill="both", expand=True)
        else:
            body = ttk.Frame(holder, padding=12)
            body.grid(row=0, column=0, sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)

        first = None
        for r, f in enumerate(fields):
            kind = f.get("kind", "entry")
            if f.get("section"):        # a titled frame across the form, no label beside it
                label = None
                frame = ttk.LabelFrame(body, text=f["section"], padding=(8, 2, 8, 6))
                frame.grid(row=r, column=0, columnspan=2, sticky="we", pady=4)
            else:
                label = ttk.Label(body, text=f["label"])
                label.grid(row=r, column=0, sticky="ne" if kind == "text" else "e",
                           padx=(0, 8), pady=4)
            value = initial.get(f["key"])
            if f.get("section"):
                w = f["make"](frame)
                w.pack(fill="x")
                w.set(value)
                self._widgets[f["key"]] = ("custom", w)
            elif kind == "entry":
                var = tk.StringVar(value="" if value is None else str(value))
                if f.get("hint"):
                    # Entry with a live explanation next to it (e.g. grad date -> 'Junior').
                    cell = ttk.Frame(body)
                    cell.grid(row=r, column=1, sticky="we", pady=4)
                    w = ttk.Entry(cell, textvariable=var, width=f.get("width", 40))
                    w.pack(side="left")
                    hint = ttk.Label(cell, foreground=ACCENT)
                    hint.pack(side="left", padx=(10, 0))

                    def update_hint(*_, var=var, hint=hint, fn=f["hint"]):
                        try:
                            hint.configure(text=fn(var.get()))
                        except Exception:
                            hint.configure(text="")
                        refit(self)     # the hint's length changes what the window needs

                    var.trace_add("write", update_hint)
                    update_hint()
                else:
                    w = ttk.Entry(body, textvariable=var, width=f.get("width", 40))
                    w.grid(row=r, column=1, sticky="we", pady=4)
                self._widgets[f["key"]] = ("var", var)
            elif kind == "combo":
                var = tk.StringVar(value="" if value is None else str(value))
                w = ttk.Combobox(body, textvariable=var, values=f.get("options", []),
                                 width=f.get("width", 38),
                                 state="readonly" if f.get("readonly_combo") else "normal")
                w.grid(row=r, column=1, sticky="w", pady=4)
                self._widgets[f["key"]] = ("var", var)
            elif kind == "check":
                var = tk.BooleanVar(value=bool(value) if value is not None else f.get("default", False))
                w = ttk.Checkbutton(body, variable=var)
                w.grid(row=r, column=1, sticky="w", pady=4)
                self._widgets[f["key"]] = ("bool", var)
            elif kind == "text":
                holder = ttk.Frame(body)
                holder.grid(row=r, column=1, sticky="nsew", pady=4)
                holder.columnconfigure(0, weight=1)
                holder.rowconfigure(0, weight=1)
                if f.get("rich"):
                    # Imported here: rich_box builds on ScrolledText from this file.
                    from .rich_box import RichText, toolbar
                    w = RichText(holder, height=f.get("height", 6), width=f.get("width", 70))
                    w.grid(row=0, column=0, sticky="nsew")
                    w.set_stored("" if value is None else str(value),
                                 (initial or {}).get(f["key"] + "_rich"))
                    toolbar(holder, w, paste=f.get("paste", False)).grid(
                        row=1, column=0, sticky="w", pady=(2, 0))
                    body.rowconfigure(r, weight=f.get("weight", 1))
                    self._widgets[f["key"]] = ("rich", w)
                    first = first or w.text
                    continue
                w = ScrolledText(holder, height=f.get("height", 6), width=f.get("width", 70))
                w.grid(row=0, column=0, sticky="nsew")
                w.set("" if value is None else str(value))
                if f.get("paste"):
                    tools = ttk.Frame(holder)
                    tools.grid(row=1, column=0, sticky="w", pady=(2, 0))
                    ttk.Button(tools, text="Paste from clipboard",
                               command=w.paste_clipboard).pack(side="left")
                    ttk.Button(tools, text="Clear",
                               command=lambda w=w: w.set("")).pack(side="left", padx=4)
                body.rowconfigure(r, weight=f.get("weight", 1))
                self._widgets[f["key"]] = ("text", w)
            elif kind == "checklist":
                label.grid_configure(sticky="ne")
                w = self._build_checklist(body, r, f, value or [])
            elif kind == "custom":
                w = f["make"](body)
                w.grid(row=r, column=1, sticky="w", pady=4)
                w.set(value)
                self._widgets[f["key"]] = ("custom", w)
            elif kind == "records":
                label.grid_configure(sticky="ne")
                w = self._build_records(body, r, f, value or [])
            else:
                raise ValueError(kind)
            if w is not None:
                self._focus[f["key"]] = w if kind != "text" else w.text
            if first is None and w is not None:
                first = w if kind != "text" else w.text

        buttons = ttk.Frame(self, padding=(12, 0, 12, 12))
        buttons.grid(row=1, column=0, sticky="e")
        if extra_save_label:
            ttk.Button(buttons, text=extra_save_label,
                       command=lambda: self._ok(new=True)).pack(side="left", padx=4)
        ttk.Button(buttons, text=save_label, command=self._ok).pack(side="left", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left")

        self.bind("<Escape>", lambda e: self.destroy())
        self.bind(f"<{MOD_KEY}-Return>", lambda e: self._ok())
        self.bind(f"<{MOD_KEY}-s>", lambda e: self._ok())
        if paned is not None:
            center_with_side(self, parent, paned)
        else:
            center_on(self, parent)
        self.grab_set()
        if first is not None:
            first.focus_set()
        self.wait_window(self)

    def _build_checklist(self, body, row: int, f: dict, selected: list):
        """'Select all that apply' boxes. f['manage'](dialog) may return
        (new_options, renames) to rebuild the boxes after the list is edited."""
        holder = ttk.Frame(body)
        holder.grid(row=row, column=1, sticky="we", pady=4)
        box = ttk.Frame(holder)
        box.pack(fill="x")
        state: dict = {"vars": {}}
        cols = f.get("columns", 3)

        def build(options, renames=None):
            if state["vars"]:
                keep = {n for n, v in state["vars"].items() if v.get()}
            else:
                keep = set(selected)
            for old, new in (renames or {}).items():
                if old in keep:
                    keep.discard(old)
                    keep.add(new)
            for child in box.winfo_children():
                child.destroy()
            state["vars"] = {}
            for i, name in enumerate(options):
                var = tk.BooleanVar(value=name in keep)
                ttk.Checkbutton(box, text=name, variable=var).grid(
                    row=i // cols, column=i % cols, sticky="w", padx=(0, 16), pady=1)
                state["vars"][name] = var
            if not options:
                ttk.Label(box, text="(the list is empty)", foreground=MUTED).grid(sticky="w")
            refit(self)     # the boxes changed, so the smallest size may have

        build(f.get("options", []))
        if f.get("manage"):
            def manage():
                result = f["manage"](self)
                self.grab_set()  # the inner window took the grab; take it back
                if result is not None:
                    build(*result)
            ttk.Button(holder, text=f.get("manage_label", "Edit list…"),
                       command=manage).pack(anchor="w", pady=(4, 0))
        self._widgets[f["key"]] = ("checklist", state)
        return None

    def _build_records(self, body, row: int, f: dict, value: list):
        """A short list of dicts with Add / Edit / Remove. f['edit'](dialog, item or
        None) returns the new item or None if cancelled; f['describe'](item) is the
        line shown. Nothing is stored until the whole form is saved."""
        items = [dict(v) for v in value]
        holder = ttk.Frame(body)
        holder.grid(row=row, column=1, sticky="we", pady=4)
        box = tk.Listbox(holder, height=f.get("height", 4), activestyle="none",
                         font=ui_font(10), exportselection=False)
        scroll.add(box)
        box.pack(fill="x")

        def show(select=None):
            box.delete(0, "end")
            for item in items:
                box.insert("end", f["describe"](item))
            if select is not None:
                box.selection_set(select)

        def open_editor(index=None):
            item = f["edit"](self, None if index is None else items[index])
            self.grab_set()  # the inner window took the grab; take it back
            if item is None:
                return
            if index is None:
                items.append(item)
                index = len(items) - 1
            else:
                items[index] = item
            show(index)

        def edit():
            if box.curselection():
                open_editor(box.curselection()[0])

        def remove():
            if box.curselection():
                del items[box.curselection()[0]]
                show()

        bar = ttk.Frame(holder)
        bar.pack(anchor="w", pady=(4, 0))
        buttons = {}
        for name, text, command in (("add", f.get("add_label", "Add…"), open_editor),
                                    ("edit", "Edit…", edit), ("remove", "Remove", remove)):
            buttons[name] = ttk.Button(bar, text=text, command=command)
            buttons[name].pack(side="left", padx=(0, 4))
        box.bind("<Double-1>", lambda e: edit())
        show()
        self._widgets[f["key"]] = ("records", {"items": items, "box": box, "buttons": buttons})
        return None

    def values(self) -> dict:
        out = {}
        for key, (kind, w) in self._widgets.items():
            if kind == "var":
                out[key] = w.get().strip()
            elif kind == "bool":
                out[key] = bool(w.get())
            elif kind == "checklist":
                out[key] = [n for n, v in w["vars"].items() if v.get()]
            elif kind == "records":
                out[key] = [dict(item) for item in w["items"]]
            elif kind == "rich":
                out[key] = w.get().strip()
                out[key + "_rich"] = w.stored()
            else:
                got = w.get()
                out[key] = got.strip() if type(got) is str else got   # a Phone keeps its .error
        return out

    def _ok(self, new: bool = False) -> None:
        vals = self.values()
        if self._validate:
            try:
                vals = self._validate(vals)
            except ValueError as exc:
                messagebox.showerror("Please check this", str(exc), parent=self)
                target = self._focus.get(getattr(exc, "key", None))
                if target is not None:
                    target.focus_set()      # also scrolls it into view when the form scrolls
                return
        self.result = vals
        self.save_and_new = new
        self.destroy()


def confirm(parent, title: str, message: str) -> bool:
    return messagebox.askyesno(title, message, parent=parent, icon="warning")


def form_keys(fields) -> set[str]:
    """Every key FormDialog.values() gives for these fields: a formatted ("rich") text
    box also gives <key>_rich, its formatting."""
    keys = {f["key"] for f in fields}
    return keys | {f["key"] + "_rich" for f in fields if f.get("rich")}


def first_line(text: str | None, limit: int = 80) -> str:
    text = (text or "").strip().splitlines()
    line = text[0] if text else ""
    return line if len(line) <= limit else line[: limit - 1] + "…"
