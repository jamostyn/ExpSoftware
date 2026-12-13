"""The export, import, differences and undo windows, hidden and filled in by script. All data is made up."""

import shutil
from pathlib import Path
from unittest import mock

from student_organizer import exchange, exchange_window, importing
from student_organizer import db as dbm
from tests.app_case import AppCase


class ExchangeWindows(AppCase):
    def setUp(self):
        self.home = self.app.db.data_dir
        self.other = self.tmp / f"other {self._testMethodName}"
        self.app._let_go()
        shutil.copytree(self.home, self.other)          # the other computer starts from a copy
        self.before = self.tmp / f"before {self._testMethodName}"
        shutil.copytree(self.home, self.before)
        self.assertTrue(self.app._open_db(self.home))
        self.app._show_student(self.sid)
        self.said = []

        def say(title, text, **_):
            self.said.append(text)
            return True
        for name in ("showinfo", "showwarning", "askyesno"):
            patch = mock.patch.object(exchange_window.messagebox, name, say)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.put_back)

    def put_back(self):
        self.app._let_go()
        shutil.rmtree(self.home)
        shutil.copytree(self.before, self.home)
        self.assertTrue(self.app._open_db(self.home))
        type(self).db = self.app.db
        self.app.student_id = self.sid
        self.app._load_students()

    def drive(self, action, *scripts):
        """Run action(); each window it opens, in order, is handed to the next script."""
        pending = list(scripts)

        def script(win, _window=None):
            self.assertFalse(win.winfo_viewable(), "a window appeared on screen")
            try:
                pending.pop(0)(win)
            finally:
                if win.winfo_exists():
                    win.destroy()
        with mock.patch.object(exchange_window.Ask, "wait_window", script), \
                mock.patch.object(exchange_window.ImportWindow, "wait_window", script), \
                mock.patch.object(exchange_window.DifferencesWindow, "wait_window", script):
            action()
        self.assertEqual(len(pending), 0, "a window never opened")

    def changed_elsewhere(self, work) -> Path:
        db = dbm.Database(self.other)
        work(db)
        file = self.tmp / f"{self._testMethodName}{exchange.SUFFIX}"
        exchange.export(db, file)
        db.close()
        return file

    def menu(self, at: int) -> tuple:
        menu, i = self.app._file_menu, self.app._differences_at + at
        return menu.entrycget(i, "label"), str(menu.entrycget(i, "state"))

    def test_the_file_menu(self):
        """Catches: export or import missing from the File menu, or 'differences' and 'undo' offered when
        there is nothing to look at or undo."""
        menu = self.app._file_menu
        labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) == "command"]
        self.assertEqual(labels[3:], ["Export data…", "Import data…", "Differences to look at…", "Undo last import…", "Exit"])
        self.assertEqual([self.menu(n)[1] for n in (0, 1)], ["disabled"] * 2)

    def test_export_says_what_the_file_is(self):
        """Catches: no word about the missing password, or a file that can't be imported."""
        file = self.tmp / f"out{exchange.SUFFIX}"
        seen = []
        with mock.patch.object(exchange_window.filedialog, "asksaveasfilename", return_value=str(file)), \
                mock.patch.object(exchange_window, "open_path") as show:
            self.drive(lambda: self.app._exchange(exchange_window.export_data, alone=False),
                       lambda w: (seen.append([c.cget("text") for c in w.winfo_children() if c.winfo_class() == "TLabel"][0]),
                                  next(b for n, b in w.buttons.items() if n.startswith("Show")).invoke()))
        show.assert_called_once_with(self.tmp)
        self.assertIn("no password", seen[0])
        self.assertIn(str(file), seen[0])
        importing.prepare(self.home, file).close()

    def test_import_look_at_the_differences_and_undo(self):
        """Catches: the preview or the buttons not doing what they say; the app left with closed data; the
        selected student lost; the menu's counts out of date."""
        mid = self.app.db.list_meetings(self.sid)[0]["id"]
        self.app.db.update_meeting(mid, notes="typed here")

        def there(db):
            db.update_meeting(mid, notes="typed there")
            db.add_todo("from the other", self.sid)
        file = self.changed_elsewhere(there)

        def preview(win):
            text = win.text.get()
            for part in ("Will be added here (1)", "from the other", "Changed on both computers (1)"):
                self.assertIn(part, text)
            win._import()

        def look(win):
            self.assertEqual([win.texts[0].get(), win.texts[1].get()], ["typed there", "typed here"])
            win.second.invoke()
            self.assertEqual((win.items, str(win.first.cget("state"))), ([], "disabled"))
        with mock.patch.object(exchange_window.filedialog, "askopenfilename", return_value=str(file)):
            self.drive(lambda: self.app._exchange(exchange_window.import_data), preview,
                       lambda w: w.buttons["Later"].invoke())
            self.assertEqual(self.menu(0), ("Differences to look at (1)…", "normal"))
            self.assertEqual(self.app.student_id, self.sid)
            self.assertEqual(self.app.db.get_meeting(mid)["notes"], "typed there")
            self.drive(lambda: self.app._exchange(exchange_window.DifferencesWindow), look)
            self.assertEqual(self.app.db.get_meeting(mid)["notes"], "typed here")
            self.assertEqual(self.menu(0), ("Differences to look at…", "disabled"))
            self.app._exchange(exchange_window.import_data)
            self.assertIn("nothing new", self.said[-1])
        self.assertEqual(self.menu(1)[1], "normal")
        self.drive(lambda: self.app._exchange(exchange_window.undo_import), lambda w: w.buttons["Cancel"].invoke())
        self.assertEqual(len(self.app.db.list_todos()), 1)
        self.drive(lambda: self.app._exchange(exchange_window.undo_import),
                   lambda w: w.buttons["Undo import and everything since"].invoke())
        self.assertEqual(len(self.app.db.list_todos()), 0)
        self.assertEqual(self.app.db.get_meeting(mid)["notes"], "typed here")
        self.assertEqual(self.menu(1), ("Undo last import…", "disabled"))

    def test_deletions_can_be_refused_and_students_joined(self):
        """Catches: 'Delete nothing here' not honoured, or 'Same student' leaving two."""
        ben = self.app.db.add_student(name="Made-up Ben")
        self.app.db.add_student(name="Made-up Cy")
        shutil.rmtree(self.other)
        self.app._let_go()
        shutil.copytree(self.home, self.other)
        self.assertTrue(self.app._open_db(self.home))
        self.app.db.add_student(name="Made-up Dee")
        file = self.changed_elsewhere(lambda db: (db.delete_student(ben), db.add_student(name="Made-up Dee")))

        def preview(win):
            self.assertIn("Will be deleted here", win.text.get())
            win.keep_deleted.set(True)
            win._import()

        def look(win):
            self.assertEqual(win.first.cget("text"), "Same student")
            win.first.invoke()
            self.assertEqual(win.items, [])
        with mock.patch.object(exchange_window.filedialog, "askopenfilename", return_value=str(file)):
            self.drive(lambda: self.app._exchange(exchange_window.import_data), preview,
                       lambda w: w.buttons["Look at them now"].invoke(), look)
        names = [s["name"] for s in self.app.db.list_students()]
        self.assertEqual(sorted(names), ["Made-up Ana", "Made-up Ben", "Made-up Cy", "Made-up Dee"])

    def test_trouble_leaves_the_data_open_as_it_was(self):
        """Catches: the app without data, or no word to the person, after a file that can't be used or an
        import that failed."""
        file = self.changed_elsewhere(lambda db: db.add_todo("x"))
        bad = self.tmp / f"bad{exchange.SUFFIX}"
        bad.write_bytes(file.read_bytes()[:500])
        with mock.patch.object(exchange_window.filedialog, "askopenfilename", return_value=str(bad)):
            self.app._exchange(exchange_window.import_data)
        self.assertIn("damaged", self.said[-1])
        with mock.patch.object(exchange_window.filedialog, "askopenfilename", return_value=str(file)), \
                mock.patch.object(importing, "_all_well", side_effect=OSError(28, "x")):
            self.drive(lambda: self.app._exchange(exchange_window.import_data), lambda w: w._import())
        self.assertIn("exactly as it was", self.said[-1])
        self.assertEqual(len(self.app.db.list_todos()), 0)
        self.assertEqual(self.app.student_id, self.sid)
        self.assertEqual([p.name for p in self.home.iterdir() if p.name.startswith(exchange.SCRATCH)], [])
