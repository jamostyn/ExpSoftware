"""Session flags, the update email, and the session-notes PDF (sessions.py,
email_update.py, contacts.email_line, pdf.py, notes_pdf.py). All data is made up."""

import json
import re
import subprocess
import sys
import tempfile
import unittest
import zlib
from unittest import mock
from datetime import datetime
from pathlib import Path

from student_organizer import email_templates, email_update, notes_pdf, pdf, sessions
from student_organizer.shared_parts import rich_text
from student_organizer import update_recipients as ur
from student_organizer.contact_roles import ROLE_COUNSELOR, ROLE_PRIMARY
from student_organizer.contacts import greeting_name
from tests.helpers import TempFolderCase, needs_real_mac_apps

NOW = datetime(2026, 12, 9, 20, 0)


def session(at, minutes=60, summary="", sid=1, title="Made-up focus", rich="", subject=""):
    return {"id": sid, "meeting_at": at, "duration_min": minutes, "ai_summary": summary,
            "ai_summary_rich": rich, "title": title, "subject": subject}


class Flags(unittest.TestCase):
    def test_future_session_is_upcoming(self):
        """Catches: a session later today or another day not being marked upcoming."""
        self.assertEqual(sessions.status(session("2026-12-09 20:30"), NOW), sessions.UPCOMING)
        self.assertEqual(sessions.status(session("2027-01-02 17:00"), NOW), sessions.UPCOMING)

    def test_summary_is_due_two_hours_after_the_session_ends(self):
        """Catches: the missing-summary flag counting from the start instead of the end,
        appearing before the two hours are up, or ignoring a blank-looking summary."""
        # 5:00 for 60 min ends 6:00; due at 8:00 (= NOW)
        self.assertEqual(sessions.status(session("2026-12-09 17:00"), NOW), sessions.NO_SUMMARY)
        # 5:30 for 60 min ends 6:30: not yet due at 8:00
        self.assertEqual(sessions.status(session("2026-12-09 17:30"), NOW), "")
        # 5:00 for 90 min ends 6:30: not yet due
        self.assertEqual(sessions.status(session("2026-12-09 17:00", 90), NOW), "")
        self.assertEqual(sessions.status(session("2026-12-09 17:00", summary="  \n"), NOW),
                         sessions.NO_SUMMARY)

    def test_a_session_with_its_summary_or_no_length_is_handled(self):
        """Catches: a session with its summary still flagged, a session logged with no
        length crashing, or a bad date crashing the Sessions tab."""
        self.assertEqual(sessions.status(session("2026-12-01 17:00", summary="Done"), NOW), "")
        self.assertEqual(sessions.status(session("2026-12-09 17:00", None), NOW),
                         sessions.NO_SUMMARY)
        self.assertEqual(sessions.status(session("not a date"), NOW), "")

    def test_sessions_since_the_last_update(self):
        """Catches: sessions from before the last update being ticked again, upcoming
        sessions (no notes yet) being ticked, or nothing ticked for a first update."""
        rows = [session("2026-11-20 17:00", sid=1), session("2026-12-02 17:00", sid=2),
                session("2026-12-09 17:00", sid=3), session("2026-12-12 17:00", sid=4)]
        self.assertEqual(sessions.since(rows, "2026-12-01 09:00", NOW), {2, 3})
        self.assertEqual(sessions.since(rows, None, NOW), {1, 2, 3})

    def test_only_upcoming_sessions_are_left_out_of_an_update(self):
        """Catches: an upcoming session offered for an update, or one that is in progress, just
        starting or without a readable date no longer offered."""
        rows = [session("2026-12-01 17:00", sid=1), session("2026-12-09 19:30", sid=2),
                session("2026-12-09 20:00", sid=3), session("2026-12-09 20:01", sid=4),
                session("2027-01-02 17:00", sid=5), session("not a date", sid=6)]
        self.assertEqual([s["id"] for s in sessions.started(rows, NOW)], [1, 2, 3, 6])
        self.assertEqual(sessions.started(rows[3:5], NOW), [])

    def test_a_ticked_session_moved_to_a_later_date_is_not_included(self):
        """Catches: the email, the PDF or the saved update picking up an upcoming session that was
        ticked before its date was changed. (The window itself isn't needed, so it is a stand-in.)"""
        rows = [session("2026-12-01 17:00", sid=1), session("2999-01-02 17:00", sid=2)]
        win = mock.Mock(sid=7, session_vars={n: mock.Mock(get=lambda: True) for n in (1, 2)})
        win.db.list_meetings.return_value = rows
        win.offered_sessions = lambda: email_update.UpdateWindow.offered_sessions(win)
        self.assertEqual([s["id"] for s in email_update.UpdateWindow.chosen_sessions(win)], [1])


