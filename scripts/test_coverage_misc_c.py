"""Closing uncovered branches (part C): queue clear/write parking, refusal_alert import."""
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)


def test_clear_prev_caught_up_delete_failure_parked(monkeypatch):
    import telegram as tg
    from scheduled.topic_queue_clear import _clear_thread_queue
    monkeypatch.setattr(tg, "send_message_id", lambda g, t, txt: 777)
    monkeypatch.setattr(tg, "unpin_message", lambda *a: True)
    monkeypatch.setattr(tg, "delete_message", lambda g, m: m != 555)  # line 103 fails
    recent = (NOW - timedelta(hours=1)).isoformat()
    slot = {"msg_ids": [900], "pin_id": 900, "fingerprint": "x",
            "last_posted_at": recent, "caught_up_msg_id": 555, "pending_delete": []}
    _clear_thread_queue(-1, "40585", slot, pid="40585", state=None,
                        config={"group_id": -1, "topic_pairs": []}, now=NOW)
    assert 555 in slot["pending_delete"]


def test_normalise_stranded_caught_up_and_signpost():
    from scheduled.topic_queue_state import normalise_queue_keys
    queues = {
        40585: {"msg_ids": [10], "fingerprint": "new"},
        "40585": {"msg_ids": [11], "pending_delete": [12],
                  "caught_up_msg_id": 13, "signpost_msg_id": 14}}
    assert normalise_queue_keys(queues) is True
    live = queues["40585"]
    assert set(live["pending_delete"]) == {11, 12, 13, 14}


def test_write_prev_caught_up_delete_failure_parked(monkeypatch):
    import telegram as tg
    from scheduled.topic_queue_write import _post_thread_queue
    monkeypatch.setattr(tg, "delete_message", lambda g, m: m != 555)
    monkeypatch.setattr(tg, "unpin_message", lambda *a: True)
    entries = [{"name": "P", "time": "2026-12-13 10:00:00", "preview": "hi",
                "message_id": "1", "link": "", "thread_id": "40585"}]
    slot = {"msg_ids": [], "fingerprint": "", "caught_up_msg_id": 555, "pending_delete": []}
    _post_thread_queue(-1, "40585", slot, entries, NOW, link_username="Path_Wars")
    assert 555 in slot["pending_delete"]  # line 105
    assert slot["caught_up_msg_id"] is None


def test_refusal_alert_import_runs_path_guard():
    # refusal_alert line 39 runs at import when _SCRIPTS_DIR not on sys.path.
    # Load by path so removing scripts/ from sys.path cannot hide the module
    # from the loader itself; the guard inside must re-add it.
    import importlib.util, sys
    scripts_dir = str(Path(__file__).parent)
    saved = list(sys.path)
    sys.path[:] = [p for p in sys.path if p != scripts_dir]
    try:
        spec = importlib.util.spec_from_file_location(
            "refusal_alert_cov", Path(__file__).parent / "refusal_alert.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        assert scripts_dir in sys.path and mod._SCRIPTS_DIR == scripts_dir
    finally:
        sys.path[:] = saved
