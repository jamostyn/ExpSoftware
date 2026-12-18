# Change protocol

For each kind of change, every place it must touch. Miss one and the app
either crashes on existing data or silently drops what the user typed.

Always: run the tests before and after
(`python3 -m unittest discover -s tests -t .`), and add a `CHANGELOG.md`
line if users will notice the change.

## Add or change a database column

1. `SCHEMA` in `db.py` (for new data folders).
2. `Database._migrate()` in `db.py` (for existing data folders). Never drop
   or rewrite user data here. It runs on a copy only, through `convert.safely`
   (an added column included). A step that changes a value already there
   needs a line in `db._intended_changes`, as narrow as possible, and the same
   rule in `meant()` in `tests/test_convert.py`; otherwise the app refuses
   to convert.
3. Bump `SCHEMA_VERSION` in `db.py`.
   Changes of the column (or table) are recorded by themselves (`recording.py`). Only if it makes sense solely together with
   another column: add it to `recording.PARTS`. Never to `recording.PRINTED`, which is frozen. A table needs an `id` or a
   primary key, and goes in `SCHEMA` (not only in `_migrate`). A table that names rows by id in a way SQLite can't see
   (like `updates.meeting_ids`) also goes in `db._gone_ids` and `merge_data.NAMED_IDS`. What an import does with a new column needs no work;
   if it changes all the time without meaning much, add it to `QUIET` in both `merge.py` and `merge_check.py`; if it holds a file's path, to
   `merge.PATHS` and `merge_check.FILES`; if it is a detail in which two copies of one entry may differ, to `merge.DETAILS` and
   `merge_check.NEARLY`. A new table needs a line in `importing.KINDS` and `describe`, a column whose name isn't plain
   words one in `importing.PARTS`.
4. If a window should save it: the matching `*_FIELDS` tuple in `db.py`.
5. `docs/DATA_FORMATS.md`.
6. Tests: **do not edit** `V5_TABLES` to `V14_TABLES` in
   `tests/test_upgrades.py`; they stand for data folders that already exist.
   Add a frozen copy of the new version, point
   `test_schema_version_is_bumped_when_the_tables_change` at it, and add the
   version it replaces to `VERSIONS` in `tests/old_folders.py`.

Guard: `tests/test_upgrades.py` fails if steps 2 or 3 are skipped, `tests/test_convert.py` if a value is lost,
`tests/test_recording.py` if a table's or column's changes are not recorded.

A stored value in an older format (a phone, a name) is read, never rewritten, unless the person edits that field.

## Add a box to a form