STUDENT = {"name": "Ana  Maria Example", "preferred_name": "Annie"}


class EmailText(unittest.TestCase):
    def test_every_slot_is_filled_whatever_its_capitals(self):
        """Catches: a slot left as typed ([first name] vs [First name]), the wrong part
        of the name in a slot, or other text in square brackets being changed."""
        rows = [session("2026-12-08 17:00", subject="Subject B"), session("2026-12-01 17:00")]
        values = email_templates.slot_values(STUDENT, rows, "  My own words.  ", "Pat", NOW)
        text = email_templates.fill(
            "[recipients]/[preferred name]/[First name]/[LAST NAME]/[Full name] ([Sessions])\n\n"
            "[My update]\n\n[see attached]", values)
        self.assertEqual(text, "Pat/Annie/Ana/Maria Example/Ana Maria Example "
                               "(Dec 1 and Dec 8 (Subject B))\n\nMy own words.\n\n[see attached]")

    def test_preferred_name_falls_back_to_the_first_name(self):
        """Catches: an empty slot (\"Hi ,\") for a student with no preferred name."""
        names = email_templates.names({"name": "Ana Example", "preferred_name": " "})
        self.assertEqual((names["Preferred name"], names["Last name"]), ("Ana", "Example"))
        self.assertEqual(email_templates.names({"name": "Ana", "preferred_name": ""})["Last name"], "")

    def test_session_dates_read_naturally(self):
        """Catches: sessions listed newest first, a missing 'and', the year shown for
        this year's dates (or missing for last year's), empty brackets, or the focus
        shown where the owner asked for the session's subject."""
        rows = [session("2026-12-08 17:00", subject="Subject B"),
                session("2025-12-30 17:00", subject=" "),
                session("2026-12-01 17:00", subject="Subject A", title="Not this")]
        self.assertEqual(email_templates.session_dates(rows, NOW),
                         "Dec 30, 2025, Dec 1 (Subject A) and Dec 8 (Subject B)")
        self.assertEqual(email_templates.session_dates(rows[:1], NOW), "Dec 8 (Subject B)")

    def test_without_an_update_slot_the_update_goes_in_the_middle(self):
        """Catches: the update dropped, or added at the very start or end, when a
        template has no [My update] slot."""
        text = email_templates.fill("Hello,\n\nIntro about [First name].\n\nAttached.\n\nBye",
                                    {"First name": "Ana", "My update": "News."})
        self.assertEqual(text, "Hello,\n\nIntro about Ana.\n\nNews.\n\nAttached.\n\nBye\n")

    def test_formatting_of_the_template_and_the_update_reaches_the_email(self):
        """Catches: Write update dropping the template's or the update's bold, sizes or tables, a
        slot losing the formatting it was typed in, the formatted email saying anything else than
        the plain one, or formatted text pasted plain by Copy email."""
        bold, big = ("font:::b",), ("font::14:",)
        template = [("Hi ", ()), ("[First name]", bold), (",\n\n[My update]\n\nBye", ())]
        update = [("  ", ()), ("big", big), (" news \n", ())]
        values = {"First name": "Ana", "My update": "big news"}
        runs = email_templates.fill_runs(template, values, update)
        self.assertEqual(runs, [("Hi ", ()), ("Ana", bold), (",\n\n", ()), ("big", big),
                                (" news\n\nBye", ())])
        plain = email_templates.fill(rich_text.plain(template), values)
        self.assertEqual(rich_text.plain(runs), plain)
        middle = email_templates.fill_runs([("Hello,\n\nAbout [First name].\n\nBye", ())], values, update)
        self.assertEqual(middle, [("Hello,\n\nAbout Ana.\n\n", ()), ("big", big), (" news\n\nBye\n", ())])
        copied = email_update.email_copy(runs)
        self.assertEqual(copied["plain"], plain)
        self.assertIn("Ana", copied["html"])
        self.assertIsNone(email_update.email_copy([(plain, ())])["html"])     # nothing formatted: plain only
        table = [("A\tB\n", ("table:1", "th")), ("1\t2", ("table:1",))]
        self.assertIn("border", email_update.email_copy(table)["html"])        # the email style's lines

    def test_the_starting_template_uses_only_real_slots(self):
        """Catches: a slot renamed in SLOTS but not in the starting template (it would
        show up in an email as typed)."""
        known = {name.lower() for name, _ in email_templates.SLOTS}
        for t in email_templates.DEFAULT_TEMPLATES:
            used = {m.lower() for m in re.findall(r"\[([^\]]+)\]", t["text"])}
            self.assertLessEqual(used, known, t["name"])

    PAT = {"name": "Pat", "email": "pat@example.com", "role": ROLE_PRIMARY}
    SAM = {"name": "Sam", "email": "Sam@Example.com", "role": ROLE_COUNSELOR}
    LEE = {"name": "Lee", "email": " lee@example.com ", "role": ""}
    NONE = {"name": "Kim", "email": "", "role": ""}

    def test_to_and_cc_are_two_lines_for_outlook(self):
        """Catches: To and CC mixed into one line, blank addresses leaving stray separators, a
        contact without an email being listed, or a separator Outlook doesn't split on."""
        got = ur.resolve([self.PAT, self.SAM, self.LEE, self.NONE],
                         [ur.TO, ur.CC, ur.CC, ur.TO])
        self.assertEqual(got.to_line, "pat@example.com")
        self.assertEqual(got.cc_line, "Sam@Example.com; lee@example.com")
        self.assertEqual(got.notes, [])

    def test_an_address_is_listed_once_and_to_wins_over_cc(self):
        """Catches: one address in both To and CC (two contacts sharing an address, in
        different capitals), the same address twice in one line, or CC losing someone silently."""
        twin = dict(self.LEE, name="Lee's work", email="PAT@example.com")
        got = ur.resolve([self.PAT, twin, self.LEE, dict(self.LEE, name="Lee again")],
                         [ur.TO, ur.CC, ur.CC, ur.CC], lambda c: c["name"])
        self.assertEqual((got.to_line, got.cc_line), ("pat@example.com", "lee@example.com"))
        self.assertEqual(got.notes, ["Lee's work is already in To, so is left out of CC."])
        both_to = ur.resolve([self.PAT, twin], [ur.TO, ur.TO])
        self.assertEqual(both_to.to_line, "pat@example.com")

    def test_the_greeting_names_one_person_or_uses_the_word(self):
        """Catches: CC counted, one address under two contacts counted as two people, two people
        greeted by one name, or "Hi ," when nobody is in To or the one contact has no name."""
        twin = dict(self.LEE, name="Pat's work", email="PAT@example.com")
        people = [self.PAT, self.SAM, twin, dict(self.LEE, name=" ")]
        for choices, expected in (
                ([ur.TO, ur.NOT_INCLUDED, ur.NOT_INCLUDED, ur.NOT_INCLUDED], "Pat"),
                ([ur.TO, ur.CC, ur.NOT_INCLUDED, ur.CC], "Pat"),
                ([ur.TO, ur.TO, ur.NOT_INCLUDED, ur.NOT_INCLUDED], "All"),
                ([ur.TO, ur.NOT_INCLUDED, ur.TO, ur.NOT_INCLUDED], "Pat"),
                ([ur.NOT_INCLUDED, ur.CC, ur.NOT_INCLUDED, ur.NOT_INCLUDED], "All"),
                ([ur.NOT_INCLUDED] * 4, "All"),
                ([ur.NOT_INCLUDED] * 3 + [ur.TO], "All")):
            with self.subTest(choices=choices):
                to = ur.resolve(people, choices).to
                self.assertEqual(ur.greeting(to, lambda c: greeting_name(c["name"]), "All"), expected)

    def test_only_the_primary_parent_starts_in_to(self):
        """Catches: the counselor or other contacts being ticked by default, or a primary
        parent with no email being put in To."""
        self.assertEqual(ur.default_choices([self.SAM, self.PAT, self.LEE]),
                         [ur.NOT_INCLUDED, ur.TO, ur.NOT_INCLUDED])
        self.assertEqual(ur.default_choices([dict(self.PAT, email="")]), [ur.NOT_INCLUDED])

    def test_a_student_with_no_parent_starts_with_nobody_in_to(self):
        """Catches: details left in the greyed Primary parent boxes being put in To by default
        ('No parent' ticked), or 'No counselor' changing the default (it must not: the counselor
        never starts in To either way). Choosing them by hand stays possible: resolve() still
        takes a primary parent chosen for To."""
        everyone = [self.SAM, self.PAT, self.LEE]
        self.assertEqual(ur.default_choices(everyone, {ROLE_PRIMARY}), [ur.NOT_INCLUDED] * 3)
        self.assertEqual(ur.default_choices(everyone, {ROLE_COUNSELOR}),
                         [ur.NOT_INCLUDED, ur.TO, ur.NOT_INCLUDED])
        self.assertEqual(ur.resolve(everyone, [ur.NOT_INCLUDED, ur.TO, ur.NOT_INCLUDED]).to_line,
                         "pat@example.com")

    def test_a_second_update_on_the_same_day_gets_its_own_pdf(self):
        """Catches: a later update overwriting the earlier PDF of the same day."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            when = datetime(2026, 12, 9)
            self.assertEqual(email_update.pdf_name(folder, when), "2026-12-09 update.pdf")
            (folder / "2026-12-09 update.pdf").touch()
            self.assertEqual(email_update.pdf_name(folder, when), "2026-12-09 update (2).pdf")


def objects_of(data: bytes) -> dict:
    """{object number: its bytes}, found by the xref table (how a reader finds them)."""
    xref = int(data.rsplit(b"startxref", 1)[1].split()[0])
    rows = data[xref:].split(b"trailer")[0].split(b"\n")[2:]
    found = {}
    for n, row in enumerate(rows):          # row 0 is the always-free object 0
        if row.endswith(b" n "):
            at = int(row[:10])
            found[n] = data[at:data.index(b"endobj", at)]
    return found


def page_text(doc: pdf.Document, index: int) -> str:
    return b"".join(doc.pages[index].ops).decode("cp1252")


class PdfFile(unittest.TestCase):
    def test_widths_match_the_font_metrics(self):
        """Catches: wrong width tables, which make lines run off the page or wrap early."""
        self.assertAlmostEqual(pdf.text_width("Hello", "Helvetica", 10), 22.78)
        self.assertAlmostEqual(pdf.text_width("Hello", "Helvetica-Bold", 10), 24.45)
        self.assertAlmostEqual(pdf.text_width("ab", "Courier", 10), 12.0)

    def test_text_the_fonts_lack_is_swapped_not_lost(self):
        """Catches: symbols common in AI summaries vanishing or breaking the file, or
        brackets and backslashes ending the PDF's text early."""
        self.assertEqual(pdf.plain_text("x ≥ 3 → done ◦ “ok” é"),
                         "x >= 3 -> done – “ok” é".encode("cp1252"))
        doc = pdf.Document("T")
        doc.new_page().text(10, 10, "a (b) \\ c")
        streams = [zlib.decompress(body.split(b"stream\n", 1)[1].rsplit(b"\nendstream", 1)[0])
                   for body in objects_of(doc.to_bytes()).values() if b"FlateDecode" in body]
        self.assertIn(rb"(a \(b\) \\ c) Tj", streams[0])

    def test_every_object_is_where_the_index_says(self):
        """Catches: wrong byte positions in the file's index, which make readers call the
        file damaged."""
        doc = pdf.Document("Made-up")
        doc.new_page().text(10, 10, "one")
        doc.new_page().link((0, 0, 10, 10), 0)
        doc.bookmark("first", 0)
        data = doc.to_bytes()
        found = objects_of(data)
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        for n, body in found.items():
            self.assertTrue(body.startswith(f"{n} 0 obj".encode()), n)
        self.assertIn(b"/Outlines", data)
        self.assertIn(b"/Subtype /Link", data)


