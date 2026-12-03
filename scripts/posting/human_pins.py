"""Messages a person pinned, so the bot never takes their pin away.

Reported 2026-12-01: the bot was removing older pins in topics.

The bot-sent registry guard (``posting.safe_delete``) already stops the
bot unpinning or deleting a message it did not send, and the pin audit
shows it never has. What that guard cannot see is a person pinning one
of the BOT's messages: a queue post, a schedule post, a poll, a map. The
message is in the bot-sent registry, so the guard lets the bot unpin it
on the next queue refresh, or delete it, and Telegram drops the pin with
it. To the person, the bot "unpinned their pin".

Telegram tells the bot when someone pins: a service message whose
``pinned_message`` field is the pinned message, with ``from`` set to the
person who pinned it. ``record_from_update`` keeps those ids here, and
``safe_delete`` checks ``is_human_pinned`` before every unpin and delete.
A message a person pinned is kept: the bot lets go of it instead.

Telegram sends nothing when a pin is REMOVED, so an id stays here until
the list's cap pushes it out. The cost of that is only that the bot
leaves one of its own old messages in place, which is the safe side.
"""

import threading
from datetime import datetime, timezone

from state_store import StateStore

_LOCK = threading.Lock()
_NAME = "human_pins"
_MAX_ENTRIES = 2000
_store = StateStore()


def _load() -> list:
    rows = _store.load_aux(_NAME, default=[])
    return rows if isinstance(rows, list) else []


def record(chat_id: int, message_id: int, *, thread_id: int | None = None,
           by: str = "", at: str | None = None) -> None:
    """Remember that a person pinned ``message_id`` in ``chat_id``."""
    with _LOCK:
        rows = [r for r in _load()
                if not (r.get("chat_id") == chat_id
                        and r.get("message_id") == message_id)]
        rows.append({
            "chat_id": chat_id, "message_id": message_id,
            "thread_id": thread_id, "by": by,
            "at": at or datetime.now(timezone.utc).isoformat(),
        })
        _store.save_aux(_NAME, rows[-_MAX_ENTRIES:])


def is_human_pinned(chat_id: int, message_id: int) -> bool:
    """True if a person pinned this message (and the bot must keep it)."""
    try:
        return any(r.get("chat_id") == chat_id
                   and r.get("message_id") == message_id for r in _load())
    except Exception as exc:  # pragma: no cover - a read error must not unpin
        print(f"[human_pins] read failed ({exc}); treating mid={message_id} as pinned")
        return True


def keep_human_pin(action: str, chat_id: int, message_id: int) -> bool:
    """Skip an unpin or delete of a message a person pinned.

    Returns True: the bot lets go of the message, so callers stop
    tracking it and never retry. No HTTP request is made, so the
    person's pin stays. Logged to the pin audit as ``keep_unpin`` or
    ``keep_delete``.
    """
    from posting.pin_audit import record_action
    from posting.sent_by_chat import is_bot_sent_in
    print(f"[{action}_message] KEPT chat={chat_id} mid={message_id}: "
          f"a person pinned it, so the bot leaves it alone")
    record_action(f"keep_{action}", chat_id, message_id, ok=True,
                  refused=True, bot_owned=is_bot_sent_in(chat_id, message_id))
    return True


def record_from_update(msg: dict) -> bool:
    """Record a person's pin from a ``pinned_message`` service message.

    Returns True when ``msg`` was a pin service message (from anyone), so
    the router can stop there: it is not a post. Pins the bot made
    itself (``from.is_bot``) are not recorded; the bot manages those.
    """
    pinned = msg.get("pinned_message")
    if not pinned:
        return False
    who = msg.get("from") or {}
    if who.get("is_bot"):
        return True
    chat_id = (msg.get("chat") or {}).get("id")
    mid = pinned.get("message_id")
    if chat_id is None or mid is None:
        return True
    date = msg.get("date")
    at = (datetime.fromtimestamp(date, tz=timezone.utc).isoformat()
          if date else None)
    record(chat_id, mid, thread_id=msg.get("message_thread_id"),
           by=who.get("username") or who.get("first_name") or str(who.get("id", "")),
           at=at)
    print(f"[human_pins] {who.get('first_name', '?')} pinned mid={mid} "
          f"in chat={chat_id}; the bot will not unpin or delete it")
    return True
