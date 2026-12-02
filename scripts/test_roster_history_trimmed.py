"""The /roster History keeps each person's first join and latest leave only."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from commands.roster import build_roster_campaign  # noqa: E402


def _ev(event, uid, name, at, username=""):
    return {"event": event, "pid": "100", "user_id": uid, "name": name,
            "username": username, "at": f"{at}T10:00:00+00:00"}


def _render(history):
    config = {"group_id": -1, "topic_pairs": [
        {"code": "C01", "name": "Test", "pbp_topic_ids": [100]}]}
    state = {"players": {}, "player_history": history}
    out = build_roster_campaign(config["topic_pairs"][0], config, state)
    return out.split("History:\n", 1)[1].splitlines()


def test_churn_collapses_to_first_join_and_last_leave():
    lines = _render([
        _ev("join", "F", "Fuzzy", "2026-08-01", "fuzzy"),
        _ev("leave", "F", "Fuzzy", "2026-09-01", "fuzzy"),
        _ev("join", "F", "Fuzzy", "2026-09-05", "fuzzy"),
        _ev("leave", "F", "Fuzzy", "2026-10-03", "fuzzy"),
    ])
    assert lines == ["  2026-08-01 ➕ joined Fuzzy (@fuzzy)",
                     "  2026-10-03 ➖ left Fuzzy (@fuzzy)"]


def test_rejoined_player_shows_last_leave_before_first_join():
    lines = _render([
        _ev("leave", "M", "Moss", "2026-08-25"),
        _ev("join", "M", "Moss", "2026-10-04"),
    ])
    assert lines == ["  2026-08-25 ➖ left Moss",
                     "  2026-10-04 ➕ joined Moss"]


def test_people_without_user_id_are_keyed_by_name():
    lines = _render([
        _ev("leave", "", "Jay", "2026-08-04"),
        _ev("leave", "", "Jay", "2026-09-04"),
        _ev("leave", "", "Kim", "2026-08-10"),
    ])
    assert lines == ["  2026-08-10 ➖ left Kim",
                     "  2026-09-04 ➖ left Jay"]


def test_lines_stay_in_date_order_across_people():
    lines = _render([
        _ev("join", "A", "Ann", "2026-01-01"),
        _ev("join", "B", "Bob", "2026-02-01"),
        _ev("leave", "A", "Ann", "2026-03-01"),
        _ev("leave", "A", "Ann", "2026-04-01"),
    ])
    assert [l.split()[0] for l in lines] == ["2026-01-01", "2026-02-01",
                                            "2026-04-01"]


def test_old_entry_without_user_id_joins_the_same_person():
    lines = _render([
        _ev("leave", "", "Dal", "2026-08-31"),
        _ev("join", "D", "Dal", "2026-09-05"),
        _ev("leave", "D", "Dal", "2026-10-03"),
    ])
    assert lines == ["  2026-09-05 ➕ joined Dal",
                     "  2026-10-03 ➖ left Dal"]
