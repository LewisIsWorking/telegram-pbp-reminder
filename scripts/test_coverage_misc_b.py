"""Closing uncovered branches: transcript edits, combat, helpers, queues."""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


def test_edits_apply_edit_guards(tmp_path, monkeypatch):
    from transcript import edits, logger as _logger
    monkeypatch.setattr(_logger, "_LOGS_DIR", tmp_path)
    # line 63: no message_id / slash command
    assert edits.apply_edit({}, set(), {}) is False
    assert edits.apply_edit({"message_id": 5, "text": "/cmd"}, set(), {}) is False
    # line 71: log file does not exist
    parsed = {"message_id": 5, "text": "hello", "pid": "111", "user_id": "7",
              "campaign_name": "C04 Test", "msg_time_iso": "2026-12-01T00:00:00+00:00",
              "raw_text": "hello"}
    cfg = {"group_id": -1, "topic_pairs": []}
    assert edits.apply_edit(parsed, set(), cfg) is False


def test_edits_apply_edit_missing_entry_returns_false(tmp_path, monkeypatch):
    from transcript import edits, logger as _logger
    from transcript.logger import sanitize_dirname
    monkeypatch.setattr(_logger, "_LOGS_DIR", tmp_path)
    folder = tmp_path / sanitize_dirname("C04 Test"); folder.mkdir(parents=True)
    (folder / "2026-12.md").write_text("no entry here\n", encoding="utf-8")
    parsed = {"message_id": 5, "text": "hello", "pid": "111", "user_id": "7",
              "campaign_name": "C04 Test", "msg_time_iso": "2026-12-01T00:00:00+00:00",
              "raw_text": "hello", "user_name": "Ana", "username": "ana",
              "user_last_name": ""}
    # line 76: replace_entry returns None (message not in transcript)
    assert edits.apply_edit(parsed, set(), {"group_id": -1, "topic_pairs": []}) is False


def test_inventory_fetch_unreachable_returns_none():
    import requests
    from combat.inventory_records import fetch_inventories
    def boom(*a, **k): raise requests.RequestException("down")
    assert fetch_inventories(get=boom, env={"PATHWARS_BOT_READ_KEY": "k"}) is None


def test_post_map_once_render_failures():
    from combat.post_map_once import render
    cfg = {"topic_pairs": [{"code": "C04", "pbp_topic_ids": [111]}]}
    pair, jpeg, why = render(cfg, "C99", "Zerius")
    assert pair is None and "no campaign" in why
    pair, jpeg, why = render(cfg, "C04", "Zerius", scene=lambda c: (None, "no scene"))
    assert pair is None and why == "no scene"
    view = {"tokens": []}
    pair, jpeg, why = render(cfg, "C04", "Zerius", scene=lambda c: (view, ""),
                             draw=lambda v, n: b"x")
    assert pair is None and "no token" in why


def test_turn_maps_default_post_and_feature_off_skip(monkeypatch):
    from combat.turn_maps import post_turn_maps, due_maps
    cfg = {"group_id": -1, "topic_pairs": [
        {"code": "C04", "pbp_topic_ids": [111], "combat_topic_id": 9}]}
    state = {}
    snap = {"encounterId": "e1", "round": 1,
            "allies": [{"acted": True, "telegramUserId": "7", "name": "Hero"}]}
    assert due_maps(state, "111", snap) == []          # first look: remembered only
    snap2 = {"encounterId": "e1", "round": 1,
             "allies": [{"acted": True, "telegramUserId": "8", "name": "Other"}]}
    assert due_maps(state, "111", snap2) == ["Other"]
    # default post=None path loads real post_map; monkeypatch it to record.
    import combat.map_view as mv
    calls = []
    monkeypatch.setattr(mv, "post_map",
                        lambda *a, **k: calls.append((a, k)) or True)
    import helpers
    monkeypatch.setattr(helpers, "feature_enabled", lambda *a: False)
    assert post_turn_maps(cfg, {}, [{"code": "C04", "snapshot": snap2}]) == 0  # line 42 skip
    monkeypatch.setattr(helpers, "feature_enabled", lambda *a: True)
    st2 = {}
    assert post_turn_maps(cfg, st2, [{"code": "C04", "snapshot": snap}]) == 0  # first look
    assert post_turn_maps(cfg, st2, [{"code": "C04", "snapshot": snap2}]) == 1  # default post used
    assert calls and calls[-1][1].get("quiet") is True


def test_foundry_ping_waiting_send_failure_returns_false(monkeypatch):
    from combat import foundry_sync as fs
    cfg = {"group_id": -1, "topic_pairs": [
        {"code": "C04", "pbp_topic_ids": [111], "combat_topic_id": 9}]}
    state = {"combat": {"111": {"waiting_user_ids": ["7"]}}, "players": {}}
    monkeypatch.setattr(fs.tg, "send_message", lambda *a, **k: False)
    monkeypatch.setattr(fs.helpers, "is_away", lambda *a, **k: None)
    assert fs.ping_waiting(cfg, state, "111", NOW, "Round 1") is False
    empty = {"combat": {"111": {"waiting_user_ids": []}}, "players": {}}
    assert fs.ping_waiting(cfg, empty, "111", NOW, "Round 1") is False  # line 117


