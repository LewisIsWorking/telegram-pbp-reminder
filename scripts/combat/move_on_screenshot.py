"""📸 A move drawn on a Foundry screenshot, in the style of map_move.py, for when post-map.yml cannot run (2026-12-25).

    python -m combat.move_on_screenshot shot.png out.jpg --path "AM75 AM74 AO72" --at 589 505.5 --cell 73.75 \\
        [--size 1] [--wall 737 255 1100 255 --wall-label "Mirrored north wall"] [--crop 180 0 1100 680] [--end-left]

--at is the top-left pixel of the start square, --cell the pixel size of one square, --size the creature's width in
squares. Every pixel number is read off the screenshot itself. Prints the distance. Posts nothing.
"""
import argparse

from PIL import Image, ImageDraw

from combat.map_draw import _font
from combat.map_move import distance, draw_arrow, draw_crossed, draw_steps, fade_disc, parse_path

WALL = (110, 225, 255, 255)


def _label(draw, text: str, x: float, y: float, font, fill=(255, 255, 255, 255)) -> None:
    box = draw.textbbox((x, y), text, font=font)
    draw.rectangle([box[0] - 3, box[1] - 2, box[2] + 3, box[3] + 2], fill=(0, 0, 0, 255))
    draw.text((x, y), text, font=font, fill=fill)


def draw_move(shot, path: str, at, cell: float, size: int = 1, wall=None, wall_label: str = "", crop=None,
              end_left: bool = False):
    """(the picture, the squares of the move)."""
    squares = parse_path(path)
    g = max(1, round(cell))  # map_move draws on whole pixels, so the picture is scaled until a square is one
    k = g / cell
    img = shot.convert("RGBA").resize((round(shot.width * k), round(shot.height * k)))
    left, top = round(at[0] * k), round(at[1] * k)
    x0, y0 = squares[0][0] * g - left, squares[0][1] * g - top
    token, side = {"w": size, "h": size}, size * g
    art = img.crop((left, top, left + side, top + side))
    if any(c * g < x0 or r * g < y0 or c * g - x0 + side > img.width or r * g - y0 + side > img.height for c, r in squares):
        raise ValueError("that path leaves the screenshot; check --at and --cell, or take a wider one")
    draw_crossed(img, squares, token, g, x0, y0)
    fade_disc(img, left, top, side, (8, 8, 10, 140))  # the token left behind
    ex, ey = squares[-1][0] * g - x0, squares[-1][1] * g - y0
    disc = Image.new("L", art.size, 0)
    ImageDraw.Draw(disc).ellipse([0, 0, side - 1, side - 1], fill=255)
    img.paste(art, (ex, ey), disc)
    draw, font = ImageDraw.Draw(img), _font(max(11, g // 4))
    if wall:
        x1, y1, x2, y2 = (v * k for v in wall)
        draw.line([x1, y1, x2, y2], fill=WALL, width=max(3, g // 14))
        if wall_label:
            _label(draw, wall_label, min(x1, x2) + g / 2, min(y1, y2) - font.size * 2, font, WALL)
    draw_arrow(draw, squares, token, g, x0, y0)
    draw_steps(draw, squares, token, g, x0, y0, _font(max(9, g // 5)))
    names = path.upper().replace(",", " ").replace(">", " ").split()
    _label(draw, f"Start {names[0]}", left + side + 6, top + side / 2, font)
    end = f"End {names[-1]}"
    _label(draw, end, ex - draw.textlength(end, font=font) - 8 if end_left else ex + side + 6, ey + side / 2, font)
    if crop:
        img = img.crop(tuple(round(v * k) for v in crop))
    return img.convert("RGB"), squares


def main(argv=None) -> None:
    a = argparse.ArgumentParser()
    a.add_argument("src")
    a.add_argument("out")
    a.add_argument("--path", required=True)
    a.add_argument("--at", nargs=2, type=float, required=True)
    a.add_argument("--cell", type=float, required=True)
    a.add_argument("--size", type=int, default=1)
    a.add_argument("--wall", nargs=4, type=float)
    a.add_argument("--wall-label", default="")
    a.add_argument("--crop", nargs=4, type=float)
    a.add_argument("--end-left", action="store_true", help="the End label on the left, when someone stands on the right")
    o = a.parse_args(argv)
    picture, squares = draw_move(Image.open(o.src), o.path, o.at, o.cell, o.size, o.wall, o.wall_label, o.crop,
                                 o.end_left)
    picture.save(o.out, quality=90)
    print(f"move_on_screenshot: the move is {distance(squares)}")


if __name__ == "__main__":  # pragma: no cover
    main()
