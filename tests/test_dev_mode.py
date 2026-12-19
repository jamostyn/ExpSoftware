"""Dev mode (``--dev``) and released mode: the app starts either way, released never needs a dev file,
and the dev part's own logic (no window). Made-up settings only (tests/__init__.py points the settings
folder at a throwaway one)."""

import importlib.util
import unittest
from unittest import mock

from student_organizer import app, config, table_copy
from student_organizer.settings_dialog import SettingsDialog
from student_organizer.shared_parts import tables

HAS_DEV = importlib.util.find_spec(app.DEV_PART) is not None


class DevMode(unittest.TestCase):
    def setUp(self):
        path = config._settings_path()
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        path.unlink(missing_ok=True)
        sections = list(SettingsDialog.extra_sections)
        self.addCleanup(setattr, SettingsDialog, "extra_sections", sections)
        self.addCleanup(table_copy.use_table_format, None)

    def test_released_copies_copy_tables_for_a_document_whatever_was_saved(self):
        """Catches: a released copy following a choice made in dev mode (the settings file is shared),
        or no default at all."""
        config.set_table_copy_format("email")
        self.assertEqual(table_copy.table_copy_format(), "document")

    def test_dev_starts_with_dev_features_and_a_released_copy_runs_as_released(self):
        """Catches: --dev ignored, or --dev on a released copy (no dev_only folder) crashing at start."""
        made = mock.MagicMock()
        with mock.patch.object(app, "App", return_value=made), \
                mock.patch.object(app, "enable_dpi_awareness"), \
                mock.patch.object(app, "add_dev_features") as add:
            app.main(["--dev"])
            app.main([])
        add.assert_called_once_with(made)
        with mock.patch.object(app, "DEV_PART", "student_organizer.no_dev_part_here"), \
                mock.patch("sys.stderr"):
            self.assertFalse(app.add_dev_features(None))

    @unittest.skipUnless(HAS_DEV, "a released copy has no dev features")
    def test_dev_mode_copies_tables_in_the_saved_format_read_at_each_copy(self):
        """Catches: the choice read once at start (a change in Settings would count only after a
        restart), Settings not offering it, or it added twice."""
        self.assertTrue(app.add_dev_features(None))
        self.assertTrue(app.add_dev_features(None))
        from student_organizer.dev_only import table_format
        self.assertEqual(SettingsDialog.extra_sections.count(table_format.add_section), 1)
        self.assertEqual(table_copy.table_copy_format(), "document")
        config.set_table_copy_format("spreadsheet")
        self.assertEqual(table_copy.table_copy_format(), "spreadsheet")
        config.set_table_copy_format("nonsense")
        self.assertEqual(table_copy.table_copy_format(), "document")

    @unittest.skipUnless(HAS_DEV, "a released copy has no dev features")
    def test_every_format_has_a_label_that_fits_and_reads_back(self):
        """Catches: a format of the shared list missing from the choice, a label cut off in its box,
        or an unknown saved value showing an empty choice."""
        from student_organizer.dev_only import table_format
        for key, label in tables.FORMATS:
            with self.subTest(key=key):
                self.assertEqual(table_format.key_of(table_format.label_of(key)), key)
                self.assertLess(len(label), table_format.choice_width())
        self.assertEqual(table_format.label_of(""), dict(tables.FORMATS)["document"])


if __name__ == "__main__":
    unittest.main()
