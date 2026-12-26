"""📸 The movement picture on a screenshot: the token lands on the end square, the wall is marked, the distance said."""
import pytest
from PIL import Image, ImageDraw

from combat.move_on_screenshot import draw_move, main

RED = (200, 0, 0)


def _shot():
    """Squares of 40.5 px; a red token on the one whose top-left pixel is (81, 162)."""
    shot = Image.new("RGB", (405, 324), (120, 120, 120))
    ImageDraw.Draw(shot).ellipse([81, 162, 121, 202], fill=RED)
    return shot


def _reddish(px):
    return px[0] > 150 and px[1] < 60


def test_the_token_is_on_the_end_square_and_faded_on_the_start():
    pic, squares = draw_move(_shot(), "C5 C4 E2", (81, 162), 40.5)
    k = 40 / 40.5
    assert len(squares) == 4 and pic.width == round(405 * k)
    assert _reddish(pic.getpixel((180, 60)))  # the middle of E2, on squares of 40
    assert 50 < pic.getpixel((100, 180))[0] < 150  # C5: the token still shows through the fade
    r, g, b = pic.getpixel((88, 152))  # C4, below its "5": the floor still shows through the gold
    assert 120 < r < 180 and 90 < b < 125


def test_a_path_off_the_picture_is_refused():
    with pytest.raises(ValueError, match="leaves the screenshot"):
        draw_move(_shot(), "C5 C1 D1 D30", (81, 162), 40.5)


def test_main_marks_the_wall_crops_and_prints_the_distance(tmp_path, capsys):
    _shot().save(tmp_path / "shot.png")
    main([str(tmp_path / "shot.png"), str(tmp_path / "out.png"), "--path", "C5 C4 E2", "--at", "81", "162", "--cell",
          "40.5", "--wall", "162", "38", "324", "38", "--wall-label", "North", "--crop", "0", "0", "324", "243"])
    pic = Image.open(tmp_path / "out.png")
    assert pic.size == (320, 240) and "4 squares (20 ft (6 m))" in capsys.readouterr().out
    r, _, b = pic.getpixel((300, 38))
    assert b > 200 and r < 150


def test_a_wall_needs_no_label():
    assert draw_move(_shot(), "C5 D5", (81, 162), 40.5, wall=(0, 10, 40, 10))[1] == [(2, 4), (3, 4)]


def test_the_end_label_can_stand_on_the_left():
    right, left = (draw_move(_shot(), "C5 G5", (81, 162), 40.5, end_left=on)[0] for on in (False, True))
    beside = (285, 183)  # just past G5, where the label stands by default
    assert right.getpixel(beside) != left.getpixel(beside)
