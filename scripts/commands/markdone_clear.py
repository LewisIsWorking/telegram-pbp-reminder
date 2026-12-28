"""Marking queue entries as replied for /markdone.

Moved out of commands/markdone.py on 2026-12-28, when clearing by topic
and by player took that file past the 200-line limit. markdone.py still
imports both names, so callers and tests find them where they were.
"""

from datetime import datetime

from commands.markdone_audit import record_clear


def _clear_entries(entries: list[dict], pid: str,
                   state: dict, now: datetime) -> int:
    """Mark entries as replied in per-campaign queue file."""
    from commands.queue_io import load as _load, save as _save
    cq = _load(pid)
    cleared = 0

    for e in entries:
        mid    = e.get("message_id")
        ts     = e.get("time", "")[:19].replace("T", " ")
        mid_str = str(mid) if mid is not None else None
        mid_key = f"msg:{mid_str}" if mid_str else None

        replied = cq.setdefault("replied", [])
        # Idempotent: only append to reply_log if this is a new clear.
        # (replied[] dedup-checked the same way, but we also gate the
        # audit-trail write so re-runs don't produce duplicate entries.)
        is_new_clear = bool(mid_key) and mid_key not in replied
        if is_new_clear:
            replied.append(mid_key)
        if ts and ts not in replied:
            replied.append(ts)

        if is_new_clear:
            record_clear(cq, pid, state,
                         mid_str=mid_str or "",
                         thread_id=e.get("thread_id", pid),
                         player_name=e.get("name", "?"),
                         preview=e.get("preview", ""),
                         now=now)

        # Remove from unreplied - compare as strings to handle int/str mismatch
        cq["unreplied"] = [
            q for q in cq.get("unreplied", [])
            if str(q.get("message_id", "")) != mid_str
        ]
        cleared += 1

    _save(pid, cq)
    return cleared


def _clear_by_msg_id(msg_id: str, pid: str, state: dict, now: datetime) -> bool:
    """Directly clear a message ID from queue_io even if not in transcript scan.

    Fallback for recent messages not yet in transcript, or scan misses.
    Returns True if found and cleared.
    """
    from commands.queue_io import load as _load, save as _save
    cq = _load(pid)
    mid_key = f"msg:{msg_id}"
    match = [e for e in cq.get("unreplied", [])
             if str(e.get("message_id", "")) == msg_id]
    if not match:
        return False
    e = match[0]
    ts = e.get("time", "")[:19].replace("T", " ")
    replied = cq.setdefault("replied", [])
    # Idempotent guard: only append to reply_log if this clear is new.
    is_new_clear = mid_key not in replied
    if is_new_clear:
        replied.append(mid_key)
    if ts and ts not in replied:
        replied.append(ts)
    if is_new_clear:
        record_clear(cq, pid, state,
                     mid_str=msg_id,
                     thread_id=e.get("thread_id", pid),
                     player_name=e.get("user_name", "?"),
                     preview=e.get("preview", ""),
                     now=now)
    cq["unreplied"] = [q for q in cq.get("unreplied", [])
                       if str(q.get("message_id", "")) != msg_id]
    _save(pid, cq)
    return True
