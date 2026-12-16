# Third-party notices

ExpSoftware has no licence of its own yet (the owner has not chosen one); until a `LICENSE` file is added,
all rights in the program's own code are reserved. The program uses only Python's standard library, so it
contains no third-party Python packages. The built apps (Mac and Windows) bundle the parts below, which
come with the Python runtime of the GitHub release build (Python 3.12, Tcl/Tk 8.6).

Every built app carries the licence texts of what it really bundles in its `licenses/` folder, collected at
build time (`tools/licence_texts.py`, run by `build_app.spec`); a bundled part without a text stops the build.
The texts for the native libraries are kept in the project's `licenses/native/`, written from each library's
published licence (not read from the bundled binaries). Python's own text is copied from the interpreter
that builds the app. This file is inside every built app as well.

## Bundled in every build

| Component | Version | Licence |
|---|---|---|
| Python (the interpreter, bundled by PyInstaller) | 3.12 | PSF-2.0 |
| Tcl/Tk (the window toolkit behind Python's tkinter) | 8.6 | Tcl/Tk licence (BSD-style; its copyright notice must stay with copies) |
| OpenSSL (secure connections, for the update check) | 3 | Apache-2.0 |
| SQLite (the app's data files) | as in the Python 3.12 build | public domain |
| mpdecimal (Python's decimal numbers) | as in the Python 3.12 build | BSD-2-Clause |
| xz / liblzma (Python's lzma module) | as in the Python 3.12 build | public domain (0BSD in some files) |
| zstd (Python's compression library) | only in builds of Python 3.14 and later; not expected in the 3.12 builds | BSD-3-Clause |
| libtommath (compiled into Tcl) | as in Tcl 8.6 | public domain (Unlicense) |

## Pictures and data files

| File | Origin | Licence |
|---|---|---|
| `assets/app.icns`, `assets/app.ico`, `assets/app.png` | drawn by `tools/make_icon.py`, the project's own | the project's own work; covered by the project's licence once one is chosen |
| `assets/timezones/` | IANA time zone database, copied by `tools/update_timezones.py` | public domain |

## Build tools (not bundled as separate files)

**PyInstaller** packages the app (pinned in `requirements-build.txt`, with its helper packages). It is
GPL-2.0-or-later with an exception that permits distributing apps built with it under any licence; its small
start-up program is part of every built app under that exception.
