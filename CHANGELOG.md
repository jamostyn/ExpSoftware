# Changelog

What changed in each release. The newest section's lines appear in the app as "What's new" when an
update is offered, so write them for the owner, not for programmers. Each release needs a section
here before the release script will run.

## [Unreleased]

## [0.6.0] - 2026-12-19
- **Trackpad two-finger scrolling now works in every list, text box and form on the Mac.** It moves the Notes page,
  tables, drop-down lists and long forms as the mouse wheel does.
- **"Color" is spelled the American way** in everything the app shows and in the documents.

## [0.5.0] - 2026-12-18
- **Formatting in more places.** Practice notes (a problem set's notes and a logged assignment's notes), the problem
  text, email templates and both boxes of Write update (your update and the finished email) keep bold, lists, tables
  and links. Bold, lists and tables you put in your update or template reach the email. Small boxes, like a problem's
  answer, stay plain.
- **Pasting a table asks how to paste it.** Paste a table (from Word, Google Docs, Excel, a web page) into a formatted
  box and the app asks once: keep it as a table, as tab-separated text, or as plain text. Tables keep their columns
  lined up and a shaded heading row. A cell with line breaks becomes one line. In a small plain box the table goes in
  as lines of tab-separated text.
- **Lists and tables copy as real tables.** In any list (students, sessions, messages, to-dos, the problem library and
  so on), Cmd+C (Ctrl+C on Windows) copies the selected row, and a right-click offers *Copy row* and *Copy whole
  table* (with the column headings). They paste as a table into Word, Excel or an email.
- **Copying keeps formatting.** Cmd+C (Ctrl+C on Windows) in a formatted box copies the bold, lists and tables too,
  and a short "Copied" note says it worked. *Copy email* copies the email with its formatting, so it pastes formatted
  into Outlook or Gmail.
- **Update every computer before moving data between them.** This changes the data format, and tables and links are
  new kinds of formatting: an older version of the app still shows all the text, but if it saves that note or
  message again, the table layout and links are lost (the words stay). Your data is converted when you first open it,
  after a checked copy is kept in the backups folder.

## [0.4.0] - 2026-12-18
- **One notes page per student.** A student's Notes page is now one scrolling page with every session's summary and notes, oldest first. Type at the bottom at any time: it saves as you type, and becomes its own dated part when the next session is recorded. This changes the data format: update the app on every computer before moving data between them.
- **Take notes while reading your other sessions.** On the Sessions tab, *Take notes…* (also in the Selected student
  menu) opens a separate notes window for the selected session. The main window stays usable behind it. Your notes are
  saved by themselves a second after you stop typing, when you click another session and when you close the window.
  Beside your notes is a list of the student's other sessions, newest first, with a search box; click one to read its
  notes and AI summary (you can select and copy from it into your notes).

## [0.3.1] - 2026-12-14
- Version 0.3.0 was never published, so this version also brings its change: students now have separate First name,
  Last name and Email boxes. Students you already have are split for you; fix any split in the student form.
- **Read your sessions while you write an update.** Write update now has a panel at the right that shows one
  session's AI summary and your own notes (with their bold, bullets and so on; you can select and copy). Click a
  session's name in the list to read it there; ticking is separate, so looking never changes what is included, and
  what you have typed is never touched. *Previous* and *Next* step through the sessions. It stays there when you
  edit the finished email, and also beside the form when you edit a parent message. The window opens wider and the
  divider can be moved.
- Write update no longer offers sessions that haven't started yet, in its list or in the panel beside it.
- All to-dos no longer shows or counts to-dos of inactive students. Nothing is deleted: they stay on the student's
  own To-do tab (tick *Show inactive students* to get there) and come back if the student is made active again.
- The automatic *Send an update* to-do now only asks when there was a session in the last 30 days that no update or
  parent message has covered yet, and says how many, e.g. *Send an update (2 sessions, last sent Nov 20)*. An update
  you wrote but didn't log as a message counts as sent.
- **Greet the people you write to.** Email templates have a new slot, `[Recipients]`: the first name when one person
  is in To ("Mrs. Lee" stays "Mrs. Lee"), or a word of your choice when there are several. Set the word in the Email
  templates window; it starts as "Everyone". CC doesn't count. Your saved templates are not changed: put the slot in
  where you want it.
