"""The bot only pins its own messages, and only unpins pins it made itself.

Hardening added 2026-12-01 after pins went missing in topics. See
``posting.bot_pins`` for the rules. Each guard has a test here, and each
test checks that no request reached Telegram when the guard says no.
"""

from unittest.mock import MagicMock

import pytest

from posting import bot_pins as bp
from posting import bot_sent_registry as reg
from posting import human_pins as hp
from posting import pin_audit as pa
from posting import refusal_log as rl
from posting.safe_delete import (perform_guarded_delete,
                                 perform_guarded_unpin, perform_pin)
from state_store import StateStore

CHAT = -1001


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    store = StateStore(state_dir=tmp_path)
    for mod in (reg, rl, pa, hp, bp):
        monkeypatch.setattr(mod, "_store", store)
    reg.reset_for_test()
    rl.reset_for_test()
    pa.reset_for_test()
    yield
    reg.reset_for_test()
    rl.reset_for_test()
    pa.reset_for_test()


def _ok():
    return MagicMock(return_value={"ok": True})


def test_pin_of_a_message_the_bot_did_not_send_is_refused():
    post = _ok()
    assert perform_pin(CHAT, 700, post) is False
    post.assert_not_called()
    assert not bp.is_bot_pinned(CHAT, 700)
    e = pa.recent()[-1]
    assert (e["action"], e["refused"], e["bot_owned"]) == ("pin", True, False)


def test_a_successful_pin_is_remembered_and_a_failed_one_is_not():
    reg.record_sent(701)
    reg.record_sent(702)
    assert perform_pin(CHAT, 701, _ok()) is True
    assert perform_pin(CHAT, 702, MagicMock(return_value=None)) is False
    assert bp.is_bot_pinned(CHAT, 701)
    assert not bp.is_bot_pinned(CHAT, 702)


def test_unpin_of_a_bot_message_the_bot_never_pinned_makes_no_request():
    """A bot message a person pinned before human_pins existed is safe too."""
    reg.record_sent(703)
    post = _ok()
    assert perform_guarded_unpin(CHAT, 703, post) is True
    post.assert_not_called()
    assert pa.recent()[-1]["action"] == "skip_unpin"


def test_pin_then_unpin_round_trip_forgets_the_pin():
    reg.record_sent(704)
    perform_pin(CHAT, 704, _ok())
    post = _ok()
    assert perform_guarded_unpin(CHAT, 704, post) is True
    assert post.call_args[0][0] == "unpinChatMessage"
    assert not bp.is_bot_pinned(CHAT, 704)
    # A second unpin of the same id is now a no-op, not a request.
    post2 = _ok()
    perform_guarded_unpin(CHAT, 704, post2)
    post2.assert_not_called()


def test_a_delete_forgets_the_pin():
    reg.record_sent(705)
    perform_pin(CHAT, 705, _ok())
    assert perform_guarded_delete(CHAT, 705, _ok()) is True
    assert not bp.is_bot_pinned(CHAT, 705)


def test_pins_are_per_chat():
    reg.record_sent(706)
    perform_pin(-2002, 706, _ok())
    post = _ok()
    perform_guarded_unpin(CHAT, 706, post)
    post.assert_not_called()


def test_unpin_cap_stops_a_runaway_and_alerts(monkeypatch):
    monkeypatch.setattr(bp, "MAX_UNPINS_PER_RUN", 2)
    for mid in (710, 711, 712):
        reg.record_sent(mid)
        bp.record_pinned(CHAT, mid)
    post = _ok()
    assert perform_guarded_unpin(CHAT, 710, post) is True
    assert perform_guarded_unpin(CHAT, 711, post) is True
    assert perform_guarded_unpin(CHAT, 712, post) is False
    assert post.call_count == 2
    e = pa.recent()[-1]
    assert e["alert"] == "unpin cap reached" and e["refused"] is True
    assert bp.is_bot_pinned(CHAT, 712)  # still ours, unpinned next run


def test_the_set_is_seeded_once_from_the_pin_audit():
    pa.record_action("pin", CHAT, 720, ok=True, bot_owned=True)
    pa.record_action("pin", CHAT, 721, ok=True, bot_owned=True)
    pa.record_action("pin", CHAT, 722, ok=True, bot_owned=False)
    pa.record_action("pin", CHAT, 723, ok=False, bot_owned=True)
    pa.record_action("unpin", CHAT, 721, ok=True, bot_owned=True)
    assert bp.is_bot_pinned(CHAT, 720)
    assert not bp.is_bot_pinned(CHAT, 721)  # unpinned since
    assert not bp.is_bot_pinned(CHAT, 722)  # not the bot's message
    assert not bp.is_bot_pinned(CHAT, 723)  # pin failed
    # Seeded once: later audit rows do not reseed over the live set.
    pa.record_action("pin", CHAT, 724, ok=True, bot_owned=True)
    assert not bp.is_bot_pinned(CHAT, 724)


def test_the_pin_alert_fires_on_a_tripped_guard(monkeypatch):
    from scheduled import pin_report
    sent = []
    monkeypatch.setattr(pin_report, "route", lambda c, k: (CHAT, 5))
    monkeypatch.setattr(pin_report.tg, "send_message",
                        lambda g, t, text: sent.append(text) or 1)
    pa.record_action("unpin", CHAT, 730, ok=False, refused=True,
                     bot_owned=True, alert="unpin cap reached")
    pin_report.alert_non_bot_pin_actions({}, {})
    assert sent and "unpin cap reached" in sent[0]
