"""The Mac launcher (ExpSoftware.command), run without Terminal or the app.

The launcher is copied to a throwaway folder next to a stand-in run.py, and
``osascript`` (which would talk to Terminal) is replaced by a stand-in that only
writes down what it was asked. No window is opened or closed.
"""

import os
import shutil
import signal
import subprocess
import sys
import time
import unittest

from tests.helpers import PROJECT_ROOT, TempFolderCase, needs_real_machine

LAUNCHER = "ExpSoftware.command"

FAKE_OSASCRIPT = """#!/bin/sh
echo "$@" >> "$CALLS"
if [ "$1" = "-" ]; then cat > /dev/null; echo 4242; fi
"""


def wait_for(check, seconds=8):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


@needs_real_machine
@unittest.skipUnless(sys.platform == "darwin", "the .command launcher is Mac only")
class MacLauncher(TempFolderCase):
    def launch(self, run_py: str, terminal="Apple_Terminal"):
        shutil.copy(PROJECT_ROOT / LAUNCHER, self.tmp / LAUNCHER)
        (self.tmp / "run.py").write_text(run_py, encoding="utf-8")
        tools = self.tmp / "tools"
        tools.mkdir()
        (tools / "osascript").write_text(FAKE_OSASCRIPT, encoding="utf-8")
        (tools / "osascript").chmod(0o755)
        (tools / "python3").symlink_to(sys.executable)
        self.calls = self.tmp / "calls.txt"
        self.calls.touch()
        env = {**os.environ, "HOME": str(self.tmp), "TERM_PROGRAM": terminal,
               "CALLS": str(self.calls), "PATH": f"{tools}:/usr/bin:/bin"}
        master, slave = os.openpty()   # a terminal device, as Terminal would give it
        self.addCleanup(os.close, master)
        self.tty = os.ttyname(slave)
        os.write(master, b"\n")        # answers "Press Return to close."
        try:
            return subprocess.run(["/bin/bash", str(self.tmp / LAUNCHER)], env=env, stdin=slave,
                                  capture_output=True, text=True, timeout=30)
        finally:
            os.close(slave)

    def test_app_keeps_running_and_its_own_window_is_closed(self):
        """Catches: the Terminal window staying open while the app runs, the app dying
        with the window, or the launcher closing some other Terminal window."""
        result = self.launch("import os, time\n"
                             "open('pid.txt', 'w').write(f'{os.getpid()} {os.getsid(0)}')\n"
                             "time.sleep(30)\n")
        pid, session = map(int, (self.tmp / "pid.txt").read_text().split())
        self.addCleanup(os.kill, pid, signal.SIGKILL)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        os.kill(pid, 0)                                    # still running
        self.assertNotEqual(session, os.getsid(0))         # not tied to the window
        self.assertTrue(wait_for(lambda: "close" in self.calls.read_text()))
        looked_up, closed = self.calls.read_text().splitlines()
        self.assertEqual(looked_up, f"- {self.tty}")
        self.assertIn("close (every window whose id is 4242)", closed)

    def test_a_crash_on_start_is_shown_and_the_window_stays(self):
        """Catches: the app failing to start and the window vanishing with the reason."""
        result = self.launch("raise SystemExit('made-up start-up problem')\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("made-up start-up problem", result.stdout)
        time.sleep(1.5)                                    # longer than the close delay
        self.assertEqual(self.calls.read_text(), "")

    def test_other_terminal_apps_are_left_alone(self):
        """Catches: closing a Terminal window when started from iTerm or an editor."""
        result = self.launch("pass\n", terminal="iTerm.app")
        self.assertEqual(result.returncode, 0)
        time.sleep(1.5)
        self.assertEqual(self.calls.read_text(), "")


if __name__ == "__main__":
    unittest.main()
