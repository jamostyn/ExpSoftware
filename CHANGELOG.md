# Changelog

What changed in each release. The newest section's lines appear in the app as "What's new" when an
update is offered, so write them for the owner, not for programmers. Each release needs a section
here before the release script will run.

## [0.2.1] - unreleased
- The project's public home on GitHub is now called ExpSoftware. Check for updates uses the new name (the old name keeps redirecting, so copies you already have still update).
- Windows: the program now passes its own tests on Windows before it is offered as an update (version 0.2.0
  was held back because that check failed). No change to how the app works.

## [0.2.0] - 2026-12-11
- The app now comes as a ready-to-use program: a Mac app (Apple chip) and a Windows program, with no
  Python needed.
- Check for updates now works in those programs. It looks at the published releases, downloads the
  new version, checks it, and replaces itself. Your data is never touched, and the old version is kept
  as a backup (and put back if the new one doesn't work).
- The app checks by itself once a day when it opens, and only speaks up when there is something new.
