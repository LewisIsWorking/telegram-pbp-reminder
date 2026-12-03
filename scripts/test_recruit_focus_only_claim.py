"""The advert's "only campaign below target" line counts every short campaign.

2026-12-02: C01 sits alone in its own tier, so the advert said it was "the
only campaign currently below target" while others were short too, just
waiting in later tiers.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from test_recruit_focus import _cfg, _pair, _state  # noqa: E402


def test_campaign_alone_in_its_tier_does_not_claim_only():
    from scheduled.recruit_focus import build_recruit_message
    c01 = _pair("C01", "100", target=6)
    c01["recruit_tier"] = -2
    cfg = _cfg(c01, _pair("C06", "200", target=6),
               _pair("C09", "300", target=6))
    text, chosen = build_recruit_message(
        cfg, _state(**{"100": 3, "200": 4, "300": 5}))
    assert chosen["code"] == "C01"
    assert "only campaign" not in text
    assert ("3 campaigns are below target, and this one is first in line"
            in text)


def test_truly_alone_still_says_only():
    from scheduled.recruit_focus import build_recruit_message
    c01 = _pair("C01", "100", target=6)
    c01["recruit_tier"] = -2
    cfg = _cfg(c01, _pair("C06", "200", target=6))
    text, _chosen = build_recruit_message(cfg, _state(**{"100": 3, "200": 6}))
    assert "only campaign currently below target" in text
