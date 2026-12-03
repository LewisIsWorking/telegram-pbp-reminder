"""C01 Doomsday Funtime is always the recruitment priority (Lewis, 2026-11-29).

*"C01 should always be the priority for recruitement."*

Same tier cascade as Kibwe (test_recruit_kibwe_first.py): C01 sits in tier
-2, below Kibwe's -1, so while it is under its target it is the campaign
named by the recruit post and starred by the Discord onboarding picker
(ComeOnOverUno reads ``recruit_tier`` from this config). Once C01 is full,
the cascade carries on with Kibwe and then the normal queue.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from test_recruit_focus import _cfg, _pair, _state  # noqa: E402

_CONFIG = os.path.join(os.path.dirname(__file__), "..", "config.json")


def _cfg_with_c01_first():
    c01 = _pair("C01", "100", target=6)
    c01["recruit_tier"] = -2
    kibwe = _pair("C06", "500", target=6)
    kibwe["recruit_tier"] = -1
    c05 = _pair("C05", "300", target=6)
    return _cfg(c01, kibwe, c05)


def test_c01_beats_a_short_kibwe_and_an_empty_campaign():
    from scheduled.recruit_focus import pick_recruit_pair
    state = _state(**{"100": 4, "500": 5, "300": 0})
    assert pick_recruit_pair(_cfg_with_c01_first(), state)["code"] == "C01"


def test_full_c01_hands_over_to_kibwe():
    from scheduled.recruit_focus import pick_recruit_pair
    state = _state(**{"100": 6, "500": 5, "300": 0})
    assert pick_recruit_pair(_cfg_with_c01_first(), state)["code"] == "C06"


def test_real_config_puts_c01_first():
    with open(_CONFIG, encoding="utf-8") as fh:
        config = json.load(fh)
    c01 = next(p for p in config["topic_pairs"] if p.get("code") == "C01")
    others = [p.get("recruit_tier", 0) for p in config["topic_pairs"]
              if p.get("code") != "C01"]
    assert c01["recruit_tier"] < min(others)
