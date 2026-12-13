"""Turn a failed test run's log into GitHub error annotations, which anyone can read without signing in.

    python tools/failed_tests.py tests.log

When Python itself was stopped (a test stuck for too long, or a crash), the first annotation holds
the line that says so and the stack of every thread. After it, one annotation per failing test line.
Used by tests.yml and release.yml.
"""
import re
import sys
from pathlib import Path

# How faulthandler starts its report: a stuck test (tests/__init__.py), or a crash.
STOPPED = re.compile(r"Timeout \([\d:.]+\)!|Fatal Python error|Windows fatal exception")
FAILED = re.compile(r'^(FAIL|ERROR):|File ".*tests')
STACK_LINES = 60   # enough for every thread of a window test
MOST = 10          # GitHub keeps ten error annotations per step and drops the rest


def annotation(title, text):
    text = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    return f"::error title={title}::{text}"


def annotations(log):
    lines = log.splitlines()
    found = []
    # The last one: Windows can report an exception that the program then survives.
    start = max((i for i, line in enumerate(lines) if STOPPED.search(line)), default=None)
    if start is not None:
        found.append(annotation("Python was stopped",
                                "\n".join(lines[start:start + STACK_LINES])))
        del lines[start:start + STACK_LINES]
    found += [annotation("Failing test", line) for line in lines if FAILED.search(line)]
    return found[:MOST]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(annotations(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))))
