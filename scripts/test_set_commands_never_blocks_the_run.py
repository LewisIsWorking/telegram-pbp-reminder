"""set_commands.py must never crash the CI job it shares with the checker.

⛔ 2026-12-13 16:26 (run 49134019911): one "Connection reset by peer"
on the second setMyCommands call raised out of set_commands.py, and the
hourly inactivity pass after it in the same job never ran.
"""

import os
import sys
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, os.path.dirname(__file__))

import set_commands as sc


def _ok():
    resp = MagicMock()
    resp.json.return_value = {"ok": True}
    return resp


def test_a_reset_connection_is_retried_and_then_succeeds(capsys):
    calls = [requests.ConnectionError("Connection reset by peer"), _ok(),
             _ok(), _ok()]
    with patch("set_commands.requests.post", side_effect=calls) as post, \
            patch("set_commands.time.sleep") as sleep:
        sc.set_commands("tok")
    assert post.call_count == 4
    sleep.assert_called_once()
    out = capsys.readouterr().out
    assert "attempt 1/3 failed" in out
    assert "commands for group admins" in out and "FAILED" not in out
    assert "Done!" in out


def test_a_dead_network_never_raises(capsys):
    with patch("set_commands.requests.post",
               side_effect=requests.ConnectionError("down")) as post, \
            patch("set_commands.time.sleep"):
        sc.set_commands("tok")  # must not raise
    assert post.call_count == 3 * sc._ATTEMPTS
    out = capsys.readouterr().out
    assert out.count("Gave up on the") == 3
    assert "FAILED (group): None" in out
    assert "Done!" in out


def test_an_unreadable_body_is_retried():
    bad = MagicMock()
    bad.json.side_effect = ValueError("not json")
    with patch("set_commands.requests.post", side_effect=[bad, _ok()]), \
            patch("set_commands.time.sleep"):
        assert sc._set_scope("https://x", [], "default") == {"ok": True}


def test_every_call_has_a_timeout():
    with patch("set_commands.requests.post", return_value=_ok()) as post:
        sc.set_commands("tok")
    assert all(c.kwargs.get("timeout") for c in post.call_args_list)