- **New Notes tab** for each student (after *Sessions*): your own notes of every session, one box each, newest
  first, with the date, time, subject and title. Whole notes are shown (the page scrolls, and is quick with many
  long notes). Under each heading, *Go to AI summary* opens that session with its summary showing; *Edit session* opens the session form. Sessions without notes
  are left out, and a line says how many.
- **Back and Forward** buttons at the top left (Cmd+[ and Cmd+] on a Mac, Alt+Left and Alt+Right on Windows) retrace
  where you were: the page, the student, their tab, and a session you jumped to. Opening a to-do counts as a step.
  They only move; they never change or save anything.
- Fixed: on a small Mac screen the student's tabs could need more width than there was. The tabs and the formatting
  buttons (B, I, U ...) are now closer together on Macs, and *Show done* on the to-do lists sits beside the hint
  line instead of on the button row.
- **To-dos in a student's own area, with deadlines.** Every student now has a **To-do** tab (after *Practice*) that
  shows only that student's to-dos, automatic and your own, with the same buttons. *+ Add to-do* there is about
  that student and doesn't ask. The page above is now called **All to-dos**; it is the same list, so adding,
  editing, ticking off or deleting in one shows in the other at once. **Selected student → Add to-do…** and
  **All students → Add to-do (any student)…** are new. Your own to-dos can have a **Due** date (typed as
  2026-12-31 or 12/31/2026, or picked from the calendar; optional, and *Clear* removes it). Lists show a Due
  column and are ordered with the soonest deadline first, then your own without one, then the automatic
  to-dos (which never have a deadline), then ticked-off ones. Late ones say **Overdue · Dec 10** and due-today
  ones say **Today** (red as well), and each tab's title counts them, e.g. *To-do (5, 2 overdue)*. Lists are
  redone each time you open them, so a to-do turns overdue at midnight the next time you look. Fixed: two
  students with the same name could get mixed up in the to-do form; they now show as *Name (1)*, *Name (2)*.
  Your existing to-dos keep everything and get no deadline.
- The student form now has its own **Primary parent** box (relationship, name, email, phone) and **Counselor**
  box (name, email, phone), with an **Other contacts** list for second parents and anyone else. Students
  whose counselor or parent isn't there can be marked **No counselor** or **No parent**: that part of the warning in the
  student list, the note under the name and the automatic to-do goes away (a missing counselor is still flagged on its own,
  and the other way round; with both ticked nothing is flagged). Ticking greys the boxes out and anything typed in them is
  kept; in Write update a student with *No parent* ticked starts with nobody in To (you can still tick the parent), and
  Log parent message no longer suggests the greyed parent first. Nothing
  stops you saving a student without a parent or counselor. Your existing contacts are sorted for you when
  the app first opens your data: the first parent with an email or phone becomes the primary parent, the
  first counselor the counselor, everyone else goes under Other contacts, and every relationship keeps its
  wording. Copies of the app older than this one will refuse to open the converted data and ask you to update.
- **Your data is converted once, safely.** The first time this version opens your existing data it asks you, then makes
  a copy and checks it (kept for good in the backups folder as `before-v14.db`), converts a second copy, and compares
  every entry with your original. Only if everything is there does the converted copy take its place. If anything goes
  wrong, your data stays exactly as it was and you are told why. Before you say yes, close the app everywhere else it
  has this data open. This happens once: afterwards the checked copy of your old data stays in the backups folder (it is
  never cleaned out), and copies of the app older than this one can no longer open the converted data, so update every
  computer that uses it before you open the data there.
- **Work on two computers.** **File → Export data…** puts everything in one file; **File → Import data…** on the other
  computer adds what is new there to what that computer has. You first see a list of what would be added, changed and deleted, and nothing
  happens until you click *Import*. If the same box was changed on both computers, the one saved later is used and the
  other text is kept: **File → Differences to look at…** shows the two side by side, and you choose. If the app can't tell
  whether two students are the same person, it keeps both and asks there. **File → Undo last import…** takes an import back.
  The export file has no password: delete it once you have imported it. Both computers need this version.
