"""The "All caught up" notice @s a campaign's players once per UK day.

Lewis, 2026-12-29, after Horia reported the bot's "ping spam": the notice
tagged the whole party every time a topic's queue was cleared.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import state_schema
from scheduled import topic_queue_clear as tqc
from test_per_topic_slim_format import (
    _config_with_perms, _player, _state_with)

_NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)


def _clear(state, now=_NOW, thread="100", pid="100", *, message_id=9,
           posted_ago=1):
    """Clear a topic's queue; return the text of the notice."""
    slot = {"msg_ids": [1], "fingerprint": "x",
            "last_posted_at": (now - timedelta(hours=posted_ago)).isoformat()}
    texts = []
    with patch.object(tqc.tg, "send_message_id",
                      lambda g, t, text: texts.append(text) or message_id), \
         patch.object(tqc.tg, "unpin_message", return_value=True), \
         patch.object(tqc.tg, "delete_message", return_value=True), \
         patch("posting.message_batch.MessageBatch.delete_all",
               return_value=[]), \
         patch("posting.message_batch.MessageBatch.edit_all",
               lambda self, g, new: texts.extend(new) or True):
        tqc._clear_thread_queue(-1, thread, slot, pid=pid, state=state,
                                config=_config_with_perms(), now=now)
    assert len(texts) == 1
    return texts[0]


def _state():
    return _state_with(_player("1", "alice"), _player("2", "bob"))


def test_second_notice_of_the_day_keeps_the_names_without_the_at():
    state = _state()
    first, second = _clear(state), _clear(state, _NOW + timedelta(hours=3))
    assert "@alice" in first and "@bob" in first
    assert "@" not in second
    assert len(second.splitlines()) == len(first.splitlines()) == 3


def test_another_topic_of_the_same_campaign_shares_the_limit():
    state = _state()
    _clear(state)
    assert "@" not in _clear(state, thread="555")


def test_the_next_day_pings_again():
    state = _state()
    _clear(state)
    assert "@alice" in _clear(state, _NOW + timedelta(days=1))


def test_the_day_is_the_uk_day():
    """23:30 UTC in July is already tomorrow in Belfast."""
    state = _state()
    evening = datetime(2026, 7, 1, 20, 0, tzinfo=timezone.utc)
    with patch("commands.roster._active_players",
               return_value=[_player("1", "alice")]):
        assert "@alice" in _clear(state, evening)
        assert "@alice" in _clear(state, evening + timedelta(hours=3.5))


def test_a_failed_send_does_not_use_up_the_ping():
    state = _state()
    _clear(state, message_id=None)
    assert "@alice" in _clear(state)


def test_an_edited_notice_does_not_use_up_the_ping():
    """Past 48h the queue post is edited, and an edit notifies nobody."""
    state = _state()
    assert "@" not in _clear(state, posted_ago=60)
    assert "@alice" in _clear(state)


def test_the_record_survives_a_save():
    declared = {k for keys in state_schema.PARTITIONS.values() for k in keys}
    assert "caught_up_pings" in declared
