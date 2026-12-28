"""The week shown on polls, across a 53-week year and into the next one."""
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from dispatch import gm_poll_cmds
from scheduled import poll_result, session_poll, week_welcome
from scheduled.session_poll_build import poll_week_label

_CONFIG = {
    "group_id": -100, "bot_topic_id": 9, "poll_post_hour": 0,
    "topic_pairs": [{"name": "Doomsday Funtime", "code": "C01",
                     "hybrid_live": True, "chat_topic_id": 5,
                     "pbp_topic_ids": [6]}],
}


def _at(year, month, day, hour=16):
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


@pytest.mark.parametrize("now, label", [
    (_at(2026, 12, 26), "52/53"),
    (_at(2026, 12, 27), "53/53"),  # Sunday: the poll for the coming week
    (_at(2026, 12, 28), "53/53"),
    (_at(2027, 1, 2), "53/53"),    # still 2026's last week
    (_at(2027, 1, 3), "1/52"),
    (_at(2027, 1, 4), "1/52"),
    (_at(2024, 12, 30), "1/52"),   # week 1 can start in December
])
def test_label(now, label):
    assert poll_week_label(now) == label


@pytest.mark.parametrize("now, label", [
    (_at(2026, 12, 27), "Week 53/53 "), (_at(2027, 1, 3), "Week 1/52 ")])
def test_session_poll_question(now, label):
    with patch.object(session_poll, "tg") as tg:
        tg.send_poll.return_value = (1, "p")
        session_poll.post_session_poll(_CONFIG, {}, now=now)
    assert label in tg.send_poll.call_args[0][2]


def test_result_on_new_years_day_belongs_to_the_old_year():
    state = {"session_poll": {"C01": {"votes": {"0": ["1"]}}}}
    with patch.object(poll_result, "tg") as tg:
        poll_result.announce_poll_result(_CONFIG, state, now=_at(2027, 1, 1))
    assert "Week 53/53 " in tg.send_message.call_args[0][2]
    assert state["poll_results"][0]["week"] == "2026-W53"


def test_welcome_names_the_week_that_is_starting():
    with patch.object(week_welcome, "tg") as tg:
        week_welcome.post_week_welcome(_CONFIG, {}, now=_at(2027, 1, 3))
    assert "Welcome to Week 1/2027!" in tg.send_message.call_args[0][2]


@pytest.mark.parametrize("posted, week", [
    ("sun2026-12-27", 53), ("sun2027-01-03", 1)])
def test_sessionplayed_takes_the_number_the_poll_shows(posted, week):
    """Lewis, 2026-12-28: the "Week 53" poll only accepted 52."""
    state = {"session_poll": {"C01": {"week_iso": posted}}}
    with patch.object(gm_poll_cmds, "tg"):
        gm_poll_cmds.handle_sessionplayed(
            f"C01 {week}", "1", "Lewis", {"gm_user_ids": [1]}, state, -100, 9)
    assert state["session_poll"]["C01"]["session_happened"] is True