| Form | Form list | Database list |
|---|---|---|
| Student | `student_form.STUDENT_FIELDS` (`email` is the exception: it goes to the contacts; `name` is built from `first_name` and `last_name`; `no_counselor` and `no_parent` are the tick boxes inside the Counselor and Primary parent sections; a new "No ..." mark goes in `contact_roles.ABSENT_MARKS` and `Database.STUDENT_FIELDS` and the version's `SCHEMA` / `_migrate` entries) | `Database.STUDENT_FIELDS` |
| Contact | `contact_form.CONTACT_FIELDS` (`role` is not on it: it is set by which student-form box the contact is typed in) | `Database.CONTACT_FIELDS` (and `CONTACT_COLUMNS`, which adds `role`) |
| Session (a meeting) | `session_form.MEETING_FIELDS` (a session's texts are also shown in the Sessions tab, the Notes tab and the Write update panel: wording in `sessions.py`) | `Database.MEETING_FIELDS` |
| Parent message | `app._message_fields()` | `Database.MESSAGE_FIELDS` |
| Problem | `practice.PROBLEM_FIELDS` | `Database.PROBLEM_FIELDS` (and `importers.FIELDS`) |
| Problem set | `practice.set_fields()` | `allowed` in `Database.update_problem_set` and the arguments of `add_problem_set` |
| Log completion | hand-built in `practice.CompletionDialog` | `Database.ATTEMPT_FIELDS` |

Both lists must change, plus the column steps above. The database layer
drops unknown keys without an error, so a missed step loses data quietly.

Guard: `tests/test_agreements.py::FieldLists` and
`tests/test_app_hidden.py` (message and student forms).

To make a long text box keep formatting, give it `"rich": True` (it must also be
`"kind": "text"`). The form then also gives back `<key>_rich`, so the database list and the
table need that column too (`widgets.form_keys` lists what a form gives back). Show it
elsewhere with a read-only `rich_box.RichText` and `set_stored(plain, rich)`.

To use the calendar for another date box, give it `"kind": "custom", "make":
DateTimeField` and check it on save with `times.normalize_datetime`.

## Add a time column the user sees

Give its table a `utc_offset` column (steps above), add it to `db.TIMES`, and use
`_shown` and `_moment` in its queries. Add it to
`tests/test_times.py::test_every_kind_of_time_is_shown_in_the_current_zone`.

## Add a student time zone, or refresh the rules

Add it to `times.ZONES`, then run `python3 tools/update_timezones.py` on a Mac and commit
`assets/timezones/`. Never change a stored name. Guard: `tests/test_agreements.py::TimeZones`.

## Change the words "Session" or "Homework"

These exact words are stored in the database (`attempts.context`,
`plan_items.kind`), so **changing them needs a data upgrade**, not just an
edit. They appear in: `SCHEMA` defaults and `Database.PLAN_KINDS`,
`list_plan` and `open_plan_by_problem` in `db.py`; `practice.CONTEXTS`,
`MISSED_LABEL`, the radio buttons and `result_text` in `practice.py`; and
many places in `app.py` (search it for `"Session"` and `"Homework"`). What the user sees ("In session", "HW #1")
can change freely.

## Change the "needs work" percentage

`app._load_practice` (two places), the filter label in
`app._build_practice_tab`, `README.md`,
`docs/PARAMETERS.md`, and the boundary test in `tests/test_app_hidden.py`.

## Add a problem-file format

1. Write a parser in `importers.py` that returns dicts using only
   `importers.FIELDS`.
2. Register it in `importers.PARSERS`.
3. Add the extension to the file picker in `practice.ProblemLibrary._upload`.
4. `README.md` ("Practice-problem files") and `docs/DATA_FORMATS.md`.
5. Never read student results out of a file. Add a test like
   `test_score_columns_are_never_imported`.

## Anything that differs between Windows and Mac

Put it in `compat.py` and import it. Guarded by
`tests/test_agreements.py::ProjectRules`.

## Reorder or add a tab

Two rows of tabs: `main_tabs` (Students, All to-dos: views across all students) and, inside the Students
page, `tabs` (Overview, Sessions, Parent messages, Practice, To-do: views of the selected student; the To-do
tab is the same `TodoTab` as All to-dos with a student filter, and `App._reload_todos` redoes both after a change). A tab
that covers all students goes in `main_tabs`; one about the selected student goes in `tabs`
(`code-standards`: menus and tabs group like with like). Tabs are switched by widget
(`App._show_tab(self.sessions_tab)`), never by position. Menus follow the same split (File | All students |
Selected student | Help). Guards: `test_tabs_group_like_with_like`, `test_menus_group_like_with_like`.

## Rename the app, an icon, or a build output

| Name | Places |
|---|---|
| What people see: `config.DISPLAY_NAME` ("ExpSoftware") | `app.APP_TITLE`, `release_install` messages; the build scripts, `install_shortcuts.ps1`, the launchers and `README.md` spell it out |
| `ExpSoftware` (Windows exe, Mac app) | `build_app.spec`, `build_exe.ps1`, `build_mac.sh`, `install_shortcuts.ps1`, `release.yml` |
| `StudentOrganizer` (settings folder) | `config.APP_NAME`, `README.md`, `docs/DATA_FORMATS.md`. **Internal id, never rename**: it makes the app forget the data folder. Same for the log folder `~/Library/Logs/StudentOrganizer`, the Windows app id `StudentOrganizer.App` (`compat`) and the Mac bundle id `local.studentorganizer.app` (`build_mac.sh`): see KNOWLEDGE. Guard: `test_internal_ids_keep_their_old_text` |
| The old launcher names `Student Organizer.command` / `.pyw` | Forwarders to the `ExpSoftware.*` launchers; never delete while checkouts with old shortcuts exist. Guard: `test_old_launcher_names_still_start_the_app` |
| `assets/` and icon file names | `compat.set_window_icon`, `compat.resource_path("assets")`, both build scripts, `tools/make_icon.py` |
| Start file `run.py` | `updates.start_again`, both build scripts, `ExpSoftware.command` |

| Release file names (`ExpSoftware-mac-arm64.zip`, `...-windows-x64.exe`, `.sha256`) and their copies under the old names (`StudentOrganizer-...`, which 0.2.2 and 0.3.0 look for and can't be changed) | `release_update.py`, `build_mac.sh`, `build_exe.ps1`, `.github/workflows/release.yml`, `README.md` |

Guard: `tests/test_agreements.py::LaunchersAndBuilds`, `tests/test_release_update.py::NamesAgree`.

## Rename the GitHub repo or its main branch

`updates.BRANCH`, `.github/workflows/tests.yml`, and the clone commands in `README.md`. Existing copies
keep the old address until `git remote set-url` is run in them.

## Add a bundled library, picture or data folder, change the Python version, or add the project's licence
Same commit: `THIRD_PARTY_NOTICES.md` (a row with version, licence and, for a picture or data, its origin), a text in `licenses/native/` for native code (and its row in `NATIVE_TEXTS` in `tools/licence_texts.py`), and the Python version in `release.yml` against the notices row (`tests/test_licence_texts.py` checks both). The build stops when a bundled part has no text. The project's own licence is one file, `LICENSE` in the project folder: `build_app.spec` bundles it when it exists; nothing else changes (then also say in the notices that the project is under it).

## Change the version number

`student_organizer/__init__.py` only. There is no release process yet.

## Open a new window

Build all of it, then place it with `widgets.center_on(win, parent)`: that also sets its smallest
size from its content (`window_fit.fit`); never type a `minsize`. Pack the button bar first (`side="bottom"`)
or grid it outside the scrolling part. Tables and text boxes ask for few rows (`Table`, `ScrolledText`
do), long labels use `window_fit.wrap_label`, every `ttk.PanedWindow` gets `limit_panes` (after its panes are added), and a change to
the content after the window is built calls `window_fit.refit(win)`. Add the window to
`test_every_dialog_hides_and_overlaps_nothing_at_its_smallest_size` in `tests/test_shown_windows.py` (it runs on GitHub only). Give any widget with an
explicit light background `TEXT_FG` as well. Never call `lift()`,
`-topmost` or a focus grab that would pull a hidden test window on screen.