class NotesPdf(unittest.TestCase):
    def test_lines_never_run_past_the_margin(self):
        """Catches: long paragraphs running off the right edge, or a word too long for a
        line (a web address) not being broken."""
        runs = [("word " * 200 + "x" * 300, ("font::14:b",))]
        lines = notes_pdf.lines_of(runs)
        self.assertGreater(len(lines), 10)
        for line in lines:
            self.assertLessEqual(line.indent + line.width, notes_pdf.WIDTH + 0.01)

    def test_lists_keep_their_indent_and_paragraphs_their_space(self):
        """Catches: a bullet list losing its indent, or space between paragraphs lost."""
        runs = rich_text.from_html("<p>Intro</p><ul><li>Point</li></ul>")
        lines = notes_pdf.lines_of(runs)
        intro, point = lines[0], lines[1]
        self.assertGreater(intro.space_after, 0)
        self.assertEqual(point.indent, notes_pdf.INDENT_PT)
        self.assertEqual("".join(p.text for p in point.pieces), "• Point")

    def test_contents_lines_point_at_each_sessions_first_page(self):
        """Catches: the contents page listing wrong page numbers or links (e.g. off by
        one after a session that takes several pages), sessions out of date order, or
        two sessions sharing a page."""
        long = "\n".join(f"Line {i}" for i in range(150))
        rows = [session("2026-12-08 17:00", summary="Short", sid=2, title="Second",
                        subject="Subject B"),
                session("2026-12-01 17:00", summary=long, sid=1, title="First"),
                session("2026-12-09 17:00", summary="", sid=3, title="Third")]
        doc = notes_pdf.build("Made-up Ana", rows, NOW)
        targets = [target for _, target in doc.pages[0].links]
        self.assertEqual(targets[0], 1)
        self.assertGreater(targets[1], targets[0] + 1)          # the long one took pages
        self.assertEqual(targets[2], targets[1] + 1)
        self.assertEqual(len(doc.pages), targets[2] + 1)
        contents = page_text(doc, 0)
        for n, target in enumerate(targets, start=1):
            self.assertIn(f"(page {target + 1})", contents)
        self.assertLess(contents.index("First"), contents.index("Second"))
        self.assertIn("Session 1 of 3", page_text(doc, targets[0]))
        self.assertIn("Subject B  —  Second", contents)             # subject in the contents
        self.assertIn("(Subject B · Second · 60 minutes)", page_text(doc, targets[1]))
        self.assertIn("No AI summary saved", page_text(doc, targets[2]))
        self.assertIn("Page 2 of", page_text(doc, 1))

    def test_summary_formatting_reaches_the_pdf(self):
        """Catches: bold, sizes or colours from the formatted summary being dropped."""
        runs = [("Big bold", ("font::16:b",)), (" red", ("color:#c00000",))]
        doc = notes_pdf.build("Made-up Ana", [session("2026-12-01 17:00", summary="Big bold red",
                                                      rich=rich_text.dump(runs))], NOW)
        body = page_text(doc, 1)
        self.assertRegex(body, r"/HelveticaBold 16\.00 Tf [\d. ]+Td \(Big\)")
        self.assertIn("0.753 0.000 0.000 rg", body)

    @needs_real_mac_apps
    @unittest.skipUnless(sys.platform == "darwin", "uses macOS's own PDF reader")
    def test_macos_reads_the_pdf(self):
        """Catches: a PDF that a real reader can't open, or whose links and bookmarks
        don't work. Reads it with macOS's PDFKit (no window)."""
        rows = [session("2026-12-01 17:00", summary="Alpha notes", sid=1),
                session("2026-12-08 17:00", summary="Beta notes", sid=2)]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.pdf"
            notes_pdf.build("Made-up Ana", rows, NOW).save(path)
            script = """ObjC.import('PDFKit');
            function run(a) { var d = $.PDFDocument.alloc.initWithURL($.NSURL.fileURLWithPath(a[0]));
              var l = d.pageAtIndex(0).annotations;
              return [d.pageCount, d.outlineRoot.numberOfChildren, l.count,
                      d.indexForPage(l.objectAtIndex(1).destination.page),
                      d.pageAtIndex(2).string.js.indexOf('Beta notes') >= 0].join(','); }"""
            out = subprocess.run(["osascript", "-l", "JavaScript", "-e", script, str(path)],
                                 capture_output=True, text=True, timeout=30)
        self.assertEqual(out.stdout.strip(), "3,2,2,2,true", out.stderr)


