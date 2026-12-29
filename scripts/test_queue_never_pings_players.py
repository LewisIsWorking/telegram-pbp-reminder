"""The GM queue names players without pinging them (Horia, 2026-12-28).

Transcripts write authors as ``Name (@handle)`` and the queue printed that
as is, so each new queue post notified every waiting player.
"""

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from commands.markdone import handle_markdone
from commands.queue import build_queue
from commands.queue_format import author_name, format_queue_line, without_pings
from scheduled import queue_nudge
from scheduled.queue_focus import build_focus_message
from scheduled.queue_oldest_waiting import oldest_waiting_lines

_NOW = datetime(2026, 12, 29, 3, 0, tzinfo=timezone.utc)
_CONFIG = {"group_id": -100, "gm_queue_topic_id": 5, "topic_pairs": [
    {"name": "Doomsday Funtime", "code": "C01", "pbp_topic_ids": [7]}]}


def _entry():
    return {"name": "Anthony NegetZ (@MrNegetZ)", "message_id": "9",
            "time": "2026-12-26 03:00:00", "thread_id": "7",
            "preview": "@Nemesiux can you roll?", "link": "https://t.me/x/7/9"}


def _scanned():
    return {"7": {"campaign": "Doomsday Funtime", "code": "C01",
                  "entries": [_entry()]}}


@pytest.mark.parametrize("raw, shown", [
    ("Moss (@Mosss)", "Moss"),
    ("Volf", "Volf"),
    ("@handle", "handle"),
    ("(@only)", "(only)"),
])
def test_author_name(raw, shown):
    assert author_name({"name": raw}) == shown


def test_missing_author():
    assert author_name({}) == "?"


def test_an_email_address_is_left_alone():
    assert without_pings("mail a@b.com or @Bob") == "mail a@b.com or Bob"


def test_queue_line_keeps_name_text_and_link():
    line = format_queue_line(1, _entry(), 72)
    assert "Anthony NegetZ: Nemesiux can you roll? 🔗 https://t.me/x/7/9" in line
    assert "@" not in line


def test_focus_and_oldest_waiting():
    focus = build_focus_message(_CONFIG, _scanned(), {}, _NOW)
    oldest = "\n".join(oldest_waiting_lines(_CONFIG, _scanned(), _NOW))
    for text in (focus, oldest):
        assert "Anthony NegetZ" in text and "@" not in text


def test_stale_alert_pings_only_the_gm():
    sent = []
    with patch.object(queue_nudge, "scan_transcripts", lambda *a: _scanned()), \
         patch.object(queue_nudge.tg, "send_message",
                      lambda g, t, text, **k: sent.append(text)):
        queue_nudge.check_queue_nudge(_CONFIG, {}, now=_NOW)
    assert len(sent) == 1 and "@PathWars - Anthony NegetZ's message" in sent[0]
    assert sent[0].count("@") == 1


def test_queue_command():
    with patch("commands.queue.scan_transcripts", lambda *a: _scanned()), \
         patch("commands.queue.drop_deleted", lambda *a, **k: _scanned()):
        text = build_queue(_CONFIG, {})
    assert "Anthony NegetZ: Nemesiux" in text and "@" not in text


@pytest.mark.parametrize("command", ["/markdone 1", "/markdone 1 2"])
def test_markdone_answer(command):
    sent = []
    scanned = _scanned()
    scanned["7"]["entries"].append(_entry())
    ctx = {"cmd_word": "/markdone", "text": command, "user_id": "1",
           "gm_ids": {"1"}, "pid": "7", "group_id": -100, "thread_id": 7,
           "state": {}, "config": _CONFIG, "campaign_name": "Doomsday Funtime"}
    with patch("commands.markdone.scan_transcripts", lambda *a: scanned), \
         patch("commands.markdone._clear_entries", lambda *a: 1), \
         patch("commands.markdone.tg.send_message",
               lambda g, t, text, **k: sent.append(text)):
        assert handle_markdone(ctx)
    assert "Anthony NegetZ" in sent[0] and "@" not in sent[0]
