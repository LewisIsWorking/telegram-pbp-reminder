"""Working out which unreplied posts a wider /markdone means.

Lewis, 2026-12-28, in the C01 chat, after replying to a finished fight's
banter one message at a time: *"I have a clear all command but I'd rather
not use it"* and *"I could probably build a clear all from user command"*.
``/markdone all`` takes the campaign's RP posts with it. These take less:

  /markdone combat          the COMBAT topic only
  /markdone here            the topic the command is typed in
  /markdone @Handle         one player, in this campaign
  /markdone from Name       the same, for a player with no @username
  /markdone here @Handle    one player, in one topic

A bare name needs ``from`` on purpose: without it, a mistyped "al" for
"all" would quietly clear everything Alastair said.

This module only picks entries. ``commands/markdone.py`` clears them.
"""

import re

_HANDLE_RE = re.compile(r"^(.*?)\s*\(@(\w+)\)$")


def parse(arg: str) -> tuple[str | None, str | None] | None:
    """Split the argument into ``(topic word, who)``.

    Either half may be None. Returns None when this is not one of the
    forms above, so the caller can go on to the usage message.
    """
    words = arg.lower().split()
    if len(words) > 1 and words[0] == "all":
        words = words[1:]
    where = words.pop(0) if words and words[0] in ("here", "combat") else None
    if not words:
        return (where, None) if where else None
    if words[0] == "from" and len(words) > 1:
        return where, " ".join(words[1:])
    if len(words) == 1 and len(words[0]) > 1 and words[0].startswith("@"):
        return where, words[0]
    return None


def split_author(author: str) -> tuple[str, str]:
    """``"Moss (@Mosss)"`` -> ``("Moss", "mosss")``; no handle gives ""."""
    m = _HANDLE_RE.match(author.strip())
    return (m.group(1), m.group(2).lower()) if m else (author.strip(), "")


def _topic_id(where: str, thread_id, config: dict,
              pid: str) -> tuple[str | None, str]:
    """Resolve the topic word to a thread id, or None and the reason."""
    pair = next((p for p in config.get("topic_pairs", [])
                 if str(p["pbp_topic_ids"][0]) == str(pid)), {})
    if where == "combat":
        combat = pair.get("combat_topic_id")
        return ((str(combat), "") if combat
                else (None, "This campaign has no COMBAT topic."))
    if str(thread_id) not in {str(t) for t in pair.get("pbp_topic_ids", [])}:
        return None, ("\"here\" only works in a campaign's RP or COMBAT "
                      "topic.")
    return str(thread_id), ""


def _by_player(entries: list[dict], who: str) -> tuple[list[dict], str]:
    """Entries by one player, or none of them and the reason.

    Transcripts write the same player with and without the handle, so a
    post with no handle belongs to the one handle using that name.
    """
    authors = [split_author(e.get("name", "?")) for e in entries]
    handles: dict[str, set[str]] = {}
    for name, handle in authors:
        if handle:
            handles.setdefault(name.lower(), set()).add(handle)

    def player(name: str, handle: str) -> str:
        known = handles.get(name.lower(), set())
        if not handle and len(known) == 1:
            handle = next(iter(known))
        return f"@{handle}" if handle else name.lower()

    players = [player(*a) for a in authors]
    if who.startswith("@"):
        wanted = {who}
    else:
        wanted = {p for p, (name, _) in zip(players, authors)
                  if f"{name.lower()} ".startswith(f"{who} ")}
    if len(wanted) > 1:
        return [], (f"\"{who}\" could be {', '.join(sorted(wanted))}. "
                    f"Nothing cleared: use the @username.")
    return [e for e, p in zip(entries, players) if p in wanted], ""


def tally(entries: list[dict]) -> str:
    """``"Anthony NegetZ 5, Moss 2"``, most posts first."""
    counts: dict[str, int] = {}
    for e in entries:
        name = split_author(e.get("name", "?"))[0]
        counts[name] = counts.get(name, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    return ", ".join(f"{name} {n}" for name, n in ranked)


def select(where: str | None, who: str | None, entries: list[dict],
           thread_id, config: dict, pid: str) -> tuple[list[dict], str]:
    """Return ``(entries to clear, "")`` or ``([], why nothing matched)``."""
    chosen = entries
    if where:
        topic, problem = _topic_id(where, thread_id, config, pid)
        if problem:
            return [], problem
        chosen = [e for e in chosen if str(e.get("thread_id", "")) == topic]
    if who:
        chosen, problem = _by_player(chosen, who)
        if problem:
            return [], problem
    if not chosen:
        return [], f"Nothing matched. Still waiting: {tally(entries)}."
    return chosen, ""
