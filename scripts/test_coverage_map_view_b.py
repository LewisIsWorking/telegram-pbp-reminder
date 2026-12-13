"""Coverage for combat/map_draw.py and combat/map_vision.py branches.

The mocked font fallback, a real background image cropped into the
frame, token art fitted (and flipped for a negative scale), the
downscale to max_side, the no-tokens ValueError, a wall corner beyond
the sight limit, and light sources widening what a dark scene shows.
"""

import io

import pytest
from PIL import Image

from combat import map_draw
from combat.map_vision import vision_mask
from test_map_command import G, _token, _view


def _jpeg(jpeg):
    return Image.open(io.BytesIO(jpeg)).convert("RGB")


def _at(jpeg, gutter, col, row):
    return _jpeg(jpeg).getpixel((gutter + int(col * G + G // 2), gutter + int(row * G + G // 2)))


class TestFont:
    def test_a_machine_without_the_bundled_fonts_still_labels(self, monkeypatch):
        from PIL import ImageFont

        real_truetype = ImageFont.truetype
        real_default = ImageFont.load_default(20)

        def no_names(name, size=0):  # every named font is missing
            raise OSError("no such font")

        def default(size=None):  # Pillow's bundled fallback, as _font falls back to
            return real_default

        monkeypatch.setattr(ImageFont, "truetype", no_names)
        monkeypatch.setattr(ImageFont, "load_default", default)
        assert map_draw._font(20) is real_default
        assert real_truetype is not None


class TestBackgroundArt:
    def test_the_scene_background_is_cropped_into_the_frame(self):
        view = _view(lit=True)
        view["scene"]["background"] = "bg.png"
        art = Image.new("RGB", (20 * G, 10 * G), (30, 90, 170))

        def fetch(src):
            return art if src == "bg.png" else None

        jpeg = map_draw.draw_map(view, fetch, margin=20, max_side=5000)
        gutter = _jpeg(jpeg).width - 20 * G
        # JPEG shifts a channel by a point or two; the blue is the proof this is the art.
        # (3,2) and (5,5) are clear of every token; (3,6) is the Ogre's disc.
        for col, row in ((3, 2), (5, 5), (10, 3)):
            r, gch, b = _at(jpeg, gutter, col, row)
            assert abs(r - 30) <= 2 and abs(gch - 90) <= 2 and abs(b - 170) <= 3


class TestTokenArt:
    def _art_view(self, scale=1):
        view = _view(lit=True)
        view["scene"]["background"] = None
        view["tokens"] = [_token("Zerius", 2, 5, party=True)]
        view["tokens"][0]["img"] = "hero.png"
        view["tokens"][0]["scale"] = scale
        return view

    def test_token_art_is_drawn_over_the_disc(self):
        art = Image.new("RGB", (4, 4), (220, 20, 20))
        jpeg = map_draw.draw_map(self._art_view(), lambda src: art, margin=20, max_side=5000)
        gutter = _jpeg(jpeg).width - 20 * G
        assert _at(jpeg, gutter, 2, 5) == (220, 20, 20)

    def test_a_negative_scale_flips_the_art(self):
        # Left half red, right half blue. A negative scale mirrors the art,
        # so the drawn map differs from the unmirrored one pixel for pixel
        # in the token square (the art spans the whole cropped frame here).
        art = Image.new("RGB", (4, 4), (220, 20, 20))
        for x in range(2, 4):
            for y in range(4):
                art.putpixel((x, y), (20, 20, 220))
        plain = map_draw.draw_map(self._art_view(scale=1), lambda src: art,
                                  margin=20, max_side=5000)
        flipped = map_draw.draw_map(self._art_view(scale=-1), lambda src: art,
                                    margin=20, max_side=5000)
        assert plain != flipped
        assert _jpeg(plain).size == _jpeg(flipped).size
        assert _jpeg(flipped).convert("RGB").getpixel((60, 60))[0] > 150

    def test_a_scene_with_no_tokens_raises(self):
        view = _view(tokens=[])
        with pytest.raises(ValueError, match="no tokens"):
            map_draw.draw_map(view, lambda src: None)


class TestDownscale:
    def test_an_oversized_map_is_shrunk_to_max_side(self):
        view = _view(lit=True)
        jpeg = map_draw.draw_map(view, lambda src: None, margin=20, max_side=120)
        assert max(_jpeg(jpeg).size) <= 120
        assert _jpeg(jpeg).size[0] >= 1


class TestVisionBranches:
    def test_a_wall_corner_past_the_sight_limit_is_skipped(self):
        view = _view(tokens=[_token("Zerius", 2, 5, party=True)],
                     walls=[(12 * G, 0, 12 * G, 10 * G)])
        far = 40  # every corner is far past this, so no angle is queued for them
        from combat.map_vision import sight_polygon
        pts = sight_polygon(2 * G + G // 2, 5 * G + G // 2,
                            [(12 * G, 0, 12 * G, 10 * G)], far)
        assert pts and all(abs(p[0] - (2 * G + G // 2)) <= far + 1 for p in pts)

    def test_a_light_source_widens_the_dark(self):
        view = _view(lit=False, walls=[(10 * G, 0, 10 * G, 10 * G)])
        view["tokens"][0]["sight"]["range"] = 0
        view["lights"] = [{"x": int(6.5 * G), "y": int(5.5 * G), "dim": 30, "bright": 15}]
        mask = vision_mask(view, view["tokens"][:1], (20 * G, 10 * G), (0, 0))
        assert mask.getpixel((int(6.5 * G), int(5.5 * G))) == 255  # inside the torch's radius
        assert mask.getpixel((int(15 * G), int(5.5 * G))) == 0    # past the wall, out of the light
