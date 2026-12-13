"""CI alert script - reads pytest output and posts failure details to bot topic.

Called by the GitHub Actions test job when pytest exits non-zero.
Reads the pytest output (PYTEST_OUTPUT, default /tmp/pytest_output.txt)
and posts FAILED test names, a coverage-gate shortfall, or coverage gaps.

⛔ The path is configurable so tests never touch the real file. Until
2026-12-13 the ci_alert tests wrote and then DELETED /tmp/pytest_output.txt
while CI's `tee` was still writing the live run into it, so every real
failure alert said "could not read output" instead of naming the tests.
"""

import os
import sys
import requests

sys.path.insert(0, "scripts")
from helpers_pkg.config import load_config
from helpers_pkg.routes import route

token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
sha = os.environ.get("GITHUB_SHA", "?")[:8]

output_path = os.environ.get("PYTEST_OUTPUT", "/tmp/pytest_output.txt")

try:
    raw = open(output_path, encoding="utf-8").read()
    lines = raw.splitlines()
    failed = [l for l in lines if l.startswith("FAILED ")]
    # pytest-cov's line when the suite passes but --cov-fail-under does
    # not: "FAIL Required test coverage of 99.5% not reached. ..."
    gate = [l for l in lines if "Required test coverage" in l and "not reached" in l]
    missing = [l for l in lines if "MISSING" in l or ("Miss" in l and "%" in l)]
    summary = []
    if failed:
        summary.append("Failed tests:")
        summary.extend(f"  {l}" for l in failed[:10])
    if gate and not failed:
        summary.append("All tests passed, but coverage is below the gate:")
        summary.append(f"  {gate[0].strip()}")
    if missing and not failed:
        summary.append("Coverage gaps:")
        summary.extend(f"  {l.strip()}" for l in missing[:5])
    detail = "\n".join(summary) if summary else "(see GitHub Actions for details)"
except Exception as e:
    detail = f"(could not read output: {e})"

config = load_config()
gid, tid = route(config, "bot_health")

if tid and token:
    text = f"\u26a0\ufe0f Tests failed on push (sha: {sha})\n\n{detail}"
    requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": gid, "message_thread_id": tid, "text": text},
    )
    print(f"Alert posted for sha {sha}")
else:
    print("No bot_topic_id or token - skipping alert")
