"""Signpost messages for per-topic pinned queues.

Drives the real write/clear paths and asserts on what reached Telegram:
one fresh signpost per real change, none on a no-change run, a silent
replacement on an age-only refresh, and no delete attempt past the
48-hour wall.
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
        calls.setdefault("silent_flags", []).append(kw.get("silent", False))
        return counter["n"]

    monkeypatch.setattr(tg, "edit_message",
                        lambda c, m, t, **k: calls["edit"].append(m) or True)
    monkeypatch.setattr(tg, "delete_message",
                        lambda c, m: calls["delete"].append(m) or True)
    monkeypatch.setattr(tg, "send_message_id", _send)
    monkeypatch.setattr(tg, "unpin_message",
                        lambda c, m: calls["unpin"].append(m) or True)
    return calls


class TestPosting:
    def test_new_post_sends_one_signpost_with_link(self, tg_calls):
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [], "fingerprint": ""}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(2), _NOW,
                           link_username="Path_Wars")
        signs = _signposts(tg_calls)
        assert len(signs) == 1
        assert signs[0] == ("📋 Unreplied: 2. Pinned queue: "
                            f"https://t.me/Path_Wars/{_THREAD}/{slot['msg_ids'][0]}")
        assert slot["signpost_msg_id"]
        assert slot["signpost_at"] == _NOW.isoformat()
        assert slot["signpost_fingerprint"] == slot["fingerprint"]

    def test_no_change_sends_nothing(self, tg_calls):
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900], "fingerprint": "2026-12-13 10:00:00",
                "last_posted_at": (_NOW - timedelta(hours=2)).isoformat()}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1)[:1], _NOW,
                           link_username="Path_Wars")
        # fingerprint of _entries(1) is "2026-12-13 10:00:00": unchanged
        assert tg_calls["send"] == []

    def test_age_only_refresh_sends_no_loud_signpost(self, tg_calls):
        # The replaced signpost must be silent (no ping for a no-change
        # refresh) and must link at the NEW pinned message, not the
        # deleted one it replaced.
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900], "fingerprint": "2026-12-13 10:00:00",
                "last_posted_at": (_NOW - timedelta(hours=40)).isoformat(),
                "signpost_msg_id": 501,
                "signpost_at": (_NOW - timedelta(hours=40)).isoformat(),
                "signpost_fingerprint": "2026-12-13 10:00:00"}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1)[:1], _NOW,
                           link_username="Path_Wars")
        # The pinned message was replaced, so the old signpost (which
        # linked at the deleted message) is retired and a fresh one
        # points at the new message. It must be silent: an age refresh
        # never pings players.
        assert 501 in tg_calls["delete"]
        signs = _signposts(tg_calls)
        assert len(signs) == 1
        assert f"/{_THREAD}/{slot['msg_ids'][0]}" in signs[0]
        assert slot["msg_ids"][0] != 900
        flags = tg_calls.get("silent_flags", [])
        body_idx = tg_calls["send"].index(signs[0])
        assert flags[body_idx] is True

    def test_failed_signpost_send_does_not_block_queue(self, tg_calls, monkeypatch):
        import telegram as tg
        from scheduled.topic_queue_write import _post_thread_queue
        real = tg.send_message_id
        monkeypatch.setattr(tg, "send_message_id",
                            lambda c, t, b, **k: None if "Pinned queue:" in b else real(c, t, b, **k))
        slot = {"msg_ids": [], "fingerprint": ""}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1), _NOW,
                           link_username="Path_Wars")
        assert slot["msg_ids"], "the queue post must still land"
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
        # orphans in the topic and the fresh signpost joins it.
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900, 901], "pin_id": 900, "fingerprint": "stale",
                "last_posted_at": (_NOW - timedelta(hours=57.5)).isoformat(),
                "signpost_msg_id": 602,
                "signpost_at": (_NOW - timedelta(hours=2)).isoformat(),
                "signpost_fingerprint": "stale", "pending_delete": []}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1), _NOW,
                           link_username="Path_Wars")
        assert 602 in tg_calls["delete"]
        assert slot.get("signpost_msg_id") != 602
        assert slot["signpost_msg_id"]
        signs = _signposts(tg_calls)
        assert len(signs) == 1
        assert f"/{_THREAD}/{slot['msg_ids'][0]}" in signs[0]

    def test_failed_chunk_edit_unchanged_still_replaces_signpost_silently(self, tg_calls):
        # Same fallthrough, but the content is unchanged: the early retire
        # clears the slot field, so the silent replacement must still fire
        # off the retire flag, or the topic loses its signpost entirely.
        from scheduled.topic_queue_write import _post_thread_queue
        slot = {"msg_ids": [900, 901], "pin_id": 900,
                "fingerprint": "2026-12-13 10:00:00",
                "last_posted_at": (_NOW - timedelta(hours=57.5)).isoformat(),
                "signpost_msg_id": 603,
                "signpost_at": (_NOW - timedelta(hours=2)).isoformat(),
                "signpost_fingerprint": "2026-12-13 10:00:00",
                "pending_delete": []}
        _post_thread_queue(_GROUP, _THREAD, slot, _entries(1)[:1], _NOW,
                           link_username="Path_Wars")
        assert 603 in tg_calls["delete"]
        signs = _signposts(tg_calls)
        assert len(signs) == 1
        assert f"/{_THREAD}/{slot['msg_ids'][0]}" in signs[0]
        flags = tg_calls.get("silent_flags", [])
        assert flags[tg_calls["send"].index(signs[0])] is True
