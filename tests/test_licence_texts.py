"""The built apps carry a licence text for every part they bundle, and the notices match what is built.

The build itself (`build_app.spec`) cannot run here, so these tests check the pieces it uses."""
import importlib.util
import re
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import PROJECT_ROOT

_spec = importlib.util.spec_from_file_location("licence_texts", PROJECT_ROOT / "tools" / "licence_texts.py")
licence_texts = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(licence_texts)

NOTICES = (PROJECT_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")


class LicenceTexts(unittest.TestCase):
    def test_every_native_text_exists_and_says_where_it_came_from(self):
        """Catches: a text file emptied or deleted, which a path check would pass while the app ships nothing."""
        for _, label, relative in licence_texts.NATIVE_TEXTS:
            text = (licence_texts.TEXTS / relative).read_text(encoding="utf-8")
            with self.subTest(label=label):
                self.assertGreater(text.count("\n"), 3)
                self.assertIn("Source of this file", text)

    def test_python_text_is_found(self):
        """Catches: a build machine whose Python has no licence file where the build looks."""
        self.assertIsNotNone(licence_texts.python_text())

    def test_the_bundled_parts_bring_their_texts(self):
        """Catches: a library in the bundle (named as PyInstaller names it) that brings no text."""
        datas, missing = licence_texts.licence_files([
            ("_tkinter.cpython-312-darwin.so", "", "BINARY"), ("_tcl_data/init.tcl", "", "DATA"),
            ("libcrypto.3.dylib", "", "BINARY"), ("_sqlite3.cpython-312-darwin.so", "", "BINARY"),
            ("_decimal.cpython-312-darwin.so", "", "BINARY"), ("_lzma.cpython-312-darwin.so", "", "BINARY"),
            ("libzstd.1.dylib", "", "BINARY"), ("tcl86t.dll", "", "BINARY")])
        folders = {folder for _, folder in datas}
        for expected in ("OpenSSL", "SQLite", "Tcl-Tk", "LibTomMath", "mpdecimal", "xz-liblzma", "zstd", "Python"):
            self.assertIn(f"licenses/{expected}", folders)
        self.assertEqual(missing, [])
        self.assertTrue(all("/" not in folder.split("licenses/")[1] for folder in folders), "one folder level")

    def test_a_bundled_part_without_a_text_stops_the_build(self):
        """Catches: a part bundled with no licence text shipping quietly."""
        with mock.patch.object(licence_texts, "python_text", return_value=None):
            with self.assertRaisesRegex(SystemExit, "Licence texts missing"):
                licence_texts.check([("_ssl.so", "", "BINARY")])
        with mock.patch.object(licence_texts, "TEXTS", PROJECT_ROOT / "nothing-here"):
            with self.assertRaisesRegex(SystemExit, "Licence texts missing"):
                licence_texts.check([("libcrypto.3.dylib", "", "BINARY")])

    def test_the_notices_name_the_python_the_github_builds_use(self):
        """Catches: the notices naming another Python than the release build installs."""
        row = next(line for line in NOTICES.splitlines() if line.startswith("| Python "))
        versions = re.findall(r"python-version: '([\d.]+)'",
                              (PROJECT_ROOT / ".github" / "workflows" / "release.yml").read_text())
        self.assertEqual(versions, ["3.12"])
        self.assertIn("| 3.12 |", row)

    def test_the_notices_list_every_library_and_asset(self):
        """Catches: a library with a text but no notices row, or a new picture or data folder with no origin."""
        for needle in ("Python", "Tcl/Tk", "OpenSSL", "SQLite", "mpdecimal", "xz", "zstd", "libtommath",
                       "PyInstaller", "tools/make_icon.py", "tools/update_timezones.py", "IANA"):
            self.assertIn(needle, NOTICES)
        listed = set(re.findall(r"`(assets/[^`]+)`", NOTICES))
        names = {f"assets/{p.name}" for p in (PROJECT_ROOT / "assets").iterdir() if p.is_file()}
        folders = {f"assets/{p.name}/" for p in (PROJECT_ROOT / "assets").iterdir() if p.is_dir()}
        for name in names | folders:
            self.assertTrue(any(name in row for row in NOTICES.splitlines()), f"{name} has no origin line")
        self.assertTrue(listed)

    def test_both_builds_use_the_spec_that_ships_the_texts(self):
        """Catches: a build script going back to its own PyInstaller options, which would leave the texts out."""
        spec = (PROJECT_ROOT / "build_app.spec").read_text()
        self.assertIn("licence_texts.check(", spec)
        self.assertIn("THIRD_PARTY_NOTICES.md", spec)
        for script in ("build_mac.sh", "build_exe.ps1"):
            text = (PROJECT_ROOT / script).read_text()
            self.assertIn("PyInstaller --noconfirm --clean build_app.spec", text)
            self.assertNotIn("--add-data", text)

    def test_adding_the_project_licence_is_one_file(self):
        """Catches: the spec needing a second edit once a LICENSE file exists (it is bundled when present)."""
        spec = (PROJECT_ROOT / "build_app.spec").read_text()
        self.assertIn("Path('LICENSE').is_file()", spec)
        self.assertIn("('LICENSE', '.')", spec)


if __name__ == "__main__":
    unittest.main()
