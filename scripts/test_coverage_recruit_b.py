"""Coverage for the recruit ads/yield rendering and the notice lines.

Covers ``commands.recruit_ads`` paths the rotation tests do not reach:
a flair demand on a due venue, an unreadable catalogue in both builders,
a focus that raises instead of failing the command, and unattributed
joins in the yield table. Plus ``scheduled.recruit_notice``: no matching
pair, and the link line when the group has a username.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from recruiting import catalogue, log

NOW = datetime(2026, 8, 25, 13, tzinfo=timezone.utc)


def _venue(vid="paizo", **over):
    venue = {"id": vid, "name": vid.title(), "kind": "forum",
             "status": "candidate", "cooldown_days": 7,
             "cooldown_source": "assumed", "format": {}}
    venue.update(over)
    return venue


class TestAdsEdges:
    def test_a_due_venue_that_needs_a_flair_says_so(self):
        from commands.recruit_ads import build_recruit_ads
        venue = _venue(format={"needs_flair": True})
        message = build_recruit_ads({}, {}, NOW, [venue])
        assert "needs a flair set" in message

    def test_an_unreadable_catalogue_is_loud_in_the_ads(self, monkeypatch):
        from commands.recruit_ads import build_recruit_ads

        def _boom(*a, **k):
            raise OSError("gone")
        monkeypatch.setattr(catalogue, "load", _boom)
        assert build_recruit_ads({}, {}) == (
            "⚠️ Could not read the venue catalogue: gone")

    def test_an_unreadable_catalogue_is_loud_in_the_yield(self, monkeypatch):
        from commands.recruit_ads import build_recruit_yield

        def _boom(*a, **k):
            raise ValueError("bad json")
        monkeypatch.setattr(catalogue, "load", _boom)
        assert build_recruit_yield({}) == (
            "⚠️ Could not read the venue catalogue: bad json")

    def test_a_focus_that_raises_still_lists_the_venues(self, monkeypatch):
        from commands import recruit_ads
        monkeypatch.setattr("scheduled.recruit_focus.build_recruit_message",
                            lambda c, s: (_ for _ in ()).throw(
                                RuntimeError("boom")))
        message = recruit_ads.build_recruit_ads(
            {}, {}, NOW, [_venue()])
        assert "Due now" in message
        assert "id: paizo" in message

    def test_unattributed_joins_are_flagged_in_the_yield(self):
        from commands.recruit_ads import build_recruit_yield
        state = {}
        log.record_post(state, "paizo", NOW)
        log.record_join(state, log.UNKNOWN_VENUE, "Mystery", NOW)
        message = build_recruit_yield(state, [_venue()])
        assert "1 join(s) with no venue recorded" in message
        assert "Paizo: 0 from 1 post(s)" in message


class TestNoticeLines:
    def test_no_matching_pair_is_none(self):
        from scheduled.recruit_notice import pair_for
        cfg = {"topic_pairs": [
            {"pbp_topic_ids": [111]},
            {"pbp_topic_ids": []},
            {"pbp_topic_ids": None},
        ]}
        assert pair_for(cfg, "999") is None
        assert pair_for(cfg, 111)["pbp_topic_ids"] == [111]

    def test_the_notice_carries_the_join_link(self):
        from scheduled.recruit_notice import recruit_notice_text
        pair = {"code": "C01", "name": "Riddleport",
                "pbp_topic_ids": [25059], "chat_topic_id": 21514}
        cfg = {"group_username": "Path_Wars"}
        players = [{"username": "alice"}]
        text = recruit_notice_text(pair, cfg, players, 2, 4, 1, 6)
        assert "https://t.me/Path_Wars/21514" in text
        assert "@alice" in text
        assert "2 seats open (4/6 players +1 perm)" in text


class TestPickSinceFallbacks:
    def test_a_naive_since_stamp_is_read_as_utc(self):
        from scheduled.recruit_pick import _since
        stamp = (NOW - timedelta(days=5)).replace(tzinfo=None).isoformat()
        record = {"66154": {"count": 3, "since": stamp}}
        assert _since(record, "66154", NOW) == (
            NOW - timedelta(days=5))

    def test_a_missing_or_broken_since_falls_back_to_now(self):
        from scheduled.recruit_pick import _since
        assert _since({}, "66154", NOW) == NOW
        broken = {"66154": {"since": "not a date"}}
        assert _since(broken, "66154", NOW) == NOW
        assert _since({"66154": None}, "66154", NOW) == NOW


class TestStaleAdvertGate:
    def test_no_destination_means_no_send_and_no_state_change(self):
        from scheduled import recruit_focus_post as rfp
        pair = {"code": "C99", "name": "Nowhere", "chat_topic_id": None,
                "pbp_topic_ids": [1]}
        state = {}
        with patch.object(rfp, "build_recruit_message",
                          return_value=("advert", pair)), \
                patch.object(rfp.tg, "send_message_id") as send:
            rfp.post_recruit_focus({"group_id": -1}, state, now=NOW)
        send.assert_not_called()
        assert state == {}

    def test_a_broken_posted_stamp_does_not_keep_the_stale_advert(self):
        from scheduled import recruit_focus_post as rfp
        state = {rfp._MSG_KEY: 500, rfp._AT_KEY: "not a timestamp"}
        deleted = []
        with patch.object(rfp, "build_recruit_message",
                          return_value=("", None)), \
                patch.object(rfp.tg, "delete_message",
                             side_effect=lambda c, m: deleted.append(
                                 (c, m)) or True):
            rfp.post_recruit_focus({"group_id": -1}, state, now=NOW)
        assert deleted == [(-1, 500)]
        assert state[rfp._MSG_KEY] is None
        assert state[rfp._AT_KEY] is None
