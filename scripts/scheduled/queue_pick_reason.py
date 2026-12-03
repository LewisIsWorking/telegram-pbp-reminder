"""The "💡 Why" line under the GM queue's 🎯 pick.

Lewis, 2026-12-01: "I just want the queue's reason and explanation more
obvious." The pick can come from four different rules, and the old lines
only hinted at which one fired (a C05 pick read like a priority pick when it
came from the quiet-campaign rule). So every pick now names its rule in
plain words, straight under the 🎯 line:

  * always-first  - ``scheduled/queue_always_first.py``
  * priority      - a ``queue_priority`` campaign, owed a reply or gone silent
  * quiet         - nobody is owed a reply there, but it has been quiet longer
                    than the oldest reply owed anywhere has waited
  * oldest reply  - the plain age queue
"""

WHY = "💡 Why:"


def priority_position(pid: str, priority_map: dict) -> str:
    """'1 of 5' style position of ``pid`` in the priority order, or ''."""
    if pid not in priority_map:
        return ""
    order = sorted(priority_map.values())
    return f"{order.index(priority_map[pid]) + 1} of {len(order)}"


def always_first_reason(age: str) -> str:
    return (f"{WHY} always-first rule. This campaign is set to go first "
            f"whenever it goes quiet, and it has been quiet for {age}.")


def priority_reply_reason(pid: str, priority_map: dict) -> str:
    return (f"{WHY} priority rule. This is priority campaign "
            f"{priority_position(pid, priority_map)}, so its replies go "
            f"before older ones in other campaigns.")


def priority_silent_reason(pid: str, priority_map: dict) -> str:
    return (f"{WHY} priority rule. This is priority campaign "
            f"{priority_position(pid, priority_map)} and it has gone silent, "
            f"so it goes before replies owed in lower campaigns.")


def quiet_reason() -> str:
    return (f"{WHY} quiet-campaign rule. Nobody is waiting on a reply there, "
            f"but it has gone quiet for longer than the oldest reply owed "
            f"anywhere has waited, so it goes first.")


def oldest_reply_reason() -> str:
    return (f"{WHY} oldest-reply rule. No priority campaign is owed a reply "
            f"and no campaign has been quiet longer, so the oldest reply "
            f"owed goes first.")
