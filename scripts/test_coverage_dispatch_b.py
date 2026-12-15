"""Closing coverage gaps in commands/* branches (queue_io, roster_players,
catchup, queue_prune).

Split from test_coverage_dispatch.py at the 200-line file limit.
"""

import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(__file__))


# ---------------------------------------------------------------------------
# commands/queue_io.py: 67, 84-85, 109-111, 131
# ---------------------------------------------------------------------------

def test_queue_io_production_path_and_missing_dir(tmp_path, monkeypatch):
    from commands import queue_io
    from state_store import StateStore
    monkeypatch.setattr(queue_io, "_QUEUES_DIR", None)
    monkeypatch.setattr(queue_io, "_store",
                        StateStore(state_dir=tmp_path))
    assert queue_io._queue_path("9").name == "9.json"  # noqa: SLF001
    monkeypatch.setattr(queue_io, "_QUEUES_DIR", tmp_path / "absent")
    assert queue_io.all_pids() == []


def test_queue_io_corrupt_file_and_failed_save(tmp_path, monkeypatch, capsys):
    from commands import queue_io
    monkeypatch.setattr(queue_io, "_QUEUES_DIR", tmp_path)
    (tmp_path / "7.json").write_text("{broken", encoding="utf-8")
    assert queue_io.load("7") == {"pid": "7", "unreplied": [],
                                  "replied": [], "reply_log": []}

    def boom(self, *a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(type(tmp_path / "x"), "write_text", boom)
    assert queue_io.save("7", {"pid": "7"}) is False
    assert "disk full" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# commands/roster_players.py: 55 (naive last_post_time), 82-84 (naive /
# unparseable history timestamps)
# ---------------------------------------------------------------------------

def test_roster_naive_and_bad_timestamps():
    from commands.roster_players import _days_ago, _recent_history
    now = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
    assert _days_ago({"last_post_time": "2026-12-10 12:00:00"}, now) == 3
    state = {"player_history": [
        {"event": "join", "at": "2026-12-01 09:00:00", "pid": "100",
         "name": "Ana"},
        {"event": "join", "at": "not-a-date", "pid": "100", "name": "Bad"},
        {"event": "join", "pid": "100", "name": "NoAt"},
    ]}
    out = _recent_history(state, now, "join")
    assert [e["name"] for e in out] == ["Ana"]


# ---------------------------------------------------------------------------
# commands/catchup.py: 150 (+N more recent-posts footer line)
# ---------------------------------------------------------------------------

def test_catchup_more_posts_footer(tmp_path, monkeypatch):
    from commands import catchup
    monkeypatch.setattr(catchup, "_LOGS_DIR", tmp_path)
    camp = tmp_path / ("Kibwe")
    camp.mkdir()
    now = datetime.now(timezone.utc)
    # Keep the posts inside the 48h window: a fixed date fails once time moves on.
    posted = now - timedelta(hours=2)
    body = "\n".join(
        f"**P{i}** ({posted:%Y-%m-%d %H:%M:%S}):\npost {i}\n"
        for i in range(3))
    (camp / f"{posted:%Y-%m}.md").write_text(body, encoding="utf-8")
    last = (now - timedelta(hours=48)).isoformat()
    others = [(now - timedelta(hours=1)).isoformat()] * 5
    state = {
        "post_timestamps": {"100": {"ME": [last], "OTHER": others}},
        "players": {"100:OTHER": {"first_name": "Other"}},
        "combat": {},
    }
    out = catchup.build_catchup("100", "ME", "Kibwe", state, set())
    assert "Other: 5 posts" in out or "Other:" in out
    assert "(+" in out and "more - use /recap" in out


# ---------------------------------------------------------------------------
# commands/queue_prune.py: 86 (campaign with no chat id is skipped)
# ---------------------------------------------------------------------------

def test_drop_deleted_skips_campaign_without_chat(tmp_path, monkeypatch):
    from commands import queue_io
    from commands.queue_prune import drop_deleted
    monkeypatch.setattr(queue_io, "_QUEUES_DIR", tmp_path)
    config = {"group_id": -1001, "queue_reactions_enabled": False,
              "topic_pairs": [{"pbp_topic_ids": [999], "code": "C99",
                               "name": "Nowhere"}]}
    scanned = {"100": {"campaign": "Kibwe", "entries": [
        {"name": "Ana", "time": "2026-10-07 10:00:00",
         "message_id": "1", "thread_id": "100"}]}}
    out = drop_deleted(config, {}, scanned, datetime.now(timezone.utc),
                       probe=lambda c, m: (_ for _ in ()).throw(AssertionError))
    assert [e["message_id"] for e in out["100"]["entries"]] == ["1"]
