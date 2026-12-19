"""Practice windows: the problem/assignment library and the 'log completion' dialog."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import importers
from .compat import MUTED, open_path, ui_font
from .datepicker import DateTimeField
from .db import Database
from .times import normalize_datetime
from .rich_box import RichText, toolbar
from .shared_parts import rich_text
from .widgets import FormDialog, Table, center_on, confirm, first_line
from .window_fit import limit_panes, refit, wrap_label

PROBLEM_FIELDS = [
    {"key": "section", "label": "Section", "kind": "combo", "options": ["Math", "Reading"]},
    {"key": "topic", "label": "Topic"},
    {"key": "number", "label": "Assignment / #", "width": 16},
    {"key": "difficulty", "label": "Difficulty", "kind": "combo",
     "options": ["", "Easy", "Medium", "Hard"]},
    {"key": "prompt", "label": "Problem", "kind": "text", "height": 8, "paste": True, "rich": True},
    {"key": "answer", "label": "Answer", "kind": "text", "height": 3, "weight": 0},   # small: stays plain
]


def set_fields(db: Database) -> list[dict]:
    """Problem-set form. The subjects offered are the tutor's own subject list."""
    return [
        {"key": "name", "label": "Set name"},
        {"key": "subject", "label": "Subject", "kind": "combo", "options": db.subject_names()},
        {"key": "notes", "label": "Notes", "kind": "text", "height": 4, "rich": True},
    ]


def _require_name(vals: dict) -> dict:
    if not vals["name"]:
        raise ValueError("Give the set a name.")
    return vals


