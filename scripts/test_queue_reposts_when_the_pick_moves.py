"""A new "Post here next" pick is a new queue post, not an edit.

Lewis, 2026-12-28: "Is the bot not meant to send the GM queue as opposed to
update it? Deleting the old one?" Queue #2610 had pointed at C11, C09 and C10
in turn, edited in place each time, because the pick was not part of the
queue's change fingerprint.

These drive the real post_queue_reminder with real picks from real state.
Only Telegram and the transcript scan are faked.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from _test_queue_post_fakes import edit_ok, faithful_post_and_persist

T0 = datetime(2026, 12, 27, 23, 11, tzinfo=timezone.utc)

# No queue_daily_hours, so every post has to be earned by a change.
# C09 and C10 are always-first (picked after 48h of quiet) and stay under the
# 5-day silent mark, so posting in one moves the pick and nothing else.
CONFIG = {"group_id": -1001, "bot_topic_id": 999,
          "topic_pairs": [
              {"pbp_topic_ids": [66154], "code": "C00", "name": "Riddleport"},
              {"pbp_topic_ids": [107171], "code": "C09", "name": "Metal City",
               "queue_always_first": True},
              {"pbp_topic_ids": [146645], "code": "C10", "name": "The Junction",
               "queue_always_first": True},
          ]}
OWED = {"66154": {"campaign": "Riddleport", "code": "C00", "entries": [
    {"name": "Ryo", "time": "2026-12-27 10:18:48", "preview": "x",
     "link": "https://t.me/Path_Wars/66154/198071"}]}}


def _state():
    """C09 quiet for 60h and C10 for 50h, both past the always-first wait."""
    return {"queue_post_count": 0, "last_queue_daily_slots": [],
            "topics": {
                "107171": {"last_message_time": (T0 - timedelta(hours=60)).isoformat()},
                "146645": {"last_message_time": (T0 - timedelta(hours=50)).isoformat()}}}


def _run(state, now):
    """One queue pass. Returns the batch it posted, or None if it edited."""
    with patch("scheduled.queue_reminder.scan_transcripts", return_value=OWED), \
         patch("scheduled.queue_reminder.post_topic_queues"), \
         patch("scheduled.queue_reminder.send_focus_dm", return_value=False), \
         patch("scheduled.queue_reminder.post_and_persist",
               side_effect=faithful_post_and_persist) as posted, \
         patch("scheduled.queue_reminder.tg.edit_message", side_effect=edit_ok):
        from scheduled.queue_reminder import post_queue_reminder
        post_queue_reminder(CONFIG, state, now=now)
    return posted.call_args.args[3] if posted.called else None


def _pick(msgs):
    return next(line for m in msgs for line in m.split("\n") if "🎯" in line)


def test_posting_in_the_picked_campaign_sends_a_new_queue():
    """The reported case: only the pick moves, from C09 to C10."""
    state = _state()
    assert "C09" in _pick(_run(state, T0))

    later = T0 + timedelta(minutes=30)
    state["topics"]["107171"]["last_message_time"] = later.isoformat()
    msgs = _run(state, later)
    assert msgs is not None, "the pick moved but the old post was edited"
    assert "C10" in _pick(msgs)
    assert state["queue_post_count"] == 2


def test_the_same_pick_getting_older_is_still_edited_in_place():
    """⛔ Ages tick every hour. Keying on them reposted the queue hourly."""
    state = _state()
    assert _run(state, T0) is not None
    assert [h for h in range(1, 24) if _run(state, T0 + timedelta(hours=h))] == []
    assert state["queue_post_count"] == 1
