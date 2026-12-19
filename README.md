# ExpSoftware

A desktop app for Windows and macOS for keeping track of tutoring clients:

1. **Sessions**: when you met, how long, the focus, and the AI summary. Pasting keeps the
   formatting (fonts, sizes, bold, lists, spacing, tables, links); notes, messages, update emails and their
   templates, problems and practice notes can be formatted too. Any list copies as a table (Cmd/Ctrl+C or right-click).
2. **Parent messages**: what you sent, to whom, how (email/text/call) and when.
   **Write update** puts together an update email in your own template, with the chosen
   sessions' AI summaries in one PDF.
3. **Practice assignments**: a checklist of assignments per student, showing when each
   was done, whether it was homework or in session, and how they did.
4. **To-do list**: your own to-dos plus automatic ones (an update due, a missing contact,
   an overdue AI summary) for all students in one place.

It's pure Python with no extra packages to install (it uses Tkinter and SQLite, which come with Python).

## Where the data lives

The first time you open the app, it asks you to **choose a data folder**. Everything about your
students goes in that folder and nowhere else:

```
<your data folder>/
    organizer.db        all students, sessions, messages, problems and attempts
    problem_files/      copies of every problem file you upload
    backups/            automatic copy of organizer.db each time the app opens (newest 15 kept), and
                        before-v<number>.db / before-import-<when>.db: your data as it was before a new version
                        converted it, or before an import (kept for good)
    updates/<student>/  the notes PDF of every update written (Write update)
    update_templates.json your update email templates
    update_words.json   your word for several recipients in those emails
    in-use.json         which computer has the app open right now (removed on closing)
```

The program folder (this one) never holds student data. The only other thing the app writes is
a small `settings.json` that remembers the data folder's path. It lives in
`%APPDATA%\StudentOrganizer` on Windows and `~/Library/Application Support/StudentOrganizer`
on a Mac. The folder keeps the app's old name on purpose: that is how an app renamed to ExpSoftware
still finds your data. Don't rename it.
To switch folders, open **Settings** (**File → Settings…**, or **Settings…** in the app menu / Cmd+, on a
Mac) and click **Change…**. **File → Change data folder…** does the same. If you pick a folder that already has an
`organizer.db`, the app opens it.

Settings also sets the **start time of a new session** (5:00 PM to begin with). It is kept on each
computer, so set it on both if you change it.

**Using two computers (Windows or Mac):** each computer keeps all the data in its own folder, and you carry a file between them.

1. On the computer you worked on: **File → Export data…**. It makes one file with everything in it. The file has no password, so
   anyone who gets it can read it.
2. Bring the file to the other computer, for example with a USB stick, and update the app there if it is older.
3. There: **File → Import data…**. A window lists what would be added, changed and deleted. Nothing changes until you click
   *Import*.
4. Delete the file.

What you changed on either computer since last time comes together:

