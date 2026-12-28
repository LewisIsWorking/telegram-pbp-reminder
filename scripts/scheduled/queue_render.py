"""Rendering helpers for the GM queue post.

Extracted from ``queue_reminder.py`` on 2026-07-30 to bring that module back
under the 200-line rule after the focus message and the caught-up age lines
were added. Everything here turns already-gathered data into text; the
orchestration, state writes and posting stay in ``queue_reminder``.

``build_body_lines`` and ``_gm_mentions`` joined them on 2026-08-25, for the
same reason: wiring in the follow-up chooser pushed the caller past 200. The
division is unchanged, only more of the rendering now lives here.
"""

from datetime import datetime, timezone

import helpers
from commands.queue_format import format_queue_line
from scheduled.queue_player_count import pair_for_pid, player_count_tag
from scheduled.queue_silent_body import silent_section_lines

AGE_LEGEND = ("Age: 🆕<1h 🌱6h 🌿12h 🌳1d 🟢2d 🟩3d 🟡4d 🟨5d 🟠6d 🟧7d "
              "🔴8d 🟥9d 🟣10d 🟪11d 🔵12d 🟦13d 🟤14d 🟫15d ⚫16d ⬛17d "
              "💀21d ☠️25d")


def build_streak(state: dict, now) -> str:
    """Return the ' | ✅ N today | 🏆 N all-time' header suffix.

    Either half is omitted when its count is zero, so a fresh day shows no
    empty counters.
    """
    from commands.queue_stats import get_today_clears, get_alltime_clears
    cleared_today = get_today_clears(state, now)
    cleared_alltime = get_alltime_clears()
    streak = f" | ✅ {cleared_today} today" if cleared_today else ""
    streak += f" | 🏆 {cleared_alltime} all-time" if cleared_alltime else ""
    return streak


def queue_fingerprint(scanned: dict, silent: list | None = None,
                      pick: str | None = None) -> str:
    """One string per queue state. A different one means a new queue post.

    It changes when an entry comes or goes, when a campaign joins or leaves
    ``silent`` (``queue_silence.silent_ids``), or when ``pick`` moves
    (``queue_focus.focus_key``).

    ``pick`` was added on 2026-12-28. Queue #2610 pointed at C11, then C09,
    then C10 as Lewis posted in each. None had an unreplied post or was
    silent, so nothing here changed and one old message was edited each time.
    Lewis expected a new post, with the old one deleted.

    ⛔ Only identities belong here, never rendered text. Text carries ages,
    which tick, and that reposts the queue every hour.
    """
    parts = [f"{pid}:{entry['time']}"
             for pid in sorted(scanned.keys())
             for entry in scanned[pid]["entries"]]
    fingerprint = "|".join(parts) if parts else "empty"
    if silent:
        fingerprint += "|silent:" + "|".join(silent)
    if pick:
        fingerprint += f"|pick:{pick}"
    return fingerprint


def build_summary(scanned: dict, sorted_pids: list) -> str:
    """Return the per-campaign count line, e.g. 'C01:3 C07:9 C05:6'."""
    parts = []
    for pid in sorted_pids:
        d = scanned[pid]
        code = d.get("code", "")
        label = code if code else d["campaign"]
        parts.append(f"{label}:{len(d['entries'])}")
    return " ".join(parts)


def build_momentum_map(state: dict, config: dict) -> dict:
    """Return {campaign code or name: fastest-responder blurb}.

    ``player_momentum`` returns display strings; this splits them back into a
    lookup so the queue can append ⚡ markers per campaign section.
    """
    from commands.queue_analytics import player_momentum
    state.setdefault("_config_cache", config)
    momentum_map = {}
    for line in player_momentum(state, config):
        if ": " in line:
            key, value = line.split(": ", 1)
            momentum_map[key] = value
    return momentum_map


def build_header(queue_num: int, total: int, streak: str, summary: str) -> str:
    """Return the queue post's first block."""
    return (f"━━━━━━━━━━━━━━━━\n"
            f"📋 GM Queue #{queue_num} - Unreplied: {total}{streak}\n"
            f"{summary}\n{AGE_LEGEND}")


def chunk_messages(lines: list, message: str) -> list:
    """Split a rendered queue into Telegram-sized messages.

    Telegram caps a message at 4096 characters. Short queues stay a single
    message; longer ones are split on line boundaries at 3900 so a chunk never
    lands mid-line.
    """
    if len(message) <= 4000:
        return [message]
    msgs = []
    current = ""
    for line in lines:
        if len(current) + len(line) + 1 > 3900:
            msgs.append(current)
            current = ""
        current += line + "\n"
    if current.strip():
        msgs.append(current.rstrip())
    return msgs


def _gm_mentions(config: dict, state: dict, pid: str) -> str:
    gm_ids = helpers.gm_ids_for_campaign(config, pid)
    if not gm_ids:
        return "@PathWars"  # pragma: no cover
    names = []
    for uid in gm_ids:
        match = next((p for p in state.get("players", {}).values()
                       if p.get("user_id") == str(uid)), None)
        if match:
            u = match.get("username", "")  # pragma: no cover
            names.append(f"@{u}" if u else match.get("first_name", "@PathWars"))  # pragma: no cover
        else:
            names.append("@PathWars")
    return ", ".join(names)


def build_body_lines(config: dict, state: dict, scanned: dict,
                     sorted_pids: list, priority_pids: set,
                     momentum_map: dict, now, silent: dict | None = None) -> list:
    """One section per campaign in ``sorted_pids`` order.

    A pid found in ``silent`` (pid -> silent row) is a silent campaign and
    gets the short section from ``queue_silent_body``; every other pid is a
    campaign with unreplied entries. See ``queue_silent_body.queue_order``.

    Entry numbering runs across the whole body rather than restarting per
    campaign, because ``/markdone N`` takes that number.
    """
    silent = silent or {}
    lines = []
    entry_num = 1
    for pid in sorted_pids:
        if pid in silent:
            pin = "📌 " if pid in priority_pids else ""
            lines.extend(silent_section_lines(silent[pid], pin,
                                              _gm_mentions(config, state, pid)))
            continue
        data = scanned[pid]
        entries = data["entries"]
        name = data["campaign"]
        code = data.get("code", "")
        # Look up campaign emoji from config
        emoji = next((p.get("emoji", "") for p in config.get("topic_pairs", [])
                      if p.get("code") == code), "")
        label = f"{code}: {name}" if code else name
        gm = _gm_mentions(config, state, pid)
        scene = state.get("current_scenes", {}).get(pid, "")
        scene_str = f" 🎭 {scene}" if scene else ""
        pin = "📌 " if pid in priority_pids else ""
        fast_key = code if code else name
        fast = f" ⚡{momentum_map[fast_key]}" if fast_key in momentum_map else ""
        emoji_prefix = f"{emoji} " if emoji else ""
        players = player_count_tag(config, state, pair_for_pid(config, pid), now)
        lines.append(f"━━ {pin}{emoji_prefix}{label} ({len(entries)}){players}"
                     f"{scene_str} ━━ {gm}{fast}")
        for entry in entries:
            hours = 0
            try:
                posted = datetime.strptime(entry["time"], "%Y-%m-%d %H:%M:%S")
                posted = posted.replace(tzinfo=timezone.utc)
                hours = helpers.hours_since(now, posted)
            except (ValueError, KeyError):  # pragma: no cover
                pass  # pragma: no cover
            lines.append(format_queue_line(entry_num, entry, hours))
            entry_num += 1
    return lines
