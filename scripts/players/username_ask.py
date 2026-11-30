"""👋 Ask a new group member with no Telegram username to set one (2026-11-29).

Lewis, 2026-11-29, after asking Wyllam by hand the moment he joined: "We should get Nudge bot to auto ask anyone who
joins who doesn't have a username on telegram to message in main chat". GMs and the bot tag players by @username, so
a player without one is hard to reach.

The ask goes in Main Chat (the group's General topic, so no thread id) and greets them with a mention by Telegram id,
which notifies a member who has no username.

Once per member, ever: a join can arrive twice (a chat_member update and a new_chat_members service message), and a
member who leaves and comes back is not asked again. If they still have no username when they next post outside the
campaign topics, at least a day later, they get ONE short reminder there. Nothing more after that.

Lewis, 2026-11-30, after Joseph (no username, a player since before the join ask existed) kept posting in C04 RP:
"the nudge bot should be pinging him to set a username every time he messages (but in the campaign chat, not RP
topic)". So EVERY campaign post (RP or combat) from a player with no username gets a short ping in that campaign's
CHAT topic (``ping_campaign_post``). Not throttled: he asked for every time.

The same welcome carries the ComeOnOver link steps when the joiner is not linked, so a joiner gets one message from
one bot, not one from each (Lewis, 2026-11-29: "That got posted twice, between two different bots").
"""
import html
from datetime import datetime, timedelta, timezone

from players import coo_link

STATE_KEY = "username_asks"
_REMIND_AFTER = timedelta(days=1)
_JOINED = ("member", "administrator", "creator")


def _groups(config: dict) -> set:
    return {config["group_id"]} | {p.get("group_id") for p in config.get("topic_pairs", []) if p.get("group_id")}


def _mention(user: dict) -> str:
    name = " ".join(x for x in (user.get("first_name"), user.get("last_name")) if x) or "there"
    return f'<a href="tg://user?id={int(user["id"])}">{html.escape(name)}</a>'


def ask_text(user: dict) -> str:
    return (f"👋 Welcome to Path Wars, {_mention(user)}!\n"
            "Could you set a Telegram username, please? It lets the GMs and the bot tag you.\n"
            "Settings -> Account -> Username")


def remind_text(user: dict) -> str:
    return (f"{_mention(user)}, a quick reminder: you still have no Telegram username.\n"
            "Settings -> Account -> Username")


def _is_member(m: dict) -> bool:
    return m.get("status") in _JOINED or (m.get("status") == "restricted" and m.get("is_member", False))


def joined_users(update: dict, config: dict) -> list[dict]:
    """The humans who just joined one of our groups, from either kind of join update."""
    cm = update.get("chat_member")
    if cm:
        if cm.get("chat", {}).get("id") not in _groups(config):
            return []
        old, new = cm.get("old_chat_member", {}), cm.get("new_chat_member", {})
        users = [new.get("user", {})] if _is_member(new) and not _is_member(old) else []
    else:
        msg = update.get("message") or {}
        if msg.get("chat", {}).get("id") not in _groups(config):
            return []
        users = msg.get("new_chat_members") or []
    return [u for u in users if u.get("id") and not u.get("is_bot")]


def link_text() -> str:
    return ("Your Telegram isn't linked to ComeOnOver yet, so Foundry has no login or character sheet for you.\n"
            f"1. Open {coo_link.LINK_URL} and sign in (or sign up).\n"
            "2. Link your Telegram there.\n"
            "3. Press Play on your campaign. Your sheet is made when you join.")


def welcome_text(user: dict, ask: bool, link: bool) -> str:
    """ONE welcome holding whichever of the two asks apply (Lewis, 2026-11-29: two bots welcomed Wyllam)."""
    if ask:
        text = ask_text(user)
    else:
        text = f"👋 Welcome to Path Wars, {_mention(user)}!"
    return text + ("\n\n" + link_text() if link else "")


def on_join(update: dict, config: dict, state: dict, now: datetime | None = None, send=None,
            linked=None) -> int:
    """Welcome each new member once, in ONE message: the username ask and/or the COO link steps.

    The link steps used to come separately from @ComeOnOverBot (players/coo_link.py) when the join's service message
    reached the "post outside every campaign" path. Sending them here and stamping coo_link's own state means that
    nudge does not fire again for the join. A joiner with a username who is already linked gets nothing.
    """
    now = now or datetime.now(timezone.utc)
    asks = state.setdefault(STATE_KEY, {})
    nudges = state.setdefault(coo_link.STATE_KEY, {})
    ids = (linked or coo_link.linked_ids)()
    if send is None:  # pragma: no cover - the real Telegram call
        import telegram as tg
        send = tg.send_message
    sent = 0
    for user in joined_users(update, config):
        uid = str(user["id"])
        ask = not user.get("username") and uid not in asks
        link = ids is not None and uid not in ids and uid not in nudges
        if not (ask or link):
            continue
        if send(config["group_id"], None, welcome_text(user, ask, link), "HTML"):
            if ask:
                asks[uid] = {"asked": now.isoformat()}
            if link:
                nudges[uid] = now.isoformat()
            sent += 1
            print(f"username_ask: welcomed {uid} (username ask {ask}, link steps {link})")
    return sent


def maybe_remind(msg: dict, config: dict, state: dict, now: datetime | None = None, send=None) -> bool:
    """One reminder, a day or more after the ask, when an asked member posts still without a username."""
    user = msg.get("from") or {}
    entry = state.get(STATE_KEY, {}).get(str(user.get("id")))
    if not entry or user.get("username") or entry.get("reminded"):
        return False
    now = now or datetime.now(timezone.utc)
    if datetime.fromisoformat(entry["asked"]) > now - _REMIND_AFTER:
        return False
    if send is None:  # pragma: no cover - the real Telegram call
        import telegram as tg
        send = tg.send_message
    if not send(msg["chat"]["id"], msg.get("message_thread_id"), remind_text(user), "HTML"):
        return False
    entry["reminded"] = now.isoformat()
    return True


def campaign_ping_text(parsed: dict) -> str:
    user = {"id": parsed["user_id"], "first_name": parsed.get("user_name") or ""}
    return (f"👋 {_mention(user)}, please set a Telegram username so the GM can tag you in your campaign.\n"
            "Settings -> Account -> Username")


def ping_campaign_post(parsed: dict, config: dict, maps, send=None) -> bool:
    """Ping a player with no username in the campaign's CHAT topic, on every RP or combat post. True when sent."""
    if parsed.get("username") or (parsed.get("text") or "").startswith("/") or not parsed.get("user_id"):
        return False
    chat_topic = maps.to_chat.get(parsed.get("pid"))
    if not chat_topic:
        return False
    if send is None:  # pragma: no cover - the real Telegram call
        import telegram as tg
        send = tg.send_message
    return bool(send(config["group_id"], chat_topic, campaign_ping_text(parsed), "HTML"))
