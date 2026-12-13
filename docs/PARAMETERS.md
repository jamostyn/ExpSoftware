# Settings and fixed values

Every value someone might want to change, where it lives, and why it has
that value. "Why: not recorded" means the code and history give no reason;
it has not been guessed.

| Value | Now | Where | Why |
|---|---|---|---|
| Backups kept | 15 | `db.MAX_BACKUPS` | Why: not recorded |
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
| Main window size | 1200×760, minimum 900×560 | `app.App.__init__` | Why: not recorded |
| Version | 0.1.0 | `student_organizer/__init__.py` | Shown in Help → About and compared with the newest release by the updater. `tools/release.py` writes it; the release workflow refuses a tag that differs |
| Student time zones | 38 choices | `times.ZONES`, rules in `assets/timezones/` | Common zones. Bundled because Python on Windows has no rules of its own |
| Time zone check | every minute | `app.CLOCK_MS` | The student's clock shows minutes |
| Where updates come from | `main` on the clone's `origin` | `updates.BRANCH` | Finished, tested work only |
| Release files | `ExpSoftware-mac-arm64.zip`, `ExpSoftware-windows-x64.exe`, each with `<name>.sha256`; every release also carries the same bytes as `StudentOrganizer-mac-arm64.zip` / `StudentOrganizer-windows-x64.exe` (+ `.sha256`) for installed 0.2.2 / 0.3.0, which look for those names only | `release_update.MAC_ASSET`, `WINDOWS_ASSET`, `LEGACY_MAC_ASSET`, `LEGACY_WINDOWS_ASSET`, `build_mac.sh`, `build_exe.ps1`, `.github/workflows/release.yml` | Names the app looks for in a release (the legacy pair is only published, never asked for). **Four copies**; a test checks they agree |
| Public repo the app updates from | `jamostyn/ExpSoftware` | `release_update.REPO` | Where releases are published |
| Automatic update check | at most once a day, at start-up | `release_update.CHECK_EVERY_S` | GitHub allows 60 anonymous requests an hour; once a day is plenty. The button always checks |
| Update server wait | 20 seconds per request | `release_update.TIMEOUT_S` | A slow connection; after that, a plain message |
| Largest download accepted | 400 MB | `release_update.MAX_BYTES` | Far above a real build (about 12 MB); stops a runaway download |
| Hosts the updater will contact | github.com, githubusercontent.com, https only | `release_update.TRUSTED_HOSTS` | A release can't point the app at another server |
| Built app's own check | 180 seconds | `release_install.SELF_TEST_TIMEOUT_S` | A one-file Windows program unpacks itself first |
| Helper waits for the app to quit | 60 seconds | `release_install.QUIT_TIMEOUT_S` | If the old app is still open (a form waiting?), nothing is swapped |
| Update time limit | 60 seconds per step | `updates.TIMEOUT_S` | A small download on a slow connection |
| Changes listed in an update | 10 | `update_button.MAX_LINES` | More would not fit in a message box |
| Update due | 14 days after the last parent message | `todos.MESSAGE_EVERY` | The owner (2026-12-10): an active student without a message sent within two weeks gets a to-do |
| Contacts every student needs | a parent and a counselor, each with an email or phone | `contacts.REQUIRED_CONTACTS` | The owner (2026-12-10). Matched by words in the typed relationship, so variants count |
| AI summary due | 2 hours after a session ends | `sessions.SUMMARY_DELAY` | The owner: AI notes arrive about two hours after a session (2026-12-09). Sets the *Needs AI summary* flag |
| Assumed session length | 60 minutes | `sessions.DEFAULT_LENGTH_MIN` | For a session logged with no length, to find when it ended; matches the new-session default |
| Address separator | `; ` | `contacts.ADDRESS_SEPARATOR` | What Outlook puts between addresses, so a pasted line splits into separate recipients |
| Notes PDF page | US Letter, 3/4 inch margins, body 10.5 pt | `pdf.PAGE_W`/`PAGE_H`, `notes_pdf.MARGIN`, `BODY_PT` | Letter is the US paper size; summaries keep their own sizes |
| Database version | 12 | `db.SCHEMA_VERSION` | Bump on every table change (see `CHANGE_PROTOCOL.md`) |
| Formatted text sizes | 6–72 pt; A+/A− steps 8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 36, 48, 72 | `richtext.MIN_SIZE`, `MAX_SIZE`, `SIZE_STEPS` | Sizes as on Windows (10 = body); the box adds the Mac shift. Steps are the usual word-processor list |
| Largest pasted space above/below a paragraph | 72 pt | `richtext.MAX_SPACE` | Stops a broken page from pushing text far apart |
| List indent | 18 pt per level, wrapped lines 10 pt further | `rich_box.INDENT_PT`, `HANGING_PT` | Wrapped lines of a bullet line up after the bullet |
| Clipboard read time limit (Mac) | 3 seconds | `compat.CLIPBOARD_TIMEOUT_S` | Reading runs a small macOS helper; if it hangs, paste falls back to plain text |

## Test-only settings

| Setting | Value | Where | Why |
|---|---|---|---|
| Stuck-test limit | 120 seconds for each test | `tests/__init__.py` (`STUCK_AFTER_S`) | Stops a hung test and prints where. Per test, not per run: the whole run takes 40 to 105 seconds on GitHub's Windows machines, and slow ones went over 120. GitHub's own limit caps the run |

No switches: every test runs with the window hidden, so there is nothing to turn on
or off. The tests redirect the settings folder to a throwaway location in
`tests/__init__.py`.
