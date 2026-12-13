"""Closing coverage gaps in dispatch/* and a few commands branches.

Router branches are driven through the real ``process_updates`` with
``build_topic_maps`` patched out (the pattern in
test_final_100_01_dispatch_router.py); the rest call the module under
test directly and assert on the state or message it produces.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(__file__))


# ---------------------------------------------------------------------------
# dispatch/router.py: 87, 93-94 (callback_query), 121-123 (leave),
# 182 (join with new_chat_members continues)
# ---------------------------------------------------------------------------

def _router_config():
    return {"group_id": -1001, "gm_user_ids": [], "topic_pairs": [],
            "bot_topic_id": None}


def _maps():
    maps = MagicMock()
    maps.all_pids.return_value = []
    maps.to_name = {}
    return maps


def test_callback_query_routes_to_hero_point_handler():
    from dispatch.router import process_updates
    state = {"offset": 0, "players": {}, "topics": {}}
    with patch("dispatch.router.build_topic_maps", return_value=_maps()), \
            patch("boons.hero_point.process_hero_campaign_callback") as hero:
        out = process_updates(
            [{"update_id": 7, "callback_query": {"id": "cb1", "data": "x"}}],
            _router_config(), state)
    hero.assert_called_once()
    assert hero.call_args.args[0]["id"] == "cb1"
    assert out == 8


def test_chat_member_leave_routes_to_left_notice():
    from dispatch.router import process_updates
    state = {"offset": 0, "players": {}, "topics": {}}
    update = {"update_id": 9, "chat_member": {
        "chat": {"id": -1001},
        "old_chat_member": {"status": "member"},
        "new_chat_member": {"status": "left", "user": {"id": 5}}}}
    with patch("dispatch.router.build_topic_maps", return_value=_maps()), \
            patch("players.left_notice.on_telegram_leave") as leave:
        out = process_updates([update], _router_config(), state)
    leave.assert_called_once()
    assert out == 10


def test_new_chat_members_join_is_not_treated_as_post():
    from dispatch.router import process_updates
    state = {"offset": 0, "players": {}, "topics": {}}
    msg = {"message_id": 1, "chat": {"id": -1001},
           "from": {"id": 5, "first_name": "New"},
           "new_chat_members": [{"id": 5, "first_name": "New"}]}
    with patch("dispatch.router.build_topic_maps", return_value=_maps()), \
            patch("players.username_ask.on_join") as join, \
            patch("dispatch.router.parse_message") as parse:
        process_updates([{"update_id": 11, "message": msg}],
                        _router_config(), state)
    join.assert_called_once()
    parse.assert_not_called()


def test_chooseboon_is_a_noop_and_never_tracked():
    from dispatch.router import process_updates
    state = {"offset": 0, "players": {}, "topics": {}}
    parsed = {
        "pid": "100", "thread_id": "100", "chat_topic_id": 200,
        "user_id": "U1", "user_name": "Alice", "campaign_name": "Kibwe",
        "now_iso": "2026-12-13T12:00:00+00:00",
        "msg_time_iso": "2026-12-13T12:00:00+00:00",
        "text": "/chooseboon", "raw_text": "/chooseboon",
    }
    maps = _maps()
    maps.to_group = {}
    msg = {"message_id": 3, "chat": {"id": -1001},
           "from": {"id": 1, "first_name": "Alice"}, "text": "/chooseboon"}
    with patch("dispatch.router.build_topic_maps", return_value=maps),             patch("dispatch.router.parse_message", return_value=parsed),             patch("dispatch.router.track_message") as track,             patch("dispatch.router.handle_combat_message") as combat:
        out = process_updates([{"update_id": 21, "message": msg}],
                              _router_config(), state)
    track.assert_not_called()
    combat.assert_not_called()
    assert out == 22


# ---------------------------------------------------------------------------
# dispatch/tracking.py: 100-105 (unknown poll voter identification)
# ---------------------------------------------------------------------------

def test_tracking_identifies_unknown_poll_voter():
    from dispatch.tracking import track_message
    now = datetime.now(timezone.utc)
    parsed = {
        "user_id": "V9", "username": "vicky", "first_name": "Vicky",
                "user_name": "Vicky", "user_last_name": "", "campaign_name": "Kibwe", "pid": "100",
        "is_gm": False, "thread_id": "100", "text": "hi",
        "raw_text": "hi", "msg_time_iso": now.isoformat(),
        "message_id": 77,
    }
    state = {
        "topics": {}, "message_counts": {}, "post_timestamps": {},
        "players": {}, "removed_players": {}, "warned_absent": {},
        "poll_unknown_voters": {"C06": ["V9", "OTHER"]},
    }
    config = {"group_id": -1001, "gm_user_ids": [], "bot_topic_id": 999}
    with patch("dispatch.poll_notify.identify_unknown_voter") as identify:
        track_message(parsed, state, config, set(), MagicMock())
    identify.assert_called_once()
    args = identify.call_args.args
    assert args[0] == "V9" and args[1] == "Vicky" and args[3] == "C06"
    assert state["poll_unknown_voters"]["C06"] == ["V9", "OTHER"]


# ---------------------------------------------------------------------------
# dispatch/cmd_proxy.py: 30-31, 35, 37 (clearproxy usage / not found)
# ---------------------------------------------------------------------------

def test_clearproxy_without_argument_shows_usage(monkeypatch):
    import telegram as tg
    from dispatch.cmd_proxy import handle_proxy
    sent = []
    monkeypatch.setattr(tg, "send_message",
                        lambda g, t, m: sent.append(m) or True)
    assert handle_proxy("/clearproxy", "/clearproxy", "100", "Kibwe",
                        {"players": {}}, -1, 5) is True
    assert sent == ["Usage: /clearproxy @absent_player"]


def test_clearproxy_unknown_player_says_not_found(monkeypatch):
    import telegram as tg
    from dispatch.cmd_proxy import handle_proxy
    sent = []
    monkeypatch.setattr(tg, "send_message",
                        lambda g, t, m: sent.append(m) or True)
    assert handle_proxy("/clearproxy", "/clearproxy @ghost", "100", "Kibwe",
                        {"players": {}}, -1, 5) is True
    assert sent == ["Player @ghost not found in Kibwe."]


# ---------------------------------------------------------------------------
# dispatch/cmd_heropoint.py: 42 (empty arg), 49 (exact name match)
# ---------------------------------------------------------------------------

def test_heropoint_match_empty_and_exact_name():
    from dispatch.cmd_heropoint import _match
    campaigns = [("100", "Kibwe", "C06")]
    assert _match("   ", campaigns) is None
    assert _match("kibwe", campaigns) == ("100", "Kibwe", "C06")
    assert _match("kib", campaigns) == ("100", "Kibwe", "C06")


# ---------------------------------------------------------------------------
# dispatch/poll_notify.py: 183 (already identified voter is a no-op)
# ---------------------------------------------------------------------------

def test_identify_unknown_voter_already_identified_is_noop():
    from dispatch.poll_notify import identify_unknown_voter
    config = {"group_id": -1001, "bot_topic_id": None, "topic_pairs": []}
    state = {"poll_unknown_voters": {"C06": ["U5"]},
             "poll_identified_voters": {"U5": {"username": "old"}}}
    identify_unknown_voter("U5", "newname", "New", "C06", config, state)
    assert state["poll_unknown_voters"]["C06"] == []
    assert state["poll_identified_voters"]["U5"]["username"] == "old"
