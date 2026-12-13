"""Signpost messages for per-topic pinned queues.

Drives the real write/clear paths and asserts on what reached Telegram:
a signpost ONLY when a real change is edited into the pinned queue in
place, never beside a freshly posted queue (that would ping players
twice for one change: Lewis, 2026-12-13), and no delete attempt past
the 48-hour wall.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

import pytest

sys.path.insert(0, os.path.dirname(__file__))

_NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
_GROUP = -1001661053273
_THREAD = "40585"


def _entries(n=1):
    return [{"name": f"P{i}", "time": f"2026-12-13 1{i}:00:00",
             "preview": "hi", "message_id": str(i), "link": "",
             "thread_id": _THREAD} for i in range(n)]


def _signposts(calls):
    return [s for s in calls["send"] if "Pinned queue:" in s]


@pytest.fixture
def tg_calls(monkeypatch):
    import telegram as tg
    calls = {"edit": [], "delete": [], "send": [], "unpin": []}
    counter = {"n": 7000}

    def _send(chat, tid, body, **kw):
        counter["n"] += 1
        calls["send"].append(body)
        return counter["n"]

    monkeypatch.setattr(tg, "edit_message",
                        lambda c, m, t, **k: calls["edit"].append(m) or True)
    monkeypatch.setattr(tg, "delete_message",
                        lambda c, m: calls["delete"].append(m) or True)
    monkeypatch.setattr(tg, "send_message_id", _send)
    monkeypatch.setattr(tg, "unpin_message",
                        lambda c, m: calls["unpin"].append(m) or True)
    return calls


def _past_wall_slot(**extra):
    slot = {"msg_ids": [900], "pin_id": 900, "fingerprint": "stale",
            "last_posted_at": (_NOW - timedelta(hours=57.5)).isoformat(),
            "pending_delete": []}
    slot.update(extra)
    return slot


class TestPosting:
    def test_new_post_sends_no_signpost(self, tg_calls):
        """⭐ A fresh queue post is itself the new message players see.
        A signpost beside it was a second loud ping for one change."""
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [], "fingerprint": ""}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(2), _NOW,
                           link_username="Path_Wars")
        assert slot["msg_ids"]
        assert _signposts(tg_calls) == []
        assert not slot.get("signpost_msg_id")

    def test_changed_fresh_repost_retires_an_old_signpost(self, tg_calls):
        """A signpost left by an earlier edit links at the batch the
        repost deletes, so it goes too, and nothing replaces it."""
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900], "fingerprint": "old",
                "last_posted_at": (_NOW - timedelta(hours=2)).isoformat(),
                "signpost_msg_id": 500,
                "signpost_at": (_NOW - timedelta(hours=2)).isoformat(),
                "signpost_fingerprint": "old"}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(2), _NOW,
                           link_username="Path_Wars")
        assert 500 in tg_calls["delete"]
        assert _signposts(tg_calls) == []
        assert not slot.get("signpost_msg_id")

    def test_no_change_sends_nothing(self, tg_calls):
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900], "fingerprint": "2026-12-13 10:00:00",
                "last_posted_at": (_NOW - timedelta(hours=2)).isoformat()}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1)[:1], _NOW,
                           link_username="Path_Wars")
        # fingerprint of _entries(1) is "2026-12-13 10:00:00": unchanged
        assert tg_calls["send"] == []

    def test_age_only_refresh_retires_the_signpost_and_sends_none(self, tg_calls):
        # The old signpost linked at the pinned message this refresh
        # deletes. The silent repost is itself the queue, so the
        # signpost is retired and not replaced.
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900], "fingerprint": "2026-12-13 10:00:00",
                "last_posted_at": (_NOW - timedelta(hours=40)).isoformat(),
                "signpost_msg_id": 501,
                "signpost_at": (_NOW - timedelta(hours=40)).isoformat(),
                "signpost_fingerprint": "2026-12-13 10:00:00"}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1)[:1], _NOW,
                           link_username="Path_Wars")
        assert 501 in tg_calls["delete"]
        assert slot["msg_ids"][0] != 900
        assert _signposts(tg_calls) == []
        assert not slot.get("signpost_msg_id")

    def test_failed_signpost_send_does_not_block_queue(self, tg_calls, monkeypatch):
        import telegram as tg
        from scheduled.topic_queue_write import _post_thread_queue
        real = tg.send_message_id
        monkeypatch.setattr(tg, "send_message_id",
                            lambda c, t, b, **k: None if "Pinned queue:" in b else real(c, t, b, **k))
        slot = _past_wall_slot()
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1), _NOW,
                           link_username="Path_Wars")
        assert tg_calls["edit"], "the queue edit must still land"
        assert slot["fingerprint"] != "stale"
        assert not slot.get("signpost_msg_id")

    def test_past_wall_edit_still_sends_signpost(self, tg_calls):
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900], "pin_id": 900, "fingerprint": "stale",
                "last_posted_at": (_NOW - timedelta(hours=57.5)).isoformat(),
                "signpost_msg_id": 601,
                "signpost_at": (_NOW - timedelta(hours=50)).isoformat(),
                "signpost_fingerprint": "stale", "pending_delete": []}
        before = slot["last_posted_at"]
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1), _NOW,
                           link_username="Path_Wars")
        assert tg_calls["edit"]
        assert slot["last_posted_at"] == before
        signs = _signposts(tg_calls)
        assert len(signs) == 1
        assert f"/{_THREAD}/900" in signs[0]
        # past-wall signpost was abandoned, never deletion-attempted
        assert 601 not in tg_calls["delete"]
        assert 601 not in (slot.get("pending_delete") or [])
        assert slot["signpost_msg_id"] != 601

    def test_failed_chunk_edit_retires_signpost_before_clear(self, tg_calls):
        # Past the wall with a chunk-count change: the edit fails, the
        # fallthrough posts fresh, and the slot is cleared. The signpost
        # has its own clock and may still be deletable, so it must be
        # retired BEFORE the clear drops its fields - otherwise it
        # orphans in the topic. The fresh post gets no new signpost.
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900, 901], "pin_id": 900, "fingerprint": "stale",
                "last_posted_at": (_NOW - timedelta(hours=57.5)).isoformat(),
                "signpost_msg_id": 602,
                "signpost_at": (_NOW - timedelta(hours=2)).isoformat(),
                "signpost_fingerprint": "stale", "pending_delete": []}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1), _NOW,
                           link_username="Path_Wars")
        assert 602 in tg_calls["delete"]
        assert not slot.get("signpost_msg_id")
        assert _signposts(tg_calls) == []
        assert slot["msg_ids"] and slot["msg_ids"][0] not in (900, 901)
