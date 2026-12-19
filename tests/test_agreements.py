"""Places where two files must say the same thing.

Each test here fails when one copy of a shared fact is changed and the other
is not. See docs/CHANGE_PROTOCOL.md for the list of what must change together.
"""

import ast
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from student_organizer import (__version__, app, compat, config, contact_form, contact_roles,
                               contacts, exchange, importers, practice, session_form, student_form,
                               times)
from student_organizer import db as dbm
from tests.helpers import PROJECT_ROOT, TempFolderCase, table_columns

PACKAGE = PROJECT_ROOT / "student_organizer"


from student_organizer.widgets import form_keys  # noqa: E402  (what a form gives back)


class FieldLists(TempFolderCase):
    def test_every_saved_field_is_a_real_column(self):
        """Catches: a field added to a *_FIELDS list in db.py without the matching
        column in SCHEMA (every save of that record would crash)."""
        db = self.open_db()
        pairs = {
            "students": dbm.Database.STUDENT_FIELDS,
            "contacts": dbm.Database.CONTACT_FIELDS,
            "meetings": dbm.Database.MEETING_FIELDS,
            "messages": dbm.Database.MESSAGE_FIELDS,
            "problems": dbm.Database.PROBLEM_FIELDS,
            "attempts": dbm.Database.ATTEMPT_FIELDS,
        }
        for table, fields in pairs.items():
            with self.subTest(table=table):
                self.assertLessEqual(set(fields), table_columns(db.conn, table))

    def test_student_form_matches_what_the_database_saves(self):
        """Catches: a box added to the student form that db.py silently never saves
        (db.py ignores keys that are not in STUDENT_FIELDS)."""
        # `name` is rebuilt from the two name boxes; `email` goes to the contacts;
        # `no_counselor` and `no_parent` are the tick boxes inside the Counselor and Primary
        # parent sections (student_form).
        self.assertEqual(form_keys(student_form.STUDENT_FIELDS) - {"email"},
                         set(dbm.Database.STUDENT_FIELDS) - {"name", "no_counselor", "no_parent"})
        self.assertEqual({f["key"] for f in student_form.contact_fields()},
                         {"primary_parent", "counselor", "contacts"})

    def test_contact_form_matches_what_the_database_saves(self):
        """Catches: a box added to the contact form that is silently never saved."""
        self.assertEqual(form_keys(contact_form.CONTACT_FIELDS), set(dbm.Database.CONTACT_FIELDS))
        # What is stored is what is typed, plus the role (set by which box it was typed in).
        self.assertEqual(set(dbm.Database.CONTACT_COLUMNS),
                         set(dbm.Database.CONTACT_FIELDS) | {"role"})

    def test_converted_parents_get_a_relationship_the_form_offers(self):
        """Catches: the upgrade labelling old parents with a word missing from the list."""
        self.assertIn(dbm.PARENT, contacts.RELATIONSHIPS)
        self.assertIn(dbm.PARENT, contacts.PARENT_RELATIONSHIPS)
        self.assertIn(contact_roles.COUNSELOR_RELATIONSHIP, contacts.RELATIONSHIPS)

    def test_meeting_form_matches_what_the_database_saves(self):
        """Catches: a box added to the meeting form that is silently never saved."""
        self.assertEqual(form_keys(session_form.MEETING_FIELDS), set(dbm.Database.MEETING_FIELDS))

    def test_problem_form_matches_what_the_database_saves(self):
        """Catches: a box added to the problem form that is silently never saved."""
        self.assertEqual(form_keys(practice.PROBLEM_FIELDS), set(dbm.Database.PROBLEM_FIELDS))

    def test_problem_set_form_matches_what_the_database_accepts(self):
        """Catches: a box added to the problem-set form that add_problem_set() rejects."""
        db = self.open_db()
        keys = form_keys(practice.set_fields(db))
        self.assertEqual(keys, {"name", "subject", "notes", "notes_rich"})
        self.assertLessEqual(keys, table_columns(db.conn, "problem_sets"))

    def test_problem_sets_offer_the_tutors_own_subjects(self):
        """Catches: the problem library going back to its own separate subject list."""
        db = self.open_db()
        db.add_subject("Made-up Subject")
        field = next(f for f in practice.set_fields(db) if f["key"] == "subject")
        self.assertEqual(field["options"], db.subject_names())

    def test_importers_and_database_use_the_same_problem_fields(self):
        """Catches: a parser returning a field the bulk import does not store."""
        # Files hold plain text only: a problem's formatting starts empty.
        self.assertEqual(set(importers.FIELDS) | {"prompt_rich"}, set(dbm.Database.PROBLEM_FIELDS))


