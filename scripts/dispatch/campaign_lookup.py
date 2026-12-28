"""Turning a bot-topic command's argument into a campaign.

Extracted from dispatch/bot_topic.py 2026-09-02 when that file went
past the 200-line limit.

⛔ Until then this matched the WHOLE argument string and nothing else,
so any command carrying an argument after the campaign name failed to
resolve at all. ``/markdone Kibwe 3`` looked up a campaign called
"kibwe 3", found none, and answered *"Specify a campaign: /markdone
<name>"*, while markdone.py's own docstring says it works "in any PBP
topic or bot topic". ``handle_bot_topic_cmd`` already strips the
campaign words back out of ``args`` before dispatching, so the trailing
argument was always the intended shape. Only the lookup disagreed.

⚠️ It was also what made two regression tests hollow: they drove
``/markdone Kibwe 1`` at the bot topic to prove a crash was fixed, and
the command bounced off "Specify a campaign" without reaching a handler
at all. Both passed, and the mutation restoring the crash survived
them.

A campaign code ("C01") resolves too, since 2026-12-28, but only written
in full: a prefix match would let "c1" clear C10's queue. ``strip_campaign``
came from bot_topic.py the same day. It drops the campaign from the front
only, where the old search-and-replace also ate the same letters out of a
player's @username.
"""

import re

_CODE_RE = re.compile(r"^c\d+$")


def strip_campaign(args: str, campaign_name: str) -> str:
    """Drop the leading campaign name or code, keeping the rest."""
    known = set(campaign_name.lower().split())
    words = args.split()
    if words and _CODE_RE.match(words[0].lower()):
        return " ".join(words[1:])
    while words and words[0].lower() in known:
        words.pop(0)
    return " ".join(words)


def resolve_campaign(args: str, maps) -> tuple[str | None, str | None]:
    """Resolve a campaign name/keyword to (pid, campaign_name).

    Returns ``(None, None)`` when the argument names no campaign.
    Longest prefix first, so a multi-word campaign name ("The Junction")
    still beats its own first word.
    """
    key = args.strip().lower()
    if not key:
        return None, None
    words = key.split()
    for n in range(len(words), 0, -1):
        candidate = " ".join(words[:n])
        pid = maps.name_to_pid.get(candidate)
        if pid:
            return pid, maps.to_name[pid]
        for name, p in maps.name_to_pid.items():
            if name.startswith(candidate) and not _CODE_RE.match(name):
                return p, maps.to_name[p]
    return None, None
