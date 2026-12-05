"""🎭 Ping players whose Foundry character still has the default token (2026-12-03).

Lewis, 2026-12-03, setting up a C04 fight where half the party were the hooded default icon: "Nudge bot needs to start
pinging people when their token is the default." Players set one in COO's PF2e Character Viewer ("Set Foundry picture",
2026-12-03: COO makes the portrait and round token and writes them onto their own Foundry character), or in Foundry with
Tokenizer 2 (module id tokenizer-2): click the portrait on the character sheet.

How: once a day per campaign, read the campaign's active Foundry scene from the COO server (the same
``api/pathwars/scene/{code}`` view /map draws, combat/map_view.py). Every party token on it whose art is a default
(Foundry's mystery man, or a system's default icon) is named in ONE message in the campaign's CHAT topic, with the
player's @username where the bot knows whose character it is. A character is named again at most every
``REMIND_DAYS``, and is dropped as soon as its token has art.

⚠️ Only tokens on the active scene are seen, and hidden tokens never leave the server, so a character who is not on
the map is not checked. No server key or no answer means no message, never a guess.
"""
import html
from datetime import datetime, timedelta, timezone

import helpers
import telegram as tg
from combat.map_view import fetch_scene
from helpers_pkg.topic_maps import get_characters, get_player

STATE_KEY = "token_nudges"
SCAN_EVERY = timedelta(hours=24)
REMIND_DAYS = 3
FEATURE = "token_nudge"
# 🖼️ Where players set their Foundry picture without Foundry permissions (COO, 2026-12-03).
VIEWER = "https://comeonover.netlify.app/tools/pf2e-character-viewer"
_DEFAULT_MARKS = ("mystery-man", "/default-icons/", "icons/svg/")


def is_default_art(src) -> bool:
    """Whether a token image is a placeholder rather than art someone chose."""
    if not src or not str(src).strip():
        return True
    low = str(src).lower()
    return any(m in low for m in _DEFAULT_MARKS)


def _owner(token_name: str, characters: dict) -> str | None:
    """The Telegram id whose character this token is: the same name, or a name the token starts with
    ("Tekuam's Familiar" is Tekuam's), else the same first word ("Kitt | Ryo" is Kitt)."""
    name = token_name.strip().lower()
    if not name:
        return None
    for uid, char in characters.items():
        if char and char.strip().lower() == name:
            return uid
    for uid, char in characters.items():
        if char and name.startswith(char.strip().lower()):
            return uid
    first = name.split()[0]
    for uid, char in characters.items():
        if char and char.strip().lower().split()[0] == first:
            return uid
    return None


def default_tokens(view: dict) -> list[str]:
    """Names of the party tokens on the scene that still have default art, each once, in scene order."""
    seen, out = set(), []
    for t in view.get("tokens") or []:
        name = (t.get("name") or "").strip()
        if t.get("party") and name and is_default_art(t.get("img")) and name.lower() not in seen:
            seen.add(name.lower())
            out.append(name)
    return out


def message_text(code: str, lines: list[str]) -> str:
    return (f"🎭 <b>{html.escape(code)} token check</b>\n"
            "These characters still have the default token in Foundry:\n"
            + "\n".join(f"• {line}" for line in lines)
            + "\n\nPlease give your character a token: open your character in the "
              f'<a href="{VIEWER}">PF2e Character Viewer</a> and press "Set Foundry picture" under the portrait. '
              "One picture becomes your portrait and your round token, no Foundry permissions needed. "
              "Or, in Foundry, click the portrait on your character sheet to use Tokenizer 2. "
              "Stuck? Ask in this chat and a GM will help.")


def check_default_tokens(config: dict, state: dict, *, now: datetime | None = None, maps=None,
                         scene=None, send=None) -> None:
    now = now or datetime.now(timezone.utc)
    scene = scene or (lambda code: fetch_scene(code)[0])
    send = send or tg.send_message
    store = state.setdefault(STATE_KEY, {})
    for pair in config.get("topic_pairs", []):
        code, pids = pair.get("code"), pair.get("pbp_topic_ids") or []
        if not code or not pids or not pair.get("chat_topic_id"):
            continue
        pid = str(pids[0])
        if not (helpers.feature_enabled(config, pid, "combat") and helpers.feature_enabled(config, pid, FEATURE)):
            continue
        record = store.setdefault(pid, {"scanned": None, "pinged": {}})
        scanned = record.get("scanned")
        if scanned and now - datetime.fromisoformat(scanned) < SCAN_EVERY:
            continue
        record["scanned"] = now.isoformat()  # once a day even when there is no answer: a scene read copies the world
        view = scene(code)
        if not isinstance(view, dict):
            continue  # no server key, no world or no answer: nothing to say
        names = default_tokens(view)
        pinged = record.setdefault("pinged", {})
        for gone in [k for k in pinged if k not in {n.lower() for n in names}]:
            del pinged[gone]  # it has art now (or left the scene): forget it, so a relapse is named at once
        due = [n for n in names
               if not pinged.get(n.lower())
               or now - datetime.fromisoformat(pinged[n.lower()]) >= timedelta(days=REMIND_DAYS)]
        if not due:
            continue
        characters = get_characters(config, pid, state)
        lines = []
        for name in due:
            uid = _owner(name, characters)
            player = get_player(state, pid, uid) if uid else {}
            if player.get("username"):
                who = f" (@{html.escape(player['username'])})"
            elif uid and str(uid).isdigit():  # no username: a mention by id still notifies them
                who = f' (<a href="tg://user?id={int(uid)}">{html.escape(player.get("first_name") or "player")}</a>)'
            else:
                who = ""
            lines.append(f"{html.escape(name)}{who}")
        group_id = pair.get("group_id") or config["group_id"]
        if send(group_id, pair["chat_topic_id"], message_text(code, lines), "HTML"):
            for name in due:
                pinged[name.lower()] = now.isoformat()
