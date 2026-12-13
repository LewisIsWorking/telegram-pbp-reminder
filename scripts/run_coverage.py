#!/usr/bin/env python3
"""
Two-phase coverage measurement using separate processes to avoid module caching.

Phase 1: run test_aaa_isolated.py in its own process (seeds edge-case branches)
Phase 2: run full suite in its own process with --cov-append

Each phase starts fresh, so module imports don't shadow earlier patches.

Usage:
    python3 scripts/run_coverage.py
    python3 scripts/run_coverage.py --html

The floor is fail_under = 99.5 in .coveragerc. Phase 2 reports it, so
this script exits non-zero below the floor even when every test
passes: coverage.py prints FAIL under 99.5% needed and pytest-cov
returns the test exit code unchanged, so the check below reads the
reported total itself.
"""
import subprocess, sys, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

COVRC = "--cov-config=.coveragerc"


def phase(label, test_args, append=False, report=False, html=False):
    print(f"\n{'='*60}\n{label}\n{'='*60}")
    cmd = (
        ["python3", "-m", "pytest"]
        + test_args
        + [f"--cov=scripts", COVRC]
        + (["--cov-append"] if append else [])
        + (["--cov-report=term-missing"] if report else ["--cov-report="])
        + (["--cov-report=html"] if html else [])
        + ["-q"]
    )
    return subprocess.run(cmd).returncode


rc1 = phase("Phase 1 - isolated edge-case tests",
            ["scripts/test_aaa_isolated.py"],
            append=False, report=False)

html = "--html" in sys.argv
rc2 = phase("Phase 2 - full test suite",
            ["scripts/"],
            append=True, report=True, html=html)

# fail_under lives in .coveragerc and governs the printed report, but
# pytest-cov does not turn a shortfall into a non-zero exit by itself.
# Enforce it here so `python3 scripts/run_coverage.py` fails the same
# way CI does.
GATE = 99.5
from coverage import Coverage  # noqa: E402

cov = Coverage(config_file=".coveragerc")
cov.load()
with open(os.devnull, "w", encoding="utf-8") as sink:
    total = cov.report(show_missing=False, file=sink)
if total < GATE:
    print(f"\nCOVERAGE GATE FAILED: {total:.2f}% covered, floor is {GATE}%.")
    sys.exit(max(rc2, 1))

sys.exit(rc1 or rc2)

