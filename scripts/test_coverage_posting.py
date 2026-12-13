"""Closing coverage gaps in posting/* and save_media error branches.

Each test drives an otherwise-untouched defensive branch and asserts on
the observable outcome (logger output, registry contents, refusal log,
audit rows, probe verdict) rather than merely touching the line.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))


# ---------------------------------------------------------------------------
# save_media.py: 39 (fresh-import path), 67, 95, 109-111, 126-127
# ---------------------------------------------------------------------------

def test_save_media_import_inserts_scripts_dir(monkeypatch):
    # Line 39 runs only when scripts/ is not yet on sys.path. A subprocess
    # run would not count toward this process coverage, so load the module
    # fresh in-process by file location with the entry removed (and let
    # monkeypatch restore sys.path afterwards).
    import importlib.util
    import save_media as sm
    scripts_dir = os.path.dirname(os.path.abspath(sm.__file__))
    monkeypatch.setattr(sys, "path", [p for p in sys.path if p != scripts_dir])
    spec = importlib.util.spec_from_file_location(
        "sm_fresh", os.path.join(scripts_dir, "save_media.py"))
    fresh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh)
    assert scripts_dir in sys.path
    assert fresh._SCRIPTS_DIR == scripts_dir


def test_recent_logs_missing_dir_returns_empty(tmp_path):
    import save_media as sm
    assert sm.recent_logs(tmp_path / "nope", 2,
                          datetime(2026, 12, 1, tzinfo=timezone.utc)) == []


def test_existing_missing_folder_returns_none(tmp_path):
    import save_media as sm
    assert sm.existing(tmp_path / "gone", 42) is None


def test_existing_no_matching_file_returns_none(tmp_path):
    import save_media as sm
    folder = tmp_path / "f"
    folder.mkdir()
    (folder / "7.txt").write_text("x", encoding="utf-8")
    assert sm.existing(folder, 7) is None


def test_shrink_keeps_original_on_bad_image(capsys):
    import save_media as sm
    data = b"not an image" * 100000  # > MAX_BYTES, undecodable
    out, ext = sm.shrink(data, ".png")
    assert out == data and ext == ".png"
    assert "could not shrink" in capsys.readouterr().out


class _Resp:
    def __init__(self, status=200, body=None, content=b""):
        self.status_code, self._body, self.content = status, body, content

    def json(self):
        return self._body


class _Session:
    def __init__(self, download_status):
        self.download_status = download_status

    def get(self, url, params=None, timeout=None):
        if url.endswith("/getFile"):
            return _Resp(body={"ok": True,
                                "result": {"file_path": "x/y.jpg"}})
        return _Resp(status=self.download_status)


def test_download_http_error_returns_none(capsys):
    import save_media as sm
    assert sm.download("tok", "fid", session=_Session(500)) is None
    assert "HTTP 500" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# posting/bot_sent_registry.py: 64-65, 67, 165-166, 179, 182-183
# ---------------------------------------------------------------------------

@pytest.fixture
def _reg(tmp_path, monkeypatch):
    from posting import bot_sent_registry as reg
    from state_store import StateStore
    monkeypatch.setattr(reg, "_store", StateStore(state_dir=tmp_path))
    reg.reset_for_test()
    yield reg, tmp_path
    reg.reset_for_test()


def test_unparseable_aux_starts_empty(_reg, capsys):
    reg, tmp_path = _reg
    # load_aux swallows corrupt JSON, so feed the registry a store whose
    # aux payload contains a non-int-convertible member via a bad type.
    class _BadStore:
        state_dir = tmp_path

        def load_aux(self, name, default=None):
            return ["not-an-int"]

        def aux_path(self, name):
            return tmp_path / f"{name}.json"

        def save_aux(self, name, data):
            pass

    reg._store = _BadStore()  # noqa: SLF001 - test double for corrupt aux
    assert reg.is_bot_sent(1) is False
    out = capsys.readouterr().out
    assert "Unparseable contents" in out


def test_backfill_tolerates_corrupt_live_and_skips_bad_candidates(_reg):
    reg, tmp_path = _reg
    (tmp_path / "live.json").write_text("{broken", encoding="utf-8")
    queues = tmp_path / "queues"
    queues.mkdir()
    q = {"topic_queues": {"100": {"msg_ids": [None, "bogus", 777],
                                  "pin_id": "also-bogus"}}}
    (queues / "100.json").write_text(json.dumps(q), encoding="utf-8")
    assert reg.is_bot_sent(777) is True
    assert reg.is_bot_sent(0) is False


# ---------------------------------------------------------------------------
# posting/message_facts.py: 74-75, 102-103, 156
# ---------------------------------------------------------------------------

def test_transcript_scan_skips_unreadable_file(tmp_path, monkeypatch):
    from posting import message_facts as mf
    logs = tmp_path / "logs"
    camp = logs / "Camp"
    camp.mkdir(parents=True)
    bad = camp / "2026-12.md"
    bad.write_text("placeholder", encoding="utf-8")
    good = camp / "2026-11.md"
    good.write_text("**Ana** (2026-11-01 10:00:00) msg#555@100:\nhello\n",
                    encoding="utf-8")

    real_read = type(good).read_text

    def flaky(self, *a, **k):
        if self == bad:
            raise OSError("unreadable")
        return real_read(self, *a, **k)

    monkeypatch.setattr(type(good), "read_text", flaky)
    monkeypatch.setattr(mf, "_LOGS", logs)
    facts = mf._from_transcripts(555)
    assert facts is not None and facts["sender"] == "Ana"
    assert facts["origin"] == mf.PLAYER


def test_queue_state_skips_corrupt_file(tmp_path, monkeypatch):
    from posting import message_facts as mf
    queues = tmp_path / "queues"
    queues.mkdir()
    (queues / "00000.json").write_text("{}", encoding="utf-8")
    (queues / "40585.json").write_text(json.dumps({"unreplied": [
        {"message_id": 999, "user_name": "Bo", "time": "t",
         "thread_id": 40585, "preview": "hi"}]}), encoding="utf-8")
    monkeypatch.setattr(mf, "_QUEUES", queues)
    real_loads = mf.json.loads
    calls = {"n": 0}

    def flaky_loads(s, *a, **k):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("corrupt")
        return real_loads(s, *a, **k)

    monkeypatch.setattr(mf.json, "loads", flaky_loads)
    facts = mf._from_queue_state(999)
    assert facts is not None and facts["sender"] == "Bo"
    assert facts["campaign"] == "40585"


def test_one_line_marks_gm():
    from posting import message_facts as mf
    facts = {"origin": mf.PLAYER, "sender": "Lewis", "is_gm": True,
             "campaign": "Kibwe", "preview": "go"}
    line = mf.one_line(1, facts)
    assert "Lewis [GM]" in line and "Kibwe" in line
