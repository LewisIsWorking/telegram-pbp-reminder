"""Last coverage gaps: ci_alert in-process, gate import guard, rotation
unknown-fit priority, and the boons history backfill.

ci_alert.py runs at import, so executing it here (with the network and
config patched) is the code path, not a copy of it. The staged-copy
tests in test_coverage_ci_alert.py cover the same behaviour through a
temp tree; this file covers the real module so the coverage report
credits scripts/ci_alert.py itself.

⚠️ Load ci_alert by file path, never by module name. The staged tests
copy the whole scripts/ tree to a temp dir and prepend it to sys.path;
that entry survives (monkeypatch restores sys.path per test, but a
later import of "ci_alert" by name can still resolve to a temp copy
where the paths differ). By-path loading always executes the real file,
so coverage always lands on scripts/ci_alert.py.
"""

import importlib
import importlib.util
import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.dirname(__file__))

_NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


def _clear_ci_alert():
    sys.modules.pop("ci_alert", None)


def _import_ci_alert(monkeypatch, tmp_path, output, token, sha):
    _clear_ci_alert()
    out = tmp_path / "pytest_output.txt"
    if output is not None:
        out.write_text(output, encoding="utf-8")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("GITHUB_SHA", sha)
    import helpers_pkg.config as cfg
    import helpers_pkg.routes as routes
    monkeypatch.setattr(cfg, "load_config", lambda: {"group_id": -1001})
    monkeypatch.setattr(routes, "route", lambda config, name: (-1001, 767))
    calls = []

    import requests

    def fake_post(url, json=None, **kw):
        calls.append({"url": url, "json": json})
        return type("R", (), {"status_code": 200})()

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr("builtins.open", _open_redirect(out))
    # Execute the real file by path (see module docstring): a name
    # import can resolve to a staged temp copy left on sys.path.
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "ci_alert.py")
    spec = importlib.util.spec_from_file_location("ci_alert", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["ci_alert"] = mod
    spec.loader.exec_module(mod)
    return mod, calls


def _open_redirect(target):
    real_open = open

    def _open(path, *args, **kw):
        if str(path) == "/tmp/pytest_output.txt":
            return real_open(target, *args, **kw)
        return real_open(path, *args, **kw)

    return _open


@pytest.fixture(autouse=True)
def _restore_ci_alert():
    yield
    _clear_ci_alert()


def test_ci_alert_posts_failed_tests(monkeypatch, tmp_path, capsys):
    output = ("FAILED scripts/test_x.py::test_a - AssertionError\n"
              "FAILED scripts/test_y.py::test_b - KeyError\n")
    _mod, calls = _import_ci_alert(
        monkeypatch, tmp_path, output, "tok123", "abcdef123456")
    assert len(calls) == 1
    assert calls[0]["url"] == (
        "https://api.telegram.org/bottok123/sendMessage")
    payload = calls[0]["json"]
    assert payload["chat_id"] == -1001
    assert payload["message_thread_id"] == 767
    assert "Tests failed on push (sha: abcdef12)" in payload["text"]
    assert "test_a" in payload["text"] and "test_b" in payload["text"]
    assert "Alert posted for sha abcdef12" in capsys.readouterr().out


def test_ci_alert_posts_coverage_gaps_without_failures(monkeypatch, tmp_path):
    output = "scripts/foo.py  100  20  80%   MISSING\nTOTAL  100  5  95%\n"
    _mod, calls = _import_ci_alert(
        monkeypatch, tmp_path, output, "tok123", "abcdef123456")
    assert len(calls) == 1
    text = calls[0]["json"]["text"]
    assert "Coverage gaps:" in text and "foo.py" in text


def test_ci_alert_no_failures_points_to_actions(monkeypatch, tmp_path):
    _mod, calls = _import_ci_alert(
        monkeypatch, tmp_path, "all passed\n", "tok123", "abcdef123456")
    assert len(calls) == 1
    assert "(see GitHub Actions for details)" in calls[0]["json"]["text"]


def test_ci_alert_missing_output_file_is_reported(monkeypatch, tmp_path):
    _mod, calls = _import_ci_alert(
        monkeypatch, tmp_path, None, "tok123", "abcdef123456")
    assert len(calls) == 1
    assert "could not read output" in calls[0]["json"]["text"]


def test_ci_alert_no_token_skips_post(monkeypatch, tmp_path, capsys):
    _mod, calls = _import_ci_alert(
        monkeypatch, tmp_path, "FAILED scripts/test_x.py::test_a\n", "",
        "abcdef123456")
    assert calls == []
    assert "skipping alert" in capsys.readouterr().out


def test_gate_import_guard_inserts_scripts_dir():
    # gate.py inserts its parent scripts/ dir on sys.path at import when
    # it is not already there. Load it fresh by path with that dir
    # removed, like the save_media import test, so the guard runs.
    #
    # ⚠️ Restore the modules this reloads. Executing gate.py re-imports
    # every preflight submodule, and later tests patch attributes on
    # those module objects - a swapped-in fresh copy would leave their
    # patches aimed at a dict nobody reads, and the real send would run.
    scripts = os.path.dirname(os.path.abspath(__file__))
    removed = [p for p in sys.path if os.path.normpath(p) == os.path.normpath(scripts)]
    for p in removed:
        sys.path.remove(p)
    saved = {n: m for n, m in sys.modules.items()
             if n == "preflight" or n.startswith("preflight.")}
    for name in saved:
        sys.modules.pop(name, None)
    try:
        spec = importlib.util.spec_from_file_location(
            "preflight.gate", os.path.join(scripts, "preflight", "gate.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert os.path.normpath(scripts) in [
            os.path.normpath(p) for p in sys.path]
    finally:
        for name in [n for n in sys.modules
                     if n == "preflight" or n.startswith("preflight.")]:
            sys.modules.pop(name, None)
        sys.modules.update(saved)
        if scripts not in sys.path:
            sys.path.insert(0, scripts)


def test_rotation_priority_unknown_fit_sorts_last():
    from recruiting.rotation import _priority
    now = _NOW
    unknown = _priority({"id": "a", "fit": "bogus"}, {}, now)
    high = _priority({"id": "b", "fit": "high"}, {}, now)
    assert unknown == (0, 0.0, 3)
    assert high == (0, 0.0, 0)
    assert unknown > high


def test_boons_backfill_fills_matching_history_record():
    from boons.resolution import _store_boon
    state = {"potw_history": [
        {"user_id": "7", "campaign_pid": "40585", "boon_chosen": None}]}
    _store_boon(state, "40585", "7", "Brave", "Kibwe", _NOW)
    assert state["potw_history"][0]["boon_chosen"] == "Brave"
    assert state["player_boons"]["40585"]["7"][0]["text"] == "Brave"


def test_boons_campaign_name_falls_back_to_the_topic_id(capsys):
    # No usable name anywhere: the topic id itself is the label, never
    # the literal "Unknown" (see _resolve_campaign_name).
    from boons.resolution import _resolve_campaign_name
    assert _resolve_campaign_name({}, {}, "40585") == "40585"
    assert "could not be resolved" in capsys.readouterr().out


def test_rotation_cooldown_remaining_for_a_never_posted_venue():
    from recruiting import rotation
    venue = {"id": "never", "cooldown_days": 7}
    assert rotation.cooldown_remaining(venue, {}, _NOW) == 0.0
