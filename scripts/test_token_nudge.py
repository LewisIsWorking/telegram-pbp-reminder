"""🎭 Players whose Foundry token is still the default are named in their campaign's chat (2026-12-03).

Lewis: "Nudge bot needs to start pinging people when their token is the default."
"""
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))

from players import token_nudge  # noqa: E402
from players.token_nudge import check_default_tokens, is_default_art  # noqa: E402

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
CONFIG = {"group_id": -100, "topic_pairs": [
    {"code": "C04", "chat_topic_id": 75826, "pbp_topic_ids": [111], "characters": {"7": "Joseph", "8": "Kitt"}},
    {"code": "C11", "chat_topic_id": 2321, "pbp_topic_ids": [222], "disabled_features": ["combat"]},
]}


def _tok(name, img, party=True):
    return {"name": name, "img": img, "party": party}


VIEW = {"tokens": [
    _tok("Joseph", "icons/svg/mystery-man.svg"),
    _tok("Kitt | Ryo", "systems/pf2e/icons/default-icons/character.svg"),
    _tok("Nadya Rudean", "worlds/c04/tokens/nadya.webp"),
    _tok(None, "icons/svg/mystery-man.svg", party=False),       # a foe, name not shown to players
    _tok("Kobold Warrior", "icons/svg/mystery-man.svg", party=False),
]}


def _state():
    return {"players": {"111:7": {"user_id": "7", "username": "joe"},
                        "111:8": {"user_id": "8", "first_name": "Ryo"}}}


def _run(state, now=NOW, view=VIEW):
    sent, reads = [], []

    def scene(code):
        reads.append(code)
        return view

    check_default_tokens(CONFIG, state, now=now, scene=scene,
                         send=lambda g, t, text, mode: sent.append((g, t, text)) or True)
    return sent, reads


def test_default_art_is_recognised():
    assert is_default_art(None) and is_default_art("") and is_default_art("icons/svg/mystery-man.svg")
    assert is_default_art("systems/sf2e/icons/default-icons/character.svg")
    assert not is_default_art("worlds/c04/tokens/nadya.webp")


def test_default_party_tokens_are_named_with_their_player():
    sent, reads = _run(_state())
    assert reads == ["C04"]  # C11 has combat off
    (group, topic, text), = sent
    assert (group, topic) == (-100, 75826)
    assert "Joseph (@joe)" in text
    assert 'Kitt | Ryo (<a href="tg://user?id=8">Ryo</a>)' in text
    assert "Nadya" not in text and "Kobold" not in text
    assert "Set Foundry picture" in text and "tools/pf2e-character-viewer" in text and "Tokenizer 2" in text


def test_scene_read_once_a_day_and_named_again_after_three_days():
    state = _state()
    _run(state)
    sent, reads = _run(state, NOW + timedelta(hours=5))
    assert (sent, reads) == ([], [])
    sent, reads = _run(state, NOW + timedelta(days=1))
    assert reads == ["C04"] and sent == []
    sent, _ = _run(state, NOW + timedelta(days=3))
    assert len(sent) == 1


def test_a_fixed_token_is_dropped_and_no_answer_says_nothing():
    state = _state()
    _run(state)
    fixed = {"tokens": [_tok("Joseph", "worlds/c04/joseph.webp")]}
    sent, _ = _run(state, NOW + timedelta(days=1), view=fixed)
    assert sent == [] and state[token_nudge.STATE_KEY]["111"]["pinged"] == {}
    sent, reads = _run(state, NOW + timedelta(days=2), view=None)
    assert sent == [] and reads == ["C04"]


def test_unknown_owner_is_still_named_without_a_ping():
    sent, _ = _run({"players": {}}, view={"tokens": [_tok("Freck", None)]})
    assert "• Freck\n" in sent[0][2]