- Importing is careful with what you have: before each import a checked copy of your data and your email templates is kept
  in the backups folder, files that come along are compared with the originals before they are used, and if anything
  fails your data stays exactly as it was. When both computers deleted a different copy of the same session, parent or
  student, one copy stays and the preview says so, also when the two differed in one detail such as the date or title (you find
  the other one's detail under Differences). If the app's own check finds something missing in the combined data, it combines
  again without deleting anything, keeps every text that differs for you to look at, and tells you; two different old texts that can't be told apart by date are always shown
  under Differences. Working files an export or import leaves behind if the app is stopped are removed the next time it
  starts.
- Good to know when two computers exchange data: look at the list of deletions before you click *Import*. If an entry
  exists twice, the two differ in several details, and each computer deleted another one, both are deleted; the copy kept
  before the import still has them.
- **Safer updates.** *Check for updates* only talks to GitHub's own addresses over a secure connection, also after GitHub
  sends it on to another server for the download. An address that only looks like GitHub's (for instance one that merely
  ends in "github.com", or has a user name or another port in it) is refused.
- Each computer keeps its own data folder. The app no longer suggests a folder shared through Google Drive or a similar service.
- If the app or the computer stopped in the middle of a save, the app now says so when it opens your data, keeps a copy
  of everything as it was, and asks you when it can't tell whether the unfinished save belongs to this data.
- A data folder whose main file is missing (moved, only partly copied, or taken off the computer by iCloud) no longer gets a
  new, empty one: the app tells you what it found and changes nothing.
- Phone numbers have a small country code box (digits, starts at +1) and a ten-digit number box that shows
  (555) 123-4567 as you type; both only take digits, and you can paste "+1 555-123-4567". A number with
  1 to 9 digits is refused. Numbers already saved are not changed unless you edit them; ones that aren't
  clearly ten digits (an extension, a note) are shown as "Saved as: ..." and kept as they are, with a *Remove saved
  phone* button.
- **Write update**: each contact with an email is put in **To**, in **CC** or left out (the primary parent
  starts in To). The result shows To and CC as two separate lines, each with its own Copy button; an empty
  CC is greyed out. The parent-message log and the saved update keep To and CC apart (older ones read as To
  only). The *Log parent message* form has an optional CC box. The student form scrolls on a small screen
  with Save and Cancel always in view.
- No window can be made so small that a button or box is hidden or overlaps another (the Edit button under the
  student list used to disappear when the window was short). Each window's smallest size now follows what is in
  it, and the draggable dividers stop before a part would be squeezed out. Long names and texts wrap or scroll
  instead of widening the window. The main window now fits a 1280x720 screen: the Overview scrolls when the window
  is short, and on the Practice tab the history sits under the checklist with its buttons beside it, and *Up next* is
  beside both, with its arrows on its title line. Margins above and below are a little tighter. The formatting buttons of a text box are on their own line under *Paste from clipboard*.
- The To-do list moved out of the row of tabs under a student's name, because it covers all students: it is now
  a page beside *Students* above that row, so choosing a student doesn't change it. The count of open to-dos
  still shows on its tab.
- Menus now group by what they act on: **File**, **All students** (new student, subject and tag lists, problem
  library, email templates), **Selected student** (edit, log, write update, delete) and **Help**. The tab is now
  called *Parent messages*, its button *+ Log parent message*, and the templates window *Email templates*.
- The app is now called ExpSoftware instead of Student Organizer: in its window titles, About box, messages,
  Mac app and menu bar, Windows program and Start menu shortcut. Your students and settings are untouched.
- If your copy was installed before this, updating keeps its file name (on a Mac it stays "Student Organizer"
  in Applications, but opens as ExpSoftware). To get the new file name, download the newest release and
  replace the old copy yourself.
- If you run the app from a downloaded folder, the old start files ("Student Organizer.command" and
  ".pyw") still work and just start ExpSoftware.

## [0.3.0] - 2026-12-13
- Students now have separate First name, Last name and Email boxes. Students you already have are split
  for you (first word is the first name, the rest is the last name) and nothing about them is lost; fix any
  split in the student form. The email box is the student's own email contact, so update emails keep working.
  Folders of past updates keep being used.

## [0.2.2] - 2026-12-13
- The project's public home on GitHub is now called ExpSoftware, and Check for updates looks there.
  Nothing else about the app changed.

## [0.2.1] - 2026-12-11
- Windows: the program now passes its own tests on Windows before it is offered as an update (version 0.2.0
  was held back because that check failed). No change to how the app works.

## [0.2.0] - 2026-12-11
- The app now comes as a ready-to-use program: a Mac app (Apple chip) and a Windows program, with no
  Python needed.
- Check for updates now works in those programs. It looks at the published releases, downloads the
  new version, checks it, and replaces itself. Your data is never touched, and the old version is kept
  as a backup (and put back if the new one doesn't work).
- The app checks by itself once a day when it opens, and only speaks up when there is something new.
