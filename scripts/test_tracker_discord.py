"""Turn trackers copied to Discord (2026-12-27, combat/tracker_discord.py)."""

from datetime import datetime, timedelta, timezone

import pytest
import requests

from combat import tracker_discord as td
from dispatch.edited import handle_edit
from helpers import build_topic_maps

NOW = datetime(2026, 12, 27, 22, 0, tzinfo=timezone.utc)
ENV = {"PATHWARS_BOT_READ_KEY": "k"}
CONFIG = {"group_id": -100, "gm_user_ids": [1], "topic_pairs": [
    {"name": "Magni Guard", "code": "C04", "chat_topic_id": 5, "pbp_topic_ids": [10, 11]}]}
TRACKER = ("⚔️ Round 1 · The Hall of Offerings\n🕰 Combat running: 19 days\n\n⏳ Still to act, any order:\n"
           "1. Hemlock · @Salaezar_PW\n2. Zal · @Zalaralith\n3. Morimus · @Slab000000")
PLAYERS = {"10:7": {"user_id": "7", "username": "Salaezar_PW", "first_name": "Sal", "pbp_topic_id": "10"},
           "10:8": {"user_id": "8", "username": "", "first_name": "Zalaralith", "pbp_topic_id": "10"}}


def _parsed(text=TRACKER, when=NOW, **extra):
    return {"pid": "10", "message_id": 99, "msg_time_iso": when.isoformat(), "raw_text": text, **extra}


class _Response:
    def __init__(self, status, body=None):
        self.status_code, self._body = status, body

    def json(self):
        if self._body is None:
            raise ValueError("not json")
        return self._body


def test_a_tracker_is_kept_and_an_ordinary_post_is_not():
    state = {"players": PLAYERS}
    td.note(_parsed("⚔️ Round 1 begins, says the bard."), state)
    td.note(_parsed(None), state)
    assert td.STATE_KEY not in state
    td.note(_parsed(), state)
    assert [p["telegramUserId"] for p in state[td.STATE_KEY][0]["players"]] == ["7", "8", None]


def test_a_name_telegram_tied_to_a_user_wins_past_the_emoji():
    text = "⚔️ Round 1 · 🌌🌌\nStill to act:\n1. Zal · Zally"
    offset = len(text[:text.index("Zally")].encode("utf-16-le")) // 2
    entities = [{"type": "bold", "offset": 0, "length": 1},
                {"type": "text_mention", "offset": offset, "length": 5, "user": {"id": 8}}]
    assert td.players_in(text, entities, {}, "10") == [{"name": "Zally", "telegramUserId": "8"}]


def test_a_player_dropped_for_going_quiet_is_still_known():
    """30 Dec 2026: Ji Yun's player was off the roster, so the real tracker went out without the @."""
    state = {"players": PLAYERS, "removed_players": {
        "10:9": {"username": "Slab000000", "first_name": "Slab"}, "20:6": {"username": "Salaezar_PW"}}}
    found = td.players_in(TRACKER, [], state, "10")
    assert [p["telegramUserId"] for p in found] == ["7", "8", "9"], "a current player's @username wins"


def test_an_edit_before_it_goes_out_is_the_one_sent():
    state = {}
    td.note(_parsed(), state)
    edited = {"chat": {"id": -100}, "message_thread_id": 10, "message_id": 99, "date": int(NOW.timestamp()),
              "from": {"id": 1}, "text": TRACKER + "\n🌌 Scene: fixed."}
    handle_edit(edited, CONFIG, state, build_topic_maps(CONFIG))
    handle_edit({**edited, "message_id": 98, "text": "other"}, CONFIG, state, build_topic_maps(CONFIG))
    assert [e["text"][-6:] for e in state[td.STATE_KEY]] == ["fixed."]


def test_sent_ones_are_forgotten_and_an_unsent_one_waits_until_it_is_a_day_old():
    state = {}
    td.note(_parsed(), state)
    td.note(_parsed(when=NOW - timedelta(hours=25)), state)
    tried = []
    td.mirror_trackers(CONFIG, state, now=NOW, env={}, deliver=lambda *a: tried.append(a))
    assert not tried and len(state[td.STATE_KEY]) == 2, "no key: nothing happens"
    td.mirror_trackers(CONFIG, state, now=NOW, env=ENV, deliver=lambda code, e: tried.append(code))
    assert tried == ["C04"] and len(state[td.STATE_KEY]) == 1
    td.mirror_trackers(CONFIG, state, now=NOW, env=ENV, deliver=lambda code, e: True)
    assert state[td.STATE_KEY] == []


@pytest.mark.parametrize("answer, done", [
    (_Response(200, {"rolePinged": True, "unmatched": ["@Slab000000"]}), True),
    (_Response(503, {"error": "not connected"}), False),
    (_Response(502), False),  # the web server, while COO restarts
    (_Response(502, {"messageIds": ["1"]}), True),  # Discord refused part 2: part 1 is up
    (_Response(404, {"error": "No single Discord channel"}), True),
    (requests.ConnectionError(), False),
    (requests.ReadTimeout(), True),
])
def test_only_a_tracker_that_cannot_have_been_posted_is_tried_again(answer, done):
    seen = {}

    def post(url, **kwargs):
        seen.update(url=url, **kwargs)
        if isinstance(answer, Exception):
            raise answer
        return answer

    entry = {"text": TRACKER, "players": []}
    assert td.send("C04", entry, post=post, env=ENV) is done
    assert seen["json"] == {"code": "C04", "text": TRACKER, "players": []}
    assert seen["headers"] == {"X-PathWars-Bot-Key": "k"}
