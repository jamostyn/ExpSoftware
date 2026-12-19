"""Storage: students, meetings, practice, plans, subjects, backups (student_organizer/db.py)."""

from pathlib import Path

from student_organizer import db as dbm
from tests.helpers import TempFolderCase


class DataFolder(TempFolderCase):
    def test_new_folder_layout(self):
        """Catches: the data folder layout the README describes changing
        (organizer.db + problem_files/), or data landing outside the chosen folder."""
        folder = self.tmp / "data"
        self.open_db(folder)
        self.assertTrue((folder / "organizer.db").is_file())
        self.assertTrue((folder / "problem_files").is_dir())

    def test_a_new_data_folder_starts_with_no_subjects(self):
        """Catches: a built-in subject list coming back (the tutor makes their own), or
        subjects the tutor added not being kept."""
        folder = self.tmp / "data"
        first = dbm.Database(folder)
        self.assertEqual(first.subject_names(), [])
        first.add_subject("Made-up Subject")
        first.close()
        self.assertEqual(self.open_db(folder).subject_names(), ["Made-up Subject"])

    def test_starting_tag_is_seeded_once_only(self):
        """Catches: no 'Before Software' tag to start with, or a deleted one coming back."""
        folder = self.tmp / "data"
        first = dbm.Database(folder)
        self.assertEqual(first.names("tag"), ["Before Software"])
        first.delete_name("tag", first.list_names("tag")[0]["id"])
        first.close()
        self.assertEqual(self.open_db(folder).names("tag"), [])

    def test_backup_is_made_each_time_an_existing_database_opens(self):
        """Catches: the automatic backup being skipped (the safety net before upgrades)."""
        folder = self.tmp / "data"
        dbm.Database(folder).close()
        self.assertFalse((folder / "backups").exists())   # nothing to back up yet
        dbm.Database(folder).close()
        self.assertEqual(len(list((folder / "backups").glob("organizer-*.db"))), 1)

    def test_backup_holds_the_data_from_before_opening(self):
        """Catches: the backup being an empty or half-written copy."""
        folder = self.tmp / "data"
        first = dbm.Database(folder)
        first.add_student(name="Made-up Student", active=1)
        first.close()
        dbm.Database(folder).close()
        backup = next((folder / "backups").glob("organizer-*.db"))
        import sqlite3
        conn = sqlite3.connect(backup)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute("SELECT name FROM students").fetchall(),
                         [("Made-up Student",)])

    def test_only_the_newest_15_backups_are_kept(self):
        """Catches: backups piling up forever, or the newest ones being the ones deleted."""
        folder = self.tmp / "data"
        dbm.Database(folder).close()
        backups = folder / "backups"
        backups.mkdir()
        for day in range(1, 21):   # 20 old backups, oldest first
            (backups / f"organizer-200001{day:02d}-000000.db").write_bytes(b"old")
        dbm.Database(folder).close()
        names = sorted(p.name for p in backups.glob("organizer-*.db"))
        self.assertEqual(len(names), 15)
        self.assertNotIn("organizer-20000101-000000.db", names)   # oldest went
        self.assertIn("organizer-20000120-000000.db", names)      # recent ones stayed
        self.assertFalse(names[-1].startswith("organizer-2000"))  # today's backup kept


