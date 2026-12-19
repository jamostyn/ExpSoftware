"""Write update: an email to a student's contacts, in one of the tutor's templates
(email_templates.py), with the chosen sessions' AI summaries in one PDF. The window collects the tutor's own words,
the sessions, and for each contact whether they are in To, in CC or left out (update_recipients.py);
the email text and the To and CC addresses (each its own box with its own Copy button) are shown
ready to copy into Outlook (or any mail program), and the PDF is saved in the student's updates
folder inside the data folder. At the right, in both steps, a panel (session_panel.py) shows any one
of the student's sessions, AI summary and own notes, to read while writing; looking at a session there
never changes what was typed or which sessions are ticked.
"""

from __future__ import annotations

import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from . import email_templates, notes_pdf, sessions
from .compat import FILE_MANAGER, MUTED, open_path, ui_font, write_clipboard
from .contact_roles import absent_roles
from .contacts import contact_name, describe_contact, greeting_name
from .rich_box import RichText, toolbar
from .scroll_body import ScrollBody
from .session_panel import SessionPanel
from .shared_parts import rich_tables, rich_text
from .update_recipients import CHOICES, default_choices, greeting, resolve
from .widgets import center_with_side
from .window_fit import limit_panes, refit, wrap_label

WARNING = "#9a6700"       # a notice that does not stop anything (dark amber, readable on light and dark)
PROBLEM = "#b00020"
NOTHING_TO_INCLUDE = "There are no sessions to include yet."     # none logged, or only upcoming ones


