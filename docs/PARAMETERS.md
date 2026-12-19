# Settings and fixed values

Every value someone might want to change, where it lives, and why it has
that value. "Why: not recorded" means the code and history give no reason;
it has not been guessed.

| Value | Now | Where | Why |
|---|---|---|---|
| Backups kept | 15 | `db.MAX_BACKUPS` | Why: not recorded. Copies from before a conversion, an import, an undo or a join don't count and are never removed |
| Import preview: lines per heading | 30 (names per kind: 6) | `importing.SHOWN`, `_by_kind` | A first import can add thousands of entries; deletions are always listed in full |
| Waiting for other programs while converting data | 5 s to get the data to itself, 6 s for the last step | `convert.BUSY_SECONDS`, `SWAP_SECONDS` | Long enough for a virus scanner or sync app to let go of the file; then it is refused with nothing changed |
| Waiting for a save in progress | 1 s | `unfinished.WAIT_SECONDS` | Only when a file of an unfinished save lies beside the data: another program may be saving at that moment |
| "Needs work" line | below 80% | `app._load_practice` (filter, and row colour), the filter's label `Needs work (<80%)` in `app._build_practice_tab`, and `README.md` | Why: not recorded. **Four copies**; a test checks the two code copies agree at exactly 80% |
| School year boundary | July 1 | `school.school_year_end`, `school._grad_end` (June 30 for a year-only date) | Stated in `school.py`: school years run July 1 – June 30 |
| Default tag list | Before Software | `db.DEFAULT_TAGS` | Asked for by the owner (2026-12-09). Added once to every data folder; the user edits it in the app |
| Problem-set subject choices | the subject list | `practice.set_fields` | Suggestions only; any text is accepted |
| Contact relationships | 9 choices | `contacts.RELATIONSHIPS` | Suggestions only; any text is accepted. "Student themself" is special: no name needed |
| Message channels | 6 names | `app.CHANNELS` | Suggestions only; any text is accepted |
| Default session length | 60 minutes | `app._add_meeting` | Why: not recorded |
| Default session start time | 5:00 PM today | `config.MEETING_TIME`; changed in Settings (`settings.json`) | The owner's meetings are almost always after 5 PM (2026-12-09) |
| Outline detection | 3+ assignment cells | `importers.parse_outline_csv` | Why: not recorded |
| Section detection | ALL CAPS, at most 3 words | `importers._is_section` | Matches the owner's tracking sheet (`MATH`, `READING`) |
| Mac font size shift | +3 points | `compat.ui_font` | Stated in `compat.py`: macOS draws the same size smaller; its normal UI text is 13 pt |
| Text colours | `#111111` on `#ffffff` / `#f7f7f7` | `compat.TEXT_FG`, `TEXT_BG`, `TEXT_BG_READONLY` | Stated in `compat.py`: keeps text readable in macOS dark mode |
| Word for several recipients, to start with | "Everyone" | `email_templates.EVERYONE` | The owner's word; changed in the Email templates window |
| Titles, endings and small last-name words in a contact's name | Mrs., Dr. …; Jr., PhD …; de, van … | `contacts.TITLES`, `AFTER_NAME`, `LAST_NAME_STARTS` | So `[Recipients]` never says "Hi Mrs." or half a last name |
| Notes tab: heading colour | `#d5e2f0` | `compat.HEADING_BG` | A light tint of the accent colour, so each session's box stands apart; dark text reads well on it |
| Main window size | opens at 1200×760 (never bigger than the screen); smallest size measured from its content | `app.OPENING_SIZE`, `window_fit.fit` | A typed-in minimum can be too big for a laptop or too small for the content (the Edit button was hidden) |
| Student list opening width | 380 px, draggable down to what its buttons need | `app.LEFT_PANE_WIDTH` | Roomy enough for the four columns |
| Rows a table asks for | 4 (it scrolls; shows more when the window is taller) | `app.SHORT_TABLE_ROWS`, `widgets.Table` | The window's smallest height follows controls, not how many rows could be shown |
| Rows a Practice table asks for | 1 (checklist, Up next), 1 (history) | `app.PRACTICE_TABLE_ROWS`, `HISTORY_ROWS` | Two tables sit above each other there; more rows would not fit a 1280x720 screen (the Back and Forward row above the pages took one row's height; was 2). They show more in a taller window |
| Margin inside a student's tab | 12 px at the sides, 6 px above and below | `app.TAB_PADDING` | A small screen is short, not narrow |
| Long student name | over 40 characters | `app.LONG_NAME` | Gets a smaller heading, so it doesn't fill the window with big lines |
| What a table / text box asks for sideways | 160 px / 20 characters, 3 lines | `window_fit.MIN_TABLE_WIDTH`, `MIN_TEXT_COLS`, `MIN_TEXT_ROWS` | Wider columns scroll sideways; a text box opens bigger (`ScrolledText.wanted`) when there is room |
| Screen room kept back | 20×50 px frame (Windows: of the monitor's work area); 40×100 px elsewhere | `window_fit.FRAME_ROOM`, `SCREEN_MARGIN` | Title bar, frame, taskbar / Dock and menu bar; a window's smallest size is capped to what remains |
| Divider thickness assumed | 10 px | `window_fit.SASH_ROOM` | At least what any system draws (about 5). Keeps a dragged divider from squeezing a pane by its own thickness |
| Wait before measuring again | 30 ms | `window_fit.REFIT_DELAY_MS` | Content often changes several times at once; measure once |
| Narrowest a wrapped label wraps | 60 px | `window_fit.MIN_WRAP` | Stops a one-letter-wide column |
| Window never limited below | 200 px | `window_fit.FLOOR` | Guards a screen size that cannot be read |
| Stat caption wrap | 90 px | `app.STAT_CAPTION_WRAP` | "assignments logged" wraps instead of widening the Overview |
| Version | 0.1.0 | `student_organizer/__init__.py` | Shown in Help → About and compared with the newest release by the updater. `tools/release.py` writes it; the release workflow refuses a tag that differs |
| Student time zones | 38 choices | `times.ZONES`, rules in `assets/timezones/` | Common zones. Bundled because Python on Windows has no rules of its own |
| Time zone check | every minute | `app.CLOCK_MS` | The student's clock shows minutes |
| Where updates come from | `main` on the clone's `origin` | `updates.BRANCH` | Finished, tested work only |
| Release files | `ExpSoftware-mac-arm64.zip`, `ExpSoftware-windows-x64.exe`, each with `<name>.sha256`; every release also carries the same bytes as `StudentOrganizer-mac-arm64.zip` / `StudentOrganizer-windows-x64.exe` (+ `.sha256`) for installed 0.2.2 / 0.3.0, which look for those names only | `release_update.MAC_ASSET`, `WINDOWS_ASSET`, `LEGACY_MAC_ASSET`, `LEGACY_WINDOWS_ASSET`, `build_mac.sh`, `build_exe.ps1`, `.github/workflows/release.yml` | Names the app looks for in a release (the legacy pair is only published, never asked for). **Four copies**; a test checks they agree |
| Public repo the app updates from | `jamostyn/ExpSoftware` | `release_update.REPO` | Where releases are published |
| Automatic update check | at most once a day, at start-up | `release_update.CHECK_EVERY_S` | GitHub allows 60 anonymous requests an hour; once a day is plenty. The button always checks |
| Update server wait | 20 seconds per request | `release_update.TIMEOUT_S` | A slow connection; after that, a plain message |
| Largest download accepted | 400 MB | `release_update.MAX_BYTES` | Far above a real build (about 12 MB); stops a runaway download |
| Hosts the updater will contact | exactly github.com and api.github.com, https on port 443, no user name; after a redirect also names under .githubusercontent.com | `web.HOSTS`, `web.DOWNLOAD_DOMAIN` | A release can't point the app at another server, and a look-alike name is refused |
| Empty working folder counts as left behind after | 60 seconds | `exchange.EMPTY_FOR` | A copy of the app that has only just made its folder is about to lock it |
| Built app's own check | 180 seconds | `release_install.SELF_TEST_TIMEOUT_S` | A one-file Windows program unpacks itself first |
| Helper waits for the app to quit | 60 seconds | `release_install.QUIT_TIMEOUT_S` | If the old app is still open (a form waiting?), nothing is swapped |
| Update time limit | 60 seconds per step | `updates.TIMEOUT_S` | A small download on a slow connection |
| Changes listed in an update | 10 | `update_button.MAX_LINES` | More would not fit in a message box |
| To-do deadline | a date, optional, hand-added to-dos only; typed `YYYY-MM-DD` or `M/D/YYYY` | `todos.parse_due` | The owner (2026-12-13): no time of day; automatic to-dos have none and sort after the dated ones |
| Update due | 14 days after the last parent message or update | `todos.MESSAGE_EVERY` | The owner (2026-12-10): an active student without a message sent within two weeks gets a to-do |
| Sessions worth an update | started in the last 30 days | `todos.UPDATE_WORTH` | The owner (2026-12-13): an update on older sessions is less use. Without such a session that no update covers (`sessions.without_update`) there is no update to-do |
| Contacts every student needs | a primary parent and a counselor, each with an email or phone | `contacts.REQUIRED_CONTACTS` | The owner (2026-12-10). Read from the contact's saved role; the counselor (or the parent) is not asked for when the student is marked *No counselor* (*No parent*); the pairing role -> mark is `contact_roles.ABSENT_MARKS`. Only the version 14 upgrade reads the relationship words (`contact_roles.PARENT_WORDS`, `COUNSELOR_WORDS`) |
| Phone number | country code 1 to 3 digits (starts at 1), number 10 digits, stored as `+1 (555) 123-4567` | `phone_format.DEFAULT_COUNTRY`, `COUNTRY_DIGITS`, `NUMBER_DIGITS` | The owner. A stored number is only changed when its boxes are edited |
| Form scroll area asks for | 200 px high | `scroll_body.ASK_HEIGHT` | Small enough that any form can shrink to a laptop screen; it opens at its content's height |
| Scroll area: room kept beside it | 80 px | `scroll_body.BESIDE_ROOM` | Its scrollbar and the window's padding, so a window with one still fits the screen |
| Scroll area: one wheel step | 20 px | `scroll_body.LINE_PIXELS` | About one line of text; also the trackpad pixels per step |
| Write update's lists ask for at most | 400 px wide | `email_update.LIST_WIDTH` | A long session title scrolls sideways instead of making the window's smallest size wider; the session panel needs room beside them |
| Write update's To and CC boxes ask for | 30 characters | `email_update.ADDRESS_WIDTH` | They stretch with the window; asking for 70 left no room for the session panel on a small Mac screen |
| Space around a tab's title | 6 px at the sides on a Mac, 14 on Windows; 6 above and below | `compat.TAB_TITLE_PADDING` | A student's six titles with their counts must fit beside the student list on a 1024-pixel Mac screen |
| Space inside a tabbed area | Mac: 10 px at the sides, 8 above, 17 below; Windows: the system's own | `compat.TABBED_AREA_PADDING` | The Mac's own is 18 at the sides, twice (tabs inside tabs) |
| Extra width of a format button (B, I, ...) | Mac: none; Windows: 2 characters | `compat.SMALL_BUTTON_EXTRA` | A Mac button's frame already adds about 40 px; seven of them made the message form too wide for the session panel beside it |
| Room a side panel is given when its window opens | 380 px (as far as the screen allows; the divider moves) | `window_fit.SIDE_PANEL_WANTS` | Write update and the parent message form open wider by this much for the session panel; the panel itself asks for little |
| Places Back remembers | 200 | `history.LIMIT` | Why: not recorded; the oldest are forgotten first |
| AI summary due | 2 hours after a session ends | `sessions.SUMMARY_DELAY` | The owner: AI notes arrive about two hours after a session (2026-12-09). Sets the *Needs AI summary* flag |
| Assumed session length | 60 minutes | `sessions.DEFAULT_LENGTH_MIN` | For a session logged with no length, to find when it ended; matches the new-session default |
| Address separator | `; ` | `update_recipients.ADDRESS_SEPARATOR` | What Outlook puts between addresses, so a pasted line splits into separate recipients |
| Notes PDF page | US Letter, 3/4 inch margins, body 10.5 pt | `pdf.PAGE_W`/`PAGE_H`, `notes_pdf.MARGIN`, `BODY_PT` | Letter is the US paper size; summaries keep their own sizes |
| Database version | 16 | `db.SCHEMA_VERSION` | Bump on every table change (see `CHANGE_PROTOCOL.md`) |
| Formatted text sizes | 6–72 pt; A+/A− steps 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 72 | `rich_text.SIZE_STEPS` (shared part) | Sizes as on Windows (10 = body); the box adds the Mac shift. Steps are the usual word-processor list |
| Largest pasted space above/below a paragraph | 72 pt | `rich_text.MAX_SPACE` (shared part) | Stops a broken page from pushing text far apart |
| List indent | 18 pt per level, wrapped lines 10 pt further | `rich_text.INDENT_PT`, shared `rich_box.HANGING_PT` | Wrapped lines of a bullet line up after the bullet |
| "Copied" note under a formatted box or a table | 1.5 s, light yellow `#fff6bf` with the normal text colour | `widgets.NOTE_MS`, `NOTE_BG` | Long enough to read, short enough not to linger; its line exists only while it shows, so no box needs more height |
| Table copy format (boxes and tables) | Word or Google Docs (`document`); other choices only in dev mode; *Copy email* always uses the email format | shared `rich_tables.DEFAULT_COPY_FORMAT` (`table_copy.py`); dev: `settings.json` `dev.table_copy_format` | The owner pastes into documents and emails most; Word, Pages and Docs all read it |
| Clipboard read time limit (Mac) | 3 seconds | shared `clipboard.TIMEOUT_S` | Reading runs a small macOS helper; if it hangs, paste falls back to plain text |

## Test-only settings

| Setting | Value | Where | Why |
|---|---|---|---|
| Stuck-test limit | 120 seconds for each test | `tests/__init__.py` (`STUCK_AFTER_S`) | Stops a hung test and prints where. Per test, not per run: the whole run takes 40 to 105 seconds on GitHub's Windows machines, and slow ones went over 120. GitHub's own limit caps the run: 10 minutes for the tests (`tests.yml`), then 3 to report where they were |
| Window must settle within | 5 seconds | `tests/window_checks.py` (`LAYOUT_LIMIT_S`) | A window still changing size after that has parts that keep resizing each other, or is far too slow; the failure says which |
| A part is in a loop | after going back 5 times to a size it had before | `tests/window_checks.py` (`LOOP_RETURNS`) | Only words the failure message; wrapping and measuring again can go back once or twice |
| Width to spare in the main window | 40 px, with three-digit counts in the titles | `tests/test_shown_windows.py` (`ROOM_TO_SPARE`) | So the next longer title doesn't push the window past a small Mac screen |

No switches: tests run with the window hidden, except `tests/test_shown_windows.py`, which shows windows and runs only
where `GITHUB_ACTIONS` is set (GitHub's machines). The tests redirect the settings folder to a throwaway location in
`tests/__init__.py`.

## Notes page (notes_tab.py)
- `SAVE_MS` 300: typing in the field is saved this long after it stops, so a crash loses at most that. `FIELD_LINES` 4: the field is at least this many lines tall (blank lines under the text, never saved). The page is put at the bottom for the first 500 ms after it is made, because Tk finishes laying out lines later than it inserts them.
