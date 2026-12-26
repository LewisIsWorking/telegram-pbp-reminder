"""Playing in a live session keeps a seat, and brings a swept one back (2026-12-26)."""

import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from commands.roster_members import _active_players  # noqa: E402
from players.live_sessions import credit_live_sessions, gm_lines, is_present, recaps, turn_order_characters  # noqa: E402
from scheduled.alerts import check_player_activity  # noqa: E402

_NOW = datetime(2026, 12, 15, 18, 43, tzinfo=timezone.utc)
_HORIA = "25059:5443237599"
_RECAP = ("Horia (playing Selenor), Thea (playing Melody), Oscar (playing Carnon)"
          " & Marco (playing Vladimir Belmont, first session!).")


@pytest.fixture
def sent(monkeypatch):
    import telegram as tg
    out = []
    monkeypatch.setattr(tg, "send_message", lambda g, t, b, **k: out.append(b) or True)
    return out


def _config(**pair):
    return {"group_id": -100, "bot_topic_id": 1, "gm_user_ids": [999], "topic_pairs": [
        {"name": "Doomsday Funtime", "code": "C01", "chat_topic_id": 21514,
         "pbp_topic_ids": [25059, 22566], "hybrid_live": True} | pair]}


def _seat(last_post="2026-11-17T18:38:59+00:00", **extra):
    return {"user_id": "5443237599", "first_name": "Horia", "last_name": "", "username": "Nemesiux",
            "campaign_name": "Doomsday Funtime", "pbp_topic_id": "25059",
            "last_post_time": last_post, "last_warned_week": 3, **extra}


def _state(players=None, removed=None):
    # The GM posted today, so no GM silence comes off the clock.
    return {"players": players or {}, "removed_players": removed or {}, "player_history": [],
            "post_timestamps": {"25059": {"999": [_NOW.isoformat()]}}}


def _swept(**extra):
    return {_HORIA: {"removed_at": "2026-12-15T18:43:34+00:00", "first_name": "Horia",
                     "username": "Nemesiux", "campaign_name": "Doomsday Funtime", **extra}}


def _logs(tmp_path, names=_RECAP, posted="2026-12-06 02:55:59", author="**Path Wars** [GM]"):
    folder = tmp_path / "Doomsday_Funtime"
    folder.mkdir(exist_ok=True)
    (folder / f"{posted[:7]}.md").write_text(
        f"{author} ({posted}) msg#194793@25059:\n## Session 292.\n\n>> 8. Players present: 5 = {names}\n",
        encoding="utf-8")
    return tmp_path


def test_a_player_who_played_live_is_not_swept(sent, tmp_path):
    state = _state({_HORIA: _seat()})
    credit_live_sessions(_config(), state, now=_NOW, logs_dir=_logs(tmp_path))
    check_player_activity(_config(), state, now=_NOW)
    assert _HORIA in state["players"]
    assert _active_players("25059", state, _config(), now=_NOW + timedelta(days=10))


def test_without_the_session_the_same_seat_is_swept(sent, tmp_path):
    state = _state({_HORIA: _seat()})
    credit_live_sessions(_config(), state, now=_NOW, logs_dir=_logs(tmp_path, "Marco (playing Vladimir)"))
    check_player_activity(_config(), state, now=_NOW)
    assert _HORIA in state["removed_players"]


def test_four_weeks_after_the_session_the_seat_still_goes(sent, tmp_path):
    later = _NOW + timedelta(days=20)
    state = _state({_HORIA: _seat()})
    state["post_timestamps"]["25059"]["999"].append(later.isoformat())
    credit_live_sessions(_config(), state, now=later, logs_dir=_logs(tmp_path))
    check_player_activity(_config(), state, now=later)
    assert _HORIA in state["removed_players"]


def test_a_swept_seat_comes_back_quietly_and_once(sent, tmp_path):
    state, logs = _state(removed=_swept()), _logs(tmp_path)
    assert credit_live_sessions(_config(), state, now=_NOW, logs_dir=logs) == [_HORIA]
    assert credit_live_sessions(_config(), state, now=_NOW, logs_dir=logs) == []
    assert _HORIA not in state["removed_players"]
    assert [e["event"] for e in state["player_history"]] == ["join"]
    check_player_activity(_config(), state, now=_NOW)
    assert sent == [], "coming back must not ping the player"


