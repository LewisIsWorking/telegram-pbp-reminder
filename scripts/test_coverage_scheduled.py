"""Coverage tests for scheduled modules: potw, countdown, roundup,
gm_escalation, due.missed_days, schedule_intervals, schedule_delivery
and roster_nudge. Complements the existing per-module test files."""

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(__file__))

_MON = datetime(2026, 8, 10, 9, 0, tzinfo=timezone.utc)   # a Monday
_THU = datetime(2026, 8, 13, 9, 0, tzinfo=timezone.utc)   # a Thursday
_NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


def _maps(to_chat, to_name):
    return SimpleNamespace(to_chat=to_chat, to_name=to_name)


def _boons_file(tmp_path, monkeypatch):
    import helpers
    p = tmp_path / "boons.json"
    p.write_text(json.dumps(["A boon"]), encoding="utf-8")
    monkeypatch.setattr(helpers, "BOONS_PATH", str(p))
    return p


class TestPotwGaps:
    def test_missing_boons_file_falls_back_and_stamps_quiet_week(self, tmp_path, monkeypatch, tg_mock):
        import helpers
        from scheduled.potw import player_of_the_week
        from scheduled.potw_schedule import week_key
        monkeypatch.setattr(helpers, "BOONS_PATH", str(tmp_path / "missing.json"))
        monkeypatch.setattr("scheduled.potw._gather_potw_candidates", lambda *a, **k: [])
        config = {"group_id": -100, "topic_pairs": [{"pbp_topic_ids": [100], "name": "Kibwe"}]}
        state = {}
        player_of_the_week(config, state, now=_MON, maps=_maps({"100": 200}, {"100": "Kibwe"}))
        assert state["potw_week"]["100"] == week_key(_MON)
        assert not tg_mock.send_message_id.called

    def test_disabled_feature_skips_without_stamp(self, tmp_path, monkeypatch, tg_mock):
        from scheduled.potw import player_of_the_week
        _boons_file(tmp_path, monkeypatch)
        def boom(*a, **k):
            raise AssertionError("gather must not run for a disabled campaign")
        monkeypatch.setattr("scheduled.potw._gather_potw_candidates", boom)
        config = {"group_id": -100, "topic_pairs": [
            {"pbp_topic_ids": [100], "name": "Kibwe", "disabled_features": ["potw"]}]}
        state = {}
        player_of_the_week(config, state, now=_MON, maps=_maps({"100": 200}, {"100": "Kibwe"}))
        assert "100" not in state.get("potw_week", {})
        assert not tg_mock.send_message_id.called

    def test_unmapped_topic_is_skipped(self, tmp_path, monkeypatch, tg_mock):
        from scheduled.potw import player_of_the_week
        _boons_file(tmp_path, monkeypatch)
        config = {"group_id": -100, "topic_pairs": []}
        state = {}
        player_of_the_week(config, state, now=_MON, maps=_maps({"100": 200}, {}))
        assert "100" not in state.get("potw_week", {})
        assert not tg_mock.send_message_id.called

    def test_no_candidates_stamps_week(self, tmp_path, monkeypatch, tg_mock):
        from scheduled.potw import player_of_the_week
        from scheduled.potw_schedule import week_key
        _boons_file(tmp_path, monkeypatch)
        monkeypatch.setattr("scheduled.potw._gather_potw_candidates", lambda *a, **k: [])
        config = {"group_id": -100, "topic_pairs": [{"pbp_topic_ids": [100], "name": "Kibwe"}]}
        state = {}
        player_of_the_week(config, state, now=_MON, maps=_maps({"100": 200}, {"100": "Kibwe"}))
        assert state["potw_week"]["100"] == week_key(_MON)


class TestPotwCountdownGaps:
    def _standings(self, monkeypatch, config, maps, gather):
        from scheduled.potw_countdown import _standings_for
        monkeypatch.setattr("scheduled.potw_countdown._gather_potw_candidates", gather)
        return _standings_for(config, {}, maps, _THU)

    def test_disabled_feature_excluded(self, monkeypatch):
        config = {"topic_pairs": [{"pbp_topic_ids": [100], "name": "Kibwe",
                                    "disabled_features": ["potw"]}]}
        rows = self._standings(monkeypatch, config, _maps({"100": 1}, {"100": "Kibwe"}),
                               lambda *a, **k: [{"avg_gap_hours": 1}])
        assert rows == []

    def test_unnamed_campaign_excluded(self, monkeypatch):
        rows = self._standings(monkeypatch, {"topic_pairs": []},
                               _maps({"100": 1}, {}), lambda *a, **k: [{"avg_gap_hours": 1}])
        assert rows == []

    def test_no_candidates_excluded(self, monkeypatch):
        config = {"topic_pairs": [{"pbp_topic_ids": [100], "name": "Kibwe"}]}
        rows = self._standings(monkeypatch, config, _maps({"100": 1}, {"100": "Kibwe"}),
                               lambda *a, **k: [])
        assert rows == []

    def test_no_bot_topic_posts_nothing(self, tg_mock):
        from scheduled.potw_countdown import post_potw_countdown
        post_potw_countdown({"group_id": -100}, {}, now=_THU, maps=_maps({}, {}))
        assert not tg_mock.send_message.called

    def test_already_done_posts_nothing(self, tg_mock):
        from scheduled.potw_countdown import post_potw_countdown
        from scheduled.potw_schedule import week_key
        state = {"last_potw_countdown": week_key(_THU)}
        post_potw_countdown({"group_id": -100, "bot_topic_id": 9}, state,
                            now=_THU, maps=_maps({}, {}))
        assert not tg_mock.send_message.called


