"""👋 Ask a new group member with no Telegram username to set one (2026-11-29).

Lewis, 2026-11-29, after asking Wyllam by hand the moment he joined: "We should get Nudge bot to auto ask anyone who
joins who doesn't have a username on telegram to message in main chat". GMs and the bot tag players by @username, so
a player without one is hard to reach.

The ask goes in Main Chat (the group's General topic, so no thread id) and greets them with a mention by Telegram id,
which notifies a member who has no username.

Once per member, ever: a join can arrive twice (a chat_member update and a new_chat_members service message), and a
member who leaves and comes back is not asked again. If they still have no username when they next post outside the
campaign topics, at least a day later, they get ONE short reminder there. Nothing more after that.
"""
import html
from datetime import datetime, timedelta, timezone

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


def on_join(update: dict, config: dict, state: dict, now: datetime | None = None, send=None) -> int:
    """Ask every new member without a username, once each. Returns how many were asked."""
    now = now or datetime.now(timezone.utc)
    asks = state.setdefault(STATE_KEY, {})
    if send is None:  # pragma: no cover - the real Telegram call
        import telegram as tg
        send = tg.send_message
    asked = 0
    for user in joined_users(update, config):
        uid = str(user["id"])
        if user.get("username") or uid in asks:
            continue
        if send(config["group_id"], None, ask_text(user), "HTML"):
            asks[uid] = {"asked": now.isoformat()}
            asked += 1
            print(f"username_ask: asked {uid} to set a username")
    return asked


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
