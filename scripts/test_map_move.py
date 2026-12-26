"""➡️ Movement on a map: path labels, the token at the end square, the ghost and arrow, and the post_map_once step."""
import io

import pytest
from PIL import Image

from combat import map_move as mm
from combat.map_draw import draw_map
from combat.post_map_once import run
from test_map_command import G, _token, _view

CONFIG = {"group_id": -100, "topic_pairs": [{"code": "C06", "pbp_topic_ids": [40585], "combat_topic_id": 137075}]}


def _picture(view, path, fetch=lambda src: None):
    squares = mm.parse_path(path)
    after = mm.move_token(view, view["tokens"][0], squares)
    return Image.open(io.BytesIO(draw_map(after, fetch, "Zerius", margin=20, max_side=5000, path=squares)))


def _is_gold(px):
    return px[0] > 200 and px[1] > 150 and px[2] < 130


def test_a_path_fills_in_the_squares_between_its_corners():
    assert mm.parse_path("AM75 AI75") == [(38, 74), (37, 74), (36, 74), (35, 74), (34, 74)]
    assert mm.parse_path("a1 > c1, D2") == [(0, 0), (1, 0), (2, 0), (3, 1)]


@pytest.mark.parametrize("bad", ["", "A1", "A1 B0", "A1 75", "A1 C2"])
def test_a_path_that_makes_no_sense_is_refused(bad):
    with pytest.raises(ValueError):
        mm.parse_path(bad)


@pytest.mark.parametrize("path, said", [("A1 B1", "1 square (5 ft (1.5 m))"), ("AM75 AI75", "4 squares (20 ft (6 m))"),
                                        ("AM75 AM74 AO72", "4 squares (20 ft (6 m))"),
                                        ("A1 C3", "3 squares (15 ft (4.5 m))")])
def test_distance_counts_every_second_diagonal_twice(path, said):
    assert mm.distance(mm.parse_path(path)) == said


def test_the_token_goes_to_the_end_and_the_foundry_view_is_untouched():
    view = _view(tokens=[_token("Zerius", 7, 2, party=True), _token("Ogre", 5, 2)])
    view["scene"]["padding"] = 0.25  # Foundry counts token positions from the padded canvas corner
    for t in view["tokens"]:
        t["x"] += 5 * G
        t["y"] += 3 * G
    zerius, squares = view["tokens"][0], mm.parse_path("H3 D3")
    after = mm.move_token(view, zerius, squares)
    assert (after["tokens"][0]["x"], after["tokens"][0]["y"]) == (8 * G, 5 * G) and zerius["x"] == 12 * G
    assert mm.occupied(view, zerius, squares) == [(5, 2)]
    assert mm.move_token(after, after["tokens"][0], squares)["tokens"] == after["tokens"]  # already moved in Foundry


def test_a_path_that_is_not_this_tokens_or_leaves_the_map_is_refused():
    view = _view(tokens=[_token("Zerius", 7, 2, party=True)])
    with pytest.raises(ValueError, match="neither the first nor the last"):
        mm.move_token(view, view["tokens"][0], mm.parse_path("A1 D1"))
    with pytest.raises(ValueError, match="leaves the map"):
        mm.move_token(view, view["tokens"][0], mm.parse_path("H3 H30"))


def test_the_arrow_runs_between_start_and_end():
    pic = _picture(_view(tokens=[_token("Zerius", 7, 2, party=True)]), "H3 D3")
    frame = pic.width - 20 * G  # the letters' strip; the whole lit map is in the picture
    row = [_is_gold(pic.getpixel((int(frame + (c + 0.5) * G), int(frame + 2.5 * G)))) for c in range(20)]
    assert [c for c, gold in enumerate(row) if gold] == [4, 5, 6]


def test_a_name_keeps_off_the_arrow():
    """2026-12-25: the Red Flame's name, just above the path, covered the arrowhead."""
    pic = _picture(_view(tokens=[_token("Zerius", 7, 2, party=True), _token("Flame", 5, 1)]), "H3 D3")
    frame = pic.width - 20 * G
    assert _is_gold(pic.getpixel((int(frame + 5.5 * G), int(frame + 2.5 * G))))
    above = [pic.getpixel((int(frame + 5.5 * G) + d, int(frame + 2 * G) + 6)) for d in range(0, 16)]
    assert min(sum(p) for p in above) > 60  # no black name plate at the top of F3, right of its "10"


