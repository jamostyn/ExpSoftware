"""Write update: an email to a student's contacts, in one of the tutor's templates
(email_templates.py), with the chosen sessions' AI summaries in one PDF. The window collects the tutor's own words,
the sessions and the contacts; the email text and addresses are shown ready to copy
into Outlook (or any mail program), and the PDF is saved in the student's updates
folder inside the data folder.
"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from . import email_templates, notes_pdf, sessions
from .compat import FILE_MANAGER, open_path, ui_font
from .contacts import SELF, contact_name, describe_contact, email_line
from .widgets import ScrolledText, center_on
from .window_fit import refit, wrap_label


def pdf_name(folder, when: datetime) -> str:
    """'2026-12-09 update.pdf', or '... update (2).pdf' if that is taken."""
    base, n = f"{when:%Y-%m-%d} update", 1
    while (folder / (f"{base}.pdf" if n == 1 else f"{base} ({n}).pdf")).exists():
        n += 1
    return f"{base}.pdf" if n == 1 else f"{base} ({n}).pdf"


# -- the window -----------------------------------------------------------------
class UpdateWindow(tk.Toplevel):
    """Choose sessions and contacts, write the update, then copy the result.
    ``on_done()`` runs after an update is saved (to refresh the main window)."""

    def __init__(self, parent, db, student_id: int, on_done=lambda: None):
        super().__init__(parent)
        self.db, self.sid, self.on_done = db, student_id, on_done
        self.student = db.get_student(student_id)
        self.title(f"Write update — {self.student['name']}")
        self.transient(parent)
        self.body = ttk.Frame(self, padding=12)
        self.body.pack(fill="both", expand=True)
        self._choose()
        self.bind("<Escape>", lambda e: self.destroy())
        center_on(self, parent)

    # -- step 1: choose --------------------------------------------------------
    def _choose(self):
        b = self.body
        # The buttons are packed first, so a short window squeezes the lists, never the buttons.
        bar = ttk.Frame(b)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Write update", command=self.write).pack(side="right", padx=4)
        all_sessions = self.db.list_meetings(self.sid)
        last = self.db.last_update_at(self.sid)
        new = sessions.since(all_sessions, last)
        ttk.Label(b, text="Sessions to include", font=ui_font(10, "bold")).pack(anchor="w")
        ttk.Label(b, text=(f"Ticked: sessions since the last update ({last})." if last else
                           "No update written yet: every past session is ticked."),
                  foreground="#555555").pack(anchor="w")
        self.session_vars = {}
        listing = self._scroll_list(b, height=110)
        for s in sorted(all_sessions, key=lambda s: s["meeting_at"] or "", reverse=True):
            flags = [w for w in ("new since last update" if s["id"] in new else "",
                                 sessions.status(s).lower()) if w]
            label = notes_pdf.session_label(s) + "".join(
                f" — {x}" for x in (s["subject"], s["title"]) if x)
            var = tk.BooleanVar(value=s["id"] in new)
            ttk.Checkbutton(listing, variable=var, text=label + (
                f"   [{', '.join(flags)}]" if flags else "")).pack(anchor="w")
            self.session_vars[s["id"]] = var
        if not all_sessions:
            ttk.Label(listing, text="No sessions logged yet.").pack(anchor="w")

        ttk.Label(b, text="Send to", font=ui_font(10, "bold")).pack(anchor="w", pady=(10, 0))
        self.contact_vars = []
        for c in self.db.list_contacts(self.sid):
            var = tk.BooleanVar(value=bool(c["email"]) and c["relationship"] != SELF)
            box = ttk.Checkbutton(b, variable=var, text=describe_contact(c, self.student["name"])
                                  + ("" if c["email"] else "  (no email)"))
            if not c["email"]:
                box.state(["disabled"])
            box.pack(anchor="w")
            self.contact_vars.append((c, var))
        if not self.contact_vars:
            ttk.Label(b, text="No contacts yet: add them with Edit student.").pack(anchor="w")

        ttk.Label(b, text="Your update (in your own words)", font=ui_font(10, "bold")).pack(
            anchor="w", pady=(10, 2))
        self.update_box = ScrolledText(b, height=5, width=70)
        self.update_box.pack(fill="both", expand=True)
        row = ttk.Frame(b)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text="Template").pack(side="left")
        self.template_var = tk.StringVar()
        self.template_combo = ttk.Combobox(row, textvariable=self.template_var,
                                           state="readonly", width=30)
        self.template_combo.pack(side="left", padx=6)
        ttk.Button(row, text="Email templates…", command=lambda: email_templates.TemplatesDialog(
            self, self.db, on_save=self._set_templates)).pack(side="left")
        self._set_templates(email_templates.load(self.db, self))
        self.log_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(b, variable=self.log_var,
                        text="Also log it under Parent messages").pack(anchor="w", pady=(6, 0))

    def _scroll_list(self, master, height):
        """A scrolling area for a long list of tick boxes."""
        outer = ttk.Frame(master)
        outer.pack(fill="x", pady=(4, 0))
        canvas = tk.Canvas(outer, height=height, highlightthickness=0)
        bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="x", expand=True)
        bar.pack(side="right", fill="y")
        return inner

    def _set_templates(self, templates) -> None:
        """Offer these templates, keeping the chosen one if it still exists."""
        self.templates = templates or [dict(t) for t in email_templates.DEFAULT_TEMPLATES]
        names = [t["name"] for t in self.templates]
        self.template_combo["values"] = names
        if self.template_var.get() not in names:
            self.template_var.set(names[0])

    def chosen_template(self) -> str:
        return next(t["text"] for t in self.templates if t["name"] == self.template_var.get())

    def chosen_sessions(self):
        ids = {i for i, v in self.session_vars.items() if v.get()}
        return [s for s in self.db.list_meetings(self.sid) if s["id"] in ids]

    def chosen_contacts(self):
        return [c for c, v in self.contact_vars if v.get() and c["email"]]

    # -- step 2: write ---------------------------------------------------------
    def write(self):
        update = self.update_box.get().strip()
        chosen = self.chosen_sessions()
        if not update:
            messagebox.showwarning("Write update", "Write your update first.", parent=self)
            return
        if not chosen:
            messagebox.showwarning("Write update", "Tick at least one session.", parent=self)
            return
        now = datetime.now()
        body = email_templates.fill(self.chosen_template(),
                                    email_templates.slot_values(self.student, chosen, update))
        to = email_line(self.chosen_contacts())
        try:
            folder = self.db.updates_folder(self.student["name"])
            path = folder / pdf_name(folder, now)
            notes_pdf.build(self.student["name"], chosen, now).save(path)
        except OSError as exc:
            messagebox.showerror("Write update", f"Couldn't save the notes PDF:\n\n{exc}",
                                 parent=self)
            return
        self.db.add_update(self.sid, body, to, [s["id"] for s in chosen], self.db.relative(path))
        if self.log_var.get():
            names = ", ".join(contact_name(c, self.student["name"]) or c["email"]
                              for c in self.chosen_contacts())
            self.db.add_message(self.sid, sent_at=now.strftime("%Y-%m-%d %H:%M"),
                                recipient=names, channel="Email", subject="Update",
                                body=body)
        self.pdf_path = path
        self.on_done()
        for w in self.body.winfo_children():
            w.destroy()
        self._result(to, body, path)

    # -- step 3: copy ----------------------------------------------------------
    def _result(self, to: str, body: str, path):
        b = self.body
        bar = ttk.Frame(b)
        bar.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(bar, text="Open PDF", command=lambda: open_path(path)).pack(side="left")
        ttk.Button(bar, text=f"Show in {FILE_MANAGER}",
                   command=lambda: open_path(path.parent)).pack(side="left", padx=4)
        ttk.Button(bar, text="Done", command=self.destroy).pack(side="right")
        ttk.Label(b, text="To", font=ui_font(10, "bold")).pack(anchor="w")
        row = ttk.Frame(b)
        row.pack(fill="x")
        self.to_var = tk.StringVar(value=to)
        entry = ttk.Entry(row, textvariable=self.to_var, width=70)
        entry.pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="Copy", command=lambda: self.copy(self.to_var.get())).pack(
            side="left", padx=(4, 0))
        if not to:
            ttk.Label(b, text="No addresses: no contact with an email was ticked.",
                      foreground="#b00020").pack(anchor="w")

        ttk.Label(b, text="Email", font=ui_font(10, "bold")).pack(anchor="w", pady=(10, 2))
        self.email_box = ScrolledText(b, height=8, width=70)
        self.email_box.pack(fill="both", expand=True)
        self.email_box.set(body)
        ttk.Button(b, text="Copy email", command=lambda: self.copy(self.email_box.get())).pack(
            anchor="w", pady=(4, 0))

        ttk.Label(b, text="Notes PDF (attach it)", font=ui_font(10, "bold")).pack(
            anchor="w", pady=(10, 2))
        where = ttk.Label(b, text=str(path))
        where.pack(fill="x")
        wrap_label(where)
        refit(self)

    def copy(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)
