"""Closing coverage gaps in posting/* (refusal_log, sent_by_chat, pin_audit,
human_pins, message_probe, bot_sent_state_scan).

Split from test_coverage_posting.py at the 200-line file limit.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))


# ---------------------------------------------------------------------------
# posting/refusal_log.py: 80, 95, 98
# ---------------------------------------------------------------------------

@pytest.fixture
def _ref(tmp_path, monkeypatch):
    from posting import refusal_log as rl
    from state_store import StateStore
    monkeypatch.setattr(rl, "_store", StateStore(state_dir=tmp_path))
    rl.reset_for_test()
    yield rl, tmp_path
    rl.reset_for_test()


def _store_with(tmp_path, log_value, marker_value):
    from state_store import StateStore
    store = StateStore(state_dir=tmp_path)
    store.save_aux("refusal_log", log_value)
    store.save_aux("refusal_log_alerted", marker_value)
    return store


def test_non_list_log_is_reset_on_record(_ref):
    rl, tmp_path = _ref
    rl._store = _store_with(tmp_path, {"not": "a list"}, {})  # noqa: SLF001
    rl.record_refusal(-1001, 42, timestamp="2026-01-01T00:00:00+00:00")
    entries = rl._store.load_aux("refusal_log", default=[])  # noqa: SLF001
    assert isinstance(entries, list) and len(entries) == 1
    assert entries[0]["message_id"] == 42


def test_non_list_log_and_non_dict_marker_read_empty(_ref):
    rl, tmp_path = _ref
    rl._store = _store_with(tmp_path, "junk", ["junk"])  # noqa: SLF001
    assert rl.get_unalerted_refusals() == []


def test_non_dict_marker_treated_as_no_marker(_ref):
    rl, tmp_path = _ref
    entry = {"timestamp": "2026-01-02T00:00:00+00:00", "message_id": 7}
    rl._store = _store_with(tmp_path, [entry], "junk")  # noqa: SLF001
    assert rl.get_unalerted_refusals() == [entry]


# ---------------------------------------------------------------------------
# posting/sent_by_chat.py: 77, 94
# ---------------------------------------------------------------------------

def test_sent_by_chat_none_id_is_noop_and_unrecorded(tmp_path, monkeypatch):
    from posting import sent_by_chat as sbc
    from state_store import StateStore
    monkeypatch.setattr(sbc, "_store", StateStore(state_dir=tmp_path))
    sbc.reset_for_test()
    sbc.record_sent_in(-1001, None)
    assert sbc.is_bot_sent_in(-1001, None) is False
    sbc.reset_for_test()


# ---------------------------------------------------------------------------
# posting/pin_audit.py: 112 (non-list stored log reset on append)
# ---------------------------------------------------------------------------

def test_pin_audit_resets_non_list_log(tmp_path, monkeypatch):
    from posting import pin_audit as pa
    from state_store import StateStore
    store = StateStore(state_dir=tmp_path)
    monkeypatch.setattr(pa, "_store", store)
    pa.reset_for_test()
    store.save_aux("pin_audit_log", {"not": "a list"})
    pa.record_action("pin", -1001, 55, True)
    entries = store.load_aux("pin_audit_log", default=[])
    assert isinstance(entries, list) and len(entries) == 1
    assert entries[0]["message_id"] == 55
    pa.reset_for_test()


# ---------------------------------------------------------------------------
# posting/human_pins.py: 98 (pin service message missing chat/mid)
# ---------------------------------------------------------------------------

def test_record_from_update_missing_fields_returns_true(tmp_path, monkeypatch):
    from posting import human_pins as hp
    from state_store import StateStore
    monkeypatch.setattr(hp, "_store", StateStore(state_dir=tmp_path))
    assert hp.record_from_update(
        {"pinned_message": {"message_id": 5},
         "from": {"is_bot": False, "first_name": "Gm"}}) is True
    assert hp.record_from_update(
        {"pinned_message": {"text": "x"}, "chat": {"id": -1},
         "from": {"is_bot": False}}) is True
    assert hp._load() == []  # noqa: SLF001


# ---------------------------------------------------------------------------
# posting/message_probe.py: 60 (non-dict JSON body)
# ---------------------------------------------------------------------------

class _ListResp:
    def json(self):
        return ["not", "a", "dict"]


def test_probe_non_dict_body_is_unknown(monkeypatch):
    from posting import message_probe as mp
    monkeypatch.setattr(mp.requests, "post",
                        lambda *a, **k: _ListResp())
    assert mp.message_exists("https://x", -1, 5) is None


# ---------------------------------------------------------------------------
# posting/bot_sent_state_scan.py: 74 (non-dict slot skipped)
# ---------------------------------------------------------------------------

def test_scan_skips_non_dict_slot():
    from posting.bot_sent_state_scan import extract_ids_from_queue
    cq = {"topic_msg_id": 11,
          "topic_queues": {"a": "junk", "b": {"msg_ids": [12]}}}
    assert extract_ids_from_queue(cq) == [11, 12]
