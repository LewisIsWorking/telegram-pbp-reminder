"""/roster - campaign player overview and per-campaign history.

/roster          - all campaigns ordered fewest to most active players
/roster C04      - drill-down: current players + join/leave history for C04
/roster 04       - same, with or without the C prefix
"""

from datetime import datetime, timezone, timedelta
from players.permanence import is_permanent
from players.proxy import proxy_note
from helpers_pkg.listing import listed_pairs

from commands.roster_members import (  # noqa: F401
    _TARGET, _ACTIVE_DAYS, _active_players, active_poll_uids,
    effective_target,
    _split_active)


def _find_pair(arg: str, config: dict) -> dict | None:
    """Find campaign pair by code (e.g. 'C04', '04', '4')."""
    norm = arg.upper().lstrip("C").lstrip("0") or "0"
    for pair in config.get("topic_pairs", []):
        code = pair.get("code", "").upper().lstrip("C").lstrip("0") or "0"
        if code == norm:
            return pair
    return None


def build_roster_overview(config: dict, state: dict, now: datetime | None = None) -> str:
    rows = []
    for pair in listed_pairs(config):
        code = pair.get("code", "")
        name = pair.get("name", "")
        pid = str(pair["pbp_topic_ids"][0])
        non_perm, perm = _split_active(_active_players(pid, state, config, now=now), config)
        target = pair.get("roster_target") or effective_target(config, state)
        rows.append((len(non_perm), len(perm), code, name, target))
    # Warnings first (non-perm vs target - perm players don't count
    # toward the target per Lewis's 2026-05-12 clarification), then by
    # non-perm count ascending so the most under-staffed campaigns
    # appear first within the warning group.
    rows.sort(key=lambda r: (r[4] <= r[0], r[0]))
    # Must show the SAME target the rows are measured against, or
    # /roster says 6 while the recruit advert says 8.
    lines = [f"📋 Campaign Roster (target: {effective_target(config, state)}, "
             f"active last {_ACTIVE_DAYS}d)\n"]
    for non_perm_n, perm_n, code, name, target in rows:
        # Icon gates on NON-PERM count only. Permanent players are full
        # members (counted in the roster, never auto-kicked, shown with
        # [perm] tags) but they don't fill "out of 6" slots - the X/Y
        # target measures non-perm activity. A campaign at "4/6 +2 perm"
        # is still under-staffed: it needs 6 non-perm active players,
        # not 6 total. See L20 + L23 in REFACTOR_PROGRESS.md.
        icon = "✅" if non_perm_n >= target else "⚠️"
        label = f"{code}: {name}" if code else name
        # Format: "4/6 +2 perm" - X non-perm, Y target, Z perm padding.
        # The "+Z perm" suffix is omitted when there are no perm players
        # so campaigns without a perm slot read cleanly as "X/Y".
        perm_suffix = f" +{perm_n} perm" if perm_n else ""
        lines.append(f"{icon} {label} - {non_perm_n}/{target}{perm_suffix}")
    return "\n".join(lines)


def _first_join_last_leave(events: list[dict]) -> list[dict]:
    """Keep each person's FIRST join and MOST RECENT leave, nothing else.

    Lewis asked for this on 2026-12-02: the C01 history had grown to 17
    lines of leave/rejoin churn, and the in-between events tell the GM
    nothing. A person is keyed by user_id, falling back to name for old
    entries that have none.
    """
    # An old entry with no user_id still belongs to the same person as a
    # later entry under the same name that has one.
    uid_by_name = {e.get("name"): str(e["user_id"])
                   for e in events if e.get("user_id")}
    first_join: dict[str, dict] = {}
    last_leave: dict[str, dict] = {}
    for e in events:
        name = e.get("name")
        key = str(e.get("user_id") or uid_by_name.get(name) or name or "?")
        at = e.get("at", "")
        if e.get("event") == "join":
            if key not in first_join or at < first_join[key].get("at", ""):
                first_join[key] = e
        elif key not in last_leave or at >= last_leave[key].get("at", ""):
            last_leave[key] = e
    return [*first_join.values(), *last_leave.values()]


def build_roster_campaign(pair: dict, config: dict, state: dict,
                          now: datetime | None = None) -> str:
    code = pair.get("code", "")
    name = pair.get("name", "")
    pid = str(pair["pbp_topic_ids"][0])
    label = f"{code}: {name}" if code else name

    players = _active_players(pid, state, config, now=now)  # now=None: the real clock
    non_perm, perm = _split_active(players, config)
    target = pair.get("roster_target") or effective_target(config, state)
    combined = len(non_perm) + len(perm)
    # Icon gates on NON-PERM count only (perm players don't count toward
    # the target). Same rationale as build_roster_overview - see comment
    # there and L23 in REFACTOR_PROGRESS.md.
    icon = "✅" if len(non_perm) >= target else "⚠️"
    perm_suffix = f" +{len(perm)} perm" if perm else ""
    # Split the names list into Current (non-perm) and Perm sections.
    # Lewis requested this on 2026-05-17 after spotting the C00 drill-
    # down listing 4 players as "Current:" when 3 were perm - the [perm]
    # inline tag was easy to miss when scanning. Two sections (omitted
    # when empty) make the split visually unambiguous. See L26.
    def _name_line(p: dict) -> str:
        # ⭐ The proxy note is not decoration. This seat may be counted on
        # somebody else's posting, and a roster that counts a name for a
        # reason the reader cannot see is exactly the disagreement this
        # feature exists to end. See players/proxy.py.
        return (f"  • {p.get('first_name', '?')}"
                + (f" (@{p['username']})" if p.get("username") else "")
                + proxy_note(p, pid, state))

    def _section(label: str, group: list[dict]) -> str:
        if not group:
            return ""
        body = "\n".join(_name_line(p) for p in
                         sorted(group, key=lambda p: p.get("first_name", "")))
        return f"{label}:\n{body}"

    roster_blocks = [s for s in (_section("Current", non_perm),
                                 _section("Perm", perm)) if s]
    roster_text = "\n".join(roster_blocks) or "Current:\n  (none)"

    history = _first_join_last_leave(
        [e for e in state.get("player_history", []) if e.get("pid") == pid])
    if history:
        hist_lines = []
        for e in sorted(history, key=lambda e: e.get("at", "")):
            ev = "➕ joined" if e["event"] == "join" else "➖ left"
            date = e.get("at", "")[:10]
            uname = f" (@{e['username']})" if e.get("username") else ""
            hist_lines.append(f"  {date} {ev} {e.get('name', '?')}{uname}")
        hist_text = "\n".join(hist_lines)
    else:
        hist_text = "  (no history recorded yet)"

    return (
        f"📋 {label}\n"
        f"{icon} {len(non_perm)}/{target}{perm_suffix} active player"
        f"{'s' if combined != 1 else ''} (last {_ACTIVE_DAYS}d)\n\n"
        f"{roster_text}\n\n"
        f"History:\n{hist_text}"
    )


def build_roster(arg: str, config: dict, state: dict) -> str:
    if not arg:
        return build_roster_overview(config, state)
    pair = _find_pair(arg, config)
    if not pair:
        return f"Campaign '{arg}' not found. Try /roster C04 or just /roster."
    return build_roster_campaign(pair, config, state)
