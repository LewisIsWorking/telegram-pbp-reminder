"""A player the bot already knows is not an "unknown voter" (2026-12-27).

Theaitetos (uid 8255519522, @Theaitetus) had voted in every C01 poll since October and still
got "Unknown voter", then "Identified ... @Theaitetos", which is their first name, not their handle.
"""

from unittest.mock import patch

from dispatch.poll_notify import capture_unknown_voter, identify_unknown_voter

UID = "8255519522"
PLAYER = {f"25059:{UID}": {"user_id": UID, "first_name": "Theaitetos", "username": "Theaitetus"}}
REGISTRY = {"25059": {UID: {"id": 10, "name": "Theaitetos"}}}


def _config(ids=(111,), names=None):
    return {"group_id": -1, "bot_topic_id": 999, "gm_user_ids": [], "topic_pairs": [
        {"code": "C01", "pbp_topic_ids": [25059], "poll_user_ids": list(ids),
         "poll_user_names": names or {}}]}


def _capture(state, config=None):
    with patch("dispatch.poll_notify.tg.send_message") as send:
        capture_unknown_voter(UID, "C01", config or _config(), state, [0])
    return send


def test_a_current_player_missing_from_the_poll_list_is_not_unknown():
    state = {"players": dict(PLAYER)}
    _capture(state).assert_not_called()
    assert "poll_unknown_voters" not in state


def test_a_past_player_in_the_registry_is_not_unknown():
    _capture({"players": {}, "player_registry": REGISTRY}).assert_not_called()


def test_a_stranger_is_still_reported():
    state = {"players": {}, "player_registry": {"25059": {"1": {"id": 1}}}}
    _capture(state).assert_called_once()
    assert state["poll_unknown_voters"]["C01"] == [UID]


def test_a_known_player_is_still_captured_while_a_slot_waits_to_be_filled():
    state = {"players": dict(PLAYER)}
    send = _capture(state, _config([9000000001], {"9000000001": "Theaitetus"}))
    assert "@Theaitetus" in send.call_args.args[2]
    assert state["poll_unknown_voters"]["C01"] == [UID]


def _identify(username):
    state = {"poll_unknown_voters": {"C01": [UID]}}
    with patch("dispatch.poll_notify.tg.send_message") as send:
        identify_unknown_voter(UID, username, "Theaitetos", "C01", _config(), state)
    return send.call_args.args[2]


def test_the_identified_message_shows_the_real_username_and_promises_nothing():
    text = _identify("Theaitetus")
    assert "@Theaitetus (Theaitetos)" in text and "promoted" not in text


def test_no_username_shows_the_name_without_an_at_sign():
    text = _identify("")
    assert "Theaitetos" in text and "@" not in text
