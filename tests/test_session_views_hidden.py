"""The session panel of Write update and of the parent message form, the Notes tab, and Back and
Forward in the main window. The window stays hidden (made-up data only); nothing here is laid out,
so sizes are checked in test_shown_windows.py."""

import unittest
from pathlib import Path
from tkinter import ttk
from unittest import mock

from student_organizer import app as appm
from student_organizer import richtext, todos
from student_organizer.email_update import UpdateWindow
from student_organizer.session_panel import SessionPanel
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
            ai_summary="the summary", notes="bold note and plain", notes_rich=richtext.dump(runs))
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
        win._result("a@example.com", "", "made-up email text", Path("Made-up update.pdf"))
        win.email_box.set("made-up email text, edited")
        win.panel.step(+1)
        self.assertEqual(win.email_box.get(), "made-up email text, edited")
        self.assertEqual(win.panel.shown, self.bare)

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
    def boxes(self):
        return [w for w in self.app.notes_tab.page.inner.winfo_children() if isinstance(w, ttk.Frame)]

    def test_the_notes_tab_shows_each_session_with_notes_and_says_how_many_are_left_out(self):
        """Catches: sessions without notes taking a box, the wrong order, a heading without its
        date, subject and title, lost formatting, a box that can be typed in, or a wrong count."""
        app = self.app
        app.notes_tab.shown()
        self.assertEqual(app.tabs.tab(app.notes_tab, "text"), "Notes (1)")
        [box] = self.boxes()
        heading, text, buttons = box.winfo_children()
        self.assertEqual(heading.cget("text"), "Fri 20 Nov 2026, 4:30 PM — Subject A — Geometry")
        self.assertEqual(text.get("1.0", "end-1c"), "bold note and plain")
        self.assertTrue(text.tag_ranges("font:::b"))
        self.assertEqual(str(text.cget("state")), "disabled")
        self.assertEqual([b.cget("text") for b in buttons.winfo_children()],
                         ["Go to AI summary", "Edit session"])
        line = [w for w in app.notes_tab.page.inner.winfo_children() if isinstance(w, ttk.Label)]
        self.assertEqual([w.cget("text") for w in line], ["2 sessions without notes are not shown."])

    def test_go_to_ai_summary_opens_that_session_and_back_returns_to_the_notes(self):
        """Catches: the button not selecting the session or not showing the Sessions tab, a
        jump Back can't return from, or Forward not coming back to the session."""
        app = self.app
        app._show_tab(app.notes_tab)
        app.notes_tab.shown()
        [box] = self.boxes()
        box.winfo_children()[2].winfo_children()[0].invoke()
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
