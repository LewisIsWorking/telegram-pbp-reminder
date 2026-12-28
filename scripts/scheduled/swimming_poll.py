"""
Weekly swimming poll - posted Sunday in the Dark Pockets main chat.

Separate from the session polls; this is a social/logistics poll for
a regular swim session. Pings 7 players weekly to find the best day.
"""

from datetime import datetime, timezone

import telegram as tg
from scheduled.session_poll_build import poll_week_label, sunday_week_key

# Dark Pockets group - main chat is thread_id 1
_GROUP_ID  = -1003496373617
_TOPIC_ID  = 1

# Known real IDs; placeholders (9000000xxx) replaced as players vote
_SWIMMERS: list[tuple[int, str]] = [
    (8018921976,   "NitNatty"),       # Natasha  ✅ real
    (6452663252,   "JackGrah"),       # Jack     ✅ real
    (9000000008,   "EliciaRoseT"),    # Elicia   ⏳ placeholder
    (9100000001,   "deft_369"),       # ⏳ placeholder
    (9100000002,   "Verminatrix"),    # ⏳ placeholder
    (9100000003,   "anweshaborah190"),# ⏳ placeholder
    (9100000004,   "TwoBad22"),       # Reece    ⏳ placeholder
    (9100000005,   "BronwynLiddle"), # Bronwyn  ⏳ placeholder
]

_OPTIONS = [
    "Monday", "Tuesday", "Wednesday", "Thursday",
    "Friday", "Saturday", "Sunday", "Can't make it",
]


def post_swimming_poll(config: dict, state: dict, *,
                       now: datetime | None = None, **_kw) -> None:
    """Post weekly swimming poll on Sunday at poll_post_hour UTC."""
    if not config.get("swimming_poll_enabled", True):
        return
    now = now or datetime.now(timezone.utc)

    if now.weekday() != 6:
        return

    post_hour = config.get("poll_post_hour", 7)
    if now.hour < post_hour:
        return

    week_key = sunday_week_key(now)
    swim_state = state.setdefault("swimming_poll", {})
    if swim_state.get("week_iso") == week_key:
        return

    week_label = poll_week_label(now)
    question = f"🏊 Week {week_label} - Swimming this week?"

    # topic_id=1 is the main chat - send without thread_id
    result = tg.send_poll(
        _GROUP_ID, None, question, _OPTIONS,
        is_anonymous=False, allows_multiple_answers=True,
        allows_adding_options=True,
        allows_revoting=True,
        open_period=518400,  # 6 days - auto-closes Saturday night
    )
    msg_id, poll_id = result if result else (None, None)
    if not msg_id:
        return

    tg.pin_message(_GROUP_ID, msg_id)

    swim_state.update({
        "week_iso":       week_key,
        "poll_id":        poll_id or "",
        "poll_message_id": msg_id,
        "voted_uids":     [],
        "last_ping_day":  -1,
    })
    print(f"Swimming poll posted + pinned (week {week_label})")

    # Daily ping next day onwards handled by post_swimming_ping


def post_swimming_ping(config: dict, state: dict, *,
                       now: datetime | None = None, **_kw) -> None:
    """Ping unvoted swimmers daily (Mon–Sat after Sunday poll)."""
    if not config.get("swimming_poll_enabled", True):
        return
    now = now or datetime.now(timezone.utc)

    swim_state = state.get("swimming_poll", {})
    week_key = sunday_week_key(now)
    if swim_state.get("week_iso") != week_key:
        return

    # Swimming already happened - no more pings this week
    if swim_state.get("session_happened"):
        return  # pragma: no cover

    today_ord = now.toordinal()
    if today_ord <= swim_state.get("last_ping_day", -1):
        return

    voted = set(str(u) for u in swim_state.get("voted_uids", []))
    unvoted = []
    for uid, uname in _SWIMMERS:
        if str(uid) not in voted:
            unvoted.append(f"@{uname}")

    if not unvoted:
        return

    link = ""
    msg_id = swim_state.get("poll_message_id")
    if msg_id:
        link = f"\n🔗 https://t.me/c/3496373617/{msg_id}"

    week_label = poll_week_label(now)
    msg = (f"━━━━━━━━━━━━━━━━\n"
           f"🏊 Week {week_label} - Vote in the swimming poll!{link}\n\n"
           f"Waiting on:\n" + "\n".join(unvoted))

    if tg.send_message(_GROUP_ID, None, msg):
        swim_state["last_ping_day"] = today_ord
        print(f"Swimming poll ping sent (week {week_label})")
