"""Times and time zones (student_organizer/times.py, and how db.py uses it)."""

import subprocess
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

from student_organizer import times
from student_organizer.compat import refresh_timezone
from tests.helpers import INDIA, LOS_ANGELES, NEW_YORK, ON_GITHUB, TempFolderCase, computer_in


class Storage(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Ana", active=1)

    def test_every_kind_of_time_is_shown_in_the_current_zone(self):
        """Catches: one list, form or total being left in the zone it was entered in."""
        set_id = self.db.add_problem_set("Made-up Set")
        pid = self.db.add_problem(set_id, number="Easy 1")
        with computer_in(NEW_YORK), mock.patch("student_organizer.db.now_str",
                                               return_value="2026-12-07 16:30"):
            when = "2026-12-07 16:30"
            meeting = self.db.add_meeting(self.sid, meeting_at=when)
            message = self.db.add_message(self.sid, sent_at=when)
            attempt = self.db.add_attempt(self.sid, problem_id=pid, attempted_at=when)
            item = self.db.add_plan_item(self.sid, pid, "Session")
            self.db.save_typed_note(self.sid, "Made-up typed note", "")

        def everywhere():
            db, sid = self.db, self.sid
            stats = db.student_stats(sid)
            return {db.list_meetings(sid)[0]["meeting_at"], db.get_meeting(meeting)["meeting_at"],
                    dict(db.get_meeting(meeting))["meeting_at"],      # what Edit forms use
                    db.last_meetings()[sid], stats["last_meeting"], stats["last_message"],
                    db.list_messages(sid)[0]["sent_at"], db.get_message(message)["sent_at"],
                    db.list_attempts(sid)[0]["attempted_at"],
                    db.get_attempt(attempt)["attempted_at"],
                    db.list_attempts_for_problem(sid, pid)[0]["attempted_at"],
                    db.latest_attempts_in_set(sid, set_id)[pid]["attempted_at"],
                    db.list_plan(sid)[0]["created_at"], db.get_plan_item(item)["created_at"],
                    db.list_student_notes(sid)[0]["written_at"]}
        for zone, shown in ((NEW_YORK, "2026-12-07 16:30"), (LOS_ANGELES, "2026-12-07 13:30"),
                            (INDIA, "2026-12-08 03:00")):
            with self.subTest(zone=zone), computer_in(zone):
                self.assertEqual(everywhere(), {shown})

    def test_order_is_by_moment_not_by_clock(self):
        """Catches: a 2 PM New York meeting listed as later than a 1 PM Los Angeles one,
        which really happened two hours after it."""
        set_id = self.db.add_problem_set("Made-up Set")
        pid = self.db.add_problem(set_id, number="Easy 1")
        for zone, at, title, missed in ((LOS_ANGELES, "2026-12-07 13:00", "second", 2),
                                        (NEW_YORK, "2026-12-07 14:00", "first", 1)):
            with computer_in(zone):
                self.db.add_meeting(self.sid, meeting_at=at, title=title)
                self.db.add_message(self.sid, sent_at=at, subject=title)
                self.db.add_attempt(self.sid, problem_id=pid, attempted_at=at, num_questions=5 + missed,
                                    num_missed=missed)
        with computer_in(NEW_YORK):
            self.assertEqual([m["title"] for m in self.db.list_meetings(self.sid)],
                             ["second", "first"])
            self.assertEqual([m["subject"] for m in self.db.list_messages(self.sid)],
                             ["second", "first"])
            self.assertEqual(self.db.student_stats(self.sid)["last_meeting"], "2026-12-07 16:00")
            self.assertEqual(self.db.last_meetings()[self.sid], "2026-12-07 16:00")
            self.assertEqual(self.db.latest_attempts_in_set(self.sid, set_id)[pid]["num_missed"], 2)
            self.assertEqual([a["num_missed"] for a in
                              self.db.list_attempts_for_problem(self.sid, pid)], [2, 1])
            self.assertEqual([a["num_missed"] for a in self.db.list_attempts(self.sid)], [2, 1])
            self.assertEqual(self.db.usual_question_count(pid), 7)

    def test_editing_while_away_keeps_the_moment(self):
        """Catches: opening a meeting in another zone and saving it moving it by hours."""
        with computer_in(NEW_YORK):
            mid = self.db.add_meeting(self.sid, meeting_at="2026-12-07 16:30", title="a")
        with computer_in(LOS_ANGELES):
            self.db.update_meeting(mid, meeting_at=self.db.get_meeting(mid)["meeting_at"])
            self.db.update_meeting(mid, title="b")        # no time given: zone untouched
        with computer_in(NEW_YORK):
            self.assertEqual(self.db.get_meeting(mid)["meeting_at"], "2026-12-07 16:30")


class StudentZone(unittest.TestCase):
    def test_summer_and_winter_differ(self):
        """Catches: one fixed gap all year. Arizona keeps the same clock, so it is 2 hours
        behind New York in winter and 3 in summer."""
        with computer_in(NEW_YORK):
            self.assertEqual(times.in_zone("2026-01-15 16:30", "America/Phoenix"),
                             "2026-01-15 14:30")
            self.assertEqual(times.in_zone("2026-07-15 16:30", "America/Phoenix"),
                             "2026-07-15 13:30")

    def test_description(self):
        """Catches: 'ahead' and 'behind' swapped, or half-hour zones rounded."""
        noon_utc = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
        with computer_in(NEW_YORK):
            for key, text in (
                    ("America/Los_Angeles", "Mon 4:00 AM  ·  US Pacific, 3 hours behind you"),
                    ("Asia/Kolkata", "Mon 5:30 PM  ·  India, 10.5 hours ahead of you"),
                    ("America/New_York", "Mon 7:00 AM  ·  US Eastern, same time as you"),
                    ("", "")):
                with self.subTest(key=key):
                    self.assertEqual(times.describe_zone_now(key, noon_utc), text)

    def test_works_without_the_computers_own_rules(self):
        """Catches: student time zones not working on Windows, where Python has no rules
        of its own and the bundled copy must be used."""
        times.load_zone.cache_clear()
        self.addCleanup(times.load_zone.cache_clear)
        with mock.patch.object(times, "ZoneInfo", wraps=times.ZoneInfo) as zone_info:
            zone_info.side_effect = times.ZoneInfoNotFoundError("none here")
            zone_info.from_file = times.ZoneInfo._mock_wraps.from_file
            with computer_in(NEW_YORK):
                self.assertEqual(times.in_zone("2026-07-15 16:30", "Asia/Tokyo"),
                                 "2026-07-16 05:30")
                self.assertEqual(times.in_zone("2026-07-15 16:30", "Not/AZone"), "")


@unittest.skipUnless(sys.platform == "win32" and ON_GITHUB,
                     "changes the computer's real time zone: only on GitHub's Windows machines")
class RealWindowsZone(unittest.TestCase):
    """The other tests fake the zone. This one changes the Windows setting itself."""

    def set_zone(self, name):
        subprocess.run(["tzutil", "/s", name], check=True)
        refresh_timezone()

    def test_changing_the_windows_setting_while_running(self):
        """Catches: the app not noticing a new zone until restarted, or Windows summer
        times being an hour out."""
        before = subprocess.run(["tzutil", "/g"], check=True, capture_output=True,
                                text=True).stdout.strip()
        self.addCleanup(self.set_zone, before)
        for name, winter, summer in (("Eastern Standard Time", -300, -240),
                                     ("Pacific Standard Time", -480, -420),
                                     ("India Standard Time", 330, 330)):
            with self.subTest(zone=name):
                self.set_zone(name)
                self.assertEqual((times.local_offset("2026-01-15 16:30"),
                                  times.local_offset("2026-07-15 16:30")), (winter, summer))


if __name__ == "__main__":
    unittest.main()
