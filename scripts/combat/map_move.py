"""➡️ Movement on a battle map: the start as a ghost, the squares crossed lit up, an arrow, the token at the end (2026-12-25).

Lewis, on a hand-drawn picture of Tarsus sliding across C06: "This is really cool, the arrow and all representation of
movement". map_draw.draw_map(path=...) draws it for any move, written with the map's own labels: "AM75 AM74 AO72".

The token is drawn, and looks, from the END square, wherever Foundry has it now, so a picture made before the token is
moved already shows the new view. Walls are not checked: whoever writes the path decides that the move is legal.
"""
import math
import re

from PIL import Image, ImageDraw

GOLD = (255, 205, 60, 255)


def square(label: str) -> tuple[int, int]:
    """'AM75' -> (38, 74): column and row, counted from 0."""
    m = re.fullmatch(r"([A-Z]+)([1-9]\d*)", label.strip().upper())
    if not m:
        raise ValueError(f"'{label}' is not a square like AM75")
    col = 0
    for ch in m[1]:
        col = col * 26 + ord(ch) - 64
    return col - 1, int(m[2]) - 1


def parse_path(text: str) -> list:
    """Every square of the move, start first. Only the corners are needed: 'H3 D3' fills in the three between."""
    corners = [square(p) for p in re.split(r"[\s,>]+", text.strip()) if p]
    if len(corners) < 2:
        raise ValueError("a move needs a start and an end square")
    squares = corners[:1]
    for (c1, r1) in corners[1:]:
        c0, r0 = squares[-1]
        dc, dr = c1 - c0, r1 - r0
        if dc and dr and abs(dc) != abs(dr):
            raise ValueError("a leg is neither straight nor diagonal; name the square where it turns")
        n = max(abs(dc), abs(dr))
        squares += [(c0 + dc * i // n, r0 + dr * i // n) for i in range(1, n + 1)]
    return squares


def distance(squares: list) -> str:
    """'4 squares (20 ft (6 m))'. Every second diagonal costs double, as in Pathfinder."""
    steps = list(zip(squares, squares[1:]))
    diagonals = sum(a[0] != b[0] and a[1] != b[1] for a, b in steps)
    cost = len(steps) + diagonals // 2
    return f"{cost} square{'' if cost == 1 else 's'} ({cost * 5} ft ({cost * 1.5:g} m))"


def _pads(view: dict) -> tuple[int, int, int]:
    s, g = view["scene"], view["scene"]["grid"]["size"]
    pad = s.get("padding", 0)
    return math.ceil(s["width"] * pad / g) * g, math.ceil(s["height"] * pad / g) * g, g


def _covers(t: dict, view: dict) -> set:
    """The squares a token stands on."""
    px, py, g = _pads(view)
    c, r = round((t["x"] - px) / g), round((t["y"] - py) / g)
    return {(c + i, r + j) for i in range(max(1, int(t["w"]))) for j in range(max(1, int(t["h"])))}


def move_token(view: dict, token: dict, squares: list) -> dict:
    """The view with `token` on the last square. A token on neither end of the path means a wrong path: refused."""
    px, py, g = _pads(view)
    at = (round((token["x"] - px) / g), round((token["y"] - py) / g))
    if at not in (squares[0], squares[-1]):
        raise ValueError(f"{token['name']} is on neither the first nor the last square of that path")
    s = view["scene"]
    if any(c * g >= s["width"] or r * g >= s["height"] for c, r in squares):
        raise ValueError("that path leaves the map")
    c, r = squares[-1]
    there = {**token, "x": px + c * g, "y": py + r * g}
    return {**view, "tokens": [there if t is token else t for t in view["tokens"]]}


def occupied(view: dict, token: dict, squares: list) -> list:
    """The squares of the path, after the first, that another token stands on."""
    others = set().union(*(_covers(t, view) for t in view["tokens"] if t is not token))
    return [sq for sq in squares[1:] if sq in others]


def path_box(squares: list, token: dict, g: int, x0: int = 0, y0: int = 0) -> tuple:
    """The outline of these squares in pixels from (x0, y0), by default the scene's own corner."""
    cols, rows = [c for c, _ in squares], [r for _, r in squares]
    return (min(cols) * g - x0, min(rows) * g - y0,
            int((max(cols) + token["w"]) * g) - x0, int((max(rows) + token["h"]) * g) - y0)


def fade_disc(img, x: int, y: int, size: int, fill: tuple) -> None:
    """A see-through disc. Drawn apart and laid over: ImageDraw on an RGBA picture replaces what is there instead."""
    disc = Image.new("RGBA", (size, size), (*fill[:3], 0))
    ImageDraw.Draw(disc).ellipse([0, 0, size - 1, size - 1], fill=fill)
    img.alpha_composite(disc, (x, y))


def _footprint(sq: tuple, token: dict) -> set:
    """Every square a token covers when its top-left one is `sq`."""
    return {(sq[0] + i, sq[1] + j) for i in range(max(1, int(token["w"]))) for j in range(max(1, int(token["h"])))}


def draw_crossed(img, squares: list, token: dict, g: int, x0: int, y0: int) -> None:
    """Lights every square newly entered, the whole width of a big creature, never the ones it starts on.

    2026-12-26: a 2-square creature's first step overlaps its start, so 20 ft was lit as 5 squares and read as 25 ft."""
    crossed = set().union(*(_footprint(sq, token) for sq in squares[1:])) - _footprint(squares[0], token)
    tile = Image.new("RGBA", (g, g), (*GOLD[:3], 60))
    ImageDraw.Draw(tile).rectangle([0, 0, g - 1, g - 1], outline=(*GOLD[:3], 200), width=max(1, g // 40))
    for c, r in crossed:
        img.alpha_composite(tile, (c * g - x0, r * g - y0))


def step_marks(squares: list, token: dict) -> list:
    """[(square, feet so far)] for each step, on a square at the creature's leading edge, so the count can be read."""
    marks, feet, diagonals = [], 0, 0
    for (c0, r0), (c, r) in zip(squares, squares[1:]):
        diagonal = c != c0 and r != r0
        diagonals += diagonal
        feet += 10 if diagonal and diagonals % 2 == 0 else 5
        marks.append(((c + (max(1, int(token["w"])) - 1) * (c > c0), r + (max(1, int(token["h"])) - 1) * (r > r0)), feet))
    return marks


def draw_steps(draw, squares: list, token: dict, g: int, x0: int, y0: int, font) -> None:
    """The distance so far in the corner of each square: '20 ft', or just '20' where that would cover the arrow."""
    marks = step_marks(squares, token)
    fits = draw.textlength(f"{marks[-1][1]} ft", font=font) + 8 < token["w"] * g / 2 - g * 0.1
    for (c, r), feet in marks:
        x, y, said = c * g - x0 + 2, r * g - y0 + 2, f"{feet} ft" if fits else str(feet)
        box = draw.textbbox((x + 2, y + 1), said, font=font)
        draw.rectangle([x, y, box[2] + 2, box[3] + 2], fill=(0, 0, 0, 255))
        draw.text((x + 2, y + 1), said, font=font, fill=GOLD)


def draw_ghost(img, art, squares: list, token: dict, g: int, x0: int, y0: int) -> tuple:
    """Lights the squares crossed and puts a faded token on the start. Returns the ghost's (label, x, y, size)."""
    draw_crossed(img, squares, token, g, x0, y0)
    w, h = int(token["w"] * g), int(token["h"] * g)
    gx, gy = squares[0][0] * g - x0, squares[0][1] * g - y0
    if art:
        ghost = art.convert("RGBA").resize((w, h))
        if (token.get("scale") or 1) < 0:
            ghost = ghost.transpose(Image.FLIP_LEFT_RIGHT)
        ghost.putalpha(ghost.getchannel("A").point(lambda a: a * 45 // 100))
        img.alpha_composite(ghost, (gx, gy))
    else:
        fade_disc(img, gx, gy, w, (200, 200, 200, 110))
    return f"{(token.get('name') or 'Token').split()[0][:12]} (start)", gx, gy, w


def _cut(points: list, length: float) -> list:
    """The line without its first `length` pixels."""
    for i, (a, b) in enumerate(zip(points, points[1:])):
        seg = math.dist(a, b)
        if length < seg:
            k = length / seg
            return [(a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k), *points[i + 1:]]
        length -= seg
    return points[-1:]


def draw_arrow(draw, squares: list, token: dict, g: int, x0: int, y0: int) -> None:
    """An arrow along the path, from the ghost's edge to the token's, over any token passed on the way."""
    half_w, half_h, head = token["w"] * g / 2, token["h"] * g / 2, g * 0.35
    points = [(c * g - x0 + half_w, r * g - y0 + half_h) for c, r in squares]
    total = sum(math.dist(a, b) for a, b in zip(points, points[1:]))
    end = min(half_w, total / 2)  # a one-square step has no gap between the two tokens, so it starts on the ghost
    start = max(0.0, min(half_w, total - end - head * 1.5))
    line = _cut(_cut(points, start)[::-1], end)  # now from the tip back to the start
    tip = line[0]
    shaft = _cut(line, head * 0.8)
    a = math.atan2(tip[1] - shaft[0][1], tip[0] - shaft[0][0])
    for colour, grow in (((0, 0, 0, 255), max(2, g // 25)), (GOLD, 0)):  # a dark edge keeps it clear on pale floors
        draw.line(shaft, fill=colour, width=max(3, g // 10) + 2 * grow, joint="curve")
        size, tx, ty = head + 2 * grow, tip[0] + grow * math.cos(a), tip[1] + grow * math.sin(a)
        draw.polygon([(tx, ty)] + [(tx - size * math.cos(a + t), ty - size * math.sin(a + t)) for t in (0.5, -0.5)],
                     fill=colour)
