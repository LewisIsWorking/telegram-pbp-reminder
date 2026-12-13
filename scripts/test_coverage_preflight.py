"""Coverage for preflight gate and state_jobs API fetcher."""

import json
import sys
from datetime import datetime, timezone

from preflight import gate
from preflight.state_jobs import make_fetch_jobs

NOW = datetime(2026, 9, 6, 14, tzinfo=timezone.utc)


def _gate_main(monkeypatch, tmp_path, argv, heartbeat_age=0.1):
    calls = {"debug": 0, "watch": 0, "alert": []}
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(gate, "debug_ping",
                        lambda: calls.__setitem__("debug", calls["debug"] + 1) or 0)
    monkeypatch.setattr(gate, "watch",
                        lambda: calls.__setitem__("watch", calls["watch"] + 1) or 0)
    monkeypatch.setattr(gate, "read_heartbeat", lambda: {"written_at": "x"})
    monkeypatch.setattr(gate, "heartbeat_age_hours",
                        lambda record, now: heartbeat_age)
    monkeypatch.setattr(gate, "fetch_runs", lambda *a, **k: None)
    monkeypatch.setattr(gate, "write_heartbeat", lambda: {"written_at": "y"})
    monkeypatch.setattr(gate, "send_alert",
                        lambda *a, **k: calls["alert"].append(a))
    monkeypatch.setattr(gate, "notify_debug", lambda text: None)
    monkeypatch.setattr(gate, "publish_halt", lambda halt: None)
    monkeypatch.setattr(gate, "drop_stale_heartbeat_reason",
                        lambda reasons, runs, hb, rid: (reasons, ""))
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    return gate.main(), calls


class TestGateDispatch:
    def test_debug_ping_flag_calls_debug_ping(self, monkeypatch, tmp_path):
        rc, calls = _gate_main(monkeypatch, tmp_path, ["gate", "--debug-ping"])
        assert rc == 0
        assert calls["debug"] == 1 and calls["watch"] == 0

    def test_watch_flag_calls_watch(self, monkeypatch, tmp_path):
        rc, calls = _gate_main(monkeypatch, tmp_path, ["gate", "--watch"])
        assert rc == 0
        assert calls["watch"] == 1 and calls["debug"] == 0

    def test_missing_heartbeat_is_reported_but_gate_still_runs(
            self, monkeypatch, tmp_path, capsys):
        rc, _ = _gate_main(monkeypatch, tmp_path, ["gate"], heartbeat_age=None)
        assert rc == 0
        assert "no readable heartbeat yet" in capsys.readouterr().out

    def test_gate_watch_passes_gate_wiring(self, monkeypatch):
        seen = []

        def fake_watch(fetch_runs, send_alert, notify, notify_debug):
            seen.append((fetch_runs, send_alert, notify, notify_debug))
            return 7

        monkeypatch.setattr("preflight.watchdog.watch", fake_watch)
        assert gate.watch() == 7
        assert seen[0][0] is gate.fetch_runs
        assert seen[0][3] is gate.notify_debug

    def test_debug_ping_without_repo_skips_fetch_and_sends_report(
            self, monkeypatch):
        sent = []
        monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
        monkeypatch.setattr(gate, "read_heartbeat",
                            lambda: {"written_at": "2026-09-06T00:00:00+00:00",
                                     "last_run_id": "9", "last_run_attempt": "1"})
        monkeypatch.setattr(gate, "heartbeat_age_hours", lambda r, n: 1.5)
        monkeypatch.setattr(gate, "notify_debug", lambda text: sent.append(text))
        monkeypatch.setattr(
            gate, "fetch_runs",
            lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
        assert gate.debug_ping() == 0
        assert len(sent) == 1
        assert "PING: manual check" in sent[0]
        assert "HEARTBEAT" in sent[0]

    def test_debug_ping_with_repo_fetches_runs(self, monkeypatch):
        sent = []
        seen = []
        monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
        monkeypatch.setenv("GITHUB_TOKEN", "tok")
        monkeypatch.setenv("GITHUB_RUN_ID", "42")
        monkeypatch.setattr(gate, "read_heartbeat", lambda: None)
        monkeypatch.setattr(gate, "heartbeat_age_hours", lambda r, n: None)
        monkeypatch.setattr(gate, "fetch_runs",
                            lambda repo, token: seen.append((repo, token)) or [])
        monkeypatch.setattr(gate, "notify_debug", lambda text: sent.append(text))
        assert gate.debug_ping() == 0
        assert seen == [("o/r", "tok")]
        assert "age: unknown" in sent[0]


class _Response:
    def __init__(self, status_code=200, payload=None, exc=None):
        self.status_code = status_code
        self._payload = payload or {"jobs": [{"name": "run"}]}
        self._exc = exc

    def json(self):
        if self._exc:
            raise self._exc
        return self._payload


class _Session:
    def __init__(self, response=None, exc=None):
        self.response = response
        self.exc = exc
        self.calls = []

    def get(self, url, headers=None, timeout=None):
        self.calls.append((url, headers, timeout))
        if self.exc:
            raise self.exc
        return self.response


class TestMakeFetchJobs:
    def test_no_run_id_returns_none_without_call(self):
        session = _Session(_Response())
        fetch = make_fetch_jobs("o/r", "tok", session=session)
        assert fetch(None) is None
        assert fetch(0) is None
        assert session.calls == []

    def test_success_returns_jobs_and_sends_auth(self):
        session = _Session(_Response(payload={"jobs": [{"name": "run"}]}))
        fetch = make_fetch_jobs("o/r", "tok", session=session)
        assert fetch(99) == [{"name": "run"}]
        url, headers, timeout = session.calls[0]
        assert url.endswith("/actions/runs/99/jobs")
        assert headers["Authorization"] == "Bearer tok"
        assert timeout == 20

    def test_non_200_returns_none(self):
        fetch = make_fetch_jobs("o/r", "tok",
                                session=_Session(_Response(status_code=404)))
        assert fetch(1) is None

    def test_request_exception_returns_none(self):
        import requests
        fetch = make_fetch_jobs("o/r", "tok",
                                session=_Session(exc=requests.ConnectTimeout("slow")))
        assert fetch(1) is None

    def test_bad_json_returns_none(self):
        fetch = make_fetch_jobs(
            "o/r", "tok",
            session=_Session(_Response(exc=json.JSONDecodeError("x", "y", 0))))
        assert fetch(1) is None


def test_publish_halt_without_output_env_is_noop(monkeypatch):
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    gate.publish_halt(True)
    gate.publish_halt(False)


def test_gate_reexports_watch_helpers_have_expected_callables():
    assert callable(gate.notify) and callable(gate.notify_debug)
    assert callable(gate.fetch_conclusions)
