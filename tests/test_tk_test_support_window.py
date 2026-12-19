"""tk_test_support on real windows. Runs only with WS_WINDOW_TESTS=1 (a project's GitHub CI), never
in the agent sandbox or on a person's screen. The window-free tests are in test_tk_test_support.py.

Each test is proven both ways in the same run: it first shows the bad pattern on this runner (a root
left in a reference cycle and freed by a worker thread; a size read once right after asking), then
shows that the helper avoids it. Where the runner does not show the bad pattern at all, the test
SKIPS and says so: a pass there would prove nothing, and a failure would be the runner's, not ours.
"""
import os
import subprocess
import sys
import textwrap
import unittest

from workspace_shared import tk_test_support as tts

CHILD_LIMIT_S = 60
FRAME_ALLOWANCE_PX = 60                # a window's frame may stick out past the screen size
CYCLE_THEN_THREAD = """
import gc, os, sys, threading
sys.path[:0] = os.environ["TTS_PATH"].split(os.pathsep)
gc.disable()                         # only the thread below may collect: the crash this guards against, made certain
{make}
del root
worker = threading.Thread(target=gc.collect)
worker.start()
worker.join()
print("survived", flush=True)
"""
BAD = """
import tkinter
root = tkinter.Tk()
root.withdraw()
root.cycle = root                    # kept alive only by a cycle, like a test's leftover root
root.destroy()
"""
GOOD = """
from workspace_shared import tk_test_support as tts
with tts.root_context() as root:
    root.cycle = root
"""


def run_child(make):
    env = dict(os.environ, TTS_PATH=os.pathsep.join(p for p in sys.path if p))
    code = CYCLE_THEN_THREAD.format(make=textwrap.dedent(make))
    try:
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env,
                              timeout=CHILD_LIMIT_S)
    except subprocess.TimeoutExpired as hung:      # a crash dialog that waits: counts as not surviving
        return subprocess.CompletedProcess(hung.cmd, -1, hung.stdout or "", f"no end in {CHILD_LIMIT_S} s")


@tts.needs_windows
class RootEndSelfTest(unittest.TestCase):
    def test_a_root_left_in_a_cycle_is_freed_on_the_main_thread(self):
        bad = run_child(BAD)
        if bad.returncode == 0:
            self.skipTest("this runner does not crash when a worker frees a Tk root; nothing to prove here")
        good = run_child(GOOD)
        self.assertEqual(good.returncode, 0, f"the helper's root crashed like the bad pattern "
                                             f"(bad exit {bad.returncode}): {good.stderr[-600:]}")
        self.assertIn("survived", good.stdout)


@tts.needs_windows
class SizeSelfTest(tts.WindowCase):
    def test_a_size_is_waited_for_where_a_single_read_is_stale(self):
        top = self.toplevel(shown=True)
        before = tts.size_of(top)
        asked = (before[0] // 2 + 150, before[1] // 2 + 120)
        top.geometry(f"{asked[0]}x{asked[1]}")
        single = tts.size_of(top)                      # the bad pattern: read once, right after asking
        if single == tts.wanted_size(top, *asked):
            self.skipTest(f"a single read already gave the asked size here ({single}); nothing to prove")
        got = tts.wait_for_size(top, *asked)
        screen = (top.winfo_screenwidth(), top.winfo_screenheight())
        self.assertTrue(tts.acceptable(got, tts.wanted_size(top, *asked), screen),
                        f"asked {asked}, a single read gave {single}, waiting gave {got} (screen {screen})")

    def test_a_size_bigger_than_the_screen_ends_up_fitting_it(self):
        top = self.toplevel(shown=True)
        screen = (top.winfo_screenwidth(), top.winfo_screenheight())
        asked = (screen[0] + 400, screen[1] + 400)
        got = tts.wait_for_size(top, *asked)
        # Only what every platform guarantees: clearly smaller than asked, and within a small frame
        # allowance of the screen (Windows adds the window frame: 1028 on a 1024 screen). A helper that
        # ignores the screen returns the asked size and fails both bounds.
        self.assertTrue(all(1 < g <= s + FRAME_ALLOWANCE_PX and g < a - 100 for g, s, a in zip(got, screen, asked)),
                        f"asked {asked}, got {got} on a {screen} screen")


@tts.needs_windows
class ShownRootSelfTest(tts.WindowCase):
    SHOWN = True

    def test_a_shown_root_has_a_real_size_and_gets_its_own_events(self):
        never_shown = self.toplevel()
        hidden_size = tts.size_of(never_shown)            # a never-shown window: 1x1 (the bad pattern)
        self.assertGreater(self.root.winfo_width(), 1, f"shown root is {tts.size_of(self.root)}; hidden {hidden_size}")
        seen = []
        self.root.bind("<<TtsPing>>", lambda e: seen.append(e))
        self.root.event_generate("<<TtsPing>>", when="tail")
        self.assertTrue(tts.wait_until(self.root, lambda: seen, timeout=5), "the shown root never got its event")


if __name__ == "__main__":
    unittest.main()
