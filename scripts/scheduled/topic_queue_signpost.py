"""Fresh signpost messages that point at a topic's pinned queue.

The pinned queue is sometimes edited in place (past Telegram's 48-hour
delete wall it cannot be replaced), so players get no new message to
open. A signpost is a new short message in the same topic on every
real queue change, linking to the pinned queue. It is never edited.

A signpost owns its own lifetime, like every tracked message: it is
deleted while a delete can still win, parked for retry if that delete
fails, and abandoned without an attempt once past the wall.
"""

from datetime import datetime

import telegram as tg
from scheduled.topic_queue_age import SAFE_TO_DELETE, is_past
from scheduled.topic_queue_state import queue_pending_deletes

_FIELDS = ("signpost_msg_id", "signpost_at", "signpost_fingerprint")

# ⚠️ A signpost opens with the same "📋 Unreplied:" as the queue post it
# points at, so anything that finds queue posts by that text also finds
# signposts. This mark is what tells them apart, and the queue delete
# audit (tools/audit_queue_deletes.py) depends on it: it shipped
# counting each signpost as a newer queue post, which made the LIVE
# pinned queue read as "superseded, never deleted" and broke CI.
SIGNPOST_MARK = "Pinned queue: "


def format_signpost(count: int, link: str) -> str:
    """One-line signpost text naming the count and the pinned queue."""
    return f"📋 Unreplied: {count}. {SIGNPOST_MARK}{link}"


def is_signpost(text: str) -> bool:
    """True when a message's text (or its logged preview) is a signpost."""
    return SIGNPOST_MARK in (text or "")


def _clear_fields(slot: dict) -> None:
    for key in _FIELDS:
        slot.pop(key, None)


def retire_signpost(group_id: int, slot: dict, now: datetime) -> None:
    """Delete the tracked signpost if a delete can still win, then forget it.

    Past the wall the ID is abandoned: no delete is attempted and the ID
    is not parked for retry, because a retry can never win either. The
    three fields are always cleared, so a retired signpost cannot be
    resurrected by a later slot clear.
    """
    mid = slot.get("signpost_msg_id")
    if not mid:
        _clear_fields(slot)
        return
    stamp = slot.get("signpost_at")
    # A missing stamp gets one delete attempt, not silence: a slot with
    # no stamp predates the field, so the message is almost certainly
    # young. If that attempt fails, the park gives it the bounded retry.
    if not stamp or not is_past(stamp, now, SAFE_TO_DELETE):
        if not tg.delete_message(group_id, mid):
            queue_pending_deletes(slot, [mid])
    else:
        print(f"Topic queue signpost past the 48h delete wall, abandoning "
              f"without a delete attempt: msg={mid}")
    _clear_fields(slot)


def post_signpost(group_id: int, thread_id: str, slot: dict, count: int,
                  link: str, fingerprint: str, now: datetime, *,
                  silent: bool = False) -> None:
    """Send a fresh signpost and track it. A failed send is swallowed.

    The old signpost is retired first, so a topic holds at most one
    live signpost. On failure nothing is stored: the queue post that
    triggered this has already succeeded and must not be undone or
    blocked by the signpost.

    ``silent`` sends with Telegram notifications off. It exists for
    the age-only refresh, where the pinned message is replaced under
    an unchanged signpost: the link target moves, so the signpost must
    be replaced too, but nothing changed for players, so nobody may
    be pinged for it. A real content change sends loud, as before.
    """
    retire_signpost(group_id, slot, now)
    try:
        mid = tg.send_message_id(group_id, int(thread_id),
                                 format_signpost(count, link),
                                 silent=silent)
    except Exception:  # a signpost must never block the queue post
        return
    if not mid:
        return
    slot["signpost_msg_id"] = mid
    slot["signpost_at"] = now.isoformat() if now else None
    slot["signpost_fingerprint"] = fingerprint
    print(f"Topic queue signpost posted: thread={thread_id} msg={mid} "
          f"entries={count}")
