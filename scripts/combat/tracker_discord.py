"""The GM's turn trackers, copied from Telegram to the campaign's Discord channel.

Added 2026-12-27. Lewis: "Can we start posting turn trackers onto each
campaigns discord text channel as well, as well as the campaign role
mention @ at the end of each tracker", and "@ the people who need to take
their turns in combat with their actual discord usernames".

``note`` keeps each tracker the GM posts in a campaign topic, ``note_edit``
follows an edit made before it went out, and ``mirror_trackers`` sends what
is waiting to ComeOnOverUno (``/api/pathwars/bot/discord-tracker``). The
server owns the Discord side: the channel, the role and which Discord
account each player has. This says only who each @ is on Telegram.

⚠️ Sent at most once. A tracker pings a whole campaign, so one is only tried
again when nothing can have been posted: the server was away (no connection,
or a gateway answer without the route's own body) or its Discord bot was.
"""

import os
import re
from datetime import datetime, timedelta

import requests

from combat.foundry_sync import DEFAULT_SERVER, KEY_HEADER

STATE_KEY = "discord_trackers"
MAX_AGE = timedelta(hours=24)  # an older tracker is out of date, not late
_ROUND = re.compile(r"^\s*⚔\ufe0f?\s*Round \d", re.MULTILINE)
_BODY = re.compile(r"Still to act|Now acting|Combat (?:running|ran):")
_HANDLE = re.compile(r"(?<!\w)@\w{3,32}")


def is_tracker(text: str) -> bool:
    """A "⚔️ Round N" line and one of the lines every tracker has."""
    return bool(_ROUND.search(text) and _BODY.search(text))


def _entity_ids(text: str, entities: list) -> dict[str, str]:
    """Names Telegram itself tied to a user (someone with no @username). Offsets count UTF-16 units."""
    raw = text.encode("utf-16-le")
    return {raw[e["offset"] * 2:(e["offset"] + e["length"]) * 2].decode("utf-16-le"): str(e["user"]["id"])
            for e in entities if e.get("type") == "text_mention"}


def _everyone(state: dict) -> list[dict]:
    """Players the bot dropped for going quiet, then the current ones. A tracker keeps a character until the
    fight ends, so a dropped player is still @'d (Ji Yun's player, 30 Dec 2026)."""
    dropped = [{**p, "pbp_topic_id": key.split(":")[0], "user_id": key.split(":")[1]}
               for key, p in state.get("removed_players", {}).items()]
    return dropped + list(state.get("players", {}).values())


def players_in(text: str, entities: list, state: dict, pid: str) -> list[dict]:
    """Everyone the text @s, with their Telegram id when known: by entity, @username, or a first name only
    one player of this campaign has."""
    tied = _entity_ids(text, entities)
    everyone = _everyone(state)  # current players last, so their @username wins
    by_username = {p["username"].lower(): str(p["user_id"]) for p in everyone if p.get("username")}
    found = []
    for name in dict.fromkeys([*tied, *_HANDLE.findall(text)]):
        bare = name.lstrip("@").lower()
        named = {str(p["user_id"]) for p in everyone
                 if p.get("pbp_topic_id") == pid and p.get("first_name", "").lower() == bare}
        uid = tied.get(name) or by_username.get(bare) or (named.pop() if len(named) == 1 else None)
        found.append({"name": name, "telegramUserId": uid})
    return found


def _entry(parsed: dict, state: dict) -> dict:
    # The text as Telegram sent it: entity offsets count from its first character.
    text = parsed["raw_text"]
    return {"pid": parsed["pid"], "message_id": parsed["message_id"], "time": parsed["msg_time_iso"],
            "text": text, "players": players_in(text, parsed.get("entities") or [], state, parsed["pid"])}


def note(parsed: dict, state: dict) -> None:
    """Keep a GM's post for Discord when it is a tracker."""
    if is_tracker(parsed["raw_text"] or ""):
        state.setdefault(STATE_KEY, []).append(_entry(parsed, state))


def note_edit(parsed: dict, state: dict) -> None:
    """An edit to a tracker still waiting replaces its text. One already on Discord is left alone."""
    waiting = state.get(STATE_KEY, [])
    for i, entry in enumerate(waiting):
        if entry["message_id"] == parsed["message_id"] and entry["pid"] == parsed["pid"]:
            waiting[i] = _entry(parsed, state)


def send(code: str, entry: dict, post=requests.post, env=os.environ) -> bool:
    """Post one tracker. False only when nothing was posted and it is worth trying again."""
    base = env.get("COO_SERVER_URL", DEFAULT_SERVER).rstrip("/")
    try:
        response = post(f"{base}/api/pathwars/bot/discord-tracker",
                        headers={KEY_HEADER: env["PATHWARS_BOT_READ_KEY"].strip()},
                        json={"code": code, "text": entry["text"], "players": entry["players"]}, timeout=60)
    except requests.ConnectionError as e:
        print(f"Discord tracker {code}: server unreachable ({type(e).__name__}), trying again next run")
        return False
    except requests.RequestException as e:
        print(f"Discord tracker {code}: no answer ({type(e).__name__}), not sent again")
        return True
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code == 200:
        print(f"Discord tracker {code}: posted, role pinged: {body.get('rolePinged')}, "
              f"no Discord account for: {', '.join(body.get('unmatched') or []) or 'nobody'}")
        return True
    print(f"Discord tracker {code}: server answered {response.status_code} {body.get('error', '')}")
    return not (response.status_code == 503 or (response.status_code in (502, 504) and "messageIds" not in body))


def mirror_trackers(config: dict, state: dict, *, now: datetime, maps=None, deliver=send, env=os.environ) -> None:
    """Send every waiting tracker, oldest first."""
    if not env.get("PATHWARS_BOT_READ_KEY", "").strip():
        return
    codes = {str(p["pbp_topic_ids"][0]): p.get("code") for p in config.get("topic_pairs", []) if p.get("pbp_topic_ids")}
    waiting = state.get(STATE_KEY, [])
    state[STATE_KEY] = [
        entry for entry in waiting
        if codes.get(entry["pid"]) and now - datetime.fromisoformat(entry["time"]) < MAX_AGE
        and not deliver(codes[entry["pid"]], entry)
    ]
