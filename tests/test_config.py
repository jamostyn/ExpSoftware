"""Remembering the data folder (student_organizer/config.py).

tests/__init__.py has already pointed the settings folder at a throwaway
location, so nothing here touches the owner's real settings.
"""

import unittest
from pathlib import Path

from student_organizer import config


class Settings(unittest.TestCase):
    def setUp(self):
        self.path = config._settings_path()
        self.addCleanup(lambda: self.path.unlink(missing_ok=True))
        self.path.unlink(missing_ok=True)

    def test_first_run_has_no_data_folder(self):
        """Catches: a missing settings file crashing the app instead of showing the
        welcome prompt."""
        self.assertEqual(config.load(), {})
        self.assertIsNone(config.get_data_dir())

    def test_data_folder_is_remembered(self):
        """Catches: the chosen data folder being forgotten between runs."""
        config.set_data_dir(Path("/made/up/folder"))
        self.assertEqual(config.get_data_dir(), Path("/made/up/folder"))

    def test_meeting_time_starts_at_5_pm_and_is_remembered(self):
        """Catches: new meetings not starting at 5:00 PM out of the box, a changed time
        being forgotten, or a damaged value crashing the meeting form."""
        self.assertEqual(config.get_meeting_time(), "17:00")
        config.set_data_dir(Path("/made/up/first"))
        config.set_meeting_time("18:30")
        self.assertEqual(config.get_data_dir(), Path("/made/up/first"))
        self.assertEqual(config.get_meeting_time(), "18:30")
        config.set_data_dir(Path("/made/up/folder"))
        self.assertEqual(config.get_meeting_time(), "18:30")
        config.save({"meeting_time": 5})
        self.assertEqual(config.get_meeting_time(), "17:00")

    def test_saving_the_folder_keeps_other_settings(self):
        """Catches: changing the data folder wiping the remembered curriculum
        (app.py stores 'practice_set' in the same file)."""
        config.save({"practice_set": "Made-up Set"})
        config.set_data_dir(Path("/made/up/folder"))
        self.assertEqual(config.load()["practice_set"], "Made-up Set")

    def test_damaged_settings_file_is_treated_as_first_run(self):
        """Catches: a half-written settings.json stopping the app from opening."""
        self.path.write_text("{ not json", encoding="utf-8")
        self.assertEqual(config.load(), {})
        self.assertIsNone(config.get_data_dir())

    def test_table_copy_format_lives_in_the_dev_section_and_keeps_other_settings(self):
        """Catches: the dev-only table format written among the released settings (a released copy
        would then be steered by a dev choice), it wiping the data folder setting, or a damaged
        value reaching the box as something other than text."""
        config.set_data_dir(Path("/made/up/folder"))
        self.assertEqual(config.get_table_copy_format(), "")
        config.set_table_copy_format("spreadsheet")
        self.assertEqual(config.load()["dev"], {"table_copy_format": "spreadsheet"})
        self.assertNotIn("table_copy_format", config.load())
        self.assertEqual(config.get_table_copy_format(), "spreadsheet")
        self.assertEqual(config.get_data_dir(), Path("/made/up/folder"))
        config.save({"dev": {"table_copy_format": 3}})
        self.assertEqual(config.get_table_copy_format(), "")
        config.save({"dev": "broken"})
        self.assertEqual(config.get_table_copy_format(), "")
