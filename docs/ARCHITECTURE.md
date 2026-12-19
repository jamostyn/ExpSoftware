# Architecture

How the code is split, what each part owns, and what it may depend on.
Kept in step with the code; see `../CHANGELOG.md` for what changed when.
For features and how to run the app, see `README.md`. For file and table
layouts, see `DATA_FORMATS.md`.

## The parts

Everything lives in `student_organizer/`, apart from the copy of code shared with other apps in
`workspace_shared/` (below). Arrows mean "imports".

```
app.py ──► practice.py ──► importers.py, db.py, times.py, datepicker.py, rich_box.py, widgets.py, compat.py
  ├──► name_lists.py ──► db.py, widgets.py, compat.py
  ├──► student_form.py ──► contact_form.py, contacts.py, db.py, school.py, widgets.py
  ├──► contact_form.py ──► contacts.py, phone_box.py, widgets.py
  ├──► contacts.py ──► contact_roles.py, phone_format.py, db.py   (no window code)
  ├──► phone_box.py ──► phone_format.py, window_fit.py, compat.py
  ├──► update_recipients.py ──► contact_roles.py   (no window code)
  ├──► scroll_body.py ──► shared_parts.py, window_fit.py
  ├──► datepicker.py ──► times.py, widgets.py, compat.py
  ├──► widgets.py ──► table_copy.py, compat.py, window_fit.py, scroll_body.py, shared_parts.py
  ├──► table_copy.py ──► shared_parts.py   (no window code)
  ├──► window_fit.py ──► compat.py
  ├──► navigation.py ──► history.py, compat.py        (places.py: what a place is, no window code)
  ├──► notes_tab.py ──► rich_box.py, sessions.py, note_chunks.py, note_taking.py, compat.py, window_fit.py
  ├──► notes_window.py ──► note_taking.py, session_panel.py, rich_box.py, widgets.py, window_fit.py
  ├──► note_taking.py ──► sessions.py   (no window code)
  ├──► session_panel.py ──► rich_box.py, sessions.py, compat.py, window_fit.py
  ├──► session_form.py ──► datepicker.py, times.py
  ├──► school.py
  ├──► config.py ──► compat.py
  ├──► compat.py
  ├──► times.py ──► compat.py
  ├──► update_button.py ──► updates.py ──► compat.py
  ├──► release_update.py ──► web.py, release_install.py ──► compat.py, config.py, updates.py (UpdateError)
  ├──► selftest.py ──► compat.py, db.py (headless check, for --self-test)
  ├──► settings_dialog.py ──► widgets.py, compat.py
  ├──► in_use.py ──► times.py
  └──► db.py ──► times.py, contact_roles.py, school.py   (school only inside the one-time grade upgrade)
```

