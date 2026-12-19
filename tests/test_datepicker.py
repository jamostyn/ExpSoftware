"""The pop-up calendar and typed time (student_organizer/datepicker.py), kept hidden."""

import tkinter as tk
import unittest
from datetime import date, datetime
from unittest import mock

from student_organizer.datepicker import CalendarPopup, DateTimeField
from student_organizer.times import format_time, normalize_time
from tests.helpers import new_tk_root


class TypedTime(unittest.TestCase):
    def test_accepted_times(self):
        """Catches: a normal way of writing a time being refused, the AM/PM choice being
        ignored, or noon and midnight being swapped."""
        cases = {("4:30", "PM"): "16:30", ("4:30", "AM"): "04:30", ("4", "PM"): "16:00",
                 ("12:00", "PM"): "12:00", ("12:15", "AM"): "00:15", ("4:30pm", "PM"): "16:30",
                 (" 9:05 a.m. ", "AM"): "09:05", ("16:30", "PM"): "16:30", ("0:15", "AM"): "00:15"}
        for (typed, half), stored in cases.items():
            with self.subTest(typed=typed, half=half):
                self.assertEqual(normalize_time(typed, half), stored)

    def test_refused_times(self):
        """Catches: a badly written time being saved, or a time that contradicts the
        AM/PM choice being saved as one or the other."""
        for typed in ("", "16", "0", "4:3", "4:75", "13:00 PM", "25:00", "16:60", "4.30",
                      "4:30 ish", "noon", "4:30 AM"):
            with self.subTest(typed=typed), self.assertRaises(ValueError):
                normalize_time(typed, "PM")
        with self.assertRaises(ValueError):
            normalize_time("16:30", "AM")

    def test_every_shown_time_can_be_saved_again(self):
        """Catches: opening a meeting and pressing Save changing or refusing its time."""
        for hour in range(24):
            shown = format_time(datetime(2026, 12, 7, hour, 5))
            self.assertEqual(normalize_time(*shown), f"{hour:02d}:05")


class HiddenTk(unittest.TestCase):
    def setUp(self):
        self.root = new_tk_root(self)

    def popup(self, selected: date) -> CalendarPopup:
        with mock.patch.object(CalendarPopup, "wait_window"):
            popup = CalendarPopup(self.root, selected)
        self.addCleanup(popup.destroy)
        self.assertEqual(popup.winfo_viewable(), 0)
        return popup


class Calendar(HiddenTk):
    def test_days_sit_under_the_right_weekday(self):
        """Catches: the day names and the dates being out of step (Dec 1 2026 is a
        Tuesday), or missing days."""
        popup = self.popup(date(2026, 12, 7))
        self.assertEqual(popup.heading.cget("text"), "December 2026")
        self.assertEqual(len(popup.days), 31)
        names = {w.grid_info()["column"]: w.cget("text")
                 for w in popup.grid_frame.grid_slaves(row=0)}
        column = popup.days[date(2026, 12, 1)].grid_info()["column"]
        self.assertEqual(names[column], "Tu")

    def test_moving_across_a_new_year(self):
        """Catches: the arrows breaking between December and January."""
        popup = self.popup(date(2026, 12, 31))
        popup.move_month(1)
        self.assertEqual(popup.heading.cget("text"), "January 2027")
        popup.move_month(-1)
        self.assertEqual(popup.heading.cget("text"), "December 2026")
        popup.select(date(2027, 1, 1))
        self.assertIn(date(2027, 1, 1), popup.days)


class Field(HiddenTk):
    def field(self, value) -> DateTimeField:
        field = DateTimeField(self.root)
        self.addCleanup(field.destroy)
        field.set(value)
        return field

    def pick(self, field, action):
        with mock.patch.object(CalendarPopup, "wait_window", lambda popup, _w=None: action(popup)):
            field.date_button.invoke()

    def test_picking_a_date_keeps_the_typed_time(self):
        """Catches: the calendar choosing the wrong day or resetting the time."""
        field = self.field("2026-12-07 16:30")
        self.assertIn("Mon, Dec 7, 2026", field.date_button.cget("text"))
        field.time_var.set("5:15 pm")
        self.pick(field, lambda popup: popup.choose(date(2026, 12, 24)))
        self.assertEqual(field.get(), "2026-12-24 PM 5:15 pm")
        self.assertIn("Thu, Dec 24, 2026", field.date_button.cget("text"))

    def test_cancelling_the_calendar_changes_nothing(self):
        """Catches: closing the calendar moving the meeting (including to today)."""
        field = self.field("2020-02-29 16:30")
        self.pick(field, lambda popup: (popup.move_month(1), popup.destroy()))
        self.assertEqual(field.get(), "2020-02-29 PM 4:30")

    def test_a_bad_time_is_pointed_out_but_never_rewritten(self):
        """Catches: the time box 'correcting' what is being typed."""
        field = self.field("2026-12-07 16:30")
        self.assertEqual(field.hint.cget("text"), "")
        field.time_var.set("4:3")
        self.assertNotEqual(str(field.hint.cget("text")), "")
        self.assertEqual(field.time_entry.get(), "4:3")

    def test_am_pm_toggle(self):
        """Catches: the toggle doing nothing, not starting on the stored half of the day,
        or ignoring a typed time that settles it."""
        field = self.field("2026-12-07 09:30")
        self.assertEqual(field.get(), "2026-12-07 AM 9:30")
        field.half_buttons["PM"].invoke()
        self.assertEqual(field.get(), "2026-12-07 PM 9:30")
        field.time_var.set("8:00 am")
        self.assertEqual(field.half_var.get(), "AM")
        field.time_var.set("16:30")
        self.assertEqual(field.half_var.get(), "PM")
        field.half_buttons["AM"].invoke()          # contradicts 16:30: say so, change nothing
        self.assertEqual(field.get(), "2026-12-07 AM 16:30")
        self.assertIn("AM/PM", str(field.hint.cget("text")))


if __name__ == "__main__":
    unittest.main()
