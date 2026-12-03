"""save_media: player images land in data/media/<folder>/<msg_id>.<ext>.

Every test passes tmp dirs and a fake HTTP session; nothing touches the
real data/ tree or the network.
"""
import io
import json
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))

import save_media as sm

NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)
FID = "AgACAgQAAx0CYwGpWQABAva8"

LOG = f"""### 📅 Wednesday, Dec 02

**Anthony NegetZ** (2026-12-02 23:11:33) msg#194225@22566:
I use recall knowledge

**Anthony NegetZ** (Allisee) (2026-12-02 23:51:27) msg#194236@22566:
*[image]*<!-- file:{FID} -->

**Path Wars** [GM] (2026-12-02 23:55:00) msg#194240@22566:
*[image]*
"""


class _Resp:
    def __init__(self, status=200, body=None, content=b""):
        self.status_code, self._body, self.content = status, body, content

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, ok=True, content=b"\xff\xd8jpegbytes", path="photos/f_1.jpg"):
        self.ok, self.content, self.path, self.calls = ok, content, path, []

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        if url.endswith("/getFile"):
            if not self.ok:
                return _Resp(body={"ok": False, "description": "file is too big"})
            return _Resp(body={"ok": True, "result": {"file_path": self.path}})
        return _Resp(content=self.content)


def _tree(tmp_path, month="2026-12"):
    logs = tmp_path / "pbp_logs" / "Doomsday_Funtime"
    logs.mkdir(parents=True)
    (logs / f"{month}.md").write_text(LOG, encoding="utf-8")
    return tmp_path / "pbp_logs", tmp_path / "media"


def test_finds_the_tagged_image_under_its_message_id(tmp_path):
    logs, _ = _tree(tmp_path)
    assert sm.tagged_images(logs / "Doomsday_Funtime" / "2026-12.md") == [(194236, FID)]


def test_saves_image_next_to_campaign_folder(tmp_path):
    logs, media = _tree(tmp_path)
    s = FakeSession()
    stats = sm.run("tok", logs, media, now=NOW, session=s)
    assert stats["saved"] == 1
    saved = media / "Doomsday_Funtime" / "194236.jpg"
    assert saved.read_bytes() == b"\xff\xd8jpegbytes"
    assert s.calls[-1].endswith("/file/bottok/photos/f_1.jpg")


def test_second_run_does_not_download_again(tmp_path):
    logs, media = _tree(tmp_path)
    sm.run("tok", logs, media, now=NOW, session=FakeSession())
    s = FakeSession()
    stats = sm.run("tok", logs, media, now=NOW, session=s)
    assert stats == {"saved": 0, "failed": 0, "skipped": 1}
    assert s.calls == []


def test_failures_are_counted_and_given_up_on(tmp_path):
    logs, media = _tree(tmp_path)
    for _ in range(sm.MAX_ATTEMPTS):
        assert sm.run("tok", logs, media, now=NOW, session=FakeSession(ok=False))["failed"] == 1
    assert json.loads((media / "failed.json").read_text(encoding="utf-8"))[FID] == sm.MAX_ATTEMPTS
    s = FakeSession()
    assert sm.run("tok", logs, media, now=NOW, session=s)["skipped"] == 1
    assert s.calls == []


def test_old_months_are_not_scanned(tmp_path):
    logs, media = _tree(tmp_path, month="2026-09")
    s = FakeSession()
    assert sm.run("tok", logs, media, now=NOW, session=s)["saved"] == 0
    assert s.calls == []
    assert sm.run("tok", logs, media, now=NOW, months=4, session=s)["saved"] == 1


def test_per_run_limit(tmp_path):
    logs, media = _tree(tmp_path)
    assert sm.run("tok", logs, media, now=NOW, session=FakeSession(), limit=0)["saved"] == 0


def test_png_extension_kept(tmp_path):
    logs, media = _tree(tmp_path)
    sm.run("tok", logs, media, now=NOW, session=FakeSession(path="documents/roll.PNG"))
    assert (media / "Doomsday_Funtime" / "194236.png").exists()


def test_large_image_is_shrunk_to_jpeg():
    from PIL import Image
    buf = io.BytesIO()
    Image.effect_noise((2400, 2400), 100).convert("RGB").save(buf, "PNG")
    data, ext = sm.shrink(buf.getvalue(), ".png")
    assert ext == ".jpg"
    assert Image.open(io.BytesIO(data)).size[0] <= sm.MAX_SIDE


def test_network_error_never_raises_or_leaks_the_token(capsys):
    class Boom:
        def get(self, url, **kw):
            raise ConnectionError(f"failed {url}")
    assert sm.download("SECRET", FID, session=Boom()) is None
    assert "SECRET" not in capsys.readouterr().out


def test_main_without_token_does_nothing(monkeypatch, capsys):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert sm.main([]) == 0
    assert "nothing to do" in capsys.readouterr().out


def test_main_never_fails_the_job(monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "SECRET")
    def boom(*a, **k):
        raise RuntimeError("https://api.telegram.org/botSECRET/x")
    monkeypatch.setattr(sm, "run", boom)
    assert sm.main([]) == 0
    assert "SECRET" not in capsys.readouterr().out


def test_main_reports_stats(monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setattr(sm, "run", lambda *a, **k: {"saved": 2})
    assert sm.main(["--months", "1"]) == 0
    assert "'saved': 2" in capsys.readouterr().out
