"""Tests for ci_alert.py, the bot-topic alert on a failed CI run.

The script runs at import time: it reads /tmp/pytest_output.txt, loads
config.json, routes to bot_health, and posts when a token and a thread
exist. These tests run it in a temp repo layout: the whole scripts/ tree
is copied into a temp dir (ci_alert inserts "scripts" relative to the
cwd, and helpers_pkg finds config.json three levels above itself), a
config.json sits at the temp root, and a fake requests module is seeded
in sys.modules before the run, so the suite's network guard can never
fire and no real call can happen.

⛔ The fixture output goes to a file in tmp_path, passed through
PYTEST_OUTPUT. These tests used to write and delete the real
/tmp/pytest_output.txt, which is the file CI's `tee` is filling with the
live run at that moment, so real failure alerts could not read it.
"""

import importlib.util
import json
import runpy
import shutil
import sys
import types
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = REPO / "scripts"

# ci_alert reads config through helpers_pkg, which other tests import and
# hold in sys.modules. Snapshot and restore them around each run.
_PKG_NAMES = [n for n in sys.modules
              if n == "helpers_pkg" or n.startswith("helpers_pkg.")]


def _fake_requests():
    mod = types.ModuleType("requests")
    mod.calls = []

    def post(url, json=None, **kw):
        mod.calls.append({"url": url, "json": json})
        return types.SimpleNamespace(status_code=200)
    mod.post = post
    return mod


def _stage(tmp_path, config, output, token, sha):
    tmp_path.mkdir(parents=True, exist_ok=True)
    scripts = tmp_path / "scripts"
    shutil.copytree(SCRIPTS, scripts,
                    ignore=shutil.ignore_patterns(
                        "__pycache__", "test_*.py", "_test_*.py",
                        "conftest.py"))
    (tmp_path / "config.json").write_text(
        json.dumps(config), encoding="utf-8")
    if output is not None:
        (tmp_path / "pytest_output.txt").write_text(output, encoding="utf-8")
    return scripts


def _run(tmp_path, monkeypatch, *, output=None, config=None,
         token="tok123", sha="abcdef123456"):
    config = config if config is not None else {
        "group_id": -1001, "bot_topic_id": 767}
    scripts = _stage(tmp_path, config, output, token, sha)
    fake = _fake_requests()
    monkeypatch.setitem(sys.modules, "requests", fake)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("GITHUB_SHA", sha)
    monkeypatch.setenv("PYTEST_OUTPUT", str(tmp_path / "pytest_output.txt"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.syspath_prepend(str(scripts))
    saved = {n: sys.modules.get(n) for n in _PKG_NAMES}
    for n in _PKG_NAMES:
        sys.modules.pop(n, None)
    try:
        runpy.run_path(str(scripts / "ci_alert.py"), run_name="__main__")
    finally:
        for n in [x for x in sys.modules
                  if x == "helpers_pkg" or x.startswith("helpers_pkg.")]:
            sys.modules.pop(n, None)
        sys.modules.update({k: v for k, v in saved.items() if v is not None})
    return fake.calls



def test_failed_tests_are_posted_to_the_bot_health_topic(tmp_path, monkeypatch):
    output = ("FAILED scripts/test_x.py::test_a - AssertionError\n"
              "FAILED scripts/test_y.py::test_b - KeyError\n"
              "3 failed, 9 passed\n")
    calls = _run(tmp_path, monkeypatch, output=output)
    assert len(calls) == 1
    assert calls[0]["url"] == (
        "https://api.telegram.org/bottok123/sendMessage")
    payload = calls[0]["json"]
    assert payload["chat_id"] == -1001
    assert payload["message_thread_id"] == 767
    assert "Tests failed on push (sha: abcdef12)" in payload["text"]
    assert "test_a" in payload["text"] and "test_b" in payload["text"]
    assert importlib.util.find_spec("ci_alert") is not None


def test_coverage_gaps_are_posted_when_no_tests_failed(tmp_path, monkeypatch):
    output = ("scripts/foo.py  100  20  80%   MISSING\n"
              "TOTAL  100  5  95%\n")
    calls = _run(tmp_path, monkeypatch, output=output)
    assert len(calls) == 1
    text = calls[0]["json"]["text"]
    assert "Coverage gaps:" in text
    assert "foo.py" in text


def test_no_failures_and_no_gaps_says_to_see_actions(tmp_path, monkeypatch):
    calls = _run(tmp_path, monkeypatch, output="all passed\n")
    assert len(calls) == 1
    assert "(see GitHub Actions for details)" in calls[0]["json"]["text"]


def test_a_missing_output_file_is_reported_in_the_alert(tmp_path, monkeypatch):
    calls = _run(tmp_path, monkeypatch, output=None)
    assert len(calls) == 1
    assert "could not read output" in calls[0]["json"]["text"]


def test_no_token_skips_the_post(tmp_path, monkeypatch, capsys):
    calls = _run(tmp_path, monkeypatch,
                 output="FAILED scripts/test_x.py::test_a\n", token="")
    assert calls == []
    assert "skipping alert" in capsys.readouterr().out


def test_a_route_without_a_thread_skips_the_post(tmp_path, monkeypatch, capsys):
    calls = _run(
        tmp_path, monkeypatch,
        output="FAILED scripts/test_x.py::test_a\n",
        config={"group_id": -1001})
    assert calls == []
    assert "skipping alert" in capsys.readouterr().out


def test_a_coverage_gate_shortfall_is_named(tmp_path, monkeypatch):
    output = ("TOTAL  12996  80  99.38%\n"
              "FAIL Required test coverage of 99.5% not reached. "
              "Total coverage: 99.38%\n"
              "3749 passed\n")
    calls = _run(tmp_path, monkeypatch, output=output)
    text = calls[0]["json"]["text"]
    assert "coverage is below the gate" in text
    assert "Required test coverage of 99.5% not reached" in text


def test_the_real_ci_output_file_is_never_touched(tmp_path, monkeypatch):
    """⛔ CI tees the live run into /tmp/pytest_output.txt while this
    suite runs. A test that writes or deletes it destroys the very
    output the failure alert needs."""
    real = Path("/tmp/pytest_output.txt")
    before = real.read_bytes() if real.exists() else None
    _run(tmp_path / "a", monkeypatch, output="FAILED scripts/test_x.py::t\n")
    _run(tmp_path / "b", monkeypatch, output=None)
    after = real.read_bytes() if real.exists() else None
    if before is None:
        assert after is None
    else:
        assert after.startswith(before)  # tee may have appended
