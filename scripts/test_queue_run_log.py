"""The last few queue checks, saved for the website (queue_run_log.py).

Lewis, 2027-01-02: "show the results of the last few runs, like if the queue
changed, show the GM queue". Every test that matters goes through the real
``post_queue_reminder``, because each way out of it has to end up in the log.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from commands.queue_format import short_preview
from scheduled.queue_run_log import KEEP, changes
import test_queue_refreshes_in_place as refresh_tests

CONFIG = {"topic_pairs": [
    {"name": "Riddleport", "code": "C00", "pbp_topic_ids": [66154, 7]},
    {"name": "The Junction", "code": "C10", "pbp_topic_ids": [146645]}]}
T1 = datetime(2026, 4, 3, 10, 0, tzinfo=timezone.utc)


def _real():
    real = refresh_tests.TestThroughTheRealQueuePost()
    return real, real._fresh()


def test_a_changed_queue_is_kept_whole():
    real, state = _real()
    real._run(state, T1)
    [run] = state["gm_queue_runs"]
    assert (run["at"], run["result"], run["waiting"], run["number"]) == (
        "2026-04-03T10:00:00+00:00", "changed", 1, 42)
    assert "GM Queue #42" in run["texts"][0]


def test_an_unchanged_queue_is_one_short_line():
    real, state = _real()
    real._run(state, T1)
    real._run(state, T1.replace(minute=20))
    run = state["gm_queue_runs"][-1]
    assert (run["result"], run["waiting"], run["number"]) == ("unchanged", 1, None)
    assert run["texts"] == [] and run["changes"] == []


def test_the_same_queue_posted_again_is_not_called_a_change():
    real, state = _real()
    real._run(state, T1)
    real._run(state, T1.replace(minute=20), edit=lambda *a: False)
    run = state["gm_queue_runs"][-1]
    assert (run["result"], run["number"]) == ("reposted", 43)
    assert "GM Queue #43" in run["texts"][0]


def test_a_post_telegram_refused_is_a_failure():
    real, state = _real()
    real._run(state, T1, post=lambda *a, **k: (False, None))
    run = state["gm_queue_runs"][-1]
    assert (run["result"], run["texts"]) == ("failed", [])


def test_an_emptied_queue_shows_the_caught_up_post():
    from scheduled.queue_reminder import post_queue_reminder
    state = {"last_queue_fingerprint": "66154:2026-04-03 08:00:00",
             "queue_post_count": 41, "gm_queue_texts": ["old queue"],
             "last_queue_daily_slots": ["2026-04-03:09"]}
    config = {**refresh_tests._qr_config(), **CONFIG}
    with patch("scheduled.queue_reminder.scan_transcripts", return_value={}), \
         patch("scheduled.queue_reminder.silent_rows", return_value=[]), \
         patch("scheduled.queue_reminder.post_topic_queues"), \
         patch("scheduled.queue_caught_up.post_and_persist", return_value=(True, 1)):
        post_queue_reminder(config, state, now=T1)
        post_queue_reminder(config, state, now=T1 + timedelta(minutes=30))
    emptied, still_empty = state["gm_queue_runs"]
    assert (emptied["result"], emptied["waiting"]) == ("changed", 0)
    assert emptied["changes"] == ["C00 Riddleport: 1 post cleared"]
    assert "All caught up!" in emptied["texts"][0]
    assert state["gm_queue_texts"] == emptied["texts"]
    assert (still_empty["result"], still_empty["texts"]) == ("unchanged", [])


def test_only_the_last_few_are_kept():
    real, state = _real()
    for n in range(KEEP + 3):
        real._run(state, T1 + timedelta(minutes=n))
    runs = state["gm_queue_runs"]
    assert len(runs) == KEEP
    assert runs[-1]["at"] == f"2026-04-03T10:{KEEP + 2:02d}:00+00:00"


def test_the_changes_are_named():
    before = ("66154:2026-12-30 02:42:19|66154:2027-01-01 10:07:48|silent:9"
              "|pick:https://t.me/Path_Wars/66154/199453")
    after = "66154:2027-01-02 09:00:00|silent:146645|pick:idle:146645"
    assert changes(before, after, CONFIG) == [
        "C00 Riddleport: 1 new post waiting",
        "C00 Riddleport: 2 posts cleared",
        "C10 The Junction: gone quiet",
        "9: no longer quiet",
        "Post here next: C10 The Junction"]


def test_the_next_answer_owed_in_the_same_campaign_is_no_news():
    before = "66154:a|66154:b|pick:https://t.me/Path_Wars/66154/1"
    after = "66154:b|pick:https://t.me/c/3496373617/66154/2"
    assert changes(before, after, CONFIG) == ["C00 Riddleport: 1 post cleared"]


def test_a_pictures_hidden_tag_stays_out_of_the_preview():
    assert short_preview('*[image]*<!-- file:AgAC_x-1 --> Rin nods.') == "*[image]* Rin nods."