SESSIONS_HEIGHT = 110     # what the list of sessions asks for (it scrolls; the window opens bigger)
LIST_WIDTH = 400          # the most the two lists ask for sideways; a long session title scrolls
CONTACTS_HEIGHT = 80      # what the list of contacts asks for (three rows)
ADDRESS_WIDTH = 30        # characters the To and CC boxes ask for; they stretch with the window, and the
                          # session panel needs room beside them on a small screen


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
        # Writing on the left (``body``: step 1, then step 2 in its place), the session panel on the
        # right in both steps. The divider moves; neither side can be made smaller than it needs.
        self.paned = ttk.PanedWindow(self, orient="horizontal")
        self.paned.pack(fill="both", expand=True)
        self.body = ttk.Frame(self.paned, padding=(12, 12, 4, 12))
        self.paned.add(self.body, weight=3)
        side = ttk.Frame(self.paned, padding=(4, 12, 12, 12))
        self.paned.add(side, weight=1)
        self.session_marks: dict[int, tuple] = {}      # session id -> (marker, name label)
        self.panel = SessionPanel(side, self.offered_sessions(), on_show=self._mark_shown)
        self.panel.pack(fill="both", expand=True)
        self._choose()
        self._mark_shown(self.panel.shown)
        limit_panes(self.paned)
        self.bind("<Escape>", lambda e: self.destroy())
        center_with_side(self, parent, self.paned)

    # -- step 1: choose --------------------------------------------------------
    def _choose(self):
        b = self.body
        # The buttons are packed first, so a short window squeezes the lists, never the buttons.
        bar = ttk.Frame(b)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bar, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(bar, text="Write update", command=self.write).pack(side="right", padx=4)
        offered = self.offered_sessions()
        last = self.db.last_update_at(self.sid)
        new = sessions.since(offered, last)
        ttk.Label(b, text="Sessions to include", font=ui_font(10, "bold")).pack(anchor="w")
        ttk.Label(b, text=("A session shows up here once it has started." if not offered else
                           f"Ticked: sessions since the last update ({last})." if last else
                           "No update written yet: every past session is ticked."),
                  foreground="#555555").pack(anchor="w")
        hint = ttk.Label(b, text="Click a session's name to read it at the right. Tick it to "
                                 "include it.", style="Sub.TLabel")
        hint.pack(fill="x")
        wrap_label(hint)
        self.session_vars = {}
        listing = ScrollBody(b, ask_height=SESSIONS_HEIGHT, ask_width=LIST_WIDTH)
        listing.pack(fill="x", pady=(4, 0))
        listing = listing.inner
        for s in sorted(offered, key=lambda s: s["meeting_at"] or "", reverse=True):
            flags = [w for w in ("new since last update" if s["id"] in new else "",
                                 sessions.status(s).lower()) if w]
            label = sessions.title_line(s)
            var = tk.BooleanVar(value=s["id"] in new)
            row = ttk.Frame(listing)
            row.pack(anchor="w")
            marker = ttk.Label(row, width=2)        # "▶" on the session shown at the right
            marker.pack(side="left")
            ttk.Checkbutton(row, variable=var).pack(side="left")
            name = ttk.Label(row, text=label + (f"   [{', '.join(flags)}]" if flags else ""),
                             cursor="hand2")
            name.pack(side="left")
            name.bind("<Button-1>", lambda e, sid=s["id"]: self.panel.show(sid))
            self.session_marks[s["id"]] = (marker, name)
            self.session_vars[s["id"]] = var
        if not offered:
            ttk.Label(listing, text=NOTHING_TO_INCLUDE).pack(anchor="w")

        ttk.Label(b, text="Send to", font=ui_font(10, "bold")).pack(anchor="w", pady=(10, 0))
        self.contact_choices = []           # (contact, the variable holding To / CC / none)
        people = ScrollBody(b, ask_height=CONTACTS_HEIGHT, ask_width=LIST_WIDTH)
        people.pack(fill="x")
        contacts = self.db.list_contacts(self.sid)
        defaults = default_choices(contacts, absent_roles(self.student))
        for row, (c, default) in enumerate(zip(contacts, defaults)):
            var = tk.StringVar(value=default)
            ttk.Label(people.inner, text=describe_contact(c, self.student["name"])
                      + ("" if c["email"] else "  (no email)")).grid(
                row=row, column=0, sticky="w", padx=(0, 12))
            for column, (choice, text) in enumerate(CHOICES, start=1):
                radio = ttk.Radiobutton(people.inner, text=text, value=choice, variable=var,
                                        command=self._update_note)
                radio.grid(row=row, column=column, sticky="w", padx=(0, 8))
                if not c["email"]:
                    radio.state(["disabled"])
            self.contact_choices.append((c, var))
        if not self.contact_choices:
            ttk.Label(people.inner, text="No contacts yet: add them with Edit student.").grid(
                row=0, column=0, sticky="w")
        self.recipient_note = ttk.Label(b, foreground=WARNING)
        self.recipient_note.pack(fill="x")
        wrap_label(self.recipient_note)
        self._update_note()

        ttk.Label(b, text="Your update (in your own words)", font=ui_font(10, "bold")).pack(
            anchor="w", pady=(10, 2))
        self.update_box = RichText(b, height=5, width=70)
        self.update_box.pack(fill="both", expand=True)
        toolbar(b, self.update_box, paste=False).pack(anchor="w", pady=(2, 0))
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

    def _mark_shown(self, session_id) -> None:
        """Mark the session the panel shows in the list (when the list is still there)."""
        for sid, (marker, name) in self.session_marks.items():
            if marker.winfo_exists():
                shown = sid == session_id
                marker.configure(text="▶" if shown else "")
                name.configure(font=ui_font(10, "bold" if shown else "normal"))

    def _set_templates(self, templates) -> None:
        """Offer these templates, keeping the chosen one if it still exists."""
        self.templates = templates or [dict(t) for t in email_templates.DEFAULT_TEMPLATES]
        names = [t["name"] for t in self.templates]
        self.template_combo["values"] = names
        if self.template_var.get() not in names:
            self.template_var.set(names[0])

    def chosen_template(self) -> list:
        """The chosen template's formatted text."""
        return email_templates.template_runs(
            next(t for t in self.templates if t["name"] == self.template_var.get()))

    def offered_sessions(self) -> list:
        """The student's sessions an update can include: never an upcoming one."""
        return sessions.started(self.db.list_meetings(self.sid))

    def chosen_sessions(self):
        """The ticked ones, as they are now (one moved to a later date meanwhile drops out)."""
        ids = {i for i, v in self.session_vars.items() if v.get()}
        return [s for s in self.offered_sessions() if s["id"] in ids]

    def recipients(self):
        """Who is in To and CC as things stand (update_recipients.Recipients)."""
        return resolve([c for c, _ in self.contact_choices],
                       [v.get() for _, v in self.contact_choices],
                       lambda c: contact_name(c, self.student["name"]))

    def _update_note(self) -> None:
        """Say, without stopping anything, when CC has people but To has nobody, or an address
        was left out of CC because it is already in To."""
        rec = self.recipients()
        notes = list(rec.notes)
        if rec.cc and not rec.to:
            notes.insert(0, "Nobody is in To: the email would only have CC addresses.")
        self.recipient_note.configure(text="\n".join(notes))
        refit(self)

    # -- step 2: write ---------------------------------------------------------
    def write(self):
        mine = rich_text.strip(self.update_box.get_runs())
        update = rich_text.plain(mine)
        chosen = self.chosen_sessions()
        if not update:
            messagebox.showwarning("Write update", "Write your update first.", parent=self)
            return
        if not chosen:
            messagebox.showwarning("Write update", "Tick at least one session." if self.session_vars
                                   else NOTHING_TO_INCLUDE, parent=self)
            return
        now = datetime.now()
        rec = self.recipients()
        hello = greeting(rec.to, lambda c: greeting_name(contact_name(c, self.student["name"])),
                         email_templates.load_several_word(self.db, self))
        runs = email_templates.fill_runs(self.chosen_template(), email_templates.slot_values(
            self.student, chosen, update, hello), mine)
        body, body_rich = rich_text.plain(runs), rich_text.dump(runs)
        to, cc = rec.to_line, rec.cc_line
        try:
            folder = self.db.updates_folder(self.student["name"])
            path = folder / pdf_name(folder, now)
            notes_pdf.build(self.student["name"], chosen, now).save(path)
        except OSError as exc:
            messagebox.showerror("Write update", f"Couldn't save the notes PDF:\n\n{exc}",
                                 parent=self)
            return
        self.db.add_update(self.sid, body, to, [s["id"] for s in chosen], self.db.relative(path),
                           cc=cc, body_rich=body_rich)
        if self.log_var.get():
            self.db.add_message(self.sid, sent_at=now.strftime("%Y-%m-%d %H:%M"),
                                recipient=self._names(rec.to), cc=self._names(rec.cc),
                                channel="Email", subject="Update", body=body, body_rich=body_rich)
        self.pdf_path = path
        self.on_done()
        for w in self.body.winfo_children():
            w.destroy()
        self._result(to, cc, runs, path)

    def _names(self, people) -> str:
        """The people's names for the parent-message log (their email when they have no name)."""
        return ", ".join(contact_name(c, self.student["name"]) or c["email"] for c in people)

    # -- step 3: copy ----------------------------------------------------------
    def _result(self, to: str, cc: str, body: list, path):
        """``body``: the email's formatted text (runs)."""
        b = self.body
        bar = ttk.Frame(b)
        bar.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(bar, text="Open PDF", command=lambda: open_path(path)).pack(side="left")
        ttk.Button(bar, text=f"Show in {FILE_MANAGER}",
                   command=lambda: open_path(path.parent)).pack(side="left", padx=4)
        ttk.Button(bar, text="Done", command=self.destroy).pack(side="right")
        self.to_var = self._address_row(b, "To", to, "")
        self.cc_var = self._address_row(b, "CC", cc, "Nobody is CC'd")
        if not to:
            ttk.Label(b, text=("Nobody is in To: the email would only have CC addresses."
                               if cc else "No addresses: no contact with an email was put in To."),
                      foreground=WARNING if cc else PROBLEM).pack(anchor="w")

        ttk.Label(b, text="Email", font=ui_font(10, "bold")).pack(anchor="w", pady=(10, 2))
        self.email_box = RichText(b, height=8, width=70)
        self.email_box.pack(fill="both", expand=True)
        self.email_box.set_runs(body)
        tools = ttk.Frame(b)
        tools.pack(fill="x", pady=(2, 0))
        toolbar(tools, self.email_box, paste=False).pack(side="left")
        ttk.Button(b, text="Copy email", command=self.copy_email).pack(anchor="w", pady=(4, 0))

        ttk.Label(b, text="Notes PDF (attach it)", font=ui_font(10, "bold")).pack(
            anchor="w", pady=(10, 2))
        where = ttk.Label(b, text=str(path))
        where.pack(fill="x")
        wrap_label(where)
        refit(self)

    def _address_row(self, master, title: str, addresses: str, when_empty: str) -> tk.StringVar:
        """A bold title, then a box with the addresses and its own Copy button. Empty, the box
        is greyed, Copy is off and ``when_empty`` says so in plain grey (not an error)."""
        ttk.Label(master, text=title, font=ui_font(10, "bold")).pack(anchor="w", pady=(6, 0))
        row = ttk.Frame(master)
        row.pack(fill="x")
        var = tk.StringVar(value=addresses)
        entry = ttk.Entry(row, textvariable=var, width=ADDRESS_WIDTH)
        entry.pack(side="left", fill="x", expand=True)
        copy = ttk.Button(row, text="Copy", command=lambda: self.copy(var.get()))
        copy.pack(side="left", padx=(4, 0))
        if not addresses and when_empty:
            entry.state(["disabled"])
            copy.state(["disabled"])
            ttk.Label(master, text=when_empty, foreground=MUTED).pack(anchor="w")
        return var

    def copy(self, text: str):
        self.clipboard_clear()
        self.clipboard_append(text)

    def copy_email(self) -> None:
        """The email as it is in the box, for a mail program: its formatting as HTML in the email
        style (tables with their lines and spacing written into each cell), and the plain text.
        Unformatted text goes as plain text only. The note under the box says it worked."""
        found = email_copy(self.email_box.get_runs())
        if found["html"] is None:
            self.copy(found["plain"])
            self.email_box.show_copied(True)
            return

        def done(ok):
            if not ok:
                try:
                    self.copy(found["plain"])
                except tk.TclError:
                    return      # the window was closed meanwhile
            self.email_box.show_copied(True)
        write_clipboard(self, found["plain"], html=found["html"], on_done=done)


def email_copy(runs) -> dict:
    """What *Copy email* puts on the clipboard: {plain, html} (html None when nothing is formatted)."""
    found = rich_tables.copy_flavours(runs, "email")
    return {"plain": found["plain"], "html": found["html"]}
