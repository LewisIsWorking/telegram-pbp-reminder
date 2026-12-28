"""/markdone for one topic or one player (Lewis, 2026-12-28).

These drive the real router or bot topic, the real transcript scan and
real queue files, because the question that matters is which posts are
still waiting afterwards.
"""

import os
import sys
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from commands import markdone_select, queue_io, queue_scan
from dispatch.campaign_lookup import resolve_campaign, strip_campaign

_RP, _COMBAT, _BOT, _GM = 25059, 22566, 7, 999

_ANT, _MOSS = "Anthony NegetZ (@MrNegetZ)", "Moss (@Mosss)"
_POSTS = [  # message id, topic, author
    ("101", _RP, _ANT), ("102", _RP, _MOSS), ("103", _COMBAT, _ANT),
    ("104", _COMBAT, "Anthony NegetZ"), ("105", _COMBAT, _MOSS),
    ("106", _COMBAT, "Mossy"),
]
_ALL = {p[0] for p in _POSTS}


def _config():
    return {"group_id": -100, "gm_user_ids": [_GM], "bot_topic_id": _BOT,
            "topic_pairs": [
                {"name": "Doomsday Funtime", "code": "C01",
                 "chat_topic_id": 21514, "combat_topic_id": _COMBAT,
                 "pbp_topic_ids": [_RP, _COMBAT]},
                {"name": "The Junction", "code": "C10",
                 "chat_topic_id": 3, "pbp_topic_ids": [146645]}]}


@pytest.fixture
def bot(tmp_path, monkeypatch):
    """Send a command; get back ``(ids still waiting, replies)``."""
    import telegram as tg
    from dispatch.router import process_updates
    logs, now = tmp_path / "logs", datetime.now(timezone.utc)
    folder = logs / "Doomsday_Funtime"
    folder.mkdir(parents=True)
    (tmp_path / "queues").mkdir()
    (folder / f"{now:%Y-%m}.md").write_text("".join(
        f"**{who}** ({now:%Y-%m}-01 10:00:{i:02d}) msg#{mid}@{topic}:\nhi\n\n"
        for i, (mid, topic, who) in enumerate(_POSTS)), encoding="utf-8")
    monkeypatch.setattr(queue_scan, "_LOGS_DIR", logs)
    monkeypatch.setattr(queue_scan, "_IDS_FILE", tmp_path / "none.json")
    monkeypatch.setattr(queue_io, "_QUEUES_DIR", tmp_path / "queues")
    sent = []
    monkeypatch.setattr(tg, "send_message",
                        lambda g, t, b, **k: sent.append(b) or True)

    def send(text, topic=_COMBAT, uid=_GM):
        config = _config()
        state = {k: {} for k in ("topics", "message_counts", "players",
                                 "post_timestamps", "removed_players")}
        process_updates([{"update_id": 1, "message": {
            "message_id": 900, "message_thread_id": topic,
            "chat": {"id": -100}, "date": int(now.timestamp()),
            "from": {"id": uid, "first_name": "Path"}, "text": text}}],
            config, state)
        found = queue_scan.scan_transcripts(config, {})
        left = found.get(str(_RP), {}).get("entries", [])
        return {e["message_id"] for e in left}, sent
    return send


@pytest.mark.parametrize("text,topic,cleared", [
    ("/markdone combat", _RP, {"103", "104", "105", "106"}),
    ("/markdone all combat", _RP, {"103", "104", "105", "106"}),
    ("/markdone here", _RP, {"101", "102"}),
    ("/markdone here", _COMBAT, {"103", "104", "105", "106"}),
    # 104 has no handle in the transcript, but is the same Anthony
    ("/markdone @MrNegetZ", _COMBAT, {"101", "103", "104"}),
    ("/markdone from Anthony", _COMBAT, {"101", "103", "104"}),
    ("/markdone from Moss", _COMBAT, {"102", "105"}),
    ("/markdone from Mossy", _COMBAT, {"106"}),
    ("/markdone combat @Mosss", _RP, {"105"}),
    ("/markdone C01 combat", _BOT, {"103", "104", "105", "106"}),
    ("/markdone Doomsday Funtime @Mosss", _BOT, {"102", "105"}),
    ("/markdone all", _COMBAT, _ALL),
])
def test_clears_exactly_these(bot, text, topic, cleared):
    left, sent = bot(text, topic)
    assert left == _ALL - cleared
    assert f"Cleared {len(cleared)} " in sent[-1]


@pytest.mark.parametrize("text,topic,says", [
    ("/markdone al", _COMBAT, "Usage"),       # a typo, not Alastair
    ("/markdone moss", _COMBAT, "Usage"),     # a bare name needs "from"
    ("/markdone @", _COMBAT, "Usage"),
    ("/markdone @Mosss 3", _COMBAT, "Usage"),
    ("/markdone @nobody", _COMBAT, "Still waiting: Anthony NegetZ 3"),
    ("/markdone C01 here", _BOT, "only works in"),
    ("/markdone C1 combat", _BOT, "Specify a campaign"),
])
def test_clears_nothing_on_a_guess(bot, text, topic, says):
    left, sent = bot(text, topic)
    assert left == _ALL
    assert says in sent[-1]


def test_the_answer_says_who_and_how_many_are_left(bot):
    _, sent = bot("/markdone combat")
    assert sent[-1].endswith(
        "Anthony NegetZ 2, Moss 1, Mossy 1. Still waiting: 2.")


def test_a_player_cannot_clear_the_queue(bot):
    left, _ = bot("/markdone combat", uid=555)
    assert left == _ALL


def test_a_name_two_players_share_clears_neither():
    entries = [{"name": "Sam (@one)"}, {"name": "Sam (@two)"}, {"name": "Sam"}]
    chosen, why = markdone_select.select("", "sam", entries, 1, {}, "1")
    assert chosen == [] and "@one" in why and "@two" in why


def test_a_campaign_with_no_combat_topic_says_so():
    chosen, why = markdone_select.select(
        "combat", None, [{"name": "Sam"}], 1, _config(), "146645")
    assert chosen == [] and "no COMBAT topic" in why


def test_codes_resolve_only_in_full():
    from helpers import build_topic_maps
    maps = build_topic_maps(_config())
    assert resolve_campaign("c10 all", maps)[0] == "146645"
    assert resolve_campaign("c1 all", maps) == (None, None)
    assert resolve_campaign("c", maps) == (None, None)


def test_the_campaign_is_only_stripped_from_the_front():
    # The old search-and-replace turned this into "@bob"
    assert strip_campaign("doomsday from @funtimebob",
                          "Doomsday Funtime") == "from @funtimebob"


def test_help_still_fits_in_one_telegram_message():
    # Telegram refuses a longer message outright, so /help would go silent.
    from dispatch.help_text import _HELP_TEXT
    assert "/markdone" in _HELP_TEXT
    assert len(_HELP_TEXT) <= 4096
