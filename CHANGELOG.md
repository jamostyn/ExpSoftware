# Changelog

What changed in each release. The newest section's lines appear in the app as "What's new" when an
update is offered, so write them for the owner, not for programmers. Each release needs a section
here before the release script will run.

## [Unreleased]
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