def test_encounter_player_unknown_returns_none():
    from combat.encounter_records import _player
    state = {"players": {"x": {"user_id": "7", "pbp_topic_id": "999", "username": "joe"}}}
    assert _player(state, "111", "7") is None
    assert _player(state, "999", "7") == "@joe"
    assert _player(state, "999", None) is None


def test_parse_message_no_thread_returns_none():
    from parsing.message import parse_message
    class M: all_pbp_ids = {"111"}
    assert parse_message({"chat": {"id": -1}}, M()) is None


def test_try_get_name_missing_pair_and_blank_name():
    from helpers_pkg.campaigns import try_get_name
    cfg = {"topic_pairs": [{"pbp_topic_ids": [111]}]}  # no name key
    assert try_get_name(cfg, "999") is None
    assert try_get_name(cfg, "111") is None


def test_campaign_route_unknown_pid_returns_none():
    from helpers_pkg.routes import campaign_route
    cfg = {"topic_pairs": [{"code": "C04", "pbp_topic_ids": [111]}],
           "notification_routes": {"bot_health": {"chat_id": -5, "campaigns": {"C04": 3}}}}
    assert campaign_route(cfg, "bot_health", "999") is None
    assert campaign_route(cfg, "bot_health", "111") == (-5, 3)


def test_signpost_missing_stamp_delete_attempt_and_failed_send(monkeypatch):
    import telegram as tg
    from scheduled.topic_queue_signpost import retire_signpost, post_signpost
    deleted = []
    monkeypatch.setattr(tg, "delete_message", lambda g, m: deleted.append(m) or True)
    slot = {"signpost_msg_id": 501, "signpost_fingerprint": "f"}  # no stamp: line 50
    retire_signpost(-1, slot, NOW)
    assert deleted == [501] and "signpost_msg_id" not in slot
    # failed send: lines 78-79 (exception path)
    def boom(*a, **k): raise RuntimeError("nope")
    monkeypatch.setattr(tg, "send_message_id", boom)
    slot2 = {}
    post_signpost(-1, "40585", slot2, 1, "https://t.me/x/1", "fp", NOW)
    assert "signpost_msg_id" not in slot2


def test_clear_past_wall_uneditable_falls_through(monkeypatch):
    import telegram as tg
    from scheduled.topic_queue_clear import _clear_thread_queue
    sent = []
    monkeypatch.setattr(tg, "send_message_id",
                        lambda g, t, txt: sent.append(txt) or 4242)
    monkeypatch.setattr(tg, "unpin_message", lambda *a: True)
    monkeypatch.setattr(tg, "delete_message", lambda *a: True)
    monkeypatch.setattr(tg, "edit_message", lambda *a, **k: False)
    old = (NOW - timedelta(hours=100)).isoformat()
    slot = {"msg_ids": [900, 901], "pin_id": 900, "fingerprint": "x",
            "last_posted_at": old, "pending_delete": []}
    _clear_thread_queue(-1, "40585", slot, pid="40585", state=None,
                        config={"group_id": -1, "topic_pairs": []}, now=NOW)
    # line 96 printed, then fell through: fresh caught-up sent, slot reset
    assert sent and slot["caught_up_msg_id"] == 4242 and slot["msg_ids"] == []




def test_checker_helpers_run_all_executes_pass_and_fail():
    import _test_checker_helpers as h
    h.test_cov_pass = lambda: None
    def _fail(): raise AssertionError("boom")
    h.test_cov_fail = _fail
    try:
        assert h._run_all() == 1
    finally:
        del h.test_cov_pass, h.test_cov_fail


def test_helpers_extra_branches():
    from players.token_nudge import _owner
    # first-word branch (line 54): full name is not a prefix of the token name
    assert _owner("Kitt Jones", {"8": "Kitt Smith"}) == "8"
    from helpers_pkg.routes import campaign_route
    import pytest
    with pytest.raises(KeyError):
        campaign_route({"topic_pairs": []}, "bogus_route", "111")


def test_signpost_missing_stamp_failed_delete_is_parked(monkeypatch):
    import telegram as tg
    from scheduled.topic_queue_signpost import retire_signpost
    monkeypatch.setattr(tg, "delete_message", lambda g, m: False)
    slot = {"signpost_msg_id": 502, "signpost_fingerprint": "f"}
    retire_signpost(-1, slot, NOW)
    assert slot["pending_delete"] == [502] and "signpost_msg_id" not in slot
