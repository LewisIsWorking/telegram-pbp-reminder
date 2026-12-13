"""Coverage for orphan_risk, stale_features, self_repair, heartbeat, diagnostics."""

import json
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from preflight import diagnostics, orphan_risk
from preflight.heartbeat import heartbeat_age_hours
from preflight.self_repair import dispatch
from preflight.stale_features import overdue, summarise_from_disk

NOW = datetime(2026, 9, 6, 14, tzinfo=timezone.utc)


class TestOrphanRisk:
    def test_bad_timestamp_parses_as_unknown_age(self, tmp_path):
        (tmp_path / "40585.json").write_text(json.dumps({
            "pid": "C06", "topic_queues": {"1": {
                "msg_ids": [10], "last_posted_at": "not-a-date"}}}),
            encoding="utf-8")
        rows = orphan_risk.scan(NOW, directory=str(tmp_path))
        assert len(rows) == 1
        assert rows[0]["age_hours"] is None
        assert rows[0]["hours_left"] is None

    def test_missing_directory_is_reported_and_scans_empty(
            self, tmp_path, capsys):
        missing = tmp_path / "gone"
        assert orphan_risk.scan(NOW, directory=str(missing)) == []
        assert "cannot list" in capsys.readouterr().out

    def test_non_json_and_bad_json_files_are_skipped(self, tmp_path, capsys):
        (tmp_path / "notes.txt").write_text("ignore me", encoding="utf-8")
        (tmp_path / "bad.json").write_text("{broken", encoding="utf-8")
        (tmp_path / "good.json").write_text(json.dumps({
            "pid": "C01", "topic_queues": {"2": {
                "msg_ids": [11],
                "last_posted_at": "2026-09-06T12:00:00+00:00"}}}),
            encoding="utf-8")
        rows = orphan_risk.scan(NOW, directory=str(tmp_path))
        assert [r["msg_ids"] for r in rows] == [[11]]
        assert rows[0]["pid"] == "C01"
        assert "cannot read bad.json" in capsys.readouterr().out

    def test_slot_without_pid_falls_back_to_filename(self, tmp_path):
        (tmp_path / "51357.json").write_text(json.dumps({
            "topic_queues": {"3": {
                "msg_ids": [12],
                "last_posted_at": "2026-09-06T13:00:00+00:00"}}}),
            encoding="utf-8")
        rows = orphan_risk.scan(NOW, directory=str(tmp_path))
        assert rows[0]["pid"] == "51357"

    def test_non_dict_slot_is_skipped(self, tmp_path):
        (tmp_path / "40585.json").write_text(json.dumps({
            "pid": "C06", "topic_queues": {"4": "nope"}}), encoding="utf-8")
        assert orphan_risk.scan(NOW, directory=str(tmp_path)) == []


class TestStaleFeaturesDisk:
    def test_missing_state_file_is_reported(self, tmp_path):
        text = summarise_from_disk(NOW, path=str(tmp_path / "nope.json"))
        assert text.startswith("Scheduled jobs: cannot read state (")

    def test_bad_json_state_file_is_reported(self, tmp_path):
        path = tmp_path / "live.json"
        path.write_text("{nope", encoding="utf-8")
        text = summarise_from_disk(NOW, path=str(path))
        assert "cannot read state" in text

    def test_overdue_and_summary_when_disabled_everywhere(
            self, monkeypatch):
        """Line 115: a known job whose feature is off in every campaign."""
        config = {"topic_pairs": [{
            "name": "Only", "chat_topic_id": 1, "pbp_topic_ids": [1],
            "disabled_features": ["recruitment"]}]}
        state = {"last_recruitment_check": {"1": "2026-08-01T00:00:00+00:00"}}
        assert overdue(state, NOW, config) == []

    def test_summarise_from_disk_tolerates_config_failure(
            self, monkeypatch, tmp_path):
        state_path = tmp_path / "live.json"
        state_path.write_text(json.dumps(
            {"last_diagnostic": "2026-09-06"}), encoding="utf-8")

        def boom():
            raise RuntimeError("no config here")

        monkeypatch.setattr("helpers_pkg.config.load_config", boom)
        text = summarise_from_disk(NOW, path=str(state_path))
        assert text == "Scheduled jobs: 1 tracked, 0 overdue"


class _FakeResponse:
    def __init__(self, status):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestSelfRepairDispatch:
    def test_successful_dispatch_is_reported(self):
        calls = []

        def fake_urlopen(request, timeout=None):
            calls.append((request, timeout))
            return _FakeResponse(204)

        with patch("urllib.request.urlopen", fake_urlopen):
            ok, detail = dispatch("o/r", "tok")
        assert ok is True
        assert detail == "dispatched pbp-reminder.yml on main"
        request, timeout = calls[0]
        assert timeout == 20
        assert request.full_url.endswith("/workflows/pbp-reminder.yml/dispatches")

    def test_unexpected_status_is_reported(self):
        with patch("urllib.request.urlopen",
                   lambda req, timeout=None: _FakeResponse(500)):
            ok, detail = dispatch("o/r", "tok")
        assert ok is False
        assert detail == "unexpected status 500"

    @pytest.mark.parametrize("code", [401, 403, 404, 500])
    def test_http_errors_name_the_fix_only_for_auth(self, code):
        err = urllib.error.HTTPError("u", code, "Forbidden", {}, None)
        with patch("urllib.request.urlopen", side_effect=err):
            ok, detail = dispatch("o/r", "tok")
        assert ok is False
        if code in (401, 403):
            assert "actions: write" in detail and str(code) in detail
        else:
            assert detail == f"HTTP {code}"


class TestHeartbeatAge:
    @pytest.mark.parametrize("record", [
        None, {}, {"written_at": None}, {"written_at": "not-a-date"},
        {"written_at": 123}, {"other": "2026-09-06"}])
    def test_unusable_records_are_unknown(self, record):
        assert heartbeat_age_hours(record, NOW) is None

    def test_naive_timestamp_is_treated_as_utc(self):
        record = {"written_at": "2026-09-06T12:00:00"}
        assert heartbeat_age_hours(record, NOW) == 2.0

    def test_small_future_skew_clamps_to_zero(self):
        record = {"written_at": (NOW + timedelta(minutes=10)).isoformat()}
        assert heartbeat_age_hours(record, NOW) == 0.0


class TestDiagnosticsCause:
    def test_fresh_history_without_heartbeat_is_undetermined(self):
        runs = [{"id": 7, "conclusion": "success",
                 "created_at": "2026-09-06T13:00:00+00:00"}]
        text = diagnostics.cause_block(runs, None, "7", 1.0)
        assert "UNDETERMINED: no readable heartbeat timestamp" in text
