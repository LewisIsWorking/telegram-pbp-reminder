"""What each of the last few queue checks found, for the website.

Lewis, 2027-01-02, about the countdown page: "next we could show the results
of the last few runs, like if the queue changed, show the GM queue". Telegram
only ever shows the newest queue, because each one replaces the last.

``logged_run`` wraps ``post_queue_reminder`` and compares the state from
before with the state after, so none of its four exits has to remember to log.
What changed is read from the two fingerprints (``queue_render``), the same
strings that decide whether a new queue is posted, so the page can never give
a different reason from the real one.

The website reads ``gm_queue_runs`` from ``data/state/live.json``, newest
last. Keep the field names.
"""

from collections import Counter
from datetime import datetime, timezone
from functools import wraps

from scheduled.queue_refresh import checked_line

# About four quiet hours. Every posted queue is kept whole, so this is also
# what stops live.json growing.
KEEP = 8


def _parse(fingerprint: str) -> tuple[Counter, set, str | None]:
    """(posts waiting, silent campaign ids, campaign to post in next)."""
    rest, _, pick = fingerprint.partition("|pick:")
    posts, _, silent = rest.partition("|silent:")
    waiting = Counter(p for p in posts.split("|") if ":" in p)
    return waiting, set(filter(None, silent.split("|"))), _pick_pid(pick)


def _pick_pid(pick: str) -> str | None:
    """The campaign in a ``queue_focus.focus_key``, in any of its shapes."""
    if pick.startswith("idle:"):
        return pick[len("idle:"):]
    if pick.startswith("https://"):
        return pick.rsplit("/", 2)[-2]
    return pick.partition("@")[0] or None


def _names(config: dict) -> dict:
    return {str(pair["pbp_topic_ids"][0]):
            f"{pair.get('code', '')} {pair['name']}".strip()
            for pair in config.get("topic_pairs", [])
            if pair.get("pbp_topic_ids")}


def _per_campaign(entries: Counter) -> Counter:
    counts: Counter = Counter()
    for entry, number in entries.items():
        counts[entry.partition(":")[0]] += number
    return counts


def changes(before: str, after: str, config: dict) -> list[str]:
    """What is different, one line each, in the words the website shows."""
    names = _names(config)
    old, old_silent, old_pick = _parse(before)
    new, new_silent, new_pick = _parse(after)
    lines = []
    for pid, n in sorted(_per_campaign(new - old).items()):
        lines.append(f"{names.get(pid, pid)}: {n} new post{'s' if n > 1 else ''} waiting")
    for pid, n in sorted(_per_campaign(old - new).items()):
        lines.append(f"{names.get(pid, pid)}: {n} post{'s' if n > 1 else ''} cleared")
    lines += [f"{names.get(pid, pid)}: gone quiet" for pid in sorted(new_silent - old_silent)]
    lines += [f"{names.get(pid, pid)}: no longer quiet" for pid in sorted(old_silent - new_silent)]
    if new_pick in names and new_pick != old_pick:
        lines.append(f"Post here next: {names[new_pick]}")
    return lines


def _result(state: dict, now: datetime, before: str, after: str, posted: bool) -> str:
    if before != after:
        return "changed"
    if posted:
        return "reposted"
    texts = state.get("gm_queue_texts") or [""]
    # An empty queue has nothing to edit, so silence there is not a failure.
    if after.startswith("empty") or checked_line(now) in texts[0]:
        return "unchanged"
    return "failed"


def logged_run(post):
    """Log what a run of ``post`` (post_queue_reminder) found."""
    @wraps(post)
    def run(config: dict, state: dict, *, now: datetime | None = None, **kw):
        now = now or datetime.now(timezone.utc)
        before = state.get("last_queue_fingerprint") or "empty"
        texts_before = state.get("gm_queue_texts")
        count_before = state.get("queue_post_count", 0)
        post(config, state, now=now, **kw)
        at = now.isoformat(timespec="seconds")
        if (state.get("gm_queue_clock") or {}).get("checked_at") != at:
            return  # no queue topic, so nothing was checked
        after = state.get("last_queue_fingerprint") or "empty"
        number = state.get("queue_post_count", 0)
        texts = state.get("gm_queue_texts") or []
        result = _result(state, now, before, after, number != count_before)
        shown = result in ("changed", "reposted") and texts != texts_before
        state["gm_queue_runs"] = [*(state.get("gm_queue_runs") or []), {
            "at": at,
            "result": result,
            "waiting": sum(_parse(after)[0].values()),
            "number": number if number != count_before else None,
            "changes": changes(before, after, config) if result == "changed" else [],
            "texts": list(texts) if shown else [],
        }][-KEEP:]
    return run