class HomeworkAndSession(unittest.TestCase):
    def test_one_spelling_everywhere(self):
        """Catches: 'Session'/'Homework' being respelled in one file only, so plans
        stop matching completions."""
        self.assertEqual(set(practice.CONTEXTS), set(dbm.Database.PLAN_KINDS))
        self.assertEqual(set(practice.MISSED_LABEL), set(practice.CONTEXTS))
        self.assertEqual(set(practice.CONTEXTS), {"Homework", "Session"})

    def test_table_defaults_use_those_spellings(self):
        """Catches: the tables' default values drifting from the words the code uses."""
        self.assertIn("context       TEXT DEFAULT 'Homework'", dbm.SCHEMA)
        self.assertIn("kind            TEXT NOT NULL DEFAULT 'Session'", dbm.SCHEMA)

    def test_default_channel_is_one_the_form_offers(self):
        """Catches: the message table defaulting to a channel missing from the list."""
        self.assertIn("channel       TEXT DEFAULT 'Email'", dbm.SCHEMA)
        self.assertIn("Email", app.CHANNELS)


class StoredDateFormat(unittest.TestCase):
    def test_stored_dates_sort_as_text(self):
        """Catches: changing DATETIME_FMT to a shape that no longer sorts by time
        (every 'newest first' list and 'last meeting' relies on text order)."""
        self.assertEqual(times.DATETIME_FMT, "%Y-%m-%d %H:%M")
        self.assertRegex(times.now_str(), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}$")
        self.assertEqual(times.normalize_datetime("2026-01-02 PM 3:04"), "2026-01-02 15:04")


class TimeZones(TempFolderCase):
    def test_every_time_column_has_an_offset(self):
        """Catches: a time column listed in db.TIMES without its utc_offset column."""
        db = self.open_db()
        for table, column in dbm.TIMES.items():
            with self.subTest(table=table):
                self.assertLessEqual({column, "utc_offset"}, table_columns(db.conn, table))

    def test_every_zone_offered_is_bundled_and_correct(self):
        """Catches: a zone added to the list without its rules (it would not work on
        Windows), or rules damaged on the way (checked against known summer offsets)."""
        from datetime import datetime
        bundled = {p.relative_to(PROJECT_ROOT / "assets" / "timezones").as_posix()
                   for p in (PROJECT_ROOT / "assets" / "timezones").rglob("*") if p.is_file()}
        self.assertEqual(bundled, set(times.ZONES.values()))
        july = datetime(2026, 7, 1)
        for key in times.ZONES.values():
            with self.subTest(zone=key):
                self.assertIsNotNone(times.bundled_zone(key))
        for key, hours in (("America/New_York", -4), ("America/Phoenix", -7),
                           ("Asia/Kolkata", 5.5), ("Asia/Tokyo", 9)):
            offset = times.bundled_zone(key).utcoffset(july).total_seconds() / 3600
            self.assertEqual(offset, hours, key)


