"""
/markdone - GM command to manually mark queue entries as replied.

Usage (in any PBP topic or bot topic):
  /markdone                 - show usage (a message number or ID is required)
  /markdone 3               - clear entry #3 from the queue list
  /markdone 2 3 5           - clear multiple entries atomically (use this!
                              sequential single commands will renumber)
  /markdone 140368          - clear by Telegram message ID
  /markdone all             - clear ALL entries for this campaign
  /markdone combat          - clear one topic or one player (also: here,
  /markdone @Handle           from Name); see commands/markdone_select.py

Each cleared entry is written to gm_reply_log for audit purposes.
"""

from datetime import datetime, timezone
from commands import markdone_select
from commands.markdone_clear import _clear_by_msg_id, _clear_entries

import telegram as tg
from commands.queue_format import author_name, without_pings
from commands.queue_scan import scan_transcripts

_USAGE = (
    "Usage: /markdone 3  /markdone 2 3 5  /markdone <msg_id>\n"
    "One topic: /markdone combat  /markdone here\n"
    "One player: /markdone @username  /markdone from Name\n"
    "Everything in this campaign: /markdone all\n"
    "Tip: use /markdone 2 3 to clear multiple at once - "
    "sequential commands renumber the queue."
)


def handle_markdone(ctx: dict) -> bool:
    """Handle /markdone [N|message_id|all] command."""
    cmd = ctx["cmd_word"]
    if cmd != "/markdone":
        return False

    text  = ctx["text"]
    uid   = ctx["user_id"]
    gm_ids = ctx["gm_ids"]
    if uid not in gm_ids:
        return False

    pid    = ctx["pid"]
    gid    = ctx["group_id"]
    tid    = ctx["thread_id"]
    state  = ctx["state"]
    config = ctx["config"]
    name   = ctx["campaign_name"]
    now    = datetime.now(timezone.utc)

    arg = text[len("/markdone"):].strip()

    # Accept full t.me links - extract the trailing message ID
    # e.g. https://t.me/Path_Wars/40585/139231 → "139231"
    if arg.startswith("http") and "/" in arg:
        arg = arg.rstrip("/").rsplit("/", 1)[-1]

    # Build current queue entries for this campaign
    scanned = scan_transcripts(config, state)
    entries = scanned.get(pid, {}).get("entries", []) if scanned else []

    if not entries:
        tg.send_message(gid, tid, f"✅ No unreplied entries in {name}.")
        return True

    if arg.lower() == "all":
        cleared = _clear_entries(entries, pid, state, now)
        tg.send_message(gid, tid,
                        f"✅ Cleared {cleared} entries from {name} queue.")
        return True

    # Try numeric index (1-based from queue display)
    # Supports single: /markdone 3  or multiple: /markdone 1 2 5
    nums = arg.split()
    if nums and all(n.isdigit() and len(n) <= 4 for n in nums):
        to_clear = []
        bad = []
        for n in nums:
            idx = int(n) - 1
            if 0 <= idx < len(entries):
                to_clear.append(entries[idx])
            else:
                bad.append(n)
        if bad:
            tg.send_message(gid, tid, f"No entr{'ies' if len(bad)>1 else 'y'} "
                                      f"{', '.join('#'+b for b in bad)} in {name} queue "
                                      f"({len(entries)} entries).")
        if to_clear:
            _clear_entries(to_clear, pid, state, now)
            if len(to_clear) == 1:
                tg.send_message(gid, tid,
                                f"✅ Marked done: {author_name(to_clear[0])} - "
                                f"{without_pings(to_clear[0].get('preview',''))[:60]}")
            else:
                names = ", ".join(author_name(e) for e in to_clear)  # pragma: no cover
                tg.send_message(gid, tid,  # pragma: no cover
                                f"✅ Marked {len(to_clear)} entries done: {names}")
        return True

    # Try message ID (longer number)
    if arg.isdigit():
        match = [e for e in entries if str(e.get("message_id", "")) == arg]
        if match:
            _clear_entries(match, pid, state, now)
            tg.send_message(gid, tid,
                            f"✅ Cleared message {arg} from {name} queue.")
        elif _clear_by_msg_id(arg, pid, state, now):
            tg.send_message(gid, tid,
                            f"✅ Cleared message {arg} from {name} queue.")
        else:
            tg.send_message(gid, tid, f"Message ID {arg} not found in {name} queue.")
        return True

    # One topic, one player, or both
    wider = markdone_select.parse(arg)
    if wider:
        chosen, problem = markdone_select.select(
            *wider, entries, tid, config, pid)
        if chosen:
            _clear_entries(chosen, pid, state, now)
            problem = (f"✅ Cleared {len(chosen)} from {name} queue: "
                       f"{markdone_select.tally(chosen)}. "
                       f"Still waiting: {len(entries) - len(chosen)}.")
        tg.send_message(gid, tid, problem)
        return True

    # No arg, or not understood - never clear on a guess
    tg.send_message(gid, tid, _USAGE)
    return True
