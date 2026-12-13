#!/bin/bash
# macOS (Apple chip): builds "dist/ExpSoftware.app", a normal double-clickable Mac app that
# doesn't need Python to run, plus the files a release publishes:
#   dist/ExpSoftware-mac-arm64.zip              the app, zipped
#   dist/ExpSoftware-mac-arm64.zip.sha256       its checksum (the app's updater checks it)
#   dist/StudentOrganizer-mac-arm64.zip(.sha256) the same bytes under the app's old name: copies
#                                               0.2.2 and 0.3.0 only look for that name
# Run from Terminal:
#
#     bash build_mac.sh
#
# Then drag "dist/ExpSoftware.app" into your Applications folder.
# The build tool is installed into a private .venv-build folder here, not system-wide, at the
# versions pinned in requirements-build.txt. The app is not signed (that costs money), so the
# first open needs right-click > Open.

set -euo pipefail
cd "$(dirname "$0")"

ZIP="ExpSoftware-mac-arm64.zip"
LEGACY_ZIP="StudentOrganizer-mac-arm64.zip"

PY="$(command -v python3 || true)"
if [ -z "$PY" ]; then
    echo "Python 3 isn't installed. Get it from https://www.python.org/downloads/"
    exit 1
fi
if ! "$PY" -c "import tkinter" 2>/dev/null; then
    echo "This Python doesn't include Tkinter (the window toolkit)."
    echo "Fix: install Python from https://www.python.org/downloads/"
    echo "     or, with Homebrew:  brew install python-tk"
    exit 1
fi

if [ ! -x ".venv-build/bin/python" ]; then
    "$PY" -m venv .venv-build
fi
.venv-build/bin/python -m pip install --quiet -r requirements-build.txt

if [ ! -f "assets/app.icns" ] || [ ! -f "assets/app.png" ]; then
    .venv-build/bin/python tools/make_icon.py
fi

# The bundle id below is an internal id, not shown anywhere. It keeps its old text on purpose: macOS
# ties an app's saved permissions (such as access to a folder) to it, and an update must not reset them.
# PyInstaller keeps its cache inside the project (build/ is ignored by git), not in the home folder.
export PYINSTALLER_CONFIG_DIR="$PWD/build/.pyinstaller-cache"
.venv-build/bin/python -m PyInstaller --noconfirm --clean --windowed \
    --target-architecture arm64 \
    --name ExpSoftware \
    --icon assets/app.icns \
    --add-data "assets:assets" \
    --osx-bundle-identifier local.studentorganizer.app \
    run.py

APP="dist/ExpSoftware.app"
# The built app must start and pass its own check (no window opens).
"$APP/Contents/MacOS/ExpSoftware" --self-test

rm -f "dist/$ZIP" "dist/$ZIP.sha256" "dist/$LEGACY_ZIP" "dist/$LEGACY_ZIP.sha256"
ditto -c -k --keepParent "$APP" "dist/$ZIP"
cp "dist/$ZIP" "dist/$LEGACY_ZIP"
(cd dist && shasum -a 256 "$ZIP" > "$ZIP.sha256" && shasum -a 256 "$LEGACY_ZIP" > "$LEGACY_ZIP.sha256")

echo
echo "Built: $APP"
echo "Release files: dist/$ZIP and dist/$LEGACY_ZIP, each with .sha256"
echo "Drag the app into Applications, or run:  open \"$APP\""