- If the same box was changed on both, the one saved later is used (by each computer's clock), and the other text is kept. Look at the two side by
  side under **File → Differences to look at…** whenever you like, and keep the one in use or use the other.
- What you deleted on one is deleted on the other, unless it holds something there that this computer had not seen yet: something added or changed, or a text still
  waiting under *Differences to look at*. It then stays, and is listed. Tick *Delete nothing here* to keep it.
- If an entry is there twice and each computer deleted a different copy, one stays, and the list says so. The two may differ in one detail (the date, title,
  length, subject ...): the detail of the other one is then under *Differences to look at*.
- The app checks the combined data before using it. If something is missing, it combines again without deleting anything, puts every text that differs under
  *Differences to look at*, and tells you.
- If the app can't tell whether two students are the same person, it keeps both and asks you under *Differences to look at*. You can also delete one of
  the two; that counts on the other computer as well.
- **File → Undo last import…** puts back your data as it was before the import, together with everything changed, added or decided since,
  email templates included.
- Export says which files are not in the file, if any. On the other computer such a file shows as missing until it comes with a later export.

The first time, if the other computer has no data yet: choose an empty folder there, then import. If both already have data, import works too;
entries from before this version are matched by what is in them, and whatever is doubtful is kept and asked about. Import once in each
direction: before that, the app can't be sure that what you delete on one computer may go on the other, and keeps it.

Your data from before each import stays in the backups folder (`before-import-…`). Don't let two computers use one shared or synced
folder: changes made on one can be lost. If the app finds that another computer has the folder open, it warns you and asks first.

## Development copy (updates itself)

For the owner's own computers. The program folder is a copy of the GitHub project, and
**Check for updates** (bottom right of the window, or in the Help menu) fetches whatever is newest on
its `main` branch. If there is something new, it lists the changes and offers to restart and apply
them. If the new version can't start on that computer, the old one is put back.

**Set up a Mac** (Python with Tkinter needed, see below). In Terminal:

```
git clone https://github.com/jamostyn/ExpSoftware.git "$HOME/ExpSoftware"
```

Then double-click `ExpSoftware.command` in the new `ExpSoftware` folder in your home
folder.

**Set up a PC.** Install Python from [python.org](https://www.python.org/downloads/) and Git from
[git-scm.com](https://git-scm.com/download/win), open a new PowerShell window, and run:

```
git clone https://github.com/jamostyn/ExpSoftware.git "$HOME\ExpSoftware"
powershell -ExecutionPolicy Bypass -File "$HOME\ExpSoftware\install_shortcuts.ps1"
```

Git asks you to sign in to GitHub the first time and remembers it. Being signed in on the GitHub
website alone is not enough.

- Use this folder only for running the app. A folder where features are being built won't update
  itself, so that unfinished work is never overwritten.
- Update both computers. If one has newer data than its app understands, the app says so and leaves
  the data alone until you update it.
- If the app ever won't open, run `git pull` in the folder.
- Help → About shows which version a computer has.

Packaged apps update themselves too, from published releases (see "Install the app" below).

## Install the app (no Python needed)

Each release on <https://github.com/jamostyn/ExpSoftware/releases> has two downloads (each also appears under its old name, `StudentOrganizer-...`, the same
file, because copies of the app from before the rename look for that name):

- **Mac (Apple chip, M1 or newer):** `ExpSoftware-mac-arm64.zip`. Open the zip, drag
  **ExpSoftware** into **Applications**, and open it from there. Intel Macs are not supported.
  **The first time**, macOS says it can't check the app, because it isn't signed (signing costs money).
  Right-click the app, choose **Open**, then **Open** again. After that it opens normally.
  If it still refuses: System Settings > Privacy & Security > scroll down > **Open Anyway**.
- **Windows:** `ExpSoftware-windows-x64.exe`. Save it somewhere you keep (for example
  `Documents\ExpSoftware`) and double-click it. Windows SmartScreen may say "unknown publisher"
  (also because it isn't signed): click **More info**, then **Run anyway**.

**How updates work.** When the app opens it looks (at most once a day) at the newest release on
GitHub. If it is newer than the one you have, it lists what's new and asks. On OK it downloads the
new version, checks that it arrived intact (size and SHA-256 checksum published with the release), tests
it, then closes, swaps itself and opens again. The old version is kept next to it with `.previous`
added to its name, and put back if the new one doesn't work (the app then tells you). **Check for
updates** (bottom right, or Help) checks right away. With no internet it says so and carries on.
Your data lives in the data folder you chose and is never touched by an update. The app must sit
somewhere you can change (on a Mac: Applications, and opened from there, not from Downloads).
An app installed before the rename keeps its file name when it updates (a Mac's stays
`Student Organizer.app`, a Windows one keeps whatever name you gave the file), and shows ExpSoftware
inside. To get the new file name, download the new release and replace the old copy by hand.

## Running it on Windows

Needs Python 3.10 or newer from [python.org](https://www.python.org/downloads/).

**Quickest:** double-click `ExpSoftware.pyw`.

**Like a normal app (Start menu + Desktop icon):** right-click `install_shortcuts.ps1` →
*Run with PowerShell*, or run:

```
powershell -ExecutionPolicy Bypass -File install_shortcuts.ps1
```

After that, search "ExpSoftware" in the Start menu (a shortcut made under the old name is replaced). You can right-click the result to pin it to
the taskbar.

**Build the standalone .exe yourself** (the releases above are built the same way by GitHub; installs PyInstaller into `.venv-build`):

```
powershell -ExecutionPolicy Bypass -File build_exe.ps1
```

This builds the single file `dist\ExpSoftware.exe`, checks it starts, and points the shortcuts at it.

## Running it on a Mac

Needs Python 3.10 or newer **with Tkinter**. The installer from
[python.org](https://www.python.org/downloads/) includes it. With Homebrew, run
`brew install python python-tk`. (The Python that comes with Xcode's command-line tools has an
old Tk and isn't recommended.)

**Quickest**, from Terminal in this folder:

```
python3 run.py
```

**Double-click from Finder:** make the launcher runnable once, then double-click
`ExpSoftware.command` (a file called `Student Organizer.command` is kept next to it, only to pass
on to it for old aliases):

```
chmod +x "ExpSoftware.command"
```

The Terminal window that appears closes by itself after a few seconds, once the app is running.
If the app can't start, the window stays open and shows why.

**Like a normal Mac app:** build `ExpSoftware.app`, then drag it from `dist` into
Applications:

```
bash build_mac.sh
```

The first time you open the built app, macOS may say it's from an unidentified developer.
Right-click the app and choose *Open* to allow it.

On a Mac the shortcuts use Cmd where Windows uses Ctrl, and right-click also works as
Control-click.

## Using it

- **Windows and menus**: no window can be made so small that a button or box is hidden or overlaps
  another; the smallest size follows what is inside (and never exceeds the screen: long text wraps or
  scrolls). The row of tabs under a student's name (Overview, Sessions, Notes, Parent messages, Practice, To-do) is
  only about that student; the page above it switches between *Students* and *To-do*, which covers all
  students and does not change when you pick a student. Menus follow the same split: **File**,
  **All students** (new student, subject and tag lists, problem library, email templates),
  **Selected student** (edit, log, write update, delete) and **Help**.

- **Students**: *+ New student* (Ctrl+N, or Cmd+N on a Mac). Untick *Active student* to hide someone without
  deleting their history. Use *Show inactive students* to see them again.
- **First name, Last name and the student's own email**: the student form has a box for each. First
  name is required; leave Last name empty for a one-word name. The email box is the email of the
  "Student themself" contact (see below), so it is the same address the update emails use. Students saved
  before this were split automatically (first word = first name, the rest = last name); correct any
  split in the form. If you change the email box and that contact in the same form to different
  addresses, the app asks you to change only one.
- **Preferred name** (optional): shown in brackets after the student's name, and found by the
  search box.
- **Contacts** on the student form: a **Primary parent** box (relationship, name, email, phone), a
  **Counselor** box (name, email, phone, and a *No counselor* tick for students who have none; the Primary parent box has a *No parent* tick the same way), and
  an **Other contacts** list (*Add contact…*) for second and further parents and anyone else; choose
  the relationship or type your own, or choose *Student themself* for the student's own email or
  phone. Ticking *No counselor* (or *No parent*) greys that section's boxes out but keeps what was typed in them; a missing counselor and a missing parent are flagged separately, and Write update starts with nobody in To when *No parent* is ticked.
  Contacts show on the Overview tab, and the search box finds students by a contact's name. Every
  student should have a primary parent and a counselor, each with an email or phone; until they do
  (unless *No counselor* or *No parent* is ticked for the missing one), the student list shows ⚠ next to them, their header says
  what's missing and the to-do list has an item. Nothing stops you saving without them.
  Phones are a country code (digits, starts at +1) and a ten-digit number that shows
  (555) 123-4567 as you type; you can paste "+1 555-123-4567". An older number that isn't clearly
  ten digits (an extension, a note) is shown as *Saved as: …* and kept exactly unless you type a new
  number or click *Remove saved phone*. The student form scrolls when the screen is small; *Save* and *Cancel* stay in view.
- **All to-dos** page (the tab beside *Students*, above the student's own tabs): everything that needs doing, for all active students, and to-dos about nobody. An inactive student's to-dos stay on their own To-do tab only, and come back here when the student is active again. Each student also has a **To-do** tab (the last of their own tabs) showing just theirs; it is the same list, so a change in one shows in the other. *Selected student → Add to-do…* and *All students → Add to-do (any student)…* add one from the menus. On the student's tab *+ Add to-do* is about that student without asking. Automatic to-dos appear by
  themselves for active students and go away once done: *Send an update* when no parent message
  or update has gone out for two weeks and there was a session in the last 30 days that none has covered
  (sessions in an update, or held before the latest message or update, are covered; double-click it to go to that student's Parent messages tab),
  *Add a … contact* (opens the student's form), and *Add the AI summary* for sessions flagged
  *Needs AI summary* (opens that session). *+ Add to-do* adds your own, optionally about a
  student (the selected one is filled in); *Done* ticks it off, *Show done* shows ticked ones
  again. Your own to-dos can have a **Due** date (typed as `2026-12-31` or `12/31/2026`, or picked with *Calendar…*; *Clear* removes it; empty means no deadline). Lists put the soonest deadline first, then your own to-dos with none, then automatic ones, then ticked-off ones; late ones read *Overdue · Dec 10* and ones due today *Today*. The tab's title shows how many are left and how many are overdue, e.g. *To-do (3, 1 overdue)*. A list is redone each time it is shown, so a to-do that turns overdue at midnight shows so the next time you open the list.
- **Graduation date**: enter it on the student form as `2028`, `June 2028`, `6/2028` or
  `6/10/2028`. The app works out their year in school (Freshman, Sophomore, Junior, Senior,
  middle-school grades, or Graduated) and shows it next to the box as you type, in the student
  list, under their name, and on the Overview tab. It updates by itself each school year
  (school years run July 1 to June 30).
- **Subjects**: the list starts empty; add the subjects you tutor. Tick every subject you tutor the student in on their New/Edit form. Click
  *Edit list…* there (or use **All students → Subject list…**) to add, rename, reorder or
  delete subjects. Renaming a subject updates every student who has it. The box under the
  search bar shows only the students in one subject.
- **Tags**: labels of your own for students. The list starts with *Before Software*. Tick tags on
  a student's New/Edit form; *Edit list…* there (or **All students → Tag list…**) adds, renames,
  reorders or deletes them. The second box under the search bar shows only students with one tag.
- **Sessions tab**: *+ Log session* (Ctrl+M). Paste the AI summary with *Paste from clipboard*.
  Double-click a session to edit it. A session's **Subject** is filled in for you when the
  student has one subject; with several, you choose (the form won't save without one).
  Unticking a subject on a student only means they no longer take it: past sessions keep it.
  The *Status* column says **Upcoming** for a session that
  hasn't started and **Needs AI summary** once a session ended over two hours ago with no summary.
- **Notes tab** (each student's own tabs, after *Sessions*): one scrolling page of everything written about the
  student, oldest first. Each session that has an AI summary or notes of yours is a chunk headed with its date, time,
  subject and title, showing the whole summary and notes with their formatting (all of it can be selected and copied);
  *Go to AI summary* opens that session on the Sessions tab, *Edit session* opens the session form. At the bottom is a
  box where you just start typing; it is saved as you type. When the next session is recorded, what you typed becomes
  its own chunk (headed *Notes written* and the day) just above that session, and the box is empty again. The page
  opens at the bottom, in the box. The tab's title counts the chunks, e.g. *Notes (12)*.
- **Back and Forward** (top left of the main window; Cmd+[ and Cmd+] on a Mac, Alt+Left and Alt+Right on
  Windows): retrace where you were, like a browser: the page (Students or All to-dos), the student, the
  student's tab, and the session a jump showed. Opening a to-do and *Go to AI summary* are steps you can go
  Back from. Going somewhere new after Back drops the old Forward steps. Typing in the search box or a list
  reloading adds no steps; students or sessions you have since deleted are skipped. The buttons only move;
  they never change or save anything.
- **Write update** (Sessions tab, or **Selected student → Write update…**): tick the sessions to include
  (those since your last update start ticked; upcoming ones are not offered), choose for each contact with an email whether they
  are in **To**, in **CC** or not included (the primary parent starts in To), and write your update in
  your own words. *Write update* then gives you the To addresses and the CC addresses as two
  separate lines (an empty CC is greyed), and the finished email (formatted like your update and template), each with its own *Copy* button for pasting into Outlook (*Copy email* keeps the formatting), and saves a PDF of the sessions' AI
  summaries (contents page first, one section per session) in `updates/<student>/` in the data
  folder, ready to attach. It is also logged under Parent messages unless you untick that.
  At the right of the window, while you write and while you edit the finished email, a panel shows one
  session's AI summary and your own notes (read-only, can be copied): click a session's name in the list
  to read it there (ticking is separate, so reading never changes what is included), or use *Previous* /
  *Next*. The same panel is beside the form when you edit a parent message. The divider can be moved.
  Pick which template to use in the window. Write templates in **All students → Email
  templates…** (or *Email templates…* in the window): add as many as you like, each with a name.
  Buttons insert the slots that get filled in for each email: `[Recipients]` (the first name when exactly
  one person is in To, or title and last name for "Mrs. Lee"; otherwise the *Word for several recipients*
  set in the same window for all templates, "Everyone" to start with; CC doesn't count), `[Preferred name]` (first name if
  none), `[First name]`, `[Last name]`, `[Full name]`, `[Sessions]` (the dates, each with the session's
  subject, e.g. "Dec 1 (Subject A) and Dec 8 (Subject B)") and `[My update]`. Templates are kept in your data folder, not with the
  program, so they never reach GitHub.
- **Parent messages tab**: *+ Log parent message* (Ctrl+P). The *To* box suggests the names,
  emails and phones of the student's contacts.
- **Practice tab**: a checklist of every assignment for the selected student, grouped
  Section → Topic → assignment (Easy 1, Medium 2…). Each topic and section shows "x/y done"
  and the average score.
  - First time: open **All students → Problem library…** → *Upload problem file…* and choose your
    assignment sheet (CSV). Only the first column is read. Any score columns in the sheet are
    ignored.
  - Double-click an assignment (or select it and click *+ Log completion*) to record:
    the date, **Homework** or **In session**, number of questions, and
    **questions missed** (homework) or **needed review** (session). The score is worked out for you.
  - Green rows scored 80% or better and orange rows scored below 80%. *Show* filters to
    *Not done yet*, *Done*, or *Needs work*.
  - **Planning**: select an assignment and click *+ Next session* or *+ Homework* (or
    right-click it). It goes into the **Up next** panel on the right, numbered in order. Use
    ↑/↓ to reorder and *Remove* to drop it. The checklist's *Planned* column shows
    "Session #2", "HW #1", and so on, and *Show → Planned* lists only planned items.
  - Double-click an Up next item (or click *Done…*) to log it. The form starts on In session or
    Homework to match how you planned it. When you save, the item leaves Up next by itself,
    and logging the same assignment from the checklist clears it too.
  - The Overview tab shows what's up next for the student.
  - Redoing an assignment adds another entry ("✓ Done ×2"). The list shows the latest one and
    the History panel underneath shows them all (double-click a history entry to edit it).
- **Dates and times** (sessions, parent messages and completed assignments): click the date to
  choose it from a calendar, type the time (`4:30`) and pick AM or PM. Typing `4:30 pm` or `16:30`
  moves the AM/PM choice for you. A time the app can't read, or one that contradicts the AM/PM
  choice, can't be saved; what you typed is left as it is for you to fix.
- **Your time zone** is the computer's, shown at the bottom of the window. The app checks it every
  minute (not while a form is open). When it changes, every time on screen changes with it: a
  session logged at 4:30 PM in New York shows as 13:30 in Los Angeles.
- **A student's time zone** (optional): choose it on the student form. The Overview tab then shows
  their time now, and the Sessions tab shows each session in their time as well as yours.
- **Times saved before time zones were added** are taken to be in the zone of the computer that
  first opens the data folder with this version. Update every computer that shares the folder.
- Click any column header to sort by it.

## Practice-problem files (scaffold)

`student_organizer/importers.py` handles reading uploaded files into problems. Right now it reads:

- **Outline CSV** (an assignment tracking sheet). The first column has a section in caps (`MATH`,
  `READING`), then topic names, each followed by `Easy 1`, `Medium 2`, `Hard 3`, etc.
- **CSV** with a header row. It recognises columns such as `Number`/`#`, `Question`/`Prompt`,
  `Answer`/`Solution`, `Topic`/`Skill`, `Difficulty`/`Level`.
- **TXT**, one problem per line.

Any other file type (PDF, Word, etc.) is still uploaded and saved, and you can add its problems by
hand. Once the real problem-file format is settled, add a parser to `PARSERS` in `importers.py`.
Nothing else needs to change.

## Project layout

```
run.py                      start the app on any system (python run.py)
ExpSoftware.pyw             Windows launcher (no console window)
ExpSoftware.command         Mac launcher (double-click in Finder)
Student Organizer.pyw/.command   old launcher names, kept only to pass on to the two above
install_shortcuts.ps1       Windows: Start menu + Desktop shortcuts
build_app.spec              the build definition both scripts run (also puts the licence texts in the apps)
build_exe.ps1               Windows: builds the standalone .exe (and the release files)
build_mac.sh                Mac: builds ExpSoftware.app (and the release zips)
requirements-build.txt      the pinned build tools
THIRD_PARTY_NOTICES.md      what the apps bundle and under which licences (texts in licenses/)
CHANGELOG.md                what changed in each release (shown in the app as What's new)
assets/                     app.ico (Windows), app.icns + app.png (Mac)
                            regenerate with: python tools/make_icon.py
    timezones/              time zone rules, copied by tools/update_timezones.py
student_organizer/
    app.py                  main window
    db.py                   SQLite storage, schema, upgrades, backups
    convert.py              converting older data: checked copy, compare, switch in one step
    recording.py            who is who and what changed, recorded by the database itself
    exchange_window.py      the windows for export, import, differences and undo
    exchange.py             the export file: everything in a data folder in one checked file
    merge.py, merge_data.py    combining two computers' data
    merge_check.py          checking the combined data separately
    importing.py            the steps of an import, undoing it, what is left to decide
    unfinished.py           an unfinished save found beside the data: keep, repair, leave out or ask
    practice.py             problem library + log-completion dialog
    updates.py              updates for a development copy (git); picks the right updater
    release_update.py       updates for the packaged app: find, download, check
    web.py                  which addresses the updater may contact (GitHub only, https)
    release_install.py      swapping the new version in, backup and roll back
    selftest.py             --self-test, the headless check of a built app
    update_button.py        the Check for updates button
    importers.py            problem-file parsers (extend here)
    school.py               graduation date -> year in school
    name_lists.py           subject list and tag list editor
    datepicker.py           pop-up calendar, typed time, AM/PM
    times.py                stored times, typed times and time zones
    contacts.py             associated contacts: roles, checks and wording
    contact_form.py         the contact boxes on the student form
    contact_roles.py        primary parent / counselor marks
    student_form.py         the student form's boxes and what is saved
    phone_format.py, phone_box.py   phone numbers: typing, storing, the two boxes
    update_recipients.py    who an update goes to (To / CC)
    scroll_body.py          the scrolling area of a long form
    widgets.py              shared UI pieces
    settings_dialog.py      the Settings window
    in_use.py               notices the data is open on another computer
    compat.py               everything that differs between Windows and Mac
    config.py               remembers the data folder path
tests/                      automatic checks: python3 -m unittest discover -s tests -t .
docs/                       how the code is organised, data formats, known issues
```
