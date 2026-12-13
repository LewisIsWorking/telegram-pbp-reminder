"""Signpost retirement on clear, and signpost state bookkeeping.

Split from test_topic_queue_signpost at 223 lines (the 200-line file
limit). The posting behaviour lives in that file; this one covers what
happens to a tracked signpost when the queue is cleared away.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.dirname(__file__))

_NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
_GROUP = -1001661053273
_THREAD = "40585"


@pytest.fixture
def tg_calls(monkeypatch):
    import telegram as tg
    calls = {"edit": [], "delete": [], "send": [], "unpin": []}

    def _send(chat, tid, body, **kw):
        calls["send"].append(body)
        return 8000 + len(calls["send"])

    monkeypatch.setattr(tg, "edit_message",
                        lambda c, m, t, **k: calls["edit"].append(m) or True)
    monkeypatch.setattr(tg, "delete_message",
                        lambda c, m: calls["delete"].append(m) or True)
    monkeypatch.setattr(tg, "send_message_id", _send)
    monkeypatch.setattr(tg, "unpin_message",
                        lambda c, m: calls["unpin"].append(m) or True)
    return calls


class TestRetireOnClear:
    def test_clear_retires_signpost(self, tg_calls):
        from scheduled.topic_queue_clear import _clear_thread_queue
        slot = {"msg_ids": [900], "fingerprint": "fp",
                "last_posted_at": (_NOW - timedelta(hours=2)).isoformat(),
                "signpost_msg_id": 777,
                "signpost_at": (_NOW - timedelta(hours=2)).isoformat(),
                "signpost_fingerprint": "fp"}
        _clear_thread_queue(_GROUP, _THREAD, slot, pid=_THREAD, state=None,
                            config={"topic_pairs": []}, now=_NOW)
        assert 777 in tg_calls["delete"]
        assert not slot.get("signpost_msg_id")

    def test_past_wall_signpost_abandoned_without_delete(self, tg_calls):
        from scheduled.topic_queue_signpost import retire_signpost
        slot = {"signpost_msg_id": 888,
                "signpost_at": (_NOW - timedelta(hours=60)).isoformat(),
                "signpost_fingerprint": "fp"}
        retire_signpost(_GROUP, slot, _NOW)
        assert tg_calls["delete"] == []
        assert not slot.get("signpost_msg_id")
        assert not slot.get("pending_delete")

    def test_missing_signpost_stamp_gets_one_delete_attempt(self, tg_calls):
        from scheduled.topic_queue_signpost import retire_signpost
        slot = {"signpost_msg_id": 889, "signpost_fingerprint": "fp"}
        retire_signpost(_GROUP, slot, _NOW)
        # No stamp means the slot predates the field: the message is
        # almost certainly young, so one attempt is worth making.
        assert tg_calls["delete"] == [889]
        assert not slot.get("signpost_msg_id")


class TestStateScan:
    def test_signpost_id_extracted_for_registry(self):
        from posting.bot_sent_state_scan import extract_ids_from_queue
        cq = {"topic_queues": {"40585": {"msg_ids": [1],
                                         "signpost_msg_id": 4242}}}
        assert 4242 in extract_ids_from_queue(cq)

    def test_single_pin_clear_drops_signpost(self):
        from posting import SinglePin
        slot = {"msg_ids": [1], "fingerprint": "f", "last_posted_at": "x",
                "signpost_msg_id": 1, "signpost_at": "x",
                "signpost_fingerprint": "f"}
        SinglePin.clear(slot)
        assert not slot.get("signpost_msg_id")