| File | Owns (one job) | May depend on | Opens windows? |
|---|---|---|---|
| `compat.py` | Every Windows / Mac / Linux difference: fonts, shortcut key, right-click events, settings folder, opening files, colours, icon, noticing a time zone change, the clipboard's formatted versions (`read_clipboard_html`, `write_clipboard`, through the shared clipboard part, loaded only here); also where bundled files are (`resource_path`); and what a packaged app needs to replace itself: where it is (`app_location`), unzipping it, starting it again, waiting for a program to quit | standard library, `workspace_shared` (`clipboard`) | no |
| `config.py` | Reading and writing `settings.json` (dev mode's settings in its `dev` section); `state_path()` for the app's other small files in the per-user settings folder | `compat` | no |
| `school.py` | Graduation date → year in school, and how both are worded | standard library only | no |
| `times.py` | Stored times, typed times, the computer's zone and students' zones | `compat` | no |
| `updates.py` | Updating a development copy (a `git` clone): fetch, apply, start again; and `current()`, which picks the updater that fits this copy (git clone, packaged app, or none). Every updater offers `check()`, `apply()`, `start_again()`, `describe()` | `compat` | no |
| `release_update.py` | The packaged app's updater: asks the public repo's GitHub Releases for the newest version, compares versions, picks this system's file, downloads it and checks size and SHA-256, once-a-day limit for the automatic check, and the four updater functions | `release_install`, `compat`, `config`, `updates` (only `UpdateError`) | no |
| `web.py` | The one place that decides which addresses the updater may contact: GitHub's exact hosts over https (no user name, no other port), every redirect checked; opens the connection | `compat` | no |
| `release_install.py` | Putting a downloaded version in place of the running app: unpack, self-test, swap with a backup, roll back, the `--apply-update` helper, and the note the next start shows | `compat`, `config`, `updates` (only `UpdateError`) | no |
| `selftest.py` | `--self-test`: a headless check that a built app is whole (code imports, database opens, bundled files, secure connections); no window | `compat`, `db` | no |
| `in_use.py` | The note in the data folder saying which computer has it open | `times` | no |
| `settings_dialog.py` | The Settings window (data folder) | `compat`, `widgets` | yes |
| `update_button.py` | The Check for updates button and what it says, including the quiet automatic check at start-up. Gets its updater (`updates.current()`) as an argument | `updates` (only `UpdateError`) | yes |
| `sessions.py` | A session's flag: upcoming, or its AI summary overdue; which sessions an update can include (`started`: all but upcoming) and which are new since the last one; how a session's own texts are worded everywhere (heading line, AI summary and notes with their formatting, the words for a missing one), the Notes tab's list, title and line, and stepping to the next session | `shared_parts`, `times` | no |
| `pdf.py` | Writing a PDF file (built-in fonts, pages, links, bookmarks) | standard library only | no |
| `notes_pdf.py` | Laying out the session-notes PDF: contents page, one section per session | `pdf`, `shared_parts`, `sessions` | no |
| `email_templates.py` | Update email templates: their slots, filling them in (`fill_runs`, formatted; `fill` is its plain text), and the templates window (a formatted box) | `times`, `rich_box`, `shared_parts`, `widgets` | yes |
| `todos.py` | The to-do list's contents: automatic to-dos worked out from the data (update due, missing contacts, overdue summaries) and the hand-added ones; that inactive students' are only on their own tab; deadlines (`parse_due`, `due_state`, `due_label`), the order (`sorted_todos`), counts and tab titles, labels for students who share a name | `contacts`, `sessions`, `times` | no |
| `todo_tab.py` | The to-do list, shown twice by the same class: the All to-dos page (beside Students) and the selected student's To-do tab (`student_id` given: only theirs, no Student column, no About box): the list, opening a to-do, adding/editing/ticking off your own, with a Due date | `todos`, `widgets`, `datepicker` | yes |
| `email_update.py` | The Write update window: choosing sessions, and for each contact To / CC / Not included; writing the email and PDF; the update and the finished email in formatted boxes, *Copy email* putting the email's formatting (email style) beside the plain text on the clipboard (`email_copy`); the To and CC lines with their own Copy buttons; in both steps the session panel sits at the right behind a divider | `compat`, `contacts`, `email_templates`, `notes_pdf`, `rich_box`, `scroll_body`, `session_panel`, `sessions`, `shared_parts`, `update_recipients`, `widgets`, `window_fit` | yes |
| `update_recipients.py` | Who an update goes to: the default (primary parent in To), one address once, To wins over CC, the two address lines, whose name the email greets (`greeting`) | `contact_roles` | no |
| `importers.py` | Turning an uploaded file into a list of problems | standard library only | no |
| `db.py` | All storage: tables, upgrades, backups, every query. Converts times to the computer's current zone as they are read | `convert`, `recording`, `unfinished`, `contact_roles`, `in_use` (the note's name, this computer's name), `times`, `school` (upgrade only) | no |
| `recording.py` | Who is who and what changed: an identity for every row, and the triggers by which the database records every change and deletion itself; identities for older rows. Knows only the tables' names and which columns belong together | standard library only | no |
| `exchange.py` | The export file: writing everything in a data folder into one checked file, and checking and unpacking one | `db`, `convert`, `compat`, `in_use` | no |
| `merge_data.py` | A database in memory with its identities and changes, for combining two; writing back only what differs | `recording`, `db` (table list) | no |
| `merge.py` | The rules for combining another computer's data with ours: matching rows, what wins, what is asked, joining two rows | `merge_data`, `db` (`collapse`) | no |
| `merge_check.py` | Checking the combined data on its own, without `merge.py`: every row and value of both is in it, or rightly replaced or deleted; nothing from nowhere | `recording`, `db` (table list) | no |
| `importing.py` | The steps of an import around those two: preview, files, templates, one-step switch, undo, the open questions and deciding them, all texts about them | `exchange`, `merge`, `merge_check`, `convert`, `db`, `in_use` | no |
| `exchange_window.py` | The windows for Export, Import, Differences to look at and Undo last import (File menu). What replaces the data goes through `App.replace_data` | `exchange`, `importing`, `widgets`, `window_fit`, `compat`, `times`, `convert` | yes |
| `unfinished.py` | An unfinished save found beside the data, settled before anything opens the data: keep both files, try both ways on copies, repair / leave out / have the person asked | `convert`, `compat` | no |
| `convert.py` | Converting a stored database without losing anything: lock, checked kept copy, convert a copy, compare everything, switch in one step; the plain messages when it can't. Knows nothing about this app's tables (`db.py` hands it the steps and the intended changes) | `compat` | no |
| `shared_parts.py` | Loads the shared parts that load no tkinter and check no system: `rich_text` (formatted text as data: reading pasted HTML, the formatting tags, tables and links, saving and loading them) and `tables` (one table model and the copy formats), `rich_tables` (tables inside formatted text, their copy flavours), `scroll` (mouse wheel and Mac trackpad gestures: every list, text box and scrolling area calls `scroll.add`; no file binds the wheel itself) | `workspace_shared` | no |
| `table_copy.py` | Copying the app's lists as tables (`table_of`, `flavours`), what a paste puts in a plain box (a table becomes tab-separated text), and the one home of the table copy format (released: always for a document; dev mode: `use_table_format`) | `shared_parts` | no |
| `window_fit.py` | Window sizes: the smallest size of a window measured from its content and capped to the screen (`fit`, `refit`), what divided areas ask for, limits for dragging dividers (`limit_panes`), wrapping labels (`wrap_label`), the first position of a divider | `compat` (never `widgets` or a dialog) | no (acts on windows, opens none) |
| `widgets.py` | Reusable window pieces: `ScrolledText` (a plain box: a pasted table goes in tab-separated), `Table` (Cmd/Ctrl+C copies the selected row, right-click Copy row / Copy whole table, as a table), `CopiedNote` (the "Copied" note under a box or table), `FormDialog` (optional read-only side panel), `center_on` (places a window and gives it its smallest size), `center_with_side` (the same for a window with a side panel), `confirm`, `first_line`, `form_keys` | `compat`, `table_copy`, `window_fit` (and `rich_box` for formatted form boxes) | yes |
| `rich_box.py` | The app's formatted text box (`RichText`) and its button row: the shared box built on `widgets.ScrolledText` with the app's font, shortcut key, window placing, the "Copied" note under the box (`widgets.CopiedNote`) and the table copy format (`table_copy`) | `workspace_shared` (`rich_box`), `compat`, `table_copy`, `widgets` | yes |
| `name_lists.py` | The "Subject list" and "Tag list" windows (one class, `kind` = subject or tag) | `compat`, `db`, `widgets` | yes |
| `datepicker.py` | Pop-up calendar, and the date-and-time box that uses it (`DateTimeField`) | `compat`, `times`, `widgets` | yes |
| `contact_roles.py` | Which contacts are the primary parent and the counselor: the role names, the "No parent / No counselor" mark for each (`ABSENT_MARKS`, `absent_roles`), the relationship words used only by the version 14 upgrade, picking them | standard library only | no |
| `contacts.py` | A student's contacts: checks, wording, missing-contact check, splitting into primary parent / counselor / others and joining back, the student's own email | `contact_roles`, `phone_format`, `db` | no |
| `contact_form.py` | The contact boxes on the student form (`ContactBox`: Primary parent and Counselor sections, each with its "No ..." tick; the Other contacts list and its small form) | `contacts`, `phone_box`, `widgets` | yes |
| `student_form.py` | The student form's boxes, its starting values and what is saved from it (sections joined into one list of contacts with roles) | `contact_form`, `contacts`, `db`, `school`, `times`, `widgets` | yes |
| `phone_format.py` | Phone numbers: typing and cursor rules, pasting, reading and writing the stored text | standard library only | no |
| `phone_box.py` | The country code and number boxes | `phone_format`, `window_fit`, `compat` | yes |
| `scroll_body.py` | The one scrolling area, for a form, page or list bigger than its room (asks for little, sideways bar when the content is wider, wheel and trackpad through the shared `scroll` part, leaving them to a list, text box or drop-down under the pointer, focus scrolls into view) | `shared_parts`, `window_fit` | yes |
| `practice.py` | Problem Library window, Log completion window, and the score / result wording (`score_of`, `result_text`, `assignment_label`); the problem text, set notes and completion notes are formatted boxes (the answer stays a small plain one) | `compat`, `datepicker`, `db`, `importers`, `rich_box`, `shared_parts`, `times`, `widgets` | yes |
| `history.py` | Back and Forward over places: a list with a current place, `visit` (drops Forward, never twice in a row), `back`, `forward`, places that no longer exist skipped. Knows nothing of this app (other apps use the same idea) | standard library only | no |
| `places.py` | What a place of the main window is (page, student, the student's tab, a session a jump showed) and whether it still exists | standard library only (it is handed the database to ask) | no |
| `navigation.py` | The Back and Forward buttons and keys, given `here()`, `show(place)`, `exists(place)`; the history is `history.py` | `compat`, `history` | yes |
| `session_panel.py` | The read-only panel with one session's AI summary and notes and Previous / Next | `compat`, `rich_box`, `sessions`, `window_fit` | yes |
| `note_taking.py` | What the note-taking window decides: which other sessions it lists (newest first, not the open one, not upcoming), the search, the count line, where the window opens, and `Autosave` (saves only a real change) | `sessions` | no |
| `notes_window.py` | The note-taking window: this session's notes (saved by themselves) beside a searchable list of the student's other sessions and a `SessionPanel`; not modal, no grab | `note_taking`, `session_panel`, `rich_box`, `widgets`, `window_fit`, `compat` | yes |
| `note_chunks.py` | When a typed draft closes into a chunk above the session recorded next, and the order of the page's chunks. No window code | `times` |
| `notes_tab.py` | The student's Notes tab: one text area, oldest first, in which each recorded session (AI summary and notes, with its buttons) and each text typed between sessions is a dated shaded chunk, and at the bottom the one editable field, saved as it is typed; made when the tab is shown | `compat`, `rich_box`, `sessions`, `window_fit` | yes |
| `session_form.py` | The session form's boxes, the subjects it offers, checking what was typed | `datepicker`, `times` | no window of its own (the form window is `widgets.FormDialog`), but it imports the window parts it names |
| `app.py` | The main window; connects everything (including what a Back / Forward place is on screen: `_here`, `_show_place`); `--dev` loads `dev_only` by name | all of the above | yes |
| `dev_only/` | Dev mode's experimental features (`python3 run.py --dev`), never in a released copy (left out by `tools/public_repo.py`, refused by `tools/publish_check.py`): `table_format.py`, the Settings section "Copied tables" (`SettingsDialog.extra_sections`) | `config`, `rich_box`, `shared_parts` | adds a section to Settings |

Start-up files, all of which just call `student_organizer.app.main()`:
`run.py`, `ExpSoftware.pyw` (Windows), `ExpSoftware.command`
(Mac, runs `run.py`), `student_organizer/__main__.py`. The old `Student Organizer.pyw` / `.command` only pass on to the two
`ExpSoftware.*` launchers (old shortcuts). The Mac launcher starts
the app separately from Terminal and then closes its own Terminal window; what
the app prints goes to `~/Library/Logs/StudentOrganizer/launcher.log`.
Starting `run.py` by hand keeps its output in the terminal, for development.

Shared code (`workspace_shared/`): a committed copy of the workspace's shared parts `rich_text`, `tables`,
`clipboard`, `rich_tables`, `paste_choice`, `rich_box` (and `__init__.py` with `use_part`), standard library only.
It ships with the app (public copy, git-clone updates, and the built app: `build_app.spec` collects it, because
parts are loaded by name). Never edited here: `tools/sync_shared.py` (workspace-only) copies it from the workspace,
with the shared parts' window, window-test-support and real-clipboard tests (`tests/test_rich_box_window.py`,
`tests/test_tk_test_support_window.py`, `tests/test_clipboard.py`, run on GitHub with `WS_WINDOW_TESTS` / `WS_REAL_CLIPBOARD`), and `tests/test_shared_copy.py` (workspace-only) fails
when the copy differs. The parts keep their own per-system switches (clipboard, shortcut key): the one exception to
rule 2 below; in the app only `compat.py` loads the clipboard part, and the shared box calls it itself.

Build files: `build_app.spec` (the one PyInstaller definition; also bundles `THIRD_PARTY_NOTICES.md` and the licence texts that `tools/licence_texts.py` works out from what is bundled), `build_mac.sh`, `build_exe.ps1`, `install_shortcuts.ps1`,
`tools/make_icon.py` (draws the icons in `assets/`; build-time only).

## Dependency rules

1. **Every file marked "no" under "Opens windows?" (except `window_fit.py`, which only acts on windows) must not import
   Tkinter at the top of the file** (`compat.py` imports it only inside
   functions). This is what lets the storage, import and date logic be
   tested without a window.
2. **OS checks only in `compat.py`.** No `sys.platform`, `os.name` or
   `os.startfile` anywhere else in `student_organizer/`, and the shared clipboard part is loaded only there
   (the copied shared parts in `workspace_shared/` have their own switches). Guarded by
   `tests/test_agreements.py::ProjectRules`.
3. **Standard library only** in the app. Guarded by the same test class.
4. **`db.py` is the only file that should write SQL.** Known exceptions today:
   `app._get_problem`,
   `practice._preview_problem` and `practice._edit_problem` (fetch one problem). They read only.
5. **Windows never talk to each other directly.** A dialog returns a
   `result`; `app.py` saves it and refreshes.
6. **`window_fit.py` imports no window code** (not `widgets.py`, not a dialog) and **no other file calls
   `minsize()`**: every window gets its smallest size from `center_on` (dialogs) or `window_fit.fit`
   (the main window). Guarded by `tests/test_window_fit.py`.

## How a save travels (example: logging a meeting)

1. `app._add_meeting` opens a `FormDialog` built from `session_form.MEETING_FIELDS`.
2. On Save, `session_form.validate_meeting` checks and converts the values (time →
   stored format, minutes → whole number). If one is wrong, the form stays open
   with everything as typed.
3. `db.add_meeting` keeps only the keys named in `Database.MEETING_FIELDS`
   and inserts the row. **Keys not in that list are dropped without any
   error**, which is why the form lists and the db lists must match.
4. `app._after_change` redraws the overview and student list.

The student form has boxes stored in their own tables: subjects, tags and
contacts (the Primary parent and Counselor sections and the Other contacts list, joined by `student_form.validate_student` into one list, each with its role). `app._save_student_lists` saves them. The form scrolls (`FormDialog(scroll=True)`) because it is taller than a small screen. Subjects and tags work the same way;
`db.LISTS` says where each is stored, and the `*_name(kind, …)` methods in `db.py` serve both. Contacts added on the form are
only held in the form until the student is saved.

## How times follow the computer

A time is stored as entered, next to the UTC offset it was entered in. Nothing is rewritten when
the user travels: `db.py` converts on the way out, so every other file only sees times in the
computer's current zone. `app._tick` runs every minute; if the zone changed, `_follow_timezone`
reloads what is on screen. It waits while a form is open, because the time typed there belongs to
the zone the form opened in.

## How an update travels

A development copy is a program folder with a `.git` folder; only there does `app.py` show the
button. `updates.check` fetches `main` without changing any program file. After a yes,
`updates.apply` moves the folder forward (`git merge --ff-only`), tries importing the new version in
a second Python, and goes back if that fails. Then `app._restart` closes the data, starts `run.py`
again and closes. Git runs in the background so the window doesn't freeze, and the restart waits
while a form is open.

## What "working" means

- The test suite passes: `python3 -m unittest discover -s tests -t .`, locally and on
  GitHub (Windows and macOS; `.github/workflows/tests.yml`).
- The main window builds and fills in for a student (tested hidden).
- Every window, at its smallest size, shows every control and overlaps nothing (tested on GitHub's
  machines with the windows on screen, `tests/test_shown_windows.py`).
- Not covered by tests, must be looked at by a person: how windows look (dark mode, shortcuts, right-click), the
  launchers, and the Mac and Windows builds.

## Development tools (not part of the app)

| File | Job |
|---|---|
| `tools/make_icon.py`, `tools/update_timezones.py` | Generate the icons and the bundled zone rules |
| `tools/failed_tests.py` | Run by both GitHub workflows when tests fail: turns the log into error notes readable without signing in, starting with what stopped Python (time limit or crash) and every thread's stack |

## Known untidy spots (seen, not changed)

- `app.py` is about 1,100 lines. It has natural seams (one section per tab), but
  the sections share a lot of window state. Not split.
- `app._style` names the font "Segoe UI" directly, although the house rule
  says font families belong in `compat.py`. It is inside an `IS_WIN` check.
- `practice._parse_num` and `practice._fmt_num` are never called.
- `Database.ATTEMPT_FIELDS` includes `score`, `time_spent_min` and
  `student_answer`, which no window reads or writes.