class Students(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()

    def test_saved_fields_come_back(self):
        """Catches: a student field being dropped on save."""
        sid = self.db.add_student(name="Ana", preferred_name="Annie", grad_date="2028",
                                  active=1)
        row = self.db.get_student(sid)
        self.assertEqual((row["name"], row["preferred_name"], row["grad_date"], row["active"]),
                         ("Ana", "Annie", "2028", 1))

    def test_contacts_are_saved_replaced_and_kept_per_student(self):
        """Catches: a contact detail dropped on save, a removed contact coming back,
        or saving one student's contacts wiping another's."""
        ana = self.db.add_student(name="Ana", active=1)
        ben = self.db.add_student(name="Ben", active=1)
        pat = {"relationship": "Mother", "name": "Pat", "email": "pat@example.com",
               "phone": "555-0100"}
        sam = {"relationship": "Father", "name": "Sam", "email": "", "phone": ""}
        self.db.set_student_contacts(ana, [sam, pat])
        self.db.set_student_contacts(ben, [sam])

        def saved(sid):
            return [(c["relationship"], c["name"], c["email"], c["phone"])
                    for c in self.db.list_contacts(sid)]
        self.assertEqual(saved(ana), [("Father", "Sam", "", ""),
                                      ("Mother", "Pat", "pat@example.com", "555-0100")])
        self.db.set_student_contacts(ana, [pat])
        self.assertEqual(saved(ana), [("Mother", "Pat", "pat@example.com", "555-0100")])
        self.assertEqual(saved(ben), [("Father", "Sam", "", "")])

    def test_inactive_students_are_hidden_unless_asked_for(self):
        """Catches: 'Show inactive students' doing nothing, or hiding active ones."""
        self.db.add_student(name="Active Al", active=1)
        self.db.add_student(name="Inactive Ida", active=0)
        self.assertEqual([r["name"] for r in self.db.list_students()], ["Active Al"])
        self.assertEqual([r["name"] for r in self.db.list_students(include_inactive=True)],
                         ["Active Al", "Inactive Ida"])

    def test_search_covers_name_preferred_name_and_contacts(self):
        """Catches: the search box ignoring preferred names or contacts' names."""
        self.db.add_student(name="Ana", preferred_name="Coco", active=1)
        ben = self.db.add_student(name="Ben", active=1)
        self.db.set_student_contacts(ben, [{"relationship": "Father", "name": "Sam Smith"}])
        self.assertEqual([r["name"] for r in self.db.list_students(search="ana")], ["Ana"])
        self.assertEqual([r["name"] for r in self.db.list_students(search="smith")], ["Ben"])
        self.assertEqual([r["name"] for r in self.db.list_students(search="coco")], ["Ana"])

    def test_practice_and_update_formatting_is_saved_beside_the_words(self):
        """Catches: a formatted box whose formatting the database drops (problem text, set notes,
        completion notes, update emails), on adding or on editing."""
        sid = self.db.add_student(name="Ana", active=1)
        fmt = '{"v":1,"runs":[["x",["font:::b"]]]}'
        set_id = self.db.add_problem_set("Made-up Set", notes="x", notes_rich=fmt)
        pid = self.db.add_problem(set_id, number="Easy 1", prompt="x", prompt_rich=fmt)
        aid = self.db.add_attempt(sid, problem_id=pid, attempted_at="2026-11-15 16:30", notes="x",
                                  notes_rich=fmt)
        self.db.add_update(sid, "x", "", [], "updates/x.pdf", body_rich=fmt)
        self.assertEqual([self.db.get_problem_set(set_id)["notes_rich"], self.db.list_problems(set_id)[0]["prompt_rich"],
                          self.db.get_attempt(aid)["notes_rich"], self.db.list_updates(sid)[0]["body_rich"]], [fmt] * 4)
        self.db.update_problem_set(set_id, notes="y", notes_rich="")
        self.db.update_problem(pid, prompt="y", prompt_rich="")
        self.db.update_attempt(aid, notes="y", notes_rich="")
        self.assertEqual([self.db.get_problem_set(set_id)["notes_rich"], self.db.list_problems(set_id)[0]["prompt_rich"],
                          self.db.get_attempt(aid)["notes_rich"]], [""] * 3)

    def test_deleting_a_student_removes_all_their_history(self):
        """Catches: orphaned meetings, messages, attempts or plan items left behind
        (the links between tables being switched off)."""
        sid = self.db.add_student(name="Ana", active=1)
        set_id = self.db.add_problem_set("Made-up Set")
        pid = self.db.add_problem(set_id, number="Easy 1")
        self.db.add_meeting(sid, meeting_at="2026-11-15 16:30")
        self.db.add_message(sid, sent_at="2026-11-15 17:00")
        self.db.add_attempt(sid, problem_id=pid, attempted_at="2026-11-15 16:30")
        self.db.add_plan_item(sid, pid, "Homework")
        self.db.add_subject("Subject A")
        self.db.set_student_subjects(sid, ["Subject A"])
        self.db.set_student_contacts(sid, [{"relationship": "Mother", "name": "Pat"}])
        self.db.delete_student(sid)
        for table in ("meetings", "messages", "attempts", "plan_items", "student_subjects",
                      "contacts"):
            with self.subTest(table=table):
                count = self.db.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(count, 0)


class MeetingsAndMessages(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Ana", active=1)

    def test_newest_first(self):
        """Catches: the meetings and messages lists losing their newest-first order."""
        self.db.add_meeting(self.sid, meeting_at="2026-01-05 10:00", title="older")
        self.db.add_meeting(self.sid, meeting_at="2026-11-15 16:30", title="newer")
        self.db.add_message(self.sid, sent_at="2026-01-05 10:00", subject="older")
        self.db.add_message(self.sid, sent_at="2026-11-15 16:30", subject="newer")
        self.assertEqual([m["title"] for m in self.db.list_meetings(self.sid)],
                         ["newer", "older"])
        self.assertEqual([m["subject"] for m in self.db.list_messages(self.sid)],
                         ["newer", "older"])

    def test_overview_numbers(self):
        """Catches: wrong meeting count, total minutes, or last-contact dates on the
        Overview tab."""
        self.db.add_meeting(self.sid, meeting_at="2026-01-05 10:00", duration_min=60)
        self.db.add_meeting(self.sid, meeting_at="2026-11-15 16:30", duration_min=45)
        self.db.add_meeting(self.sid, meeting_at="2026-03-01 09:00", duration_min=None)
        self.db.add_message(self.sid, sent_at="2026-02-02 08:00")
        stats = self.db.student_stats(self.sid)
        self.assertEqual(stats["meeting_count"], 3)
        self.assertEqual(stats["total_minutes"], 105)
        self.assertEqual(stats["last_meeting"], "2026-11-15 16:30")
        self.assertEqual(stats["message_count"], 1)
        self.assertEqual(stats["last_message"], "2026-02-02 08:00")

    def test_new_student_has_no_accuracy(self):
        """Catches: dividing by zero for a student with nothing logged."""
        stats = self.db.student_stats(self.sid)
        self.assertEqual(stats["attempt_count"], 0)
        self.assertIsNone(stats["accuracy"])


class ProblemFiles(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.upload = self.tmp / "sheet.csv"
        self.upload.write_text("first", encoding="utf-8")

    def test_upload_is_copied_into_the_data_folder(self):
        """Catches: the library pointing at the original file instead of a copy, or
        storing a path that only works on one operating system."""
        rel = self.db.copy_problem_file(self.upload)
        self.assertEqual(rel, "problem_files/sheet.csv")   # relative, forward slashes
        self.assertEqual(self.db.problem_file_path(rel).read_text(encoding="utf-8"), "first")

    def test_same_file_name_never_overwrites(self):
        """Catches: a second upload with the same name replacing the first one."""
        self.db.copy_problem_file(self.upload)
        self.upload.write_text("second", encoding="utf-8")
        rel = self.db.copy_problem_file(self.upload)
        self.assertEqual(rel, "problem_files/sheet (1).csv")
        kept = self.db.problem_file_path("problem_files/sheet.csv")
        self.assertEqual(kept.read_text(encoding="utf-8"), "first")

    def test_old_windows_paths_still_open(self):
        """Catches: data folders made on Windows (backslash paths) breaking on a Mac."""
        self.db.copy_problem_file(self.upload)
        self.assertEqual(self.db.problem_file_path("problem_files\\sheet.csv"),
                         Path(self.db.data_dir) / "problem_files" / "sheet.csv")


class Practice(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Ana", active=1)
        self.set_id = self.db.add_problem_set("Made-up Set")
        self.db.add_problems_bulk(self.set_id, [
            {"section": "Math", "topic": "Algebra", "number": "Easy 1", "difficulty": "Easy"},
            {"section": "Math", "topic": "Algebra", "number": "Hard 1", "difficulty": None},
        ])
        self.p1, self.p2 = [p["id"] for p in self.db.list_problems(self.set_id)]

    def test_bulk_import_keeps_order_and_fills_blanks(self):
        """Catches: imported assignments shuffled, or missing values stored as 'None'."""
        rows = self.db.list_problems(self.set_id)
        self.assertEqual([r["number"] for r in rows], ["Easy 1", "Hard 1"])
        self.assertEqual(rows[1]["difficulty"], "")
        self.assertEqual(rows[0]["prompt"], "")

    def test_problem_count_per_set(self):
        """Catches: the library's 'Problems' column showing the wrong count."""
        self.db.add_problem_set("Empty set")
        counts = {s["name"]: s["problem_count"] for s in self.db.list_problem_sets()}
        self.assertEqual(counts, {"Made-up Set": 2, "Empty set": 0})

    def test_latest_attempt_is_by_date_not_by_entry_order(self):
        """Catches: the checklist showing an older result because it was typed in last."""
        self.db.add_attempt(self.sid, problem_id=self.p1, attempted_at="2026-11-15 16:30",
                            num_questions=10, num_missed=1)
        self.db.add_attempt(self.sid, problem_id=self.p1, attempted_at="2026-10-01 16:30",
                            num_questions=10, num_missed=9)   # back-dated, entered later
        latest = self.db.latest_attempts_in_set(self.sid, self.set_id)
        self.assertEqual(latest[self.p1]["num_missed"], 1)
        self.assertEqual(self.db.attempt_counts_in_set(self.sid, self.set_id), {self.p1: 2})
        self.assertNotIn(self.p2, latest)

    def test_accuracy_counts_questions_not_assignments(self):
        """Catches: accuracy averaged per assignment (10/10 and 0/2 is 83%, not 50%),
        or old right/wrong entries being left out."""
        self.db.add_attempt(self.sid, problem_id=self.p1, attempted_at="2026-11-01 10:00",
                            num_questions=10, num_missed=0)
        self.db.add_attempt(self.sid, problem_id=self.p2, attempted_at="2026-11-02 10:00",
                            num_questions=2, num_missed=2)
        self.assertAlmostEqual(self.db.student_stats(self.sid)["accuracy"], 10 / 12)
        # An old-style entry (just right/wrong) counts as one question.
        self.db.add_attempt(self.sid, problem_id=self.p2, attempted_at="2026-11-03 10:00",
                            correct=1)
        stats = self.db.student_stats(self.sid)
        self.assertAlmostEqual(stats["accuracy"], 11 / 13)
        self.assertEqual(stats["attempt_count"], 3)

    def test_question_count_default_comes_from_the_last_log(self):
        """Catches: the Log completion form pre-filling a stale question count."""
        self.assertIsNone(self.db.usual_question_count(self.p1))
        self.db.add_attempt(self.sid, problem_id=self.p1, attempted_at="2026-10-01 10:00",
                            num_questions=8, num_missed=0)
        self.db.add_attempt(self.sid, problem_id=self.p1, attempted_at="2026-11-01 10:00",
                            num_questions=6, num_missed=0)
        self.assertEqual(self.db.usual_question_count(self.p1), 6)

    def test_deleting_a_set_removes_its_problems_and_attempts(self):
        """Catches: attempts on deleted assignments lingering and skewing accuracy."""
        self.db.add_attempt(self.sid, problem_id=self.p1, attempted_at="2026-11-01 10:00",
                            num_questions=5, num_missed=5)
        self.db.add_plan_item(self.sid, self.p2, "Session")
        self.db.delete_problem_set(self.set_id)
        self.assertEqual(self.db.list_attempts(self.sid), [])
        self.assertEqual(self.db.list_plan(self.sid), [])
        self.assertIsNone(self.db.student_stats(self.sid)["accuracy"])


class Planning(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Ana", active=1)
        set_id = self.db.add_problem_set("Made-up Set")
        self.pids = [self.db.add_problem(set_id, topic="Algebra", number=f"Easy {n}")
                     for n in (1, 2, 3)]

    def numbers(self, kind):
        return [i["number"] for i in self.db.list_plan(self.sid) if i["kind"] == kind]

    def test_session_items_come_before_homework_in_planned_order(self):
        """Catches: Up next losing its order, or mixing session and homework items."""
        p1, p2, p3 = self.pids
        self.db.add_plan_item(self.sid, p3, "Homework")
        self.db.add_plan_item(self.sid, p2, "Session")
        self.db.add_plan_item(self.sid, p1, "Session")
        self.assertEqual([(i["kind"], i["number"]) for i in self.db.list_plan(self.sid)],
                         [("Session", "Easy 2"), ("Session", "Easy 1"), ("Homework", "Easy 3")])

    def test_planning_the_same_thing_twice_adds_nothing(self):
        """Catches: clicking '+ Homework' twice creating a duplicate Up next row."""
        first = self.db.add_plan_item(self.sid, self.pids[0], "Homework")
        second = self.db.add_plan_item(self.sid, self.pids[0], "Homework")
        self.assertEqual(first, second)
        self.assertEqual(self.numbers("Homework"), ["Easy 1"])

    def test_planned_column_labels(self):
        """Catches: the checklist's Planned column showing the wrong number or kind
        ('Session #2', 'HW #1')."""
        p1, p2, _ = self.pids
        self.db.add_plan_item(self.sid, p1, "Session")
        self.db.add_plan_item(self.sid, p2, "Session")
        self.db.add_plan_item(self.sid, p2, "Homework")
        self.assertEqual(self.db.open_plan_by_problem(self.sid),
                         {p1: "Session #1", p2: "Session #2, HW #1"})

    def test_move_up_and_down(self):
        """Catches: the ↑/↓ buttons moving the wrong item, or moving across lists."""
        for pid in self.pids:
            self.db.add_plan_item(self.sid, pid, "Session")
        hw = self.db.add_plan_item(self.sid, self.pids[0], "Homework")
        last = [i["id"] for i in self.db.list_plan(self.sid) if i["kind"] == "Session"][-1]
        self.db.move_plan_item(last, -1)
        self.assertEqual(self.numbers("Session"), ["Easy 1", "Easy 3", "Easy 2"])
        self.db.move_plan_item(last, -1)
        self.assertEqual(self.numbers("Session"), ["Easy 3", "Easy 1", "Easy 2"])
        self.db.move_plan_item(last, -1)   # already first: nothing happens
        self.assertEqual(self.numbers("Session"), ["Easy 3", "Easy 1", "Easy 2"])
        self.db.move_plan_item(hw, 1)      # only homework item: stays put
        self.assertEqual(self.numbers("Homework"), ["Easy 1"])

    def test_logging_a_completion_clears_it_from_up_next(self):
        """Catches: finished assignments staying in Up next after they are logged."""
        p1, p2, _ = self.pids
        self.db.add_plan_item(self.sid, p1, "Session")
        self.db.add_plan_item(self.sid, p1, "Homework")
        self.db.add_plan_item(self.sid, p2, "Session")
        attempt = self.db.add_attempt(self.sid, problem_id=p1, attempted_at="2026-11-15 16:30")
        self.assertEqual(self.db.complete_plan_items(self.sid, p1, attempt), 2)
        self.assertEqual(self.db.open_plan_by_problem(self.sid), {p2: "Session #1"})

    def test_remove_from_plan(self):
        """Catches: 'Remove from plan' removing another student's or assignment's item."""
        other = self.db.add_student(name="Ben", active=1)
        p1, p2, _ = self.pids
        self.db.add_plan_item(self.sid, p1, "Session")
        self.db.add_plan_item(self.sid, p2, "Session")
        self.db.add_plan_item(other, p1, "Session")
        self.db.remove_plan_for_problem(self.sid, p1)
        self.assertEqual(self.numbers("Session"), ["Easy 2"])
        self.assertEqual(len(self.db.list_plan(other)), 1)


class Subjects(TempFolderCase):
    def setUp(self):
        super().setUp()
        self.db = self.open_db()
        self.sid = self.db.add_student(name="Ana", active=1)
        for name in ("Subject A", "Subject B", "Subject C"):
            self.db.add_subject(name)

    def test_duplicate_names_are_refused_whatever_the_capitals(self):
        """Catches: 'subject a' being added next to 'Subject A'."""
        with self.assertRaises(ValueError):
            self.db.add_subject("subject a")
        with self.assertRaises(ValueError):
            self.db.add_subject("   ")

    def test_renaming_updates_every_student(self):
        """Catches: a rename leaving students attached to the old name."""
        self.db.set_student_subjects(self.sid, ["Subject B", "Subject A"])
        skills = next(r["id"] for r in self.db.list_subjects() if r["name"] == "Subject B")
        self.db.rename_subject(skills, "Study Skills")
        self.assertEqual(self.db.get_student_subjects(self.sid), ["Subject A", "Study Skills"])
        self.assertEqual([r["name"] for r in self.db.list_students(subject="Study Skills")],
                         ["Ana"])
        with self.assertRaises(ValueError):
            self.db.rename_subject(skills, "Subject A")

    def test_subject_filter(self):
        """Catches: the subject box under the search bar showing the wrong students."""
        ben = self.db.add_student(name="Ben", active=1)
        self.db.set_student_subjects(self.sid, ["Subject A"])
        self.db.set_student_subjects(ben, ["Subject B"])
        self.assertEqual([r["name"] for r in self.db.list_students(subject="Subject A")],
                         ["Ana"])

    def test_tags_are_kept_apart_from_subjects(self):
        """Catches: saving tags wiping a student's subjects (or the other way round), the
        tag filter showing the wrong students, or a deleted tag staying on a student."""
        ben = self.db.add_student(name="Ben", active=1)
        self.db.set_student_subjects(self.sid, ["Subject A"])
        self.db.set_student_tags(self.sid, ["Before Software"])
        self.assertEqual(self.db.get_student_subjects(self.sid), ["Subject A"])
        self.db.set_student_subjects(self.sid, [])
        self.assertEqual(self.db.get_student_tags(self.sid), ["Before Software"])
        self.assertEqual([r["name"] for r in self.db.list_students(tag="Before Software")],
                         ["Ana"])
        self.db.set_student_subjects(ben, ["Subject A"])
        self.assertEqual(self.db.list_students(subject="Subject A", tag="Before Software"), [])
        new = self.db.add_name("tag", "Made-up Tag")
        self.db.set_student_tags(ben, ["Made-up Tag", "Before Software"])
        self.assertEqual(self.db.get_student_tags(ben), ["Before Software", "Made-up Tag"])
        self.assertEqual({r["name"]: r["student_count"] for r in self.db.list_names("tag")},
                         {"Before Software": 2, "Made-up Tag": 1})
        with self.assertRaises(ValueError):
            self.db.add_name("tag", "before software")
        self.db.move_name("tag", new, -1)
        self.assertEqual(self.db.names("tag"), ["Made-up Tag", "Before Software"])
        self.db.rename_name("tag", new, "Renamed Tag")
        self.assertEqual(self.db.get_student_tags(ben), ["Renamed Tag", "Before Software"])
        self.db.delete_name("tag", new)
        self.assertEqual(self.db.get_student_tags(ben), ["Before Software"])
        self.assertEqual(self.db.subject_names(), ["Subject A", "Subject B", "Subject C"])

    def test_replacing_a_students_subjects(self):
        """Catches: unticked subjects staying on the student."""
        self.db.set_student_subjects(self.sid, ["Subject A", "Subject B"])
        self.db.set_student_subjects(self.sid, ["Subject B"])
        self.assertEqual(self.db.get_student_subjects(self.sid), ["Subject B"])
        self.db.set_student_subjects(self.sid, [])
        self.assertEqual(self.db.get_student_subjects(self.sid), [])

    def test_deleting_a_subject_takes_it_off_students(self):
        """Catches: a deleted subject still listed on student profiles."""
        self.db.set_student_subjects(self.sid, ["Subject A", "Subject B"])
        skills = next(r for r in self.db.list_subjects() if r["name"] == "Subject B")
        self.assertEqual(skills["student_count"], 1)
        self.db.delete_subject(skills["id"])
        self.assertEqual(self.db.get_student_subjects(self.sid), ["Subject A"])

    def test_reordering(self):
        """Catches: Move up / Move down changing the wrong subject's place."""
        names = self.db.subject_names()
        second = self.db.list_subjects()[1]["id"]
        self.db.move_subject(second, -1)
        self.assertEqual(self.db.subject_names()[:2], [names[1], names[0]])
        self.db.move_subject(second, -1)   # already first: nothing happens
        self.assertEqual(self.db.subject_names()[:2], [names[1], names[0]])


class StudentNames(TempFolderCase):
    def test_the_whole_name_is_always_first_plus_last(self):
        """Catches: `name` (used by sorting, search, update folders) drifting from the first
        and last names, on add or on update, or a one-word name getting a trailing space."""
        db = self.open_db()
        a = db.add_student(first_name=" Ana ", last_name="Van   Dyke")
        b = db.add_student(first_name="Madonna", last_name="")
        c = db.add_student(name="Old Style Name")        # callers that only know the whole name
        db.update_student(b, first_name="Mado", last_name="Nna")
        got = [tuple(db.get_student(i)[k] for k in ("name", "first_name", "last_name"))
               for i in (a, b, c)]
        self.assertEqual(got, [("Ana Van Dyke", "Ana", "Van Dyke"), ("Mado Nna", "Mado", "Nna"),
                               ("Old Style Name", "Old", "Style Name")])
        for name, first, last in got:
            self.assertEqual(name, f"{first} {last}".strip())
