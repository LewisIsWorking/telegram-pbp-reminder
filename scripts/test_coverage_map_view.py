"""Coverage for combat/map_view.py: the parts no live test reached.

fetch_scene's non-200 answer, make_fetch's image loading (success,
failure, oversize, cache), send_photo's outcomes, and post_map's
ValueError path when the scene has tokens to name but none to draw.
All HTTP goes through fake get/post callables; conftest blocks the
real network anyway.
"""
import io

import requests
from PIL import Image

from _test_telegram_mock import _sent_messages
from combat import map_view
from test_map_command import CONFIG, ENV, _Resp, _view


def _png_bytes(colour=(200, 30, 30), size=(8, 8)):
    buf = io.BytesIO()
    Image.new("RGB", size, colour).save(buf, "PNG")
    return buf.getvalue()


def _asset_resp(status=200, content=b""):
    resp = _Resp(status)
    resp.content = content
    return resp


class TestFetchSceneServerError:
    def test_a_500_is_reported_not_silently_empty(self, capsys):
        view, why = map_view.fetch_scene("C06", get=lambda *a, **k: _Resp(500), env=ENV)
        assert view is None
        assert why == "The server could not read the map right now."
        assert "server answered 500" in capsys.readouterr().out

    def test_a_403_is_also_a_server_error(self):
        assert map_view.fetch_scene("C06", get=lambda *a, **k: _Resp(403), env=ENV) == (
            None, "The server could not read the map right now.")


class TestMakeFetch:
    def test_a_relative_path_is_quoted_onto_the_foundry_base(self):
        seen = {}

        def get(url, timeout):
            seen["url"] = url
            return _asset_resp(200, _png_bytes())

        img = map_view.make_fetch(get=get)("images/a b.png?token=1")
        assert img.getpixel((0, 0)) == (200, 30, 30)
        assert seen["url"] == map_view.FOUNDRY + "images/a%20b.png"

    def test_an_absolute_url_is_fetched_as_given(self):
        seen = {}

        def get(url, timeout):
            seen["url"] = url
            return _asset_resp(200, _png_bytes((1, 2, 3)))

        img = map_view.make_fetch(get=get)("https://cdn.example/z.png")
        assert seen["url"] == "https://cdn.example/z.png"
        assert img.getpixel((0, 0)) == (1, 2, 3)

    def test_the_same_source_is_fetched_once_and_cached(self):
        calls = []

        def get(url, timeout):
            calls.append(url)
            return _asset_resp(200, _png_bytes())

        fetch = map_view.make_fetch(get=get)
        first, second = fetch("t.png"), fetch("t.png")
        assert first is second and len(calls) == 1

    def test_no_source_fetches_nothing(self):
        def get(url, timeout):
            raise AssertionError("must not fetch without a source")

        fetch = map_view.make_fetch(get=get)
        assert fetch(None) is None and fetch("") is None

    def test_a_missing_asset_draws_no_art(self):
        fetch = map_view.make_fetch(get=lambda url, timeout: _asset_resp(404))
        assert fetch("gone.png") is None

    def test_an_oversized_asset_is_refused(self, monkeypatch):
        monkeypatch.setattr(map_view, "MAX_ASSET", 4)
        fetch = map_view.make_fetch(get=lambda url, timeout: _asset_resp(200, _png_bytes()))
        assert fetch("huge.png") is None

    def test_broken_bytes_and_network_errors_draw_no_art(self, capsys):
        broken = map_view.make_fetch(get=lambda url, timeout: _asset_resp(200, b"not an image"))
        assert broken("svg.png") is None

        def down(url, timeout):
            raise requests.ConnectionError()

        assert map_view.make_fetch(get=down)("x.png") is None
        out = capsys.readouterr().out
        assert "could not use svg.png" in out and "could not use x.png" in out


class TestSendPhoto:
    def _post(self, status=200, text=""):
        seen = {}

        def post(url, data, files, timeout):
            seen.update(url=url, data=data, files=files)
            resp = _Resp(status)
            resp.text = text
            return resp

        return post, seen

    def test_success_posts_the_jpeg_with_thread_and_reply(self):
        post, seen = self._post()
        assert map_view.send_photo(-100, 21528, b"jpeg-bytes", "cap", post=post, reply_to=99)
        assert seen["url"].endswith("/sendPhoto")
        assert seen["data"] == {"chat_id": -100, "caption": "cap", "parse_mode": "HTML",
                                "message_thread_id": 21528, "reply_to_message_id": 99}
        assert seen["files"] == {"photo": ("map.jpg", b"jpeg-bytes", "image/jpeg")}

    def test_no_thread_omits_the_thread_field(self):
        post, seen = self._post()
        assert map_view.send_photo(-100, None, b"j", "cap", post=post)
        assert "message_thread_id" not in seen["data"]

    def test_a_failed_send_returns_false_and_says_why(self, capsys):
        post, _seen = self._post(status=400, text="chat not found")
        assert not map_view.send_photo(-100, 1, b"j", "cap", post=post)
        assert "sendPhoto failed: chat not found" in capsys.readouterr().out

    def test_a_network_error_returns_false(self, capsys):
        def post(url, data, files, timeout):
            raise requests.Timeout()

        assert not map_view.send_photo(-100, 1, b"j", "cap", post=post)
        assert "sendPhoto network error" in capsys.readouterr().out


class TestPostMapNoTokensToDraw:
    def test_a_value_error_from_the_draw_is_said_in_chat(self, monkeypatch):
        _sent_messages.clear()

        def boom(view, fetch, wanted):
            raise ValueError("no tokens on the scene")

        monkeypatch.setattr(map_view, "draw_map", boom)
        ok = map_view.post_map(CONFIG, "40585", "C06", "Zerius", -100, 21528,
                               scene=lambda code: (_view(), ""), fetch=lambda src: None,
                               send=lambda *a: (_ for _ in ()).throw(AssertionError("must not post")))
        assert not ok
        assert any("C06's map has no tokens on it." in m.get("text", "") for m in _sent_messages)

    def test_a_quiet_value_error_posts_nothing(self, monkeypatch):
        _sent_messages.clear()
        monkeypatch.setattr(map_view, "draw_map",
                            lambda *a: (_ for _ in ()).throw(ValueError("no tokens on the scene")))
        ok = map_view.post_map(CONFIG, "40585", "C06", "Zerius", -100, 21528,
                               scene=lambda code: (_view(), ""), fetch=lambda src: None,
                               send=lambda *a: True, quiet=True)
        assert not ok
        assert _sent_messages == []
