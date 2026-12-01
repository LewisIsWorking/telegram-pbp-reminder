"""The messages the bot itself pinned, kept per chat, so it only ever unpins those.

Hardening added 2026-12-01, after pins went missing in topics. Before
this, the unpin guard asked only "did the bot SEND this message?". A
message the bot sent but never pinned (or one a person pinned) still
passed. Now an unpin needs all three:

* the bot sent the message (``posting.sent_by_chat``),
* no person pinned it (``posting.human_pins``),
* the bot pinned it itself (this module).

and a pin needs the bot to have sent the message, so a person's message
can never enter this set and later be unpinned by the bot.

The set lives in the ``bot_pins`` state file. When that file does not
exist yet it is seeded once from the pin audit: every successful bot pin
not followed by a successful unpin or delete of the same id.

There is also a per-run cap on unpins (``MAX_UNPINS_PER_RUN``). A normal
run unpins at most 4 (measured from the pin audit, 2026-11-03 to
2026-12-01). Anything far beyond that is a bug, so the bot stops
unpinning for the rest of the run and the pin alert names it.
"""

import threading

from state_store import StateStore

_LOCK = threading.Lock()
_NAME = "bot_pins"
_MAX_PER_CHAT = 500
MAX_UNPINS_PER_RUN = 20
_store = StateStore()
_unpins_this_run = [0]


def _seed_from_audit() -> dict:
    from posting import pin_audit
    pinned: dict[str, list[int]] = {}
    for e in pin_audit.recent(limit=10**6):
        if not e.get("ok"):
            continue
        key, mid = str(e.get("chat_id")), e.get("message_id")
        ids = pinned.setdefault(key, [])
        if e.get("action") == "pin" and e.get("bot_owned") and mid not in ids:
            ids.append(mid)
        elif e.get("action") in ("unpin", "delete") and mid in ids:
            ids.remove(mid)
    return pinned


def _load() -> dict:
    data = _store.load_aux(_NAME, default=None)
    if not isinstance(data, dict):
        data = _seed_from_audit()
        _store.save_aux(_NAME, data)
    return data


def record_pinned(chat_id: int, message_id: int) -> None:
    """Remember a pin the bot just made."""
    with _LOCK:
        data = _load()
        ids = [i for i in data.get(str(chat_id), []) if i != message_id]
        ids.append(message_id)
        data[str(chat_id)] = ids[-_MAX_PER_CHAT:]
        _store.save_aux(_NAME, data)


def forget(chat_id: int, message_id: int) -> None:
    """Drop an id once it is unpinned or deleted."""
    with _LOCK:
        data = _load()
        ids = data.get(str(chat_id), [])
        if message_id in ids:
            data[str(chat_id)] = [i for i in ids if i != message_id]
            _store.save_aux(_NAME, data)


def is_bot_pinned(chat_id: int, message_id: int) -> bool:
    try:
        return message_id in _load().get(str(chat_id), [])
    except Exception as exc:  # pragma: no cover - a read error must not unpin
        print(f"[bot_pins] read failed ({exc}); refusing unpin of mid={message_id}")
        return False


def take_unpin_slot() -> bool:
    """Count one unpin against this run's cap. False once the cap is reached."""
    with _LOCK:
        if _unpins_this_run[0] >= MAX_UNPINS_PER_RUN:
            return False
        _unpins_this_run[0] += 1
        return True


def reset_for_test() -> None:
    _unpins_this_run[0] = 0
