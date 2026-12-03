"""A message a person pinned is never unpinned or deleted by the bot.

Reported 2026-12-01: the bot was removing older pins in topics. The
bot-sent registry let the bot unpin or delete any message it SENT, including one a GM had pinned (a queue post, a poll, a map),
and Telegram drops the pin with the message. ``posting.human_pins``
remembers pins people make, and the guards keep those messages.
"""

from unittest.mock import MagicMock

import pytest

from posting import bot_pins as bp
from posting import bot_sent_registry as reg
from posting import human_pins as hp
from posting import pin_audit as pa
from posting import refusal_log as rl
from posting.safe_delete import perform_guarded_delete, perform_guarded_unpin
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


def _pin_update(mid, *, is_bot=False, chat=CHAT, thread=42):
    return {"message_id": 9000, "date": 1764600000,
            "chat": {"id": chat}, "message_thread_id": thread,
            "from": {"id": 7, "is_bot": is_bot, "first_name": "Gm"},
            "pinned_message": {"message_id": mid}}


def test_person_pinning_a_bot_message_stops_its_unpin():
    reg.record_sent(500)
    assert hp.record_from_update(_pin_update(500)) is True
    post_fn = MagicMock(return_value={"ok": True})
    assert perform_guarded_unpin(CHAT, 500, post_fn) is True
    post_fn.assert_not_called()


def test_person_pinning_a_bot_message_stops_its_delete():
    """Deleting would drop the pin too, so the message is kept."""
    reg.record_sent(501)
    hp.record_from_update(_pin_update(501))
    post_fn = MagicMock(return_value={"ok": True})
    assert perform_guarded_delete(CHAT, 501, post_fn) is True
    post_fn.assert_not_called()


def test_kept_actions_are_audited_not_alerted():
    reg.record_sent(502)
    hp.record_from_update(_pin_update(502))
    perform_guarded_unpin(CHAT, 502, MagicMock())
    perform_guarded_delete(CHAT, 502, MagicMock())
    actions = [e["action"] for e in pa.recent()]
    assert actions == ["keep_unpin", "keep_delete"]
    assert all(e["bot_owned"] for e in pa.recent())


def test_bot_own_pins_are_not_recorded():
    """The bot's own pin service message must not freeze its queue pin."""
    reg.record_sent(503)
    bp.record_pinned(CHAT, 503)
    assert hp.record_from_update(_pin_update(503, is_bot=True)) is True
    post_fn = MagicMock(return_value={"ok": True})
    assert perform_guarded_unpin(CHAT, 503, post_fn) is True
    post_fn.assert_called_once()


def test_pin_in_another_chat_does_not_protect_same_id_here():
    reg.record_sent(504)
    hp.record_from_update(_pin_update(504, chat=-2002))
    post_fn = MagicMock(return_value={"ok": True})
    perform_guarded_delete(CHAT, 504, post_fn)
    post_fn.assert_called_once()


def test_router_records_a_person_pin_and_stops():
    """The pin service message is recorded and never parsed as a post."""
    from unittest.mock import patch
    from dispatch.router import process_updates
    reg.record_sent(505)
    config = {"group_id": CHAT, "gm_user_ids": [], "topic_pairs": [],
              "bot_topic_id": None}
    state = {"offset": 0, "players": {}, "topics": {}}
    with patch("dispatch.router.build_topic_maps", return_value=MagicMock()), \
         patch("dispatch.router.parse_message") as parse:
        process_updates([{"update_id": 1, "message": _pin_update(505)}],
                        config, state)
    parse.assert_not_called()
    assert hp.is_human_pinned(CHAT, 505)


def test_ordinary_message_is_not_a_pin():
    assert hp.record_from_update({"chat": {"id": CHAT}, "text": "hi"}) is False


def test_record_is_bounded_and_deduplicated(monkeypatch):
    monkeypatch.setattr(hp, "_MAX_ENTRIES", 3)
    for mid in (1, 2, 2, 3, 4):
        hp.record(CHAT, mid)
    rows = hp._load()
    assert [r["message_id"] for r in rows] == [2, 3, 4]