class SessionSubjects(TempFolderCase):
    def test_renaming_a_subject_renames_it_on_sessions_but_removing_keeps_them(self):
        """Catches: a renamed subject leaving sessions under the old name, or unticking
        or deleting a subject wiping it from past sessions."""
        db = self.open_db()
        sid = db.add_student(name="Made-up Ana")
        a = db.add_subject("Subject A")
        db.add_subject("Subject B")
        db.set_student_subjects(sid, ["Subject A", "Subject B"])
        m1 = db.add_meeting(sid, meeting_at="2026-12-01 17:00", subject="Subject A")
        m2 = db.add_meeting(sid, meeting_at="2026-12-02 17:00", subject="Subject B")
        db.rename_name("subject", a, "Subject A2")
        self.assertEqual(db.get_meeting(m1)["subject"], "Subject A2")
        db.set_student_subjects(sid, ["Subject A2"])
        db.delete_name("subject", next(r["id"] for r in db.list_subjects() if r["name"] == "Subject B"))
        self.assertEqual(db.get_meeting(m2)["subject"], "Subject B")

    def test_a_session_can_keep_a_subject_the_student_no_longer_takes(self):
        """Catches: editing an old session forcing it onto a current subject."""
        from student_organizer.session_form import subject_choices
        self.assertEqual(subject_choices(["Subject A"], "Old subject"), ["Subject A", "Old subject"])
        self.assertEqual(subject_choices(["Subject A"], "Subject A"), ["Subject A"])
        self.assertEqual(subject_choices([], ""), [])


