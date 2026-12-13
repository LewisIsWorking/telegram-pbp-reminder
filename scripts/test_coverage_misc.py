"""Closing specific uncovered branches: players, helpers, state, telegram.

Each test drives the real function and asserts its observable effect.
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

sys.path.insert(0, os.path.dirname(__file__))
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


def test_checker_helpers_run_all_and_factories():
    import _test_checker_helpers as h
    assert h._utc(2026, 1, 2).isoformat().startswith("2026-01-02")
    cfg = h._make_config(); assert cfg["bot_topic_id"] == 300
    assert h._make_state()["offset"] == 0
    m = h._make_msg(1, 100, "hi", user_id=7)
    assert m["message"]["from"]["id"] == 7 and m["message"]["text"] == "hi"
    # _run_all runs globals test_* on that helper module; it currently has
    # none, so it must report 0 failed rather than crash on empty list.
    assert h._run_all() == 0
    h._reset(); assert h._sent_messages == []


def test_telegram_mock_buttons_and_answer_record():
    import _test_telegram_mock as mock
    mock._sent_messages.clear()
    assert mock._mock_send_buttons(-1, 2, "pick", [[("A", "a")]]) == 99999
    assert mock._mock_answer("cb9", "ok") is True
    kinds = [m["type"] for m in mock._sent_messages]
    assert kinds == ["buttons", "answer"]
    assert mock._sent_messages[0]["buttons"] == [[("A", "a")]]
    assert mock._sent_messages[1]["cb_id"] == "cb9"


def test_left_notice_skips_pair_without_pbp_and_pair_without_chat():
    from players.left_notice import announce_left, played_in
    cfg = {"group_id": -100, "topic_pairs": [
        {"code": "CX", "name": "NoPbp", "chat_topic_id": 9},
        {"code": "C04", "name": "Magni", "pbp_topic_ids": [111],
         "chat_topic_id": 4, "roster_target": 6},
        {"code": "C06", "name": "NoChat", "pbp_topic_ids": [222],
         "roster_target": 6}]}
    state = {"players": {
        "111:1": {"user_id": "1", "pbp_topic_id": "111",
                  "last_post_time": (NOW - timedelta(days=1)).isoformat()},
        "222:1": {"user_id": "1", "pbp_topic_id": "222",
                  "last_post_time": (NOW - timedelta(days=1)).isoformat()}}}
    found = played_in(cfg, state, "1", NOW)
    assert [p["code"] for p, _ in found] == ["C04", "C06"]  # CX skipped (line 24)
    sent = []
    n = announce_left(cfg, state, 1, "Ana", "Discord server", now=NOW,
                      send=lambda g, t, txt: sent.append(t) or True)
    assert n == 1 and sent == [4]  # C06 has no chat topic: skipped (line 55)


def test_left_notice_default_send_uses_telegram_mock():
    from players.left_notice import announce_left
    import _test_telegram_mock as mock
    mock._sent_messages.clear()
    cfg = {"group_id": -100, "topic_pairs": [
        {"code": "C04", "name": "Magni", "pbp_topic_ids": [111],
         "chat_topic_id": 4, "roster_target": 6}]}
    state = {"players": {"111:1": {"user_id": "1", "pbp_topic_id": "111",
               "last_post_time": (NOW - timedelta(days=1)).isoformat()}}}
    assert announce_left(cfg, state, 1, "Ana", "Discord", now=NOW) == 1
    assert mock._sent_messages and "has left" in mock._sent_messages[-1]["text"]


def test_left_notice_telegram_leave_wrong_group_and_bot_user():
    from players.left_notice import on_telegram_leave
    cfg = {"group_id": -100, "topic_pairs": []}
    wrong = {"chat_member": {"chat": {"id": -999},
             "old_chat_member": {"status": "member"},
             "new_chat_member": {"status": "left", "user": {"id": 1}}}}
    assert on_telegram_leave(wrong, cfg, {}, send=lambda *a: True) is False
    bot = {"message": {"chat": {"id": -100},
           "left_chat_member": {"id": 5, "is_bot": True, "first_name": "Bot"}}}
    called = []
    assert on_telegram_leave(bot, cfg, {}, send=lambda *a: called.append(a)) is True
    assert called == []  # bots never announced, but it was a leave


def test_token_owner_empty_and_first_word_and_startswith():
    from players.token_nudge import _owner
    chars = {"7": "Joseph", "8": "Kitt"}
    assert _owner("", chars) is None
    assert _owner("   ", chars) is None
    assert _owner("Joseph's Familiar", chars) == "7"      # startswith branch
    assert _owner("Kitt | Ryo", chars) == "8"             # first-word branch
    assert _owner("Nobody Else", chars) is None


def test_token_nudge_skips_pair_without_chat_code_or_pbp():
    from players.token_nudge import check_default_tokens
    cfg = {"group_id": -1, "topic_pairs": [
        {"chat_topic_id": 1, "pbp_topic_ids": [111]},          # no code
        {"code": "C04", "pbp_topic_ids": [111]},               # no chat
        {"code": "C05", "chat_topic_id": 2}]}                  # no pbp
    reads = []
    check_default_tokens(cfg, {}, now=NOW,
                         scene=lambda c: reads.append(c) or None,
                         send=lambda *a: True)
    assert reads == []


def test_dual_class_recent_handles_bad_stamps():
    from players.dual_class_help import _recent, TOPIC_COOLDOWN
    assert _recent("not-a-date", NOW, TOPIC_COOLDOWN) is False
    assert _recent(12345, NOW, TOPIC_COOLDOWN) is False  # TypeError path
    assert _recent(NOW.isoformat(), NOW, TOPIC_COOLDOWN) is True
    assert _recent(None, NOW, TOPIC_COOLDOWN) is False


def test_proxy_own_none_proxy_present_returns_proxy_time():
    from players.proxy import effective_post_time
    state = {"players": {"111:9": {"user_id": "9", "username": "proxy1",
               "pbp_topic_id": "111",
               "last_post_time": "2026-12-10T00:00:00+00:00"}}}
    seat = {"played_by": "@proxy1", "last_post_time": "junk"}
    got = effective_post_time(seat, "111", state)
    assert got is not None and got.day == 10
    # proxy present but own also present and later -> later wins
    seat2 = {"played_by": "proxy1", "last_post_time": "2026-12-12T00:00:00+00:00"}
    assert effective_post_time(seat2, "111", state).day == 12


def test_history_post_roster_no_config_returns_quietly(capsys):
    from players.history import post_roster, on_join
    post_roster("111", {}, {})          # line 39: falsy config
    post_roster("111", None, {})
    state = {}
    on_join("111", "1", "Ana", "ana", state, config=None)
    assert state["player_history"][0]["name"] == "Ana"


def test_state_load_missing_key_falls_back_to_none(monkeypatch, tmp_path):
    import state as st
    monkeypatch.setattr(st, "_state_dir", lambda: tmp_path)
    # Build a store whose load_partition returns a dict missing a key that
    # PARTITIONS expects via raw[k] would KeyError? Code guards `if k in raw`,
    # so force KeyError by a partition whose keys list contains a key and
    # load_partition returns a dict subclass raising on `in`? Simpler: patch
    # PARTITIONS to a fake partition and StateStore to raise KeyError.
    real_store = st.StateStore
    class BoomStore(real_store):
        def partition_exists(self, p): return True
        def load_partition(self, p): raise KeyError(p)
    monkeypatch.setattr(st, "StateStore", BoomStore)
    assert st._load_from_files() is None


def test_queue_exists_true_and_false(tmp_path):
    from state_store import StateStore
    store = StateStore(state_dir=tmp_path)
    assert store.queue_exists("40585") is False
    store.save_queue("40585", {"topic_queues": {}})
    assert store.queue_exists("40585") is True
    assert store.load_queue("40585") == {"topic_queues": {}}


def test_real_telegram_delete_message_delegates(monkeypatch):
    # telegram.py in sys.modules is the mock under pytest; load real file fresh.
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location(
        "real_telegram_cov", pathlib.Path(__file__).parent / "telegram.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    calls = []
    monkeypatch.setattr(mod, "_post", lambda *a, **k: calls.append(a) or True)
    import posting.safe_delete as sd
    orig = sd.perform_guarded_delete
    monkeypatch.setattr(sd, "perform_guarded_delete",
                        lambda c, m, post: orig(c, m, post) if False else calls.append((c, m)) or "done")
    # perform_guarded_delete is imported inside delete_message from posting.safe_delete,
    # so patching the module attr is seen at call time.
    assert mod.delete_message(-100, 42) == "done"
    assert calls[-1] == (-100, 42)
