"""Turn a failed test run's log into GitHub error annotations, which anyone can read without signing in.

    python tools/failed_tests.py tests.log

When Python itself was stopped (a test stuck for too long, or a crash), the first annotation holds
the line that says so and the stack of every thread. After it, one annotation per failing test: its
name, where in the tests it failed, and what its assertion said (trimmed). A test that fails with a
list of problems (the window checks) shows the list. Past the limit of ten, the last annotation
names the tests that did not fit. Used by tests.yml and release.yml.
"""
import re
import sys
from pathlib import Path

# How faulthandler starts its report: a stuck test (tests/__init__.py), or a crash.
STOPPED = re.compile(r"Timeout \([\d:.]+\)!|Fatal Python error|Windows fatal exception")
HEADER = re.compile(r"^(FAIL|ERROR): (.*)")
BLOCK_END = re.compile(r"^(={70}|Ran \d+ tests?)")
DASHES = re.compile(r"^-{70}$")
WHERE = re.compile(r'File ".*[\\/](tests[\\/][^"]*)", line (\d+)')
STACK_LINES = 60   # enough for every thread of a window test
MOST = 10          # GitHub keeps ten error annotations per step and drops the rest
MESSAGE_CHARS = 3000   # of one test's assertion message; the rest is cut with a note


def annotation(title, text):
    text = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
    return f"::error title={title}::{text}"


def failing_tests(lines):
    """[(header, where, message)] for each FAIL / ERROR block of a unittest log. ``where`` is
    'tests/file.py line N' (the last frame inside the tests) and ``message`` the exception line
    and what follows it; either is '' when the log has none."""
    out, i = [], 0
    while i < len(lines):
        head = HEADER.match(lines[i])
        if not head:
            i += 1
            continue
        block, i = [], i + 1
        while i < len(lines) and not BLOCK_END.match(lines[i]) and not HEADER.match(lines[i]):
            block.append(lines[i])
            i += 1
        where = ""
        for line in block:
            found = WHERE.search(line)
            if found:
                where = f"{found.group(1).replace(chr(92), '/')} line {found.group(2)}"
        message = []
        if any(line.startswith("Traceback") for line in block):
            start = next(n for n, line in enumerate(block) if line.startswith("Traceback")) + 1
            tail = [line for line in block[start:]]
            first = next((n for n, line in enumerate(tail) if line and not line[0].isspace()), None)
            if first is not None:
                for line in tail[first:]:
                    if DASHES.match(line):
                        break
                    message.append(line)
        text = "\n".join(message).strip()
        if len(text) > MESSAGE_CHARS:
            text = text[:MESSAGE_CHARS] + "\n... (cut)"
        out.append((head.group(0), where, text))
    return out


def annotations(log):
    lines = log.splitlines()
    found = []
    # The last one: Windows can report an exception that the program then survives.
    start = max((i for i, line in enumerate(lines) if STOPPED.search(line)), default=None)
    if start is not None:
        found.append(annotation("Python was stopped",
                                "\n".join(lines[start:start + STACK_LINES])))
        del lines[start:start + STACK_LINES]
    tests = failing_tests(lines)
    room = MOST - len(found)
    shown = tests if len(tests) <= room else tests[:room - 1]
    for header, where, message in shown:
        text = "\n".join(part for part in (header + (f"   [{where}]" if where else ""), message)
                         if part)
        found.append(annotation("Failing test", text))
    if len(shown) < len(tests):
        names = "\n".join(header for header, _, _ in tests[len(shown):])
        found.append(annotation(f"{len(tests) - len(shown)} more failing tests", names))
    return found[:MOST]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print("\n".join(annotations(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))))
