"""Coverage for the recruit write commands and catalogue guards.

Covers ``dispatch.cmd_recruit`` paths the posting-link tests do not reach:
the GM-only refusal, the usage replies, a catalogue that cannot be read,
and crediting a join. Plus the catalogue's own validation of a bogus
cooldown source and a non-positive cooldown, and naive timestamps being
read as UTC in rotation and roster_basis.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from recruiting import catalogue, log

NOW = datetime(2026, 8, 25, 13, tzinfo=timezone.utc)


def _venue(vid="paizo", **over):
    venue = {"id": vid, "name": "Paizo", "kind": "forum",
             "status": "candidate", "cooldown_days": 7,
             "cooldown_source": "assumed", "format": {}}
    venue.update(over)
    return venue


class TestRecruitWriteGuards:
    def _run(self, monkeypatch, text, *, user="GM", gm_ids={"GM"},
             venues=None, load_error=None, state=None):
        from dispatch import cmd_recruit
        sent = []
        monkeypatch.setattr(cmd_recruit.tg, "send_message",
                            lambda g, t, m: sent.append(m) or True)
        if load_error is not None:
            def _boom(*a, **k):
                raise load_error
            monkeypatch.setattr(catalogue, "load", _boom)
        else:
            monkeypatch.setattr(
                catalogue, "load",
                lambda *a, **k: venues if venues is not None else [_venue()])
        ctx = {"group_id": -1, "reply_topic": 9, "user_id": user,
               "text": text, "state": state if state is not None else {}}
        handled = cmd_recruit.handle_recruit_write(
            text.split()[0], ctx, gm_ids)
        return handled, ctx["state"], sent

    def test_a_non_gm_is_refused_and_nothing_is_recorded(self, monkeypatch):
        handled, state, sent = self._run(
            monkeypatch, "/recruitposted paizo", user="999")
        assert handled is True
        assert sent == ["⛔ GM only."]
        assert state == {}, "a refused command must leave state untouched"

    def test_no_venue_id_shows_the_usage_for_that_command(self, monkeypatch):
        _h, state, sent = self._run(monkeypatch, "/recruitposted")
        assert sent[0].startswith("Usage: /recruitposted <venue-id> [link]")
        assert not log.get_log(state)["posts"]

    def test_an_unreadable_catalogue_is_reported_not_raised(self, monkeypatch):
        handled, _state, sent = self._run(
            monkeypatch, "/recruitposted paizo",
            load_error=OSError("no such file"))
        assert handled is True
        assert "Could not read the catalogue: no such file" in sent[0]

    def test_a_join_is_credited_and_counted(self, monkeypatch):
        state = {}
        _h, _s, sent = self._run(
            monkeypatch, "/recruitjoined paizo Terra Nova", state=state)
        assert sent == ["✅ Terra Nova credited to Paizo "
                        "(1 from there so far)."]
        assert log.joins_for(state, "paizo")[0]["player"] == "Terra Nova"
        _h, _s, sent = self._run(
            monkeypatch, "/recruitjoined paizo Second", state=state)
        assert "(2 from there so far)" in sent[0]

    def test_a_join_without_a_player_name_shows_usage(self, monkeypatch):
        _h, state, sent = self._run(monkeypatch, "/recruitjoined paizo")
        assert sent[0].startswith("Usage: /recruitjoined <venue-id>")
        assert log.joins_for(state, "paizo") == []

    def test_the_posted_reply_names_the_cooldown_and_does_not_nag(
            self, monkeypatch):
        link = "https://discord.com/channels/1/2"
        _h, state, sent = self._run(
            monkeypatch, f"/recruitposted paizo {link}")
        assert sent == ["✅ Recorded a post to Paizo. Next due in 7d."]
        assert log.last_post_url(state, "paizo") == link


class TestCatalogueValidationEdges:
    def _cat(self, tmp_path, venue):
        path = tmp_path / "v.json"
        path.write_text(json.dumps({"venues": [venue]}), encoding="utf-8")
        return str(path)

    def test_an_unknown_cooldown_source_is_refused(self, tmp_path):
        bad = _venue(cooldown_source="guess")
        with pytest.raises(catalogue.CatalogueError,
                           match="cooldown_source"):
            catalogue.load(self._cat(tmp_path, bad))

    def test_a_zero_cooldown_is_refused(self, tmp_path):
        bad = _venue(cooldown_days=0, cooldown_source="rule")
        with pytest.raises(catalogue.CatalogueError,
                           match="positive number"):
            catalogue.load(self._cat(tmp_path, bad))

    def test_a_text_cooldown_is_refused(self, tmp_path):
        bad = _venue(cooldown_days="7", cooldown_source="rule")
        with pytest.raises(catalogue.CatalogueError,
                           match="positive number"):
            catalogue.load(self._cat(tmp_path, bad))


class TestNaiveTimestampsAreUtc:
    def test_rotation_reads_a_naive_timestamp_as_utc(self):
        from recruiting import rotation
        naive = (NOW - timedelta(days=2)).replace(tzinfo=None).isoformat()
        assert rotation.days_since(naive, NOW) == pytest.approx(2.0)

    def test_roster_basis_reads_a_naive_timestamp_as_utc(self):
        from recruiting.roster_basis import posted_days_ago
        naive = (NOW - timedelta(days=3)).replace(tzinfo=None).isoformat()
        player = {"last_post_time": naive}
        assert posted_days_ago(player, NOW) == pytest.approx(3.0)
