"""The GM queue says when it will next be checked.

Lewis, 2026-09-15: "It would be great to see a live countdown clock until the
next queue check." A Telegram message cannot tick, so the queue shows the
time of the next scheduled check under "Checked", and the in-place refresh
keeps it current on every run.

⛔ 2026-12-26: it used to name the next :13 or :43 cron. The queue said
"~20:43", nothing ran then, and Lewis asked what was wrong with the bot. The
time is now counted from the run itself, and only as right as ``MAX_GAP`` is,
so the last test checks that against the heartbeat that starts the runs.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

from scheduled.queue_refresh import MAX_GAP, next_check, next_check_line
# ⚠️ The module, not the class: a Test class imported by name is collected
# again here, and every one of its tests would run twice.
import test_queue_refreshes_in_place as refresh_tests
from telegram_utils import COUNTDOWN_URL, without_site_card

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "tools"))

from external_heartbeat import CHECK_EVERY, DISPATCH_COOLDOWN  # noqa: E402


def _utc(hour, minute, second=0, day=15):
    return datetime(2026, 9, day, hour, minute, second, tzinfo=timezone.utc)


def test_the_next_check_is_counted_from_this_run():
    """The 26 December case: a late run at 20:24 must not promise 20:43."""
    assert next_check(_utc(20, 24)) == _utc(20, 56)


def test_the_next_check_crosses_midnight():
    assert next_check(_utc(23, 50)) == _utc(0, 22, day=16)


def test_the_line_reads_in_local_time():
    assert next_check_line(_utc(17, 15)) == "⏭ Next check by 18:47 BST"


def test_the_promise_covers_the_heartbeat():
    """⛔ Slowing the heartbeat without moving MAX_GAP shows a wrong time."""
    start_up = timedelta(minutes=2)
    assert DISPATCH_COOLDOWN + CHECK_EVERY + start_up <= MAX_GAP


def test_posted_and_refreshed_heads_carry_the_next_check():
    """Through post_queue_reminder, on both the repost and the refresh."""
    real = refresh_tests.TestThroughTheRealQueuePost()
    state = real._fresh()
    t1 = datetime(2026, 4, 3, 10, 0, tzinfo=timezone.utc)
    posted, _edits = real._run(state, t1)
    head = posted.call_args.args[3][0]
    assert ("🕒 Checked 11:00 BST\n⏭ Next check by 11:32 BST\n"
            f"⏳ Live countdown: {COUNTDOWN_URL}\n") in head, head
    _posted, edits = real._run(state, t1.replace(minute=20))
    heads = [c.args[2] for c in edits.call_args_list if "GM Queue" in c.args[2]]
    assert heads and "⏭ Next check by 11:52 BST" in heads[0], heads
    assert COUNTDOWN_URL in heads[0], heads


def test_every_check_saves_the_times_the_website_counts_to():
    """Posted or only refreshed: the page shows what the queue shows."""
    real = refresh_tests.TestThroughTheRealQueuePost()
    state = real._fresh()
    t1 = datetime(2026, 4, 3, 10, 0, tzinfo=timezone.utc)
    real._run(state, t1)
    assert state["gm_queue_clock"] == {
        "checked_at": "2026-04-03T10:00:00+00:00",
        "next_check_by": "2026-04-03T10:32:00+00:00"}
    real._run(state, t1.replace(minute=20))
    assert state["gm_queue_clock"]["next_check_by"] == "2026-04-03T10:52:00+00:00"


def test_an_empty_queue_still_counts_as_checked():
    from unittest.mock import patch
    from scheduled.queue_reminder import post_queue_reminder
    state = {"last_queue_fingerprint": "empty"}
    with patch("scheduled.queue_reminder.scan_transcripts", return_value={}), \
         patch("scheduled.queue_reminder.post_topic_queues"), \
         patch("scheduled.queue_reminder.silent_rows", return_value=[]):
        post_queue_reminder(refresh_tests._qr_config(), state, now=_utc(20, 24))
    assert state["gm_queue_clock"]["next_check_by"] == "2026-09-15T20:56:00+00:00"


def test_the_countdown_link_brings_no_website_card():
    """Posting and editing alike; any other message keeps its preview."""
    linked = {"chat_id": 1, "text": f"queue\n{COUNTDOWN_URL}\nmore"}
    assert without_site_card(linked) == {
        **linked, "link_preview_options": {"is_disabled": True}}
    for other in ({"text": "https://t.me/Path_Wars/1"}, {"message_id": 5}):
        assert without_site_card(other) is other


def test_an_empty_queue_links_the_countdown_too():
    from scheduled.queue_caught_up import CAUGHT_UP_TEXT
    assert CAUGHT_UP_TEXT.endswith(COUNTDOWN_URL)