class Stored(TempFolderCase):
    def test_updates_are_remembered_and_the_latest_found(self):
        """Catches: the last update not being found (so old sessions get ticked again)."""
        db = self.open_db()
        sid = db.add_student(name="Made-up Ana")
        self.assertIsNone(db.last_update_at(sid))
        with mock.patch("student_organizer.db.now_str", return_value="2026-12-01 10:00"):
            db.add_update(sid, "body", "a@example.com", [3, 4], "updates/x.pdf")
        with mock.patch("student_organizer.db.now_str", return_value="2026-12-08 10:00"):
            db.add_update(sid, "body2", "", [5], "updates/y.pdf")
        self.assertEqual(db.last_update_at(sid), "2026-12-08 10:00")
        self.assertEqual(db.list_updates(sid)[1]["meeting_ids"], "3,4")

    def test_each_student_gets_a_safe_updates_folder(self):
        """Catches: a name with a slash or colon making a folder in the wrong place (or
        none on Windows)."""
        db = self.open_db()
        folder = db.updates_folder("Ana / O:Neil?")
        self.assertEqual(folder, db.data_dir / "updates" / "Ana _ O_Neil_")
        self.assertTrue(folder.is_dir())

    def test_a_folder_made_for_a_spaced_out_name_is_still_used_after_the_name_is_tidied(self):
        """Catches: saving a student whose stored name had extra spaces (the name is then
        rebuilt with single spaces) starting a second updates folder, leaving the old
        updates behind in a folder nothing uses any more."""
        db = self.open_db()
        old = db.data_dir / "updates" / "Ana  Maria Example"
        old.mkdir(parents=True)
        (old / "2026-12-01 update.pdf").write_bytes(b"x")
        sid = db.add_student(name="Ana  Maria Example")
        db.update_student(sid, first_name="Ana", last_name="Maria Example")   # name now tidied
        self.assertEqual(db.get_student(sid)["name"], "Ana Maria Example")
        self.assertEqual(db.updates_folder(db.get_student(sid)["name"]), old)
        self.assertEqual([p.name for p in (db.data_dir / "updates").iterdir()],
                         ["Ana  Maria Example"])

    def test_renaming_a_student_keeps_old_updates_reachable(self):
        """Catches: a real rename making past updates unreachable: their PDF path is stored
        with the update, so the old folder keeps working; new ones start in the new folder."""
        db = self.open_db()
        sid = db.add_student(first_name="Ana", last_name="Example")
        pdf = db.updates_folder("Ana Example") / "2026-12-01 update.pdf"
        pdf.write_bytes(b"x")
        db.add_update(sid, "body", "a@example.com", [], db.relative(pdf))
        db.update_student(sid, first_name="Anna", last_name="Example")
        stored = db.list_updates(sid)[0]["pdf_file"]
        self.assertTrue((db.data_dir / stored).is_file())

    def test_templates_are_kept_in_the_data_folder_in_order(self):
        """Catches: templates being lost, reordered, or kept on one computer only."""
        db = self.open_db()
        self.assertEqual(db.get_templates(), [])
        saved = [{"name": "Monthly", "text": "Hi [First name] ✓", "text_rich": ""},
                 {"name": "Short", "text": "x", "text_rich": rich_text.dump([("x", ("font:::b",))])}]
        db.set_templates(saved)
        self.assertEqual(self.open_db(db.data_dir).get_templates(), saved)

    def test_template_formatting_is_a_key_older_versions_ignore(self):
        """Catches: formatting stored where an older version reads the template's words (it reads
        name and text of each entry), a file without formatting failing to load, or formatting
        that no longer matches its words (an older version edited them) being used."""
        db = self.open_db()
        db.set_templates([{"name": "N", "text": "x", "text_rich": rich_text.dump([("x", ("font:::b",))])}])
        stored = json.loads((db.data_dir / "update_templates.json").read_text(encoding="utf-8"))
        self.assertEqual([(t["name"], t["text"]) for t in stored], [("N", "x")])
        (db.data_dir / "update_templates.json").write_text(
            json.dumps([{"name": "N", "text": "edited", "text_rich": stored[0]["text_rich"]}]), encoding="utf-8")
        old = db.get_templates()[0]
        self.assertEqual(email_templates.template_runs(old), [("edited", ())])

    def test_a_damaged_template_file_is_reported_not_replaced(self):
        """Catches: a damaged file being read as 'no templates', so the next save would
        wipe the tutor's templates."""
        db = self.open_db()
        path = db.data_dir / "update_templates.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ValueError):
            db.get_templates()
        with mock.patch.object(email_templates.messagebox, "showerror") as shown:
            self.assertEqual(email_templates.load(db), email_templates.DEFAULT_TEMPLATES)
        shown.assert_called_once()
        self.assertEqual(path.read_text(encoding="utf-8"), "{not json")

    def test_the_word_for_several_is_kept_beside_the_templates(self):
        """Catches: the word lost, an empty box giving "Hi ,", an existing data folder without the
        word failing, or the word changing the templates file, which older versions must read."""
        db = self.open_db()
        db.set_templates([{"name": "Old", "text": "Hi,"}])
        before = (db.data_dir / "update_templates.json").read_bytes()
        self.assertEqual(email_templates.load_several_word(db), "Everyone")
        db.set_several_word(" Família ")
        again = self.open_db(db.data_dir)
        self.assertEqual(email_templates.load_several_word(again), "Família")
        again.set_several_word("  ")
        self.assertEqual(email_templates.load_several_word(again), "Everyone")
        self.assertEqual((db.data_dir / "update_templates.json").read_bytes(), before)

    def test_a_damaged_word_file_is_reported(self):
        """Catches: a damaged file stopping Write update, or being passed over without a word."""
        db = self.open_db()
        path = db.data_dir / "update_words.json"
        for damaged in ("{not json", "[]", '{"several_recipients": 3}'):
            path.write_text(damaged, encoding="utf-8")
            with self.subTest(damaged=damaged), \
                    mock.patch.object(email_templates.messagebox, "showerror") as shown:
                self.assertEqual(email_templates.load_several_word(db), "Everyone")
                shown.assert_called_once()
                self.assertEqual(path.read_text(encoding="utf-8"), damaged)

if __name__ == "__main__":
    unittest.main()
