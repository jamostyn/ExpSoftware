"""The guard that stops a stuck test, and the report GitHub shows when a run was stopped."""

import faulthandler
import importlib.util
import unittest
from unittest import mock

from tests.helpers import PROJECT_ROOT

STOPPED_LOG = """\
test_one (tests.test_db.Made.test_one) ... ok
test_two (tests.test_db.Made.test_two)
Catches: 100% made up. ... Timeout (0:02:00)!
Thread 0x00001a2c (most recent call first):
  File "D:\\a\\App\\student_organizer\\update_button.py", line 70 in job

Thread 0x00000b10 (most recent call first):
  File "D:\\a\\App\\tests\\test_db.py", line 323 in test_two
"""


class StuckGuard(unittest.TestCase):
    def test_every_test_gets_the_full_time(self):
        """Catches: one time limit for the whole run, which stopped healthy runs on GitHub's
        slow Windows machines (2026-12-13)."""
        class Two(unittest.TestCase):
            def test_a(self): pass
            def test_b(self): pass

        with mock.patch.object(faulthandler, "dump_traceback_later") as restarted:
            unittest.defaultTestLoader.loadTestsFromTestCase(Two).run(unittest.TestResult())
        self.assertEqual(restarted.call_count, 2)


class FailureReport(unittest.TestCase):
    def test_a_stopped_run_shows_why_and_every_thread(self):
        """Catches: a stopped run reported as one bare file line, with nothing saying it was the
        time limit (read as a crash on 2026-12-13)."""
        spec = importlib.util.spec_from_file_location(
            "failed_tests", PROJECT_ROOT / "tools" / "failed_tests.py")
        report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report)
        (only,) = report.annotations(STOPPED_LOG)
        self.assertNotIn("\n", only)   # GitHub reads one line; %0A is its line break
        self.assertIn("100%25 made up. ... Timeout (0:02:00)!%0AThread 0x00001a2c", only)
        self.assertIn("line 70 in job", only)
        self.assertIn("line 323 in test_two", only)
        self.assertEqual(report.annotations("FAIL: test_x (tests.test_db.Made.test_x)\n"),
                         ["::error title=Failing test::FAIL: test_x (tests.test_db.Made.test_x)"])

    def test_a_run_that_was_cut_off_names_the_test_it_was_at(self):
        """Catches: a run stopped by GitHub's time limit that doesn't say where, or how long the tests before it took
        (2026-12-13)."""
        begun = "test_a (tests.test_x.A.test_a) ... \ntook 2.5 s: tests.test_x.A.test_a\nok\n"
        cut, slowest = self.report_module().times(begun + "test_b (tests.test_x.A.test_b)\nCatches: x. ... ")
        self.assertIn("::error title=The tests were cut off::", cut)
        self.assertIn("test_b", cut)
        self.assertRegex(slowest, r"^::notice title=Timing::.*%0A +2\.5 s  test_x\.A\.test_a$")
        self.assertEqual(self.report_module().times(begun + "Ran 1 test in 2.5s\n"), [slowest])

    @staticmethod
    def report_module():
        spec = importlib.util.spec_from_file_location(
            "failed_tests", PROJECT_ROOT / "tools" / "failed_tests.py")
        report = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(report)
        return report

    FAILED_LOG = """\
test_a (tests.test_x.A.test_a) ... FAIL
test_b (tests.test_x.A.test_b) ... ERROR
======================================================================
FAIL: test_a (tests.test_x.A.test_a)
Catches: a made-up mistake.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "D:\\a\\App\\tests\\test_x.py", line 12, in test_a
    self.fail(report)
AssertionError: 2 problem(s) found
a is 50% cut off
b overlaps c

======================================================================
ERROR: test_b (tests.test_x.A.test_b)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/runner/App/tests/test_x.py", line 20, in test_b
    boom()
  File "/home/runner/App/student_organizer/x.py", line 3, in boom
    raise KeyError('k')
KeyError: 'k'

----------------------------------------------------------------------
Ran 5 tests in 1.0s

FAILED (failures=1, errors=1)
"""

    def test_each_failing_test_shows_where_and_what_its_assertion_said(self):
        """Catches: a failed run reported as bare file lines, so what a failing window check
        found (the whole list of problems) could not be read without signing in."""
        first, second = self.report_module().annotations(self.FAILED_LOG)
        self.assertIn("FAIL: test_a (tests.test_x.A.test_a)   [tests/test_x.py line 12]"
                      "%0AAssertionError: 2 problem(s) found%0Aa is 50%25 cut off%0Ab overlaps c",
                      first)
        self.assertNotIn("Ran 5", first)
        self.assertIn("[tests/test_x.py line 20]%0AKeyError: 'k'", second)

    def test_more_failures_than_github_keeps_are_named_in_the_last_annotation(self):
        """Catches: failures past GitHub's ten annotations disappearing without a trace."""
        log = "".join(f"{'=' * 70}\nFAIL: test_{n} (tests.t.A.test_{n})\n{'-' * 70}\n"
                      f"Traceback (most recent call last):\n  File \"tests/t.py\", line 1, in f\n"
                      f"AssertionError: no {n}\n" for n in range(12))
        got = self.report_module().annotations(log + "-" * 70 + "\nRan 12 tests in 1s\n")
        self.assertEqual(len(got), 10)
        self.assertIn("title=3 more failing tests::FAIL: test_9", got[-1])
        self.assertIn("FAIL: test_11", got[-1])


if __name__ == "__main__":
    unittest.main()