class ProblemLibrary(tk.Toplevel):
    """Manage problem sets (usually one per uploaded file) and their problems."""

    def __init__(self, parent, db: Database, on_change=None):
        super().__init__(parent)
        self.db = db
        self.on_change = on_change or (lambda: None)
        self.title("Problem Library")
        self.transient(parent)

        paned = ttk.PanedWindow(self, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=10, pady=10)

        # Sets ---------------------------------------------------------
        left = ttk.Frame(paned)
        ttk.Label(left, text="Problem sets", font=ui_font(11, "bold")).pack(anchor="w")
        self.sets = Table(left, [("name", "Name", 200), ("subject", "Subject", 120),
                                 ("count", "Problems", 70)], stretch_col="name")
        self.sets.pack(fill="both", expand=True, pady=4)
        self.sets.bind_select(self._load_problems)
        self.sets.bind_activate(self._edit_set)
        bar = ttk.Frame(left)
        bar.pack(fill="x")
        ttk.Button(bar, text="Upload problem file…", command=self._upload).pack(side="left")
        ttk.Button(bar, text="New empty set", command=self._new_set).pack(side="left", padx=4)
        bar2 = ttk.Frame(left)
        bar2.pack(fill="x", pady=(4, 0))
        ttk.Button(bar2, text="Edit", command=self._edit_set).pack(side="left")
        ttk.Button(bar2, text="Open file", command=self._open_file).pack(side="left", padx=4)
        ttk.Button(bar2, text="Delete set", command=self._delete_set).pack(side="left")
        paned.add(left, weight=1)

        # Problems -----------------------------------------------------
        right = ttk.Frame(paned)
        self.set_label = ttk.Label(right, text="Problems", font=ui_font(11, "bold"))
        self.set_label.pack(anchor="w")
        self.problems = Table(right, [("section", "Section", 70), ("topic", "Topic", 220),
                                      ("number", "Assignment", 90),
                                      ("difficulty", "Difficulty", 70),
                                      ("prompt", "Problem", 200), ("answer", "Answer", 80)],
                              stretch_col="topic")
        self.problems.pack(fill="both", expand=True, pady=4)
        self.problems.bind_activate(self._edit_problem)
        self.problems.bind_select(self._preview_problem)
        self.preview = RichText(right, height=6, readonly=True)
        self.preview.pack(fill="x", pady=(0, 4))
        pbar = ttk.Frame(right)
        pbar.pack(fill="x")
        ttk.Button(pbar, text="Add problem", command=self._add_problem).pack(side="left")
        ttk.Button(pbar, text="Edit", command=self._edit_problem).pack(side="left", padx=4)
        ttk.Button(pbar, text="Delete", command=self._delete_problem).pack(side="left")
        paned.add(right, weight=2)

        self._load_sets()
        limit_panes(paned)
        center_on(self, parent, size=(1100, 620))

    # -- sets ---------------------------------------------------------------
    def _load_sets(self, select=None):
        rows = self.db.list_problem_sets()
        self.sets.load([(r["id"], (r["name"], r["subject"], r["problem_count"])) for r in rows])
        if select is not None:
            self.sets.select(select)
        elif self.sets.selected_id() is None and rows:
            self.sets.select(rows[0]["id"])
        self._load_problems()

    def _upload(self):
        path = filedialog.askopenfilename(
            parent=self, title="Choose a problem file",
            filetypes=[("Problem files", "*.csv *.txt *.pdf *.docx *.xlsx *.json"),
                       ("All files", "*.*")])
        if not path:
            return
        src = Path(path)
        dlg = FormDialog(self, "New problem set from file", set_fields(self.db),
                         initial={"name": src.stem}, validate=_require_name)
        if not dlg.result:
            return
        rel = self.db.copy_problem_file(src)
        set_id = self.db.add_problem_set(dlg.result["name"], dlg.result["subject"], rel,
                                         dlg.result["notes"], dlg.result["notes_rich"])
        rows, msg = importers.parse_problem_file(self.db.problem_file_path(rel))
        if rows:
            self.db.add_problems_bulk(set_id, rows)
        messagebox.showinfo("Upload complete", msg, parent=self)
        self._load_sets(select=set_id)
        self.on_change()

    def _new_set(self):
        dlg = FormDialog(self, "New problem set", set_fields(self.db), validate=_require_name)
        if dlg.result:
            set_id = self.db.add_problem_set(**dlg.result)
            self._load_sets(select=set_id)
            self.on_change()

    def _edit_set(self):
        sid = self.sets.selected_id()
        if sid is None:
            return
        row = self.db.get_problem_set(sid)
        dlg = FormDialog(self, "Edit problem set", set_fields(self.db), initial=dict(row),
                         validate=_require_name)
        if dlg.result:
            self.db.update_problem_set(sid, **dlg.result)
            self._load_sets(select=sid)
            self.on_change()

    def _open_file(self):
        sid = self.sets.selected_id()
        if sid is None:
            return
        row = self.db.get_problem_set(sid)
        if not row["source_file"]:
            messagebox.showinfo("No file", "This set wasn't created from a file.", parent=self)
            return
        path = self.db.problem_file_path(row["source_file"])
        if not path.exists():
            messagebox.showerror("Missing file", f"Can't find {path}", parent=self)
            return
        open_path(path)

    def _delete_set(self):
        sid = self.sets.selected_id()
        if sid is None:
            return
        row = self.db.get_problem_set(sid)
        if confirm(self, "Delete set",
                   f"Delete the set '{row['name']}', all its problems, and every student "
                   "attempt on them?\n\n(The uploaded file stays in the problem_files folder.)"):
            self.db.delete_problem_set(sid)
            self._load_sets()
            self.on_change()

    # -- problems ---------------------------------------------------------
    def _load_problems(self):
        sid = self.sets.selected_id()
        if sid is None:
            self.problems.load([])
            self.set_label.configure(text="Problems")
            self.preview.set("")
            return
        row = self.db.get_problem_set(sid)
        self.set_label.configure(text=f"Problems in “{row['name']}”")
        self.problems.load([(p["id"], (p["section"], p["topic"], p["number"], p["difficulty"],
                                       first_line(p["prompt"]), first_line(p["answer"], 30)))
                            for p in self.db.list_problems(sid)])
        self._preview_problem()

    def _preview_problem(self):
        pid = self.problems.selected_id()
        if pid is None:
            self.preview.set("")
            return
        p = self.db.conn.execute("SELECT * FROM problems WHERE id = ?", (pid,)).fetchone()
        prompt = rich_text.load(p["prompt_rich"], p["prompt"]) or [(p["prompt"] or "", ())]
        self.preview.set_runs([*prompt, (f"\n\nAnswer: {p['answer'] or ''}", ())])

    def _add_problem(self):
        sid = self.sets.selected_id()
        if sid is None:
            messagebox.showinfo("Pick a set", "Select or create a problem set first.", parent=self)
            return
        while True:
            dlg = FormDialog(self, "Add problem", PROBLEM_FIELDS,
                             extra_save_label="Save & add another")
            if not dlg.result:
                break
            self.db.add_problem(sid, **dlg.result)
            self._load_problems()
            if not dlg.save_and_new:
                break
        self._load_sets(select=sid)
        self.on_change()

    def _edit_problem(self):
        pid = self.problems.selected_id()
        if pid is None:
            return
        p = self.db.conn.execute("SELECT * FROM problems WHERE id = ?", (pid,)).fetchone()
        dlg = FormDialog(self, "Edit problem", PROBLEM_FIELDS, initial=dict(p))
        if dlg.result:
            self.db.update_problem(pid, **dlg.result)
            self._load_problems()
            self.on_change()

    def _delete_problem(self):
        pid = self.problems.selected_id()
        if pid is None:
            return
        if confirm(self, "Delete problem",
                   "Delete this problem and every student attempt on it?"):
            self.db.delete_problem(pid)
            self._load_sets(select=self.sets.selected_id())
            self.on_change()


