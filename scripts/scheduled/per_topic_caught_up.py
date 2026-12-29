"""Per-topic "All caught up!" message builder.

The per-topic pinned queue lifecycle (managed by
``scheduled/topic_queue_poster.py``) emits a caught-up message when
the thread transitions from "unreplied" to "everyone replied."

Format (Lewis 2026-05-19, Option A - full pings; numbered 2026-10-12):
    📋 All caught up. Time for players to post!
    1. Alice (@alice)
    2. Bob (@bob)

Numbered, one per line, because Lewis asked (2026-10-12): the old
space-joined line ran four names together and was hard to scan.

Active roster = ``commands.roster._active_players(pid, state, config)``
which returns non-perm-recent + perm players (everyone counted on
the campaign's roster). They are @-mentioned at most once a day per
campaign (Lewis, 2026-12-29, after Horia called it ping spam: a busy
evening clears the same queue several times). The first notice of the
UK day pings, later ones list the same names without the @. Until then
every notice pinged, by design since 2026-05-19.

Edge cases:
  * No active roster (state=None or 0 active) → returns
    ``📋 All caught up here.`` (drop tag line and nudge text).
  * Player without ``username`` → ``helpers.player_mention`` returns a
    first-name fallback; that won't ping but still appears in the
    line so the GM can see who'd been intended.

Why this lives in its own file: ``topic_queue_poster.py`` sits at
or near the 200-line cap. Keeping the caught-up builder separate
preserves room there and follows L25/L26's pattern of extracting
single-purpose helpers into sibling modules.

See L27 in ``docs/dev/REFACTOR_PROGRESS.md`` for the broader
feedback-driven UX-trim rationale.
"""

from datetime import datetime

import helpers
from scheduled.local_time import to_local

_PINGS_KEY = "caught_up_pings"  # {pid: UK date of the last notice that pinged}

_BARE_CAUGHT_UP = "📋 All caught up here."
_NUDGE_HEADER = "📋 All caught up. Time for players to post!"


def may_ping_today(pid: str, state: dict | None, now: datetime) -> bool:
    """True until this campaign's players have been pinged this UK day."""
    pinged = (state or {}).get(_PINGS_KEY, {})
    return pinged.get(str(pid)) != to_local(now).date().isoformat()


def record_ping(pid: str, state: dict | None, now: datetime) -> None:
    """Remember that a notice went out today with its @s."""
    if state is not None:
        day = to_local(now).date().isoformat()
        state.setdefault(_PINGS_KEY, {})[str(pid)] = day


def build_caught_up_text(pid: str, state: dict | None,
                         config: dict, *, ping: bool = True) -> str:
    """Return the per-topic caught-up message text.

    When ``state`` is None or the campaign has no active players,
    falls back to the bare "📋 All caught up here." form
    (no tag line, no nudge - nobody to nudge). When the active
    roster is non-empty, every player is listed: @-mentioned when
    ``ping`` is true, by name only when it is not.

    The active roster is computed via the same helper that builds
    ``/roster``: ``commands.roster._active_players``, which folds in
    non-perm-recent posters AND every permanent player (per-record
    or config-listed). One source of truth.
    """
    if state is None:
        return _BARE_CAUGHT_UP
    # Lazy import to avoid commands/roster pulling in this module's
    # parent package at import time (the modules don't depend on each
    # other functionally, only at call time).
    from commands.roster import _active_players

    active = _active_players(pid, state, config)
    if not active:
        return _BARE_CAUGHT_UP
    show = helpers.player_mention if ping else helpers.player_full_name
    lines = [f"{i}. {show(p)}"
             for i, p in enumerate(active, start=1)]
    return "\n".join([_NUDGE_HEADER, *lines])