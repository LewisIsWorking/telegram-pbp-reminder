"""Every 🎯 pick names the rule that chose it (Lewis, 2026-12-01)."""

from scheduled.queue_pick_reason import (always_first_reason, oldest_reply_reason,
                                         priority_position, priority_reply_reason,
                                         priority_silent_reason, silent_reason)

RANKS = {"kibwe": 0, "dooms": 1, "junction": 2, "pockets": 3, "metal": 4}


def test_position_counts_from_one_in_rank_order():
    assert priority_position("kibwe", RANKS) == "1 of 5"
    assert priority_position("metal", RANKS) == "5 of 5"
    assert priority_position("c05", RANKS) == ""


def test_silent_rule_explains_the_comparison():
    line = silent_reason()
    assert line.startswith("💡 Why: silent-campaign rule.")
    assert "longer than the oldest reply owed" in line


def test_each_rule_has_its_own_name():
    lines = [always_first_reason("2d"), priority_reply_reason("dooms", RANKS),
             priority_silent_reason("metal", RANKS), silent_reason(),
             oldest_reply_reason()]
    assert all(l.startswith("💡 Why: ") for l in lines)
    assert "always-first rule" in lines[0]
    assert "priority campaign 2 of 5" in lines[1]
    assert "priority campaign 5 of 5" in lines[2]
    assert "oldest-reply rule" in lines[4]
