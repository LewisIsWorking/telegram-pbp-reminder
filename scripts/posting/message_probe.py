"""Ask Telegram whether a message still exists, without changing anything.

Shared by ``maintenance/audit_orphans.py`` (did a delete the bot claimed
really happen?) and ``commands/queue_prune.py`` (has a player deleted a
post the GM queue is still waiting on?). Telegram never tells a bot that
a message was deleted, so asking is the only way to find out.

Two probes, one per kind of message:

``message_exists`` (bot's own messages, ``maintenance/audit_orphans.py``).
``setMessageReaction`` with an empty list removes the **bot's own**
reaction. The bot never reacts to its own messages, so nothing changes.

    "message to react not found"  -> GONE    (False)
    network error, 429, junk body -> UNKNOWN (None)
    anything else                 -> EXISTS  (True)

``player_post_exists`` (player posts, ``commands/queue_prune.py``).
``editMessageReplyMarkup`` on a message the bot did not send is always
refused, so it changes nothing and nobody is notified:

    "message to edit not found"   -> GONE    (verified live 2026-12-21, 190203)
    "message can't be edited"     -> EXISTS  (verified live 2026-12-21, 197086)

⚠️ Never probe player posts with ``setMessageReaction``. Since 2026-11-23
the bot puts 👀 on queued posts, and every reaction call on a player's
post, even one that re-sets the same 👀, pings that player. The queue
probe re-set 👀 on every queued post every 6 hours, so players got the
same "reacted 👀" notification several times a day (Ryo, 2026-12-21).
Before 2026-11-30 it sent an empty list instead, which wiped the 👀.

Only the exact "message to react not found" answer counts as gone. A
looser "not found" match would also catch "chat not found", and a wrong
chat id would then wipe a whole campaign's queue.

⚠️ Never use ``player_post_exists`` on the bot's OWN messages. There
the edit is allowed: ``telegram.send_button_message`` sends inline
keyboards, and an empty-markup edit would strip the buttons and break an
interactive message (verified 2026-08-16). Use ``message_exists`` there.

⚠️ Never call ``getUpdates`` from here. Doing so would consume the bot's
update offset and make the live poller miss real player messages.
"""

import requests

GONE_MARKER = "message to react not found"
EDIT_GONE_MARKER = "message to edit not found"


def message_exists(api: str, chat_id: int, message_id: int,
                   timeout: int = 20, reaction: str = "") -> bool | None:
    """True if the message exists, False if Telegram says it is gone,
    None when the answer could not be obtained (network, rate limit).

    ``reaction`` is the emoji the bot's reaction is left as ("" = none)."""
    payload = {"chat_id": chat_id, "message_id": int(message_id),
               "reaction": ([{"type": "emoji", "emoji": reaction}]
                            if reaction else [])}
    return _probe(api, "setMessageReaction", payload, GONE_MARKER, timeout)


def player_post_exists(api: str, chat_id: int, message_id: int,
                       timeout: int = 20) -> bool | None:
    """Like ``message_exists``, for a post the bot did NOT send. Touches no reaction, so no one is pinged."""
    payload = {"chat_id": chat_id, "message_id": int(message_id),
               "reply_markup": {"inline_keyboard": []}}
    return _probe(api, "editMessageReplyMarkup", payload, EDIT_GONE_MARKER, timeout)


def _probe(api: str, method: str, payload: dict, gone: str,
           timeout: int) -> bool | None:
    message_id = payload["message_id"]
    try:
        r = requests.post(f"{api}/{method}", json=payload, timeout=timeout)
        body = r.json()
    except (requests.RequestException, ValueError) as e:
        print(f"  probe {message_id}: no answer, skipped "
              f"({type(e).__name__})")
        return None
    if not isinstance(body, dict):
        return None
    if body.get("ok"):
        return True
    description = str(body.get("description", ""))
    if gone in description:
        return False
    if (body.get("error_code") == 429 or "FLOOD" in description.upper()
            or "Too Many" in description):
        print(f"  probe {message_id}: rate limited, skipped")
        return None
    # Any other error still proves Telegram found the message.
    return True
