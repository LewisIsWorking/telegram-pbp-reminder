"""Who the bot already knows when a session-poll vote comes in (2026-12-27).

A player outside ``poll_user_ids`` was reported as an "unknown voter" every
week, because only that list was checked and the captured uid is cleared after
each run. Theaitetos had been in the player registry since 2 October and still
got the alert on 27 December.
"""


def is_known_player(uid: str, state: dict) -> bool:
    """True when uid plays, or has ever played, in any campaign."""
    if any(str(p.get("user_id", "")) == uid
           for p in state.get("players", {}).values()):
        return True
    return any(uid in members
               for members in state.get("player_registry", {}).values())


def open_slots(pair: dict) -> list[str]:
    """@names of poll roster slots still holding a placeholder ID."""
    names = pair.get("poll_user_names") or {}
    return [f"@{names.get(str(u), str(u))}"
            for u in pair.get("poll_user_ids", [])
            if 9000000000 <= int(u) < 9200000000]
