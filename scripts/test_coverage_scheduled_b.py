"""Coverage tests (part b): schedule_post empty fixed-clock day,
queue_reactions prune, queue_focus_dm empty text, schedule_table
day_label, local_time naive input, queue_silent_body empty entries."""

import os
import sys
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(__file__))

_NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)  # a Sunday
_MON = datetime(2026, 8, 10, 9, 15, tzinfo=timezone.utc)


class TestSchedulePostEmptyDay:
    def test_nothing_on_fixed_clock_today(self, monkeypatch):
        from scheduled import schedule_post
        monkeypatch.setattr(schedule_post, "todays_items", lambda c, n: [])
        monkeypatch.setattr(schedule_post, "_upcoming_days", lambda c, n: [])
        monkeypatch.setattr(schedule_post, "interval_lines", lambda c, s, n: [])
        text = schedule_post.build_schedule_text({"group_id": -100}, {}, _NOW)
        assert "Nothing on the fixed clock today." in text
        assert "Next run:" in text


class TestQueueReactionsPrune:
    def test_prune_drops_finished_writing_and_failed_only(self):
        from scheduled.queue_reactions import _prune, WRITING
        old = (_NOW - timedelta(days=40)).isoformat()
        tracked = {
            "1:10": {"emoji": WRITING, "at": old},          # finished, old -> drop
            "1:11": {"want": "x", "fails": 3},               # failed, not wanted -> drop
            "1:12": {"emoji": WRITING, "at": _NOW.isoformat()},  # fresh -> keep
            "1:13": {"want": "x", "fails": 3},               # failed but wanted -> keep
        }
        _prune(tracked, {"1:13"}, _NOW)
        assert tracked == {"1:12": {"emoji": WRITING, "at": _NOW.isoformat()},
                           "1:13": {"want": "x", "fails": 3}}


class TestQueueFocusDmEmptyText:
    def test_empty_focus_text_sends_nothing(self, monkeypatch, tg_mock):
        from scheduled.queue_focus_dm import send_focus_dm
        monkeypatch.setattr("scheduled.queue_focus_dm.focus_key", lambda *a, **k: "key-1")
        monkeypatch.setattr("scheduled.queue_focus_dm.build_focus_message",
                            lambda *a, **k: "")
        state = {}
        sent = []
        ok = send_focus_dm({"gm_user_id": 42}, state, {}, {}, _NOW,
                           send=lambda *a, **k: sent.append(a) or True)
        assert ok is False
        assert sent == []
        assert "last_focus_dm_key" not in state


class TestDayLabel:
    def test_daily_and_weekday_labels(self):
        from scheduled.schedule_table import day_label
        assert day_label(None) == "daily"
        assert day_label(0) == "Monday"
        assert day_label(6) == "Sunday"


class TestLocalTimeNaive:
    def test_naive_datetime_treated_as_utc(self, monkeypatch):
        import scheduled.local_time as lt
        monkeypatch.setattr(lt, "_zone", None)
        monkeypatch.setattr(lt, "_zone_loaded", True)
        naive = datetime(2026, 8, 10, 9, 15)
        out = lt.to_local(naive)
        assert out == naive.replace(tzinfo=timezone.utc)
        assert lt.tz_label(out) == "UTC"


class TestQueueSilentBodyEmptyEntries:
    def test_campaign_with_no_entries_is_left_out(self):
        from scheduled.queue_silent_body import queue_order, silent_since
        scanned = {"100": {"entries": []}, "200": {"entries": [{"time": "2026-12-01 00:00:00"}]}}
        assert queue_order(scanned, [], {}, _NOW) == ["200"]
        # And a never-posted silent row sorts last in its tier (line via silent_since).
        row = SimpleNamespace(pid="300", ever_posted=False, days=99)
        assert queue_order(scanned, [row], {}, _NOW) == ["200", "300"]
        assert silent_since(row, _NOW) == "~"


class TestScheduleDeliveryGaps:
    def test_covered_slots_skips_bad_timestamps(self):
        from scheduled.schedule_delivery import covered_slots
        good = (_NOW - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        runs = [{"event": "schedule", "created_at": "garbage"},
                {"event": "push", "created_at": good}]
        assert covered_slots(runs, _NOW) == 1

    def test_oldest_is_inside_when_timestamp_unreadable(self):
        from scheduled.schedule_delivery import _oldest_is_inside
        cutoff = _NOW - timedelta(hours=24)
        assert _oldest_is_inside([{"created_at": "garbage"}], cutoff) is True
        old = (_NOW - timedelta(hours=48)).isoformat().replace("+00:00", "Z")
        assert _oldest_is_inside([{"created_at": old}], cutoff) is False


class TestRosterNudgeGap:
    def test_corrupt_last_nudge_still_posts(self, tg_mock):
        from scheduled.roster_nudge import post_roster_nudge
        config = {"group_id": -100, "bot_topic_id": 999, "topic_pairs": [
            {"pbp_topic_ids": [100], "code": "C04", "name": "Test", "roster_target": 6}]}
        state = {"last_roster_nudge": "not-a-date",
                 "last_roster_snapshot": "C04:0/6", "players": {}}
        post_roster_nudge(config, state, now=_NOW)
        assert state["last_roster_nudge"] == _NOW.isoformat()
        assert tg_mock.send_message.called
