"""The outside trigger fires only when the bot has actually gone quiet.

2026-09-01. The watchdog inside GitHub cannot save the bot from GitHub's
own scheduler, because it is scheduled too. Delivery, measured after
moving the crons off the contended minutes:

```
2026-08-30   18 / 48   38%
2026-08-31    3 / 48    6%
2026-09-01    8 / 48   17%
```

⭐⭐ **It reads the committed heartbeat, not the Actions run list**, and
that is a cost AND a correctness decision:

```
GitHub Actions run list   306,759 bytes   1415 ms
raw ci_heartbeat.json         200 bytes    452 ms
```

1,500x less traffic on Lewis's VPS, and a better signal. The heartbeat is
only written by a run that did the work **and pushed**, so a `skipped`
run cannot produce one. The first version needed an explicit "skipped
does not count" rule; this gets that property for free, because a skipped
run leaves nothing to misread.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "tools"))

from external_heartbeat import (CHECK_EVERY, DISPATCH_COOLDOWN, QUIET_AFTER,
                                parse_written_at, should_dispatch)

_NOW = datetime(2026, 9, 1, 20, 0, tzinfo=timezone.utc)


def _mins(n):
    return timedelta(minutes=n)


class TestItStaysQuietWhenTheBotIsRunning:
    def test_a_fresh_heartbeat_needs_no_help(self):
        assert not should_dispatch(_mins(10), None)

    def test_a_stale_heartbeat_dispatches(self):
        assert should_dispatch(_mins(90), None)

    def test_the_grace_window_is_where_it_is_documented(self):
        assert not should_dispatch(QUIET_AFTER - _mins(1), None)
        assert should_dispatch(QUIET_AFTER + _mins(1), None)

    def test_the_window_is_pinned_in_absolute_terms(self):
        # ⛔ The test above reads QUIET_AFTER, so it moves WITH the
        # constant and cannot detect the constant changing. A mutation
        # widening it to ten hours survived until this existed.
        # ⭐ 2026-09-25: the lower bound moved from 30m to 15m on purpose. The
        # VPS is now the scheduler, so the window must be under 30 minutes
        # to keep the half-hourly pace. Too short, and it fires on a run still finishing.
        assert _mins(15) <= QUIET_AFTER < _mins(30), (
            f"QUIET_AFTER is {QUIET_AFTER}; at 30m or more a missed slot is "
            f"skipped, under 15m it dispatches on top of runs in flight.")

    def test_two_runs_an_hour_can_fire(self):
        # A cooldown of 30 or more would slow the half-hourly pace.
        assert DISPATCH_COOLDOWN < _mins(30)
        assert should_dispatch(QUIET_AFTER + _mins(1), _mins(30))


class TestAnOddlyTimedRunCannotSkipASlot:
    def test_no_gap_is_longer_than_half_an_hour(self):
        """⛔ 2026-12-26: a run at 20:24 made the 20:43 look do nothing, and
        with looks only at :13 and :43 the bot was silent until 21:13."""
        for offset in range(5):  # the run lands anywhere between two looks
            age = _mins(offset)
            while not should_dispatch(age, None):
                age += CHECK_EVERY
            assert age <= _mins(30)

    def test_the_documented_crontab_matches(self):
        import external_heartbeat
        minutes = int(CHECK_EVERY.total_seconds() // 60)
        assert f"3-59/{minutes} * * * * GITHUB_TOKEN" in external_heartbeat.__doc__


class TestTheCooldownStopsItMultiplyingABrokenRun:
    """⛔ If the bot RUNS but its push is broken, the heartbeat never
    refreshes and nothing this script does will help. Without a floor it
    would fire every tick forever."""

    def test_a_recent_dispatch_blocks_another(self):
        assert not should_dispatch(_mins(600), DISPATCH_COOLDOWN - _mins(1))

    def test_an_old_dispatch_does_not(self):
        assert should_dispatch(_mins(600), DISPATCH_COOLDOWN + _mins(1))

    def test_the_cooldown_outranks_even_an_unreadable_heartbeat(self):
        assert not should_dispatch(None, _mins(1))

    def test_never_dispatched_is_not_treated_as_recent(self):
        # can-fail counterpart: None must not read as "just dispatched",
        # or the very first run after install would do nothing.
        assert should_dispatch(_mins(600), None)

    def test_the_cooldown_is_pinned_in_absolute_terms(self):
        assert _mins(15) <= DISPATCH_COOLDOWN <= timedelta(hours=2)


class TestWhenItCannotTell:
    def test_an_unreadable_heartbeat_dispatches(self):
        # ⚠️ The opposite of the posting gate's rule, deliberately: there
        # a wrong guess sends a message that can never be deleted, here
        # it costs one cheap run.
        assert should_dispatch(None, None)


class TestReadingTheHeartbeat:
    def test_it_reads_a_real_payload(self):
        payload = (b'{"last_run_id":"33568046800","last_run_attempt":"1",'
                   b'"written_at":"2026-09-01T22:48:25.915769+00:00"}')
        assert parse_written_at(payload) == datetime(
            2026, 9, 1, 22, 48, 25, 915769, tzinfo=timezone.utc)

    def test_a_naive_timestamp_is_treated_as_utc(self):
        got = parse_written_at(b'{"written_at":"2026-09-01T22:48:25"}')
        assert got.tzinfo is timezone.utc

    def test_malformed_json_reads_as_unknown(self):
        assert parse_written_at(b"not json") is None

    def test_a_missing_field_reads_as_unknown(self):
        assert parse_written_at(b'{"why":"no timestamp here"}') is None

    def test_an_unparseable_timestamp_reads_as_unknown(self):
        assert parse_written_at(b'{"written_at":"soon"}') is None
