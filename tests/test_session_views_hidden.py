"""The session panel of Write update and of the parent message form, the Notes tab, and Back and
Forward in the main window. The window stays hidden (made-up data only); nothing here is laid out,
so sizes are checked in test_shown_windows.py."""

import unittest
from pathlib import Path
from tkinter import ttk
from unittest import mock

from student_organizer import app as appm
from student_organizer import email_update, todos
from student_organizer.shared_parts import rich_text
from student_organizer.email_update import NOTHING_TO_INCLUDE, UpdateWindow
from student_organizer.session_panel import NO_SESSIONS, SessionPanel
from student_organizer.widgets import FormDialog
from tests.app_case import AppCase

BOLD = ("font:::b",)


def everything_in(widget):
    for child in widget.winfo_children():
        yield child
        yield from everything_in(child)


class SessionViews(AppCase):
    @classmethod
    def setUpClass(cls):
        shown = mock.patch.object(appm.App, "deiconify")      # nothing may come up on the screen
        shown.start()
        cls.addClassCleanup(shown.stop)
        super().setUpClass()

    def setUp(self):
        runs = [("bold note", BOLD), (" and plain", ())]
        self.first = self.db.list_meetings(self.sid)[0]["id"]
        self.noted = self.db.add_meeting(
            self.sid, meeting_at="2026-11-20 16:30", title="Geometry", subject="Subject A",
            ai_summary="the summary", notes="bold note and plain", notes_rich=rich_text.dump(runs))
        self.bare = self.db.add_meeting(self.sid, meeting_at="2026-11-18 16:30", title="Bare")
        self.addCleanup(self.clean_up)
        self.app._after_change()

    def clean_up(self):
        for mid in (self.noted, self.bare):
            self.db.delete_meeting(mid)
        self.app._show_tab(self.app.overview_tab)
        self.app._after_change()

    # -- the panel beside Write update --------------------------------------------------
    def test_switching_the_session_shown_keeps_the_typing_and_the_ticks(self):
        """Catches: looking at another session clearing what was typed, changing which sessions
        are ticked, or leaving the row marker and the panel disagreeing, in either step."""
        win = UpdateWindow(self.app, self.db, self.sid)
        self.addCleanup(win.destroy)
        win.update_box.set("made-up words typed so far")
        win.session_vars[self.bare].set(True)
        win.session_vars[self.noted].set(False)
        ticks = {i: v.get() for i, v in win.session_vars.items()}
        win.panel.show(self.noted)
        self.assertEqual(win.panel.summary.get(), "the summary")
        self.assertEqual(win.panel.notes.get(), "bold note and plain")
        self.assertTrue(win.panel.notes.text.tag_ranges("font:::b"))        # formatting kept
        self.assertEqual(win.panel.heading.cget("text"),
                         "Fri 20 Nov 2026, 4:30 PM — Subject A — Geometry")
        win.panel.show(self.bare)
        self.assertEqual(win.panel.summary.get(), "(no AI summary yet)")
        self.assertEqual(win.panel.notes.get(), "(no notes)")
        win.panel.step(-1)
        self.assertEqual(win.panel.shown, self.first)
        self.assertEqual(win.update_box.get(), "made-up words typed so far")
        self.assertEqual({i: v.get() for i, v in win.session_vars.items()}, ticks)
        self.assertEqual([i for i, (m, _) in win.session_marks.items() if m.cget("text")], [self.first])
        # step 2 keeps the panel, and switching there leaves the email text alone
        for child in win.body.winfo_children():
            child.destroy()
        win._result("a@example.com", "", [("made-up email text", ())], Path("Made-up update.pdf"))
        win.email_box.set("made-up email text, edited")
        win.panel.step(+1)
        self.assertEqual(win.email_box.get(), "made-up email text, edited")
        self.assertEqual(win.panel.shown, self.bare)

    def test_upcoming_sessions_are_in_neither_the_list_nor_the_panel(self):
        """Catches: an upcoming session offered or counted ("Session 3 of 4"), or Write update not
        opening, or saying nothing, for a student who has only upcoming sessions."""
        coming = self.db.add_meeting(self.sid, meeting_at="2999-01-02 16:30", title="Coming")
        self.addCleanup(self.db.delete_meeting, coming)
        win = UpdateWindow(self.app, self.db, self.sid)
        self.addCleanup(win.destroy)
        self.assertEqual(set(win.session_vars), {self.first, self.bare, self.noted})
        self.assertEqual(win.panel.where.cget("text"), "Session 3 of 3")
        new = self.db.add_student(name="Made-up Newcomer")
        self.addCleanup(self.db.delete_student, new)
        self.db.add_meeting(new, meeting_at="2999-01-03 16:30", title="Coming too")
        empty = UpdateWindow(self.app, self.db, new)
        self.addCleanup(empty.destroy)
        self.assertEqual(empty.session_vars, {})
        texts = [w.cget("text") for w in everything_in(empty) if isinstance(w, ttk.Label)]
        self.assertIn(NOTHING_TO_INCLUDE, texts)
        self.assertIn(NO_SESSIONS, texts)
        empty.update_box.set("Words")
        with mock.patch.object(email_update.messagebox, "showwarning") as warn:
            empty.write()
        self.assertEqual(warn.call_args.args[1], NOTHING_TO_INCLUDE)
        self.assertEqual(self.db.list_updates(new), [])

    def test_the_panel_steps_in_date_order_and_stops_at_the_ends(self):
        """Catches: Previous / Next going the wrong way, wrapping round, or staying lit at an end."""
        rows = self.db.list_meetings(self.sid)
        panel = SessionPanel(self.app, rows)
        self.addCleanup(panel.destroy)
        self.assertEqual(panel.shown, self.noted)                    # opens on the newest
        self.assertTrue(panel.next.instate(["disabled"]))
        panel.step(+1)
        self.assertEqual(panel.shown, self.noted)
        panel.step(-1)
        self.assertEqual(panel.shown, self.bare)
        panel.step(-1)
        panel.step(-1)
        self.assertEqual(panel.shown, self.first)
        self.assertTrue(panel.previous.instate(["disabled"]))

    def test_the_parent_message_form_has_the_panel(self):
        """Catches: no way to read a session while editing an update logged under Parent messages."""
        app = self.app
        seen = []
        with mock.patch.object(FormDialog, "wait_window", lambda win, _w=None: seen.append(win)):
            app._edit_message()
        try:
            self.assertEqual(len(seen), 1)
            self.assertTrue([w for w in everything_in(seen[0]) if isinstance(w, SessionPanel)])
        finally:
            seen[0].destroy()

    # -- the Notes tab -------------------------------------------------------------------
    def test_the_notes_tab_shows_each_recorded_session_oldest_first_and_says_how_many_are_left_out(self):
        """Catches: sessions with nothing recorded taking a chunk, a heading without its date, subject
        and title, a missing summary or notes, lost formatting, a wrong count, or a page that is
        made again leaving the old buttons behind."""
        app = self.app
        app.notes_tab.shown()
        self.assertEqual(app.tabs.tab(app.notes_tab, "text"), "Notes (2)")
        text = app.notes_tab.page.text
        self.assertEqual(text.get("1.0", "end").split("\n")[:8],
                         ["1 session without an AI summary or notes is not shown.", "",
                          "Sun 15 Nov 2026, 4:30 PM — Subject A — Algebra", "", "AI summary", "made-up summary",
                          "", "Fri 20 Nov 2026, 4:30 PM — Subject A — Geometry"])
        self.assertEqual(text.get("12.0", "14.0").split("\n")[:2], ["My notes", "bold note and plain"])
        self.assertEqual([str(i) for i in text.tag_ranges("font:::b")][:2], ["13.0", "13.9"])
        self.assertEqual(list(app.notes_tab.buttons), [self.first, self.noted])
        self.assertEqual([b.cget("text") for b in app.notes_tab.buttons[self.noted]],
                         ["Go to AI summary", "Edit session"])
        self.assertIn("notes buttons", text.tag_names(str(app.notes_tab.buttons[self.noted][0])))
        self.db.update_meeting(self.noted, notes="changed", notes_rich="")
        app.notes_tab._stale = True
        app.notes_tab.reload()
        app.notes_tab.shown()
        self.assertEqual(text.get("13.0", "13.end"), "changed")
        self.assertEqual(len(text.winfo_children()), 4)

    def test_only_the_field_at_the_bottom_can_be_typed_in_and_it_saves_what_is_typed(self):
        """Catches: a chunk that can be edited, typing lost on leaving the tab, the field not
        starting empty, or a closed text coming back into the field."""
        app = self.app
        tab, text = app.notes_tab, app.notes_tab.page.text
        tab.shown()
        before = text.get("1.0", "end")
        text.insert("1.0", "x")                          # a chunk: refused
        text.delete("1.0", "3.0")
        text.delete("fieldstart -3c", "fieldstart")      # reaching up from the field: refused
        self.assertEqual(text.get("1.0", "end"), before)
        text.insert("fieldstart", "made-up typed words")
        tab.flush()
        # typed "today": back-dated so the session below (held later) still closes it after that day
        self.db._update("student_notes", self.db.list_student_notes(self.sid)[0]["id"],
                        {"written_at": "2026-11-21 10:00"})
        self.addCleanup(lambda: [self.db._delete("student_notes", n["id"])
                                 for n in self.db.list_student_notes(self.sid)])
        self.assertEqual([n["text"] for n in self.db.list_student_notes(self.sid)], ["made-up typed words"])
        # the next session is recorded: the text becomes a chunk above it and the field is empty
        later = self.db.add_meeting(self.sid, meeting_at="2999-01-01 16:30", notes="after")
        self.addCleanup(self.db.delete_meeting, later)
        self.db.update_meeting(later, meeting_at="2026-12-30 16:30")
        tab.reload()
        tab.shown()
        page = text.get("1.0", "end")
        self.assertLess(page.index("made-up typed words"), page.index("after"))
        self.assertIn("Notes written", page)
        self.assertEqual(tab._read_field(), ("", ""))

    def test_go_to_ai_summary_opens_that_session_and_back_returns_to_the_notes(self):
        """Catches: the button not selecting the session or not showing the Sessions tab, a
        jump Back can't return from, or Forward not coming back to the session."""
        app = self.app
        app._show_tab(app.notes_tab)
        app.notes_tab.shown()
        app.notes_tab.buttons[self.noted][0].invoke()
        self.assertEqual(app.tabs.select(), str(app.sessions_tab))
        self.assertEqual(app.meetings.selected_id(), self.noted)
        self.assertEqual(app._here().session_id, self.noted)
        app.nav.back()
        self.assertEqual(app.tabs.select(), str(app.notes_tab))
        app.nav.forward()
        self.assertEqual((app.tabs.select(), app.meetings.selected_id()),
                         (str(app.sessions_tab), self.noted))

    # -- Back and Forward ----------------------------------------------------------------
    def test_back_and_forward_follow_the_tabs_and_ignore_reloads(self):
        """Catches: tabs not being steps, a reload or search typing filling the history, a new step
        after Back keeping the old Forward, and the buttons lit with nowhere to go."""
        app, nav = self.app, self.app.nav
        app._show_tab(app.overview_tab)
        app._show_tab(app.messages_tab)
        app._show_tab(app.practice_tab)
        steps = len(nav.history._places)
        app.search_var.set("no-such-student")
        app.search_var.set("")
        app._load_students()
        self.assertEqual(len(nav.history._places), steps)
        nav.back()
        self.assertEqual(app.tabs.select(), str(app.messages_tab))
        self.assertFalse(nav.forward_button.instate(["disabled"]))
        app._show_tab(app.overview_tab)                       # somewhere new: Forward is dropped
        self.assertTrue(nav.forward_button.instate(["disabled"]))
        nav.back()
        self.assertEqual(app.tabs.select(), str(app.messages_tab))

    def test_opening_a_todo_is_a_step_back_can_return_from(self):
        """Catches: opening a to-do from All to-dos leaving no way back to that page."""
        app = self.app
        app._show_tab(app.overview_tab)
        app.main_tabs.select(app.todo_tab)
        app.nav.visit()
        app._open_todo(todos.Todo("x", self.sid, "Made-up Ana", todos.GO_SESSION, item_id=self.noted))
        self.assertEqual((app.main_tabs.select(), app.tabs.select()),
                         (str(app.students_page), str(app.sessions_tab)))
        self.assertEqual(app.meetings.selected_id(), self.noted)
        app.nav.back()
        self.assertEqual(app.main_tabs.select(), str(app.todo_tab))

    def test_back_skips_a_session_that_was_deleted(self):
        """Catches: Back going to a session that no longer exists."""
        app = self.app
        app._show_session(self.bare)
        app._show_tab(app.messages_tab)
        self.db.delete_meeting(self.bare)
        app._load_students()
        app.nav.back()
        self.assertNotEqual(app._here().session_id, self.bare)
        self.bare = self.db.add_meeting(self.sid, meeting_at="2026-11-18 16:30", title="Bare")

    def test_the_keys_are_bound_on_the_main_window_only(self):
        """Catches: Back and Forward keys reaching dialogs, or missing on the main window."""
        from student_organizer.compat import BACK_FORWARD_KEYS
        for key in BACK_FORWARD_KEYS:
            self.assertTrue(self.app.bind(key), key)
            self.assertFalse(self.app.bind_all(key), key)


if __name__ == "__main__":
    unittest.main()