class TestPotwRoundupGap:
    def test_no_bot_topic_posts_nothing(self, tg_mock):
        from scheduled.potw_roundup import post_potw_roundup
        awarded = [{"campaign": "Kibwe", "pid": "100", "winner": {"user_id": "u1"}}]
        post_potw_roundup({"group_id": -100}, {}, awarded, now=_MON)
        assert not tg_mock.send_message.called


class TestGmEscalationGaps:
    def test_bad_entries_are_skipped_and_oldest_wins(self):
        from scheduled.gm_escalation import _oldest_hours
        good = (_NOW - timedelta(hours=20)).strftime("%Y-%m-%d %H:%M:%S")
        entries = [{"time": "not-a-date"}, {"nope": 1}, {"time": good}]
        assert _oldest_hours(entries, _NOW) == 20.0

    def test_empty_scan_returns_quietly(self, monkeypatch, tg_mock):
        from scheduled.gm_escalation import check_gm_escalation
        monkeypatch.setattr("scheduled.gm_escalation.scan_transcripts", lambda c, s: {})
        config = {"gm_user_id": 42, "bot_topic_id": 9, "group_id": -100}
        state = {}
        check_gm_escalation(config, state, now=_NOW)
        assert not tg_mock.send_message.called
        assert "gm_escalation" not in state

    def test_corrupt_last_at_still_sends(self, monkeypatch, tg_mock):
        from scheduled.gm_escalation import check_gm_escalation
        old = (_NOW - timedelta(hours=20)).strftime("%Y-%m-%d %H:%M:%S")
        scanned = {"100": {"campaign": "Kibwe", "code": "C06", "entries": [{"time": old}]}}
        monkeypatch.setattr("scheduled.gm_escalation.scan_transcripts", lambda c, s: scanned)
        config = {"gm_user_id": 42, "bot_topic_id": 9, "group_id": -100}
        state = {"gm_escalation": {"last_at": "garbage"}}
        check_gm_escalation(config, state, now=_NOW)
        assert tg_mock.send_message.called
        assert state["gm_escalation"]["last_at"] == _NOW.isoformat()


class TestMissedDays:
    def test_none_and_short_and_non_str(self):
        from scheduled.due import missed_days
        assert missed_days(_NOW, None) is None
        assert missed_days(_NOW, "short") is None
        assert missed_days(_NOW, 20261213) is None

    def test_unparseable_date(self):
        from scheduled.due import missed_days
        assert missed_days(_NOW, "2026-99-99T00:00") is None

    def test_counts_whole_days(self):
        from scheduled.due import missed_days
        assert missed_days(_NOW, "2026-12-03") == 10
        assert missed_days(_NOW, _NOW.isoformat()) == 0


class TestScheduleIntervalGaps:
    def test_live_pids_swallows_config_errors(self, monkeypatch):
        from scheduled import schedule_intervals as si
        def boom(config):
            raise KeyError("group_id")
        monkeypatch.setattr(si, "build_topic_maps", boom)
        assert si.live_pids({}) == set()

    def test_job_pids_swallows_feature_errors(self, monkeypatch):
        from scheduled import schedule_intervals as si
        monkeypatch.setattr(si, "live_pids", lambda config: {"100"})
        def boom(config, pid, feature):
            raise AttributeError("nope")
        monkeypatch.setattr(si.helpers, "feature_enabled", boom)
        job = si.INTERVAL_JOBS[1]  # Roster summary, feature-gated
        assert si.job_pids({}, job) is None

    def test_interval_lines_skip_feature_off_everywhere(self, monkeypatch):
        from scheduled import schedule_intervals as si
        monkeypatch.setattr(si, "live_pids", lambda config: {"100"})
        monkeypatch.setattr(si.helpers, "feature_enabled", lambda c, p, f: False)
        lines = si.interval_lines({}, {}, _NOW)
        assert not any("Roster summary" in line for line in lines)
        assert any("Leaderboard" in line for line in lines)