class ProjectRules(unittest.TestCase):
    def source_files(self):
        return sorted(PACKAGE.glob("*.py")) + [PROJECT_ROOT / "run.py",
                                               PROJECT_ROOT / "ExpSoftware.pyw"]

    def test_standard_library_only(self):
        """Catches: an import of a package that is not part of Python itself
        (the app must run with nothing extra installed). The copy of the shared parts it
        ships (workspace_shared/) is held to the same rule."""
        allowed = set(sys.stdlib_module_names) | {"student_organizer", "workspace_shared"}
        for path in self.source_files() + sorted((PROJECT_ROOT / "workspace_shared").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module or ""]
                else:
                    continue
                for name in names:
                    with self.subTest(file=path.name, module=name):
                        self.assertIn(name.split(".")[0], allowed)

    def test_files_listed_as_having_no_window_code_load_no_window_toolkit(self):
        """Catches: a file that docs/ARCHITECTURE.md says has no window code importing one that
        does (contacts once imported widgets, so the to-do list and the recipients logic loaded
        Tkinter without anyone noticing)."""
        code = ("import sys\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import student_organizer.contact_roles, student_organizer.contacts, "
                "student_organizer.todos, student_organizer.update_recipients, "
                "student_organizer.history, student_organizer.places, student_organizer.sessions, "
                "student_organizer.notes_pdf, student_organizer.unfinished, student_organizer.note_taking, student_organizer.note_chunks, "
                "student_organizer.recording, student_organizer.exchange, student_organizer.merge, student_organizer.merge_data, "
                "student_organizer.merge_check, student_organizer.importing, student_organizer.db, student_organizer.table_copy\n"
                "sys.exit(1 if 'tkinter' in sys.modules else 0)")
        done = subprocess.run([sys.executable, "-I", "-c", code, str(PROJECT_ROOT)])
        self.assertEqual(done.returncode, 0, "one of them loads tkinter")

    def test_operating_system_checks_live_only_in_compat(self):
        """Catches: a Windows/Mac check written outside compat.py, where the other
        system's version is easily forgotten, or the shared clipboard part (one way per
        system) loaded anywhere else. The copy of the shared parts (workspace_shared/) has its
        own switches; the shared text box calls the clipboard part itself."""
        for path in sorted(PACKAGE.rglob("*.py")):
            if path.name == "compat.py":
                continue
            text = path.read_text(encoding="utf-8")
            for banned in ("sys.platform", "os.startfile", "os.name", 'use_part("clipboard"', ".clipboard."):
                with self.subTest(file=path.name, banned=banned):
                    self.assertNotIn(banned, text)

    def test_student_data_can_never_be_committed(self):
        """Catches: the .gitignore lines that keep student data out of GitHub being
        removed, or a new data-folder file (e.g. the update template, which may name the
        owner's company) added without one."""
        lines = (PROJECT_ROOT / ".gitignore").read_text(encoding="utf-8").split()
        for needed in ("*.db", "problem_files/", "backups/", "in-use.json", "settings.json", f"*{exchange.SUFFIX}",
                       "*.csv", "*.xlsx", "*.pdf", "*.docx", f"{dbm.UPDATES_DIR}/",
                       dbm.TEMPLATES_FILENAME, dbm.UPDATE_WORDS_FILENAME):
            with self.subTest(line=needed):
                self.assertIn(needed, lines)

    def test_only_program_files_are_in_the_repository(self):
        """Catches: a data file, an uploaded sheet or a document being committed anyway
        (for example with 'git add -f'). The repository is public."""
        import subprocess
        try:
            out = subprocess.run(["git", "ls-files"], cwd=PROJECT_ROOT, capture_output=True,
                                 text=True, check=True).stdout.splitlines()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a git checkout")
        allowed = {".py", ".pyw", ".md", ".yml", ".sh", ".command", ".ps1", ".png", ".ico",
                   ".icns", ".gitignore", ".gitattributes", "requirements-build.txt", "build_app.spec"}
        for name in out:
            path = Path(name)
            if path.parts[:2] == ("assets", "timezones"):
                continue  # the bundled zone rules (see test TimeZones)
            if path.parts[0] == "licenses" and path.suffix == ".txt":
                continue  # licence texts of the bundled libraries (tests/test_licence_texts.py)
            if path.name == "LICENSE":
                continue  # the project's own licence, once chosen (one file; the build spec bundles it)
            with self.subTest(file=name):
                self.assertTrue(path.suffix in allowed or path.name in allowed, name)

    def test_temp_files_go_to_the_workspace_scratch_folder(self):
        """Catches: test temp files landing in the system temp folder again (workspace rule,
        2026-12-11). Only checked inside the workspace; GitHub's machines use their own temp."""
        workspace = PROJECT_ROOT.parent.parent
        if not (workspace / "LOCK.md").is_file():
            self.skipTest("not inside the workspace")
        import tempfile
        self.assertEqual(Path(tempfile.gettempdir()).resolve(),
                         (workspace / ".scratch" / "tutoring-tests").resolve())

    def test_settings_file_lives_in_the_app_settings_folder(self):
        """Catches: settings.json moving (the README tells the owner where it is),
        and proves these tests are using a throwaway folder, not the real one."""
        from tests import FAKE_HOME
        path = config._settings_path()
        self.assertEqual(path.name, "settings.json")
        self.assertEqual(path.parent.name, "StudentOrganizer")
        self.assertEqual(config.APP_NAME, "StudentOrganizer")
        self.assertTrue(str(path.resolve()).startswith(str(
            __import__("pathlib").Path(FAKE_HOME).resolve())))