@pytest.mark.parametrize("removed, posted, pair", [
    (_swept(kicked=True), "2026-12-06 02:55:59", {}),
    (_swept(), "2026-11-10 02:55:59", {}),
    (_swept(), "2026-12-06 02:55:59", {"hybrid_live": False}),
], ids=["kicked", "session too old", "not a live campaign"])
def test_a_swept_seat_stays_gone(removed, posted, pair, tmp_path):
    state = _state(removed=removed)
    assert credit_live_sessions(_config(**pair), state, now=_NOW,
                                logs_dir=_logs(tmp_path, posted=posted)) == []
    assert _HORIA in state["removed_players"]


def test_a_session_older_than_the_last_post_keeps_the_warnings(tmp_path):
    state = _state({_HORIA: _seat(last_post="2026-12-07T00:00:00+00:00", last_warned_week=1)})
    credit_live_sessions(_config(), state, now=_NOW, logs_dir=_logs(tmp_path))
    assert state["players"][_HORIA]["last_warned_week"] == 1


def test_no_transcripts_is_not_an_error(tmp_path):
    assert credit_live_sessions(_config(), _state(removed=_swept()), now=_NOW, logs_dir=tmp_path) == []


def test_only_the_gm_can_write_a_recap(tmp_path):
    text = (_logs(tmp_path, author="**Horia**") / "Doomsday_Funtime" / "2026-12.md").read_text(encoding="utf-8")
    assert recaps(gm_lines(text)) == []


@pytest.mark.parametrize("first, username, plays, expected", [
    ("Horia", "Nemesiux", set(), True),
    ("Moss", "Mosss", {"carnon"}, True),
    ("Theaitetos", "Theaitetus", {"melody"}, True),
    ("Vladimir", "vlad", set(), False),
    ("Playing", "", {""}, False),
    ("", "", set(), False),
])
def test_matching_by_name_or_character(first, username, plays, expected):
    assert is_present(_RECAP, first, username, plays) is expected


def test_the_recaps_loose_spellings_still_match():
    names = " Katmidlar, Fuzzy (playing Warden) 2nd session and Thea playing Melody)."
    assert is_present(names, "Katmidlar", "", set())
    assert is_present(names, "Fuzzy", "", set())
    assert is_present(names, "Thea", "", set())
    assert is_present(names, "Theaitetos", "", {"melody"})


def test_a_short_name_is_matched_through_the_turn_order(tmp_path):
    seat = _seat(user_id="8255519522", first_name="Theaitetos", username="Theaitetus")
    state, logs = _state({"25059:8255519522": seat}), _logs(tmp_path)
    credit_live_sessions(_config(), state, now=_NOW, logs_dir=logs)
    assert "last_played_time" not in seat, "nothing says yet who plays Melody"
    with open(logs / "Doomsday_Funtime" / "2026-12.md", "a", encoding="utf-8") as f:
        f.write("**Path Wars** [GM] (2026-12-07 10:00:00) msg#2@22566:\n1. Melody · @Theaitetus\n")
    credit_live_sessions(_config(), state, now=_NOW, logs_dir=logs)
    assert seat["last_played_time"].startswith("2026-12-06")


def test_the_latest_turn_order_says_who_plays_a_character():
    lines = [(_NOW, line) for line in (
        "2. Melody · @OldPlayer", "- Allisee · @MrNegetZ · 1 of 3 actions used", "3. Rino",
        "🕰 Round 1 · @Nobody", "2. Melody Vane · @Theaitetus")]
    assert turn_order_characters(lines) == {"melody": "theaitetus", "allisee": "mrnegetz"}


def test_it_runs_before_the_sweep():
    import inspect
    import checker
    src = inspect.getsource(checker._run_checks)
    assert src.index("credit_live_sessions") < src.index("check_player_activity")