CONTEXTS = ("Homework", "Session")
MISSED_LABEL = {"Homework": "Questions missed", "Session": "Needed review"}


def assignment_label(p) -> str:
    bits = [p["section"], p["topic"], p["number"]]
    return " › ".join(b for b in bits if b)


def result_text(a) -> str:
    """e.g. '5/6 · 1 missed'  or  '6/6 · none reviewed'."""
    q, m = a["num_questions"], a["num_missed"]
    if not q:
        return "Done"
    m = m or 0
    word = "missed" if a["context"] != "Session" else "reviewed"
    return f"{q - m}/{q} · {m if m else 'none'} {word}"


def score_of(a):
    q = a["num_questions"]
    if q:
        return (q - (a["num_missed"] or 0)) / q
    if a["correct"] is not None:
        return float(a["correct"])
    return None


class CompletionDialog(tk.Toplevel):
    """Log (or edit) one student's completion of one assignment."""

    def __init__(self, parent, db: Database, problem, initial: dict | None = None,
                 default_context: str | None = None):
        super().__init__(parent)
        self.result: dict | None = None
        self.title("Edit completion" if initial else "Log completion")
        self.transient(parent)
        self.resizable(True, True)
        initial = initial or {}

        f = ttk.Frame(self, padding=14)
        f.grid(sticky="nsew")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        f.columnconfigure(1, weight=1)

        title = ttk.Label(f, text=assignment_label(problem), font=ui_font(11, "bold"))
        title.grid(row=0, column=0, columnspan=2, sticky="we", pady=(0, 10))
        wrap_label(title)

        default_q = initial.get("num_questions") or db.usual_question_count(problem["id"])
        self.when = DateTimeField(f)
        self.when.set(initial.get("attempted_at"))
        self.ctx_var = tk.StringVar(
            value=initial.get("context") or default_context or "Homework")
        self.q_var = tk.StringVar(value="" if default_q is None else str(default_q))
        missed = initial.get("num_missed")
        self.m_var = tk.StringVar(value="0" if missed is None else str(missed))

        def row(r, label, widget, sticky="w"):
            lbl = ttk.Label(f, text=label)
            lbl.grid(row=r, column=0, sticky="e", padx=(0, 8), pady=4)
            widget.grid(row=r, column=1, sticky=sticky, pady=4)
            return lbl

        row(1, "Completed on", self.when)
        ctx = ttk.Frame(f)
        ttk.Radiobutton(ctx, text="Homework", value="Homework", variable=self.ctx_var,
                        command=self._ctx_changed).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(ctx, text="In session", value="Session", variable=self.ctx_var,
                        command=self._ctx_changed).pack(side="left")
        row(2, "Where", ctx)
        row(3, "Number of questions", ttk.Entry(f, textvariable=self.q_var, width=8))
        self.m_label = row(4, "", ttk.Entry(f, textvariable=self.m_var, width=8))
        self.hint = ttk.Label(f, foreground=MUTED)
        self.hint.grid(row=5, column=1, sticky="w")
        ttk.Label(f, text="Notes").grid(row=6, column=0, sticky="ne", padx=(0, 8), pady=4)
        notes = ttk.Frame(f)
        notes.grid(row=6, column=1, sticky="nsew", pady=4)
        notes.columnconfigure(0, weight=1)
        notes.rowconfigure(0, weight=1)
        self.notes = RichText(notes, height=4, width=50)
        self.notes.grid(row=0, column=0, sticky="nsew")
        self.notes.set_stored(initial.get("notes") or "", initial.get("notes_rich"))
        toolbar(notes, self.notes, paste=False).grid(row=1, column=0, sticky="w", pady=(2, 0))
        f.rowconfigure(6, weight=1)
        self._ctx_changed()
        for var in (self.q_var, self.m_var):
            var.trace_add("write", lambda *_: self._update_hint())

        buttons = ttk.Frame(self, padding=(14, 0, 14, 14))
        buttons.grid(row=1, column=0, sticky="e")
        ttk.Button(buttons, text="Save", command=self._ok).pack(side="left", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="left")
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", lambda e: self._ok() if e.widget is not self.notes.text else None)

        center_on(self, parent)
        self.grab_set()
        self.wait_window(self)

    def _ctx_changed(self):
        self.m_label.configure(text=MISSED_LABEL[self.ctx_var.get()])
        self._update_hint()

    def _update_hint(self):
        try:
            q = int(self.q_var.get())
            m = int(self.m_var.get() or 0)
        except ValueError:
            self.hint.configure(text="")
            return
        if q > 0 and 0 <= m <= q:
            self.hint.configure(text=f"Score: {q - m}/{q} = {(q - m) / q:.0%}")
        else:
            self.hint.configure(text="")
        refit(self)

    def _ok(self):
        try:
            when = normalize_datetime(self.when.get())
            q_text, m_text = self.q_var.get().strip(), self.m_var.get().strip()
            q = int(q_text) if q_text else None
            m = int(m_text) if m_text else 0
            if q is not None and q < 1:
                raise ValueError("Number of questions should be at least 1.")
            if m < 0 or (q is not None and m > q):
                raise ValueError(f"{MISSED_LABEL[self.ctx_var.get()]} must be between 0 and "
                                 "the number of questions.")
        except ValueError as exc:
            msg = str(exc)
            if "invalid literal" in msg:
                msg = "Questions and missed/reviewed should be whole numbers."
            messagebox.showerror("Please check this", msg, parent=self)
            return
        self.result = {
            "attempted_at": when,
            "context": self.ctx_var.get(),
            "num_questions": q,
            "num_missed": m if q is not None else None,
            "correct": None,
            "notes": self.notes.get().strip(),
            "notes_rich": self.notes.stored(),
        }
        self.destroy()


def _parse_num(text: str, label: str):
    text = (text or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"{label} should be a number.") from None


def _fmt_num(value) -> str:
    if value is None:
        return ""
    return str(int(value)) if float(value).is_integer() else str(value)