class LaunchersAndBuilds(unittest.TestCase):
    def read(self, name: str) -> str:
        return (PROJECT_ROOT / name).read_text(encoding="utf-8")

    def test_icon_files_exist_under_the_names_the_code_uses(self):
        """Catches: an icon being renamed or deleted while compat.py and the build
        scripts still ask for the old name."""
        for icon in ("app.ico", "app.icns", "app.png"):
            self.assertTrue((PROJECT_ROOT / "assets" / icon).is_file(), icon)
        compat_text = self.read("student_organizer/compat.py")
        self.assertIn('"app.ico"', compat_text)
        self.assertIn('"app.png"', compat_text)
        spec = self.read("build_app.spec")
        self.assertIn("'assets/app.icns'", spec)
        self.assertIn("'assets\\\\app.ico'", spec)

    def test_built_apps_bundle_the_assets_folder_the_app_looks_for(self):
        """Catches: the built app losing its icon because the bundled folder name
        and the name app.py looks up no longer match, or leaving out the shared code."""
        self.assertIn('resource_path("assets")', self.read("student_organizer/app.py"))
        self.assertIn("('assets', 'assets')", self.read("build_app.spec"))
        # the shared parts are loaded by name, which the build can't see by itself
        self.assertIn("hiddenimports=collect_submodules('workspace_shared')", self.read("build_app.spec"))
        for script in ("build_mac.sh", "build_exe.ps1"):
            self.assertIn("build_app.spec", self.read(script))

    def test_windows_shortcut_points_at_the_exe_the_build_makes(self):
        """Catches: renaming the Windows build without updating the shortcut script."""
        self.assertIn("name='ExpSoftware'", self.read("build_app.spec"))
        self.assertIn("dist\\ExpSoftware.exe", self.read("install_shortcuts.ps1"))
        self.assertIn("ExpSoftware.pyw", self.read("install_shortcuts.ps1"))
        self.assertIn("name='ExpSoftware.app'", self.read("build_app.spec"))

    def test_every_launcher_starts_run_py_or_the_same_main(self):
        """Catches: a launcher or build script pointing at a start file that was
        moved or renamed."""
        self.assertTrue((PROJECT_ROOT / "run.py").is_file())
        self.assertIn("['run.py']", self.read("build_app.spec"))
        self.assertIn("run.py", self.read("ExpSoftware.command"))
        for name in ("run.py", "ExpSoftware.pyw", "student_organizer/__main__.py"):
            self.assertIn("from student_organizer.app import main", self.read(name))
        self.assertTrue(callable(app.main))

    def test_mac_scripts_have_unix_line_endings(self):
        """Catches: a shell script saved with Windows line endings (it will not run
        on a Mac)."""
        for name in ("build_mac.sh", "ExpSoftware.command", "Student Organizer.command"):
            self.assertNotIn(b"\r", (PROJECT_ROOT / name).read_bytes(), name)

    def test_old_launcher_names_still_start_the_app(self):
        """Catches: an existing shortcut, alias or Dock stack entry for "Student Organizer.command" /
        ".pyw" going dead after the rename (in a source copy that updates through git)."""
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            for name in ("Student Organizer.pyw", "Student Organizer.command"):
                (tmp / name).write_bytes((PROJECT_ROOT / name).read_bytes())
            (tmp / "ExpSoftware.pyw").write_text(
                "from pathlib import Path\nPath(__file__).with_name('pyw-ran').write_text(__name__)\n")
            subprocess.run([sys.executable, str(tmp / "Student Organizer.pyw")], check=True, timeout=30)
            self.assertEqual((tmp / "pyw-ran").read_text(), "__main__")
            if os.name == "posix":
                (tmp / "ExpSoftware.command").write_text('#!/bin/bash\necho "ran $1" > "$(dirname "$0")/cmd-ran"\n')
                subprocess.run(["/bin/bash", str(tmp / "Student Organizer.command"), "x"], check=True, timeout=30)
                self.assertEqual((tmp / "cmd-ran").read_text().strip(), "ran x")
        self.assertTrue(os.access(PROJECT_ROOT / "Student Organizer.command", os.X_OK) or os.name != "posix")

    def test_nobody_sees_the_old_name(self):
        """Catches: "Student Organizer" left in a title, dialog, launcher or the README after the
        rename to ExpSoftware. Allowed: the forwarding launchers' own file names, and the lines that
        explain the old name in the README."""
        files = [*PACKAGE.glob("*.py"), PROJECT_ROOT / "ExpSoftware.pyw", PROJECT_ROOT / "ExpSoftware.command",
                 PROJECT_ROOT / "build_mac.sh", PROJECT_ROOT / "build_exe.ps1",
                 PROJECT_ROOT / ".github" / "workflows" / "release.yml"]
        for path in files:
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if path.name == "compat.py" and "Student Organizer.app" in line:
                    continue   # explains why the program inside an old install has another name
                self.assertNotIn("Student Organizer", line, f"{path.name}:{number}")
        self.assertEqual(app.APP_TITLE, "ExpSoftware")

    def test_internal_ids_keep_their_old_text(self):
        """Catches: the settings folder, bundle id or taskbar id being "tidied" to the new name, which
        would make every installed copy forget its data folder or lose its permissions and taskbar pin."""
        self.assertEqual(config.APP_NAME, "StudentOrganizer")
        self.assertIn("bundle_identifier='local.studentorganizer.app'", self.read("build_app.spec"))
        self.assertIn('"StudentOrganizer.App"', self.read("student_organizer/compat.py"))
        self.assertIn("Logs/StudentOrganizer", self.read("ExpSoftware.command"))

    def test_version_number_looks_like_a_version(self):
        """Catches: the version shown in Help > About being blanked or mangled."""
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")

    def test_shortcut_keys_follow_the_operating_system(self):
        """Catches: Mac shortcuts wired to Ctrl, or Windows ones to Command."""
        if compat.IS_MAC:
            self.assertEqual((compat.MOD_KEY, compat.MOD_LABEL), ("Command", "Cmd"))
        else:
            self.assertEqual((compat.MOD_KEY, compat.MOD_LABEL), ("Control", "Ctrl"))
        self.assertTrue(all(re.fullmatch(r"<[\w-]+>", e) for e in compat.RIGHT_CLICK_EVENTS))
