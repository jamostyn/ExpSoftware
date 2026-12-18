"""Random-history stress check for the import and conversion code. Workspace-only helper (not shipped).

    python3 tools/stress_histories.py [--seeds 40] [--first 100] [--rounds 3]

Runs many seeded random histories of two and of three made-up computers (tests/two_computers.py) and stops at
the first one that loses a text or ends different. Prints the seeds, the count and the seconds.

WHEN: only after a change to the code that combines or converts data: merge.py, merge_check.py, merge_data.py,
importing.py, exchange.py, convert.py, recording.py or the conversion part of db.py. At most 3 runs per change
; the report names the count and the seconds. Never as routine confidence: the
suite already runs a few fixed seeds (tests/test_importing.py, Histories).
Run through memguard: python3 tools/memguard.py --limit-gb 4 --timeout 600 --for R<n>-tutoring -- python3 tools/stress_histories.py
"""
import argparse
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import tests  # noqa: E402,F401  (points the settings folder at a throwaway one before the app is imported)
from tests import two_computers  # noqa: E402

STARTS = ("copy", "converted", "drifted", "separate")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=40, help="how many histories of each kind")
    parser.add_argument("--first", type=int, default=100, help="the first seed")
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    folder = Path(tempfile.mkdtemp(prefix="stress-"))     # (tests/__init__.py has put the temp folder inside the workspace)
    began, done = time.monotonic(), 0
    try:
        for seed in range(args.first, args.first + args.seeds):
            start = STARTS[seed % len(STARTS)]
            for kind in ("history", "three"):
                where = folder / f"{kind}-{seed}"
                try:
                    if kind == "history":
                        two_computers.history(where, seed, start, rounds=args.rounds)
                    else:
                        two_computers.three(where, seed, start, steps=6)
                except Exception as error:          # the seed is what makes it repeatable
                    print(f"FAILED {kind} seed={seed} start={start}: {error!r}", flush=True)
                    return 1
                shutil.rmtree(where, ignore_errors=True)
                done += 1
            print(f"seed {seed} ok ({done} histories, {time.monotonic() - began:.0f} s)", flush=True)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(f"OK: {done} histories, {time.monotonic() - began:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