def test_the_way_stays_in_the_picture_behind_the_viewers_back():
    zerius = _token("Zerius", 4, 1, party=True)
    still = {**zerius, "y": 7 * G, "sight": {"enabled": True, "range": 0, "angle": 160}, "rotation": 0}
    alone = Image.open(io.BytesIO(draw_map(_view(tokens=[still]), lambda s: None, "Zerius", margin=20, max_side=5000)))
    moved = _picture(_view(tokens=[{**still, "y": G}]), "E2 E8")
    assert moved.height > alone.height


def test_art_flips_for_the_ghost_and_a_one_square_step_still_has_an_arrow():
    art = Image.new("RGBA", (10, 10), (0, 0, 255, 255))
    zerius = {**_token("Zerius", 7, 2, party=True), "img": "a", "scale": -1}
    pic = _picture(_view(tokens=[zerius]), "H3 G3", lambda src: art if src else None).convert("RGB")
    assert any(_is_gold(p) for p in pic.get_flattened_data())


def test_cutting_more_than_the_line_leaves_its_last_point():
    assert mm._cut([(0, 0), (3, 0), (3, 4)], 5) == [(3, 2), (3, 4)]
    assert mm._cut([(0, 0), (3, 0)], 9) == [(3, 0)]


def test_the_map_keeps_the_last_column_and_row_the_viewer_sees():
    pic = Image.open(io.BytesIO(draw_map(_view(tokens=[_token("Zerius", 10, 5, party=True)]), lambda s: None, "Zerius",
                                         margin=20, max_side=5000)))
    assert pic.width - pic.height == 10 * G and pic.width > 20 * G


def _run(path, tmp_path, tokens):
    seen = []

    def draw(view, name, squares=()):
        seen.append((view["tokens"][0]["x"] // G, squares))
        return b"picture"
    ok = run(CONFIG, "preview", "C06", "Zerius", scene=lambda code: (_view(tokens=tokens), ""), draw=draw,
             out=str(tmp_path / "map.jpg"), path=path)
    return ok, seen


def test_preview_draws_the_move_and_warns_of_a_token_in_the_way(tmp_path, capsys):
    ok, seen = _run("H3 E3", tmp_path, [_token("Zerius", 7, 2, party=True), _token("Ogre", 5, 2)])
    out = capsys.readouterr().out
    assert ok and seen == [(4, [(7, 2), (6, 2), (5, 2), (4, 2)])]
    assert "3 squares (15 ft (4.5 m))" in out and "stands on F3" in out


def test_preview_says_what_is_wrong_with_a_path_and_draws_nothing(tmp_path, capsys):
    assert _run("A1 D1", tmp_path, [_token("Zerius", 7, 2, party=True)]) == (False, [])
    assert "neither the first nor the last" in capsys.readouterr().out


def test_a_big_creature_lights_only_the_squares_it_newly_enters():
    """2026-12-26: the Red Flame, 2 squares wide, slid 20 ft but 5 rows were lit, so it read as 25 ft."""
    img = Image.new("RGBA", (6 * G, 8 * G), (0, 0, 0, 255))
    mm.draw_crossed(img, mm.parse_path("B6 B2"), {"w": 2, "h": 2}, G, 0, 0)
    lit = {(c, r) for c in range(6) for r in range(8) if img.getpixel((c * G + G // 2, r * G + G // 2))[0] > 30}
    assert lit == {(c, r) for c in (1, 2) for r in (1, 2, 3, 4)}


@pytest.mark.parametrize("path, size, marks", [
    ("B6 B2", 2, [((1, 4), 5), ((1, 3), 10), ((1, 2), 15), ((1, 1), 20)]),
    ("A1 C3", 1, [((1, 1), 5), ((2, 2), 15)]),
    ("A1 C1", 2, [((2, 0), 5), ((3, 0), 10)])])
def test_the_steps_are_counted_at_the_leading_edge(path, size, marks):
    assert mm.step_marks(mm.parse_path(path), {"w": size, "h": size}) == marks
