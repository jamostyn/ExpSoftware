#!/bin/bash
# macOS: double-click this file in Finder to start the app from source.
# First time only, make it runnable:  chmod +x "ExpSoftware.command"
# The Terminal window closes itself once the app is running. If the app fails to
# start, the window stays open and shows the error.
# (For a proper app in your Applications folder, run build_mac.sh instead.)

cd "$(dirname "$0")" || exit 1

if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
else
    PY="$(command -v python3 || command -v python)"
fi
if [ -z "$PY" ]; then
    echo "Python 3 isn't installed. Get it from https://www.python.org/downloads/"
    read -r -p "Press Return to close."
    exit 1
fi
if ! "$PY" -c "import tkinter" 2>/dev/null; then
    echo "This Python doesn't include Tkinter (the window toolkit)."
    echo "Fix: install Python from https://www.python.org/downloads/"
    echo "     or, with Homebrew:  brew install python-tk"
    read -r -p "Press Return to close."
    exit 1
fi

LOG_DIR="$HOME/Library/Logs/StudentOrganizer"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/launcher.log"   # what the app would have printed; replaced each start

# detach SECONDS COMMAND...: run COMMAND in its own session, so closing this window
# doesn't end it. Watches it for SECONDS and fails if it crashes in that time.
detach() {
    "$PY" -c '
import subprocess, sys
app = subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL, start_new_session=True)
try:
    sys.exit(1 if app.wait(timeout=float(sys.argv[1])) else 0)
except subprocess.TimeoutExpired:
    pass  # still running: good
' "$@"
}

# 2 seconds: long enough to catch a crash on start-up.
if ! detach 2 "$PY" run.py >"$LOG" 2>&1; then
    echo "ExpSoftware couldn't start:"
    echo
    cat "$LOG"
    read -r -p "Press Return to close."
    exit 1
fi

# Close this window, and only this one. It is looked up by its terminal device now
# and closed a second later, when this script has ended (closing it sooner makes
# Terminal ask about running processes). Left alone if it has other tabs.
if [ "$TERM_PROGRAM" = "Apple_Terminal" ] && TTY="$(tty)"; then
    WINDOW="$(osascript - "$TTY" 2>/dev/null <<'END'
on run argv
    tell application "Terminal"
        repeat with w in windows
            try
                if (count of tabs of w) is 1 and tty of tab 1 of w is (item 1 of argv) then return id of w
            end try
        end repeat
    end tell
    return ""
end run
END
)"
    if [ -n "$WINDOW" ]; then
        detach 0 /bin/sh -c 'sleep 1; osascript -e "tell application \"Terminal\" to close (every window whose id is $1) saving no"' \
            close-window "$WINDOW" >/dev/null 2>&1
    fi
fi
exit 0
