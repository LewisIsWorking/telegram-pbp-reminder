"""Playing in a live session counts as playing (2026-12-26).

C01 Doomsday Funtime is played both by post and live (``hybrid_live``).
Horia's last post there was 2026-11-17, but Horia played Selenor in the
live sessions of 2026-11-18 and 2026-12-05, both named in the GM's session
recap. The 4-week sweep only looked at posts, so on 2026-12-15 it took
Horia off the roster, and "Time for players to post!" stopped naming the
player whose turn it was. The same had happened on 2026-10-29.

The rule: being named on a recap's "Players present" line counts as
activity on the day the recap was posted. It is a date, not an exemption:
four counted weeks with neither a post nor a session still ends the seat.

⭐ Read from the transcripts on every full run, not from the message as it
arrives. The GM posts the recap when the session starts and adds players
by editing it, and the transcript is where those edits land.

⭐ A recap may use a short or real name ("Thea (playing Melody)" for
Theaitetos), so the character counts too. Whose character it is comes from
the GM's own turn orders ("Melody · @Theaitetus") as well as from COO,
which does not know every player's sheet.

A seat the sweep already took comes back if its last session is still
inside the window. A seat the GM removed with /kick never does.
"""

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import helpers
from helpers import build_topic_maps, get_characters
from players.history import _log
from players.proxy import last_active_time
from scheduled.gm_silence import KEEP_DAYS, counted_days
from transcript.logger import sanitize_dirname

LOGS_DIR = Path(__file__).parent.parent.parent / "data" / "pbp_logs"
_HEADER = re.compile(r"^\*\*.+\((\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\) msg#\d+@\d+:\s*$")
_PRESENT = re.compile(r"\bPlayers present:\s*(?:\d+\s*=)?(.*)$", re.IGNORECASE)
_PLAYING = re.compile(r"(?:\((?:playing\s+)?|\bplaying\s+)([^,()]+)", re.IGNORECASE)
_TURN = re.compile(r"^[-\s\d.]*(\w[^·@]*?)\s*·\s*@(\w+)")


def gm_lines(text: str) -> list[tuple[datetime, str]]:
    """``(posted at, line)`` for every line the GM wrote in a transcript."""
    found, at = [], None
    for line in text.splitlines():
        header = _HEADER.match(line)
        if header:
            at = (datetime.strptime(header.group(1), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                  if "** [GM] " in line else None)
        elif at:
            found.append((at, line))
    return found


def recaps(lines: list[tuple[datetime, str]]) -> list[tuple[datetime, str]]:
    """``(posted at, names)`` for each session recap."""
    return [(at, found.group(1)) for at, line in lines if (found := _PRESENT.search(line))]


def turn_order_characters(lines: list[tuple[datetime, str]]) -> dict[str, str]:
    """``{character's first word: username}``, the latest turn order winning."""
    return {_first_word(found.group(1)): found.group(2).lower()
            for _at, line in lines if (found := _TURN.match(line))}


def _first_word(text: str) -> str:
    words = re.findall(r"\w+", text or "")
    return words[0].lower() if words else ""


def is_present(names: str, first_name: str, username: str, played: set[str]) -> bool:
    """Whether a recap names this player, by name, @username or a character they play."""
    characters = {_first_word(c) for c in _PLAYING.findall(names)}
    players = {_first_word(p) for p in re.split(r",|&|\band\b", re.sub(r"\([^)]*\)?", "", names))}
    return bool((players & {_first_word(first_name), (username or "").lower()} - {""})
                or (characters & played - {""}))


def credit_live_sessions(config: dict, state: dict, *, now: datetime | None = None,
                         maps=None, logs_dir: Path | None = None) -> list:
    """Record who played live; put back swept seats that did. Returns those keys."""
    now = now or datetime.now(timezone.utc)
    maps = maps or build_topic_maps(config)
    restored = []
    for pair in config.get("topic_pairs", []):
        if not pair.get("hybrid_live"):
            continue
        pid = str(pair["pbp_topic_ids"][0])
        lines = _recent_gm_lines((logs_dir or LOGS_DIR) / sanitize_dirname(pair["name"]), now)
        sessions = recaps(lines)
        if not sessions:
            continue
        characters = get_characters(config, pid, state)
        in_turn_orders = turn_order_characters(lines)

        def last_played(key: str, seat: dict) -> datetime | None:
            username = (seat.get("username") or "").lower()
            plays = {_first_word(characters.get(key.split(":", 1)[1], ""))} | {
                character for character, player in in_turn_orders.items() if player == username}
            return max((at for at, names in sessions if is_present(
                names, seat.get("first_name", ""), username, plays)), default=None)

        for key, player in state.get("players", {}).items():
            played = last_played(key, player) if key.startswith(f"{pid}:") else None
            if played and played.isoformat() > player.get("last_played_time", ""):
                before = last_active_time(player, pid, state)
                player["last_played_time"] = played.isoformat()
                if before is None or played > before:
                    player["last_warned_week"] = 0  # the clock restarted, so do the warnings
        for key, entry in list(state.get("removed_players", {}).items()):
            if not key.startswith(f"{pid}:") or entry.get("kicked") or key in state["players"]:
                continue
            played = last_played(key, entry)
            weeks = int(counted_days(config, state, pid, played, now) / 7) if played else None
            if weeks is not None and weeks < helpers.PLAYER_REMOVE_WEEKS:
                _restore(key, entry, played, weeks, maps.to_name[pid], state)
                restored.append(key)
    return restored


def _recent_gm_lines(folder: Path, now: datetime) -> list[tuple[datetime, str]]:
    """Lines young enough to matter, given GM silences can stretch the clock."""
    since = now - timedelta(days=KEEP_DAYS)
    return [entry for path in sorted(folder.glob("*.md")) if path.stem >= since.strftime("%Y-%m")
            for entry in gm_lines(path.read_text(encoding="utf-8", errors="replace")) if entry[0] >= since]


def _restore(key: str, entry: dict, played: datetime, weeks: int,
             campaign: str, state: dict) -> None:
    """Put a swept seat back, without a message: the roster was wrong, not the player.

    ``weeks`` already on the clock count as warned, so coming back pings nobody.
    """
    pid, uid = key.split(":", 1)
    # The sweep fires on the first run past the limit, which dates the last post.
    last_post = datetime.fromisoformat(entry["removed_at"]) - timedelta(weeks=helpers.PLAYER_REMOVE_WEEKS)
    state["players"][key] = {
        "user_id": uid, "first_name": entry.get("first_name", ""), "last_name": "",
        "username": entry.get("username", ""), "campaign_name": campaign, "pbp_topic_id": pid,
        "last_post_time": last_post.isoformat(), "last_played_time": played.isoformat(),
        "last_warned_week": weeks}
    del state["removed_players"][key]
    _log("join", pid, uid, entry.get("first_name", ""), entry.get("username", ""), state)
