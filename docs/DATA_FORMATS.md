# Data formats

Contents: [Data folder](#data-folder) · [Settings file](#settings-file) ·
[Database tables](#database-tables) · [Stored text formats](#stored-text-formats) ·
[Upgrades](#upgrades) · [Uploaded problem files](#uploaded-problem-files) ·
[Window row ids](#window-row-ids)

Source of truth for all of this is the code.

## Data folder

Chosen by the user; never inside the program folder. Names come from
constants at the top of `student_organizer/db.py`.

| Path | What | Constant |
|---|---|---|
| `organizer.db` | The SQLite database: everything about students | `DB_FILENAME` |
| `problem_files/` | A copy of every uploaded problem file | `PROBLEM_FILES_DIR` |
| `in-use.json` | While the app has the folder open: `computer` (network name), `since` (UTC, ISO 8601), `token`. Removed on closing, unless another computer has replaced it. A note from another computer makes the app ask before opening. | `in_use.NOTE` |
| `updates/<student name>/YYYY-MM-DD update.pdf` (the name with spaces collapsed; a folder already made for the same name with extra spaces keeps being used) | The notes PDF of each update written (`(2)`, `(3)`… for more than one a day). Characters not allowed in folder names become `_` (`Database.updates_folder`) | `UPDATES_DIR` |
| `update_templates.json` | The update email templates, UTF-8 JSON: `[{"name": ..., "text": ..., "text_rich": ...}, ...]` in the tutor's order. `text_rich` (since 2026-12-18, version 16 of the app's data) is the template's formatting (`rich_text.dump`; left out when there is none, so such a file is exactly what older versions wrote); older versions read only `name` and `text`, ignore it, and save the file again without it, and formatting whose words no longer match `text` is not used, so the words always win. Combining two computers keeps one template per `text`, so two templates with the same words and different formatting keep ours. Slots in the text are written `[Slot name]` (any capitals; list in `email_templates.SLOTS`). Missing means `email_templates.DEFAULT_TEMPLATES`; unreadable is reported and left alone. Written whole to a `.tmp` file, then swapped in | `TEMPLATES_FILENAME` |
| `update_words.json` | UTF-8 JSON: `{"several_recipients": "Everyone"}`, what `[Recipients]` becomes unless exactly one person with a usable name is in To. Missing or empty means `email_templates.EVERYONE`; damaged is reported and left alone until the Email templates window is saved. A file of its own so `update_templates.json` keeps its format: older versions read and save the templates as before, ignore this file, and leave `[Recipients]` in an email as typed. Written like the templates | `UPDATE_WORDS_FILENAME`, `SEVERAL_KEY` |
| `backups/organizer-YYYYMMDD-HHMMSS.db` | Copy of the database made each time an existing database is opened, before any upgrade. Newest 15 kept. | `BACKUPS_DIR`, `MAX_BACKUPS` |

`.gitignore` blocks `*.db`, `problem_files/`, `backups/`, `updates/`, the templates and their word for several recipients so student data
cannot be committed by accident (guarded by a test).

## Settings file

`settings.json`, in the per-user settings folder (`compat.config_dir`), next to the updater's own small files
(`update_check.json` the time of the last automatic check; `update_note.json` the one-time message about
the last update; `update-staging/` a download being installed, removed at the next start):

| System | Folder |
|---|---|
| Windows | `%APPDATA%\StudentOrganizer` (the app's old name, kept as an internal id; `config.APP_NAME`) |
| macOS | `~/Library/Application Support/StudentOrganizer` |
| Linux | `$XDG_CONFIG_HOME/StudentOrganizer` or `~/.config/StudentOrganizer` |

| Key | Meaning | Written by |
|---|---|---|
| `data_dir` | Full path of the data folder | `config.set_data_dir` |
| `meeting_time` | Start time of a new meeting, `HH:MM` 24-hour; missing or damaged means `config.MEETING_TIME` (17:00) | `config.set_meeting_time` (Settings window) |
| `practice_set` | Name of the curriculum last chosen on the Practice tab | `app._curriculum_changed` |
| `dev` → `table_copy_format` | Dev mode only (`--dev`, `student_organizer/dev_only`): where tables copied from a formatted box are meant to be pasted, a key of `tables.FORMATS` (`document`, `spreadsheet`, `email`, `plain`, `ours`); missing or unknown = `document`. Released copies never read the `dev` section and always copy for a document | Settings > Copied tables (dev mode) |

A missing or unreadable file is treated as a first run.

## Database tables

Defined in `SCHEMA` in `db.py`. `PRAGMA user_version` is set to
`SCHEMA_VERSION` (currently 16) on every open. If the file's number is higher
than the app's, the app refuses to open it (`db.NewerData`) before touching anything.
Copies of the app from before 2026-12-07 don't check.

Deleting a parent row deletes its children (`ON DELETE CASCADE`), which
relies on `PRAGMA foreign_keys = ON` being set at connect time.

| Table | One row is | Notable columns |
|---|---|---|
| `students` | a student | `name` (the whole name; always `first_name` + " " + `last_name`, written only by `Database._name_fields`; sorting, search, titles and `updates/<name>/` use it); `first_name`, `last_name` (since version 13; the last is empty for a one-word name); `preferred_name` (optional); `grad_date` (see formats below); `time_zone` (optional, a standard name such as `America/New_York`); `active` 1/0; `no_counselor` and `no_parent` (since version 14; the second was added to 14 itself before 14 was released) 1 = the student has no counselor / no primary parent: only that contact's missing signs and (for the parent) the default recipient go, nothing typed is deleted. Legacy, kept so nothing is lost but never written: `grade`, `school`, `parent_name`, `parent_email`, `parent_phone`, `notes` (old notes still show on the Overview tab) |
| `contacts` | someone to contact about a student | `relationship`: free text, the form offers `contacts.RELATIONSHIPS`; `contacts.SELF` ("Student themself") means the student, whose `name` may be blank; `email`; `phone` (free text; new values are `+<code> (NNN) NNN-NNNN` or empty, older values stay as typed and are only replaced when the person edits the phone boxes); `role` (since version 14): empty, `primary_parent` or `counselor`, at most one of each per student (a unique index), set by which box of the student form the contact was typed in. Listed primary parent, counselor, others, then by id |
| `meetings` | a logged session (the app calls meetings "sessions"; the code keeps the old name) | `meeting_at`, `duration_min` (may be empty), `ai_summary`, `notes`; `ai_summary_rich`, `notes_rich` (their formatting, since version 9; see below); `subject` (since version 11): the subject's name as text, so unticking a subject on the student or deleting it from the list leaves past sessions as they were; renaming a subject renames it here too (`Database.rename_name`) |
| `messages` | a logged parent message | `sent_at`, `channel` (free text; the form offers `app.CHANNELS`), `recipient` (To), `cc` (since version 14; empty on older rows), `subject`, `body`; `body_rich` (its formatting, since version 9) |
| `problem_sets` | a curriculum, usually one uploaded file | `source_file`: path relative to the data folder, forward slashes; `notes`, `notes_rich` (its formatting, since version 16) |
| `problems` | one assignment or problem in a set | `section`, `topic`, `number` (the assignment name, e.g. "Hard 2"), `difficulty`, `prompt`, `answer`; `prompt_rich` (the problem's formatting, since version 16; empty for problems read from a file; the answer stays plain) |
| `attempts` | one completion of an assignment by a student | `context` ('Homework' or 'Session'), `num_questions`, `num_missed`; legacy `correct` 1/0; `score`, `time_spent_min`, `student_answer` are unused; `notes`, `notes_rich` (their formatting, since version 16) |
| `subjects` | a subject on the editable list | `name` unique ignoring capitals; `position` = list order |
| `student_subjects` | "this student takes this subject" | — |
| `tags` | a tag on the editable list (since version 8) | `name` unique ignoring capitals; `position` = list order |
| `student_tags` | "this student has this tag" | — |
| `student_notes` | a note the tutor typed between sessions on the Notes page (since version 15; `note_chunks.py`) | `written_at` + `utc_offset` (when the typing began, shown in the computer's zone); `text`, `text_rich` (formatting, `rich_text.dump`); `placed_at`: `''` = the open draft, the text still in the field at the bottom of the page (a student has one; an import of two computers can leave two: the page shows the one written last, ties by text, and the others read-only, none hidden); otherwise the date and time of the session that closed it, copied once and used only to put the note right above that session (a later change to that session's date does not move it). An emptied draft keeps its row and is reused. Existing notes are not touched: session notes stay in `meetings.notes` |
| `todos` | a to-do the tutor added by hand (since version 12; automatic to-dos are worked out each time, never stored) | `student_id` (empty if not about one student; deleted with the student); `text`; `created_at`; `done_at` (when ticked off, empty while still to do); `due` (since version 14: the deadline as `YYYY-MM-DD`, a date with no time; empty = none; only hand-added to-dos have one; written only after `todos.parse_due` / `db._stored_date` checked it; a stored value that is not a valid date reads as no deadline) |
| `updates` | an update written to a student's contacts (since version 10) | `created_at` (a time, with `utc_offset`); `body` (the finished email), `body_rich` (its formatting, since version 16; the same email logged under Parent messages carries it in `messages.body_rich`); `recipients` (the To addresses, `; `-separated; the name is older than CC), `cc` (the CC addresses, since version 14; empty on older rows, which read as To only); `meeting_ids` (comma-separated session ids in the PDF); `pdf_file` (relative to the data folder). The newest one decides which sessions start ticked next time |
| `plan_items` | an assignment queued in Up next | `kind` ('Session' or 'Homework'), `position`, `done_attempt_id` (empty = still open) |
| `writers` | one opening of the app that changed something | `uid` (random, new at every opening), `computer` (network name, only for people to read), `started` (UTC), `last` (the highest number it has given out; stored, never worked out again) |
| `identity` | who a row of any table above is, deleted rows too | `uid` (random, permanent); `tbl`, `row_key` (the row's id, `student,subject` or `student,tag` for a link); `writer`, `n`, `at`: who made it, with which number, when (all empty: older than these records); `deleted_writer`, `deleted_n`, `deleted_at` (empty text in the last: gone before these records began, or deleted by a program that doesn't record); `old_key`, `old_at`, `old_print`: of an older row, its id, `created_at` and fingerprint when it got its identity |
| `field_changes` | the latest change of one part of a row | `record` (-> `identity.id`), `part`, `writer`, `n`, `at`; `base`: of an older row, the fingerprint of what the part held before its first change. Removed when the row is deleted |
| `aliases` | another identity found to be the same row (joined by an import) | `uid`; `record` (-> `identity.id`); `old_key`, `old_at`, `old_print` as in `identity` |
| `questions` | what an import left for the person to decide; stays once decided | `uid` (made from what it is about: the same on both computers); `record`; `other`: the second of two students that may be the same; or `part` with `unused`: the text not in use, as JSON `{column: value}` (a row as `{"row": identity}`, bytes as `{"hex": ...}`); `used_by`/`used_at`, `unused_by`/`unused_at`: computer and time (UTC) of each; `made`; `decided`: empty = open, else `kept`, `swapped`, `same`, `different` |
| `imports` | every import that is part of this data | `file_id` (the export's `id`), `computer`, `exported_at`, `at` (UTC), `kept` (the copy from before it, in `backups/`), `changes` (the sum of `writers.last` then: what came since can be counted) |

### Who is who and what changed (`recording.py`, inside version 14)

What an import rests on (see "Import" below). A row's id is only a counter of this
one file, so every row also has a random identity. **The database does the recording itself**: at every opening
`recording.start` makes triggers for every table in `db.RECORDED` (all but these six) from its columns as they are.
They belong to the connection and are not in the file. They also see rows deleted because their student was, and are part
of the same save, so an undone save leaves no record. A change to the same value records nothing.

- **Writers.** One opening is one writer, not one computer. So a copied folder, a restored backup and an app that was open
  twice can never give out the same (writer, number) for different changes, and nothing has to notice that a folder was
  copied. Identities and records from before the copy are the same in both, which is what makes them comparable.
- **Parts.** Each column is recorded on its own, except those that only make sense together (`recording.PARTS`: a text and its
  formatting, a time and its zone, the three names).
- **Fingerprints** (`fingerprint`, of the columns in `recording.PRINTED`): the same for the same row on every computer,
  whichever version converted it. The list is frozen: a later column never joins it.
- **Not allowed:** `INSERT OR REPLACE` (its deletion isn't reported), changing an id (refused), deleting and adding again a
  row that stays.
- **Size:** one line per row ever made, one per part ever changed of a row that is still there, one per opening that changed
  something. Measured with a made-up year (30 students, 1,000 sessions, 1,000 messages, 2,000 completions, 730 openings):
  about 1 MB beside 5.4 MB of data.

Formatted text (`*_rich` columns, `rich_text.dump` / `load`; the shared part in `workspace_shared/rich_text.py`,
which stores exactly what the app's own `richtext.py` stored before 2026-12-18): the plain text stays in its own
column, which is what everything else reads (lists, search, copying). The `_rich` column holds JSON
`{"v": 1, "runs": [[text, [tag, ...]], ...]}`, or is empty when the text has no formatting. Tags:
`font:<family>:<size>:<flags>` (family or size may be empty; flags from `b` bold, `i` italic,
`m` fixed-width), `u` underline, `s` strike-through, `color:#rrggbb`, `before:<pt>` / `after:<pt>`
(space above/below a paragraph), `indent:<levels>`, `align:center|right`. Since 2026-12-18 (still `"v": 1`):
`link:<url>` (http, https or mailto only, checked again when read), and on table rows `table:<n>` (the row
belongs to table n of that text) and `th` (a heading row); a row's cells are tab-separated in the plain text
and never hold a line break. Sizes are written as on Windows. **Older versions** (before 2026-12-18) read every
word of such text but don't know the three new tags: if one of them saves that text again, the table layout and
the links are dropped from the formatting (the words stay). If the runs' text no longer equals the plain column (edited by a copy without formatting),
the formatting is ignored and the plain text shown.

Score rules (two copies that must agree: SQL in `db.py` `QUESTIONS_EXPR` /
`RIGHT_EXPR`, and Python in `practice.score_of`):
- with a question count: right = `num_questions - num_missed`;
- legacy rows with only `correct`: count as one question;
- neither: no score.

Plan item behaviour worth knowing: `done_attempt_id` is cleared when its
attempt is deleted, so **deleting a logged completion puts the item back in
Up next**. Whether that is intended is undecided.

## Stored text formats

| What | Format | Where enforced |
|---|---|---|
| Date and time (`meeting_at`, `sent_at`, `attempted_at`, `created_at`) | `YYYY-MM-DD HH:MM`, as entered | `times.DATETIME_FMT`, `times.normalize_datetime` (calendar date, AM/PM and typed time) |
| `utc_offset` (meetings, messages, attempts, plan_items) | minutes from UTC where the time was entered, e.g. -300 | `Database._with_offset`; which column it belongs to: `db.TIMES` |
| Graduation date | `YYYY`, `YYYY-MM` or `YYYY-MM-DD` | `school.parse_grad_date` |
| Problem file path | relative to data folder, forward slashes; old backslash paths still accepted on read | `db.copy_problem_file`, `db.problem_file_path` |

The table's time plus its `utc_offset` is one exact moment. Queries show it with
`db._shown` (the computer's zone now) and sort with `db._moment` (UTC). Sorting is
on plain text, which only works because the format runs from largest unit to
smallest. Do not change it. `created_at` outside `plan_items` has no offset and is
not shown.

## Upgrades

Converting stored data never loses any. How that is met (`convert.py`, used by `Database.__init__`):

1. `settle_unfinished()` (`unfinished.py`), on every opening, before SQLite sees the data: a file of an unfinished save
   beside it (`-journal`, `-wal`) would be used by SQLite without asking whose it is. Both files are copied to
   `backups/unfinished-<when>-<random>/` (never pruned; the same pair only once), then the data is tried on copies with
   and without it. It is used if it is surely this data's or if only the repaired data is whole; left
   out if it is surely another copy's or doesn't help; if neither can be told, the app asks (`Unsettled`). The counter of
   saves on page 1 can only rule it out (another copy may have been saved as often). Proof is in the marks each opening
   leaves (`writers`, below): the repaired data holds an opening this file doesn't know, or more than one differs: another
   copy's; the journal's pages hold this file's newest opening: its own. Data from before those marks has no proof. Either way the
   person is told where the copies are. Empty or finished leftovers and `-shm` are harmless and only removed when converting.
   Missing or empty data where there are signs of some (the app's other files, `organizer*`, iCloud's `.<name>.icloud`
   stubs) is refused, never replaced by a new database, and so is data from a newer version or that can't be read.
2. `must_convert()`: is anything not in today's form? That is an older version number, a missing table, column or index, a
   time without `utc_offset`, or a first / last name that doesn't say what `name` says, a row
   without an identity or an identity without its row (written by a copy of the app that doesn't record). If not, opening writes nothing
   to the database (it only makes the usual backup). If so, the app asks the person first.
3. The database is locked against writing, SQLite checks it, and a copy is made and compared with it in every value:
   `backups/before-vNN.db` (NN = the new version number), or `before-vNN-2.db` and so on when a different one has that name. Never overwritten or pruned.
4. `Database._upgrade()` runs on a second copy (`converting-<random>.db` in the data folder): missing tables (`SCHEMA`) →
   `_migrate()` adds missing columns → `_fill_names()` → `_fill_offsets()` → `DEFAULT_TAGS` only if the `tags` table did
   not exist before → if the `contacts` table did not exist before, the version 6 conversion → roles (version 14) →
   `recording.identify` (an identity for every row without one; rows that others still name but are gone get one marked
   deleted) → stamp `user_version`.
5. That copy is compared with the original: every table, column, index and row still there, no row added to an old table,
   every old value the same in content and kind, except what `db._intended_changes` lists, each with the exact value it
   must get (times that had no zone, first and last names, contact roles below version 14, an old grade or an old first
   and last name added under the notes). New columns are checked too: by the same list, or else for their default. So is every identity
   (the right row, id, time and fingerprint). Last, step 2 is asked of the copy: nothing may be left to do. Rows that already belonged to
   nothing are kept; no new ones may appear.
6. Only then one rename puts it in the original's place. On any problem before that the original is untouched and the
   person is told why (`NotConverted`). Leftover `converting-*` / `unchecked-*` files of an app that was stopped are
   removed at the next conversion.

A new, empty folder gets `_upgrade()` directly. The other files in the data folder are never touched by a conversion.
Guards: `tests/test_convert.py`, with a filled folder of every stored version (`tests/old_folders.py`).

Version 14: `_mark_contact_roles()` marks, for each student, the first parent-type contact with an email or phone as the primary parent (else the first parent-type one) and picks the counselor the same way among the rest (`contact_roles.choose_roles`; the words are only read here); everything else has no role and the relationship text is never changed. It runs only for a file whose stored version is below 14, and skips a student who already has a mark, so running it again changes nothing. A folder already stamped 14 by a development copy that lacks `students.no_parent` gets the column from `_migrate` (every row 0, no roles redone), by the same steps as any conversion. The same goes for `todos.due` (added to 14 itself, 2026-12-13): `_migrate` adds it to any folder that lacks it (old to-dos get no deadline and lose nothing). The newer-data guard refuses to open schema 14 data in a copy of the app that only knows schema 13 (copies from before 2026-12-07 don't check).

`_fill_names()` (version 13, then whenever a name needs it) gives each student a first and last name worked out from `name`
(`db.split_name`: first word, then the rest; the same rule the update email slots use). It never changes `name`. It only
writes when first + last, with spaces collapsed, no longer equal `name` with spaces collapsed (or both are empty), so a split
corrected by hand, and a name stored with double spaces, are left alone, and a `name` changed by an older copy of the app is split again.
What the first and last name said before then goes under `notes` ("Earlier notes" on the Overview tab): `(First and last name before: … / …)`.

The student form's Email box is not a column: it is the email of the first "Student themself" contact that has one
(`contacts.own_email` / `merge_own_email`). `set_student_contacts` writes only differences: a contact keeps its row
(and so its identity) by its id, which the student form carries along, or by being the same in every detail; never because
the role or the name fits.

`_fill_offsets()` gives every time without a `utc_offset` (saved before version 7, or
since by an older copy of the app) the offset this computer's zone had on that date.
The stored time itself is not changed.

When `_migrate()` adds `meetings.subject` (version 11, once per data folder),
`_fill_session_subjects()` gives every session without a subject the student's subject if the
student has exactly one ticked; sessions of students with several or none stay blank.

The version 6 conversion runs once per data folder:
- a student's old parent name / email / phone become one contact with the
  relationship "Parent" (the old columns are left as they were);
- the subject list is left as it is (before 2026-12-09 this step also swapped in a
  built-in starting list; there is no built-in list any more).

It checks for the table rather than `user_version` because a copy of the
app from before 2026-12-07 stamps the version back down, which would make the conversion run twice.

Columns `_migrate()` knows how to add: `students.preferred_name`,
`students.grad_date` (and converts the
old `grade` number into a class year; unconvertible values are appended to
the student's notes), `problems.section`, `attempts.context`,
`attempts.num_questions`, `attempts.num_missed`, `students.time_zone`, and
`utc_offset` on the four tables in `db.TIMES`.

`tests/test_upgrades.py` holds frozen copies of the version 5, 6 and 7 tables and
of the earliest known tables, and checks they all upgrade to exactly the current
shape with no rows lost.

## Uploaded problem files

`importers.parse_problem_file(path)` picks a parser by file extension from
`importers.PARSERS` and returns `(rows, message)`. Each row is a dict using
only the keys in `importers.FIELDS` (the same six as
`Database.PROBLEM_FIELDS`). Unknown extensions and parser errors return no
rows and a message; the file is still kept.

| Format | Rule |
|---|---|
| Outline CSV | Used when the first column has 3 or more cells starting with Easy / Medium / Hard. Only the first column is read. An ALL-CAPS cell of up to 3 words starts a section; an assignment cell becomes a problem; anything else starts a topic. **Score columns are never read** (privacy rule, guarded by a test). |
| Table CSV | First row is a header. Recognised header names are in `importers._ALIASES`. Rows without a number are numbered 1, 2, 3… |
| TXT | One problem per non-blank line. |

Known problem: in a table CSV, a `Section` header is mapped to **topic**, and
if the sheet also has a `Topic` column the real topic is dropped
(`importers.py:64`, `:80`).

## Export file

`ExpSoftware data YYYY-MM-DD.expsoftware` (`exchange.py`): a zip file, without a password, with

- `contents.json`: `kind` ("ExpSoftware data"), `format` (1; raised when an older app could not read the file properly), `app`,
  `data_version` (the database's version), `id` (random), `computer`, `exported_at` (UTC), and `files`: `name`, `size` and `sha256`
  of every file in it;
- `organizer.db`: a copy of the database, compared with the original, then packed so that deleted entries can't be read in it;
- `update_templates.json`, `update_words.json` and everything under `problem_files/` and `updates/`. Not the backups.
  Left out, and named to the person when the export is done: links that lead out of the data folder, linked folders, what can't be read, names
  that can't be had on Windows (`a\b` beside `a/b`, a `\` at the end), and files an entry names that aren't there. Only what the systems
  put there themselves (`exchange.JUNK`) is left out unsaid.

It appears under its name only when it has been read back whole. Reading one (`exchange.unpack`) refuses, with nothing
changed: anything not listed or not matching its size and SHA-256, names outside those places, a newer `format` or
`data_version`, a damaged database. A database of an older version is converted in the unpacked copy. The unpacked files get names
of our own in `exchange-<random>/` in the data folder, removed afterwards. While it is in use `in-use.db` in it is locked; if the app was stopped,
the folder (and the half-written export named in its `half-written.txt`) goes at the next opening of the data. A stop between making the folder and locking it leaves an
empty one, without `in-use.db`: it goes the same way, only if its name is exactly ours (`exchange-` and 32 hex digits), it is not a link, it has been empty for
`EMPTY_FOR` seconds and `rmdir` accepts it (which refuses anything with a file in it). If the folder can't be made lockable the app removes it again at once.

## Import

`importing.py` (the steps), `merge.py` (the rules, on `merge_data.py`), `merge_check.py` (the check, its own code). Nothing is changed until the person
says Import; then: files are added (never overwritten: a taken name gets a mark made from the contents. Names are made ones that
Windows and Macs both accept, and that differ in more than capitals or the way an accent is stored: characters, endings and device names
that Windows refuses are changed, a path stays under `LONGEST_PATH`; the entries point to the new name. An entry whose file is not in the export gets a name that no file here has, `... (missing)`, if its
own is taken, and gets the file once an export has it. A name that an entry here uses is taken too, also if its file is missing: so
no other file lands under it), a checked copy is kept as `backups/before-import-<when>.db` (with `...-update_templates.json` and `...-update_words.json`, each copied, compared with its original and written to the disk like the database, the backups folder too;
never pruned), the merge is done on another copy, checked against both originals, and put in place in one step. Email templates are
added after that; ours are never changed. `before-import-<when>-after.json` holds what was decided, and the templates, just after the import: to count
what an undo would take back.

**Rules.** A side *knows* a change if it has seen that number of that writer. Where a part of a row differs:
- a row from before the records has one identity per computer it was matched with. Its texts without a stamp are known only to a side that has ALL of
  them, as the text may have come with any;
- exactly one side knows the other's change: it saw that text and changed it. Its text is used, nobody is asked. (Except when it still
  has its own text from before the records: it saw the change in another row, deleted since, that turned out to be this one. Then it is asked.);
- two different texts that are both from before the records are always asked about (once): knowing the entry doesn't prove that the text was seen;
- otherwise the one saved later is used, by each computer's clock, and the other goes into `questions`. Without times (from before the records) a text wins
  from an empty one, then the longer one (not where the text names another entry: how much is written in that changes), then by a hash of both. So the winner depends
  only on what the question's `uid` is made of, or the two computers could each keep the other one's text in the same question;
- a part of an older row whose `base` is what the other side still holds: the changed one is used, nobody is asked. Not where two entries
  of one computer are joined: who changed one of them left the other as it was. If `base` is something else than the text from before the records that stands here,
  a program that doesn't record wrote this one since, and the other side never saw it: it is asked about;
- `position` and `done_attempt_id` follow the newer one without a question; a blank that loses is not asked about.

A row deleted there goes here only if the deletion is recorded and that side had seen everything in it and under it: every identity of the row, every
change, and every question that still waits here: a text, or whether a student is the same as another one (whichever of the two the question names first). So after two folders were converted separately, deletions carry over once each has imported the other. Otherwise it stays, with what
was deleted along with it. A decision made about a row that was then deleted there doesn't count here: the text waits as before, also if the row came back
there since. `swapped` doesn't count either, on whichever side, once the text it put away is the one in use after the import: the other side's version of the
question stands. The same question with another text waiting on each computer: the one that is in use needs no question, each other one goes on waiting, in a
question of its own if need be. A row never goes because of something from before the records. If a student deleted there turns out to be the same as one that is still there, what belonged
to the deleted one stays too.

**Copies.** Where nothing would be left of a row that is there more than once, because each computer deleted another copy, one copy stays, the same one on both,
and the preview says so. Copies: the same in every detail, under the same parents or parents that are copies; students while it is open whether they are the same one.
Who deletes all copies, or the last one knowing that it is the last, deletes the entry. Also copies: those that differ in ONE part of `merge.DETAILS` (a date,
title, length, subject, deadline ...) with the rest the same and a text of `merge.MAIN` in it (`created_at` is left out). The one with the smallest identity stays, and the
other one's detail waits in `questions`. `merge_check.NEARLY` is its own copy of the two lists, on purpose.

**When the check refuses** (`importing.Refused`), the merge is done once more with `careful`: no deletion counts, on either side, and every text that loses
waits in `questions`, also one that was typed over. That is checked too, and the person is told. Only if it fails as well is the import refused. The next import on
the other computer is an ordinary one, and both then hold the same.

**Known limits.** 1. An entry whose file is missing on both computers under the same name opens the other one's file if that one is put back by hand, and passes it on to a
third computer: the data holds only names, no size or checksum of a file, so nothing can tell them apart. 2. A text written by a program that doesn't record
(the app before 2026-12-07, another SQLite tool) into an entry that was made or already changed since the records began, and then typed over on the other
computer, goes without a question: nothing in the data says that it differs from what was recorded. 3. If an entry's file was away while
another computer imported it, and the entry is then deleted where the file is and comes back from there, it shows its file as missing: that computer only had the name. The file
itself stays in the folder.

Rows with different identities are matched by what they held when the records began, then by id, time and name, then by being the
same in every detail under the same student; subjects and tags by name, contacts by name and relationship. Students only by the first two;
the same name, or the same id and time, makes a question. Joining two rows makes one identity an alias of the other (one from
before the records stays, else the smaller one) and is never a deletion. "Two different students" is remembered; if they were joined on the other computer, the person is asked
before anything is imported.

Every choice comes out the same on both computers, and gets the same stamp (a `writers` row made from what was chosen between), so after each has imported
the other both hold the same. Our own row ids never change, and a new row never gets an id that was ever used here.

**Undo** puts `kept` back through the same steps, after keeping the data as it is (`before-undo-<when>.db`). **Use the other** (Differences) is
an ordinary change, and the text it replaces takes its place in `questions`. **Same student** joins on a copy, also checked (`before-joining-<when>.db`).

## Window row ids

Tree rows carry ids that the code parses back. Changing a prefix means
changing every place that reads it (all in `app.py`).

| Prefix | Means | Tree |
|---|---|---|
| `p<id>` | a problem | Practice checklist |
| `g<n>` | a section or topic group | Practice checklist |
| `q<id>` | a plan item | Up next |
| `hSession`, `hHomework` | the two headings | Up next |
| plain number | the database id of the row | every `widgets.Table` |
