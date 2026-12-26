"""Cut the Virtual Office picture into depth layers for its 2.5D view.

Each layer is the picture itself, kept only inside polygons drawn on the art's own 1672 x 941
pixels (the edges feathered a little), saved as WebP with alpha next to the art. The back layer
is the whole picture, so nothing behind a layer is ever a hole. Run once after the art changes:

    .venv\\Scripts\\python.exe scripts\\office_depth_layers.py [--debug out.png]
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
DESIGN = ROOT / "frontend" / "public" / "assets" / "studio" / "design"
ART = DESIGN / "office-scene-v2.webp"
SIZE = (1672, 941)
FEATHER = 2.0

Poly = list[tuple[float, float]]


def ellipse(cx: float, cy: float, rx: float, ry: float, n: int = 48) -> Poly:
    return [
        (cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n))
        for i in range(n)
    ]


def rect(x0: float, y0: float, x1: float, y1: float) -> Poly:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


LAYERS: dict[str, list[Poly]] = {
    # (b) the upper level: the owner's cabin, the meeting room and the balcony slab under them.
    "upper": [
        [(78, 22), (640, 18), (652, 60), (650, 262), (640, 300), (70, 300), (70, 60)],
        [(1080, 22), (1598, 22), (1612, 60), (1612, 300), (1075, 300), (1075, 60)],
        rect(0, 250, 1672, 302),
        ellipse(668, 205, 52, 75),
        ellipse(1020, 205, 55, 75),
    ],
    # (c) the globe, its holo panels and the pedestal.
    "core": [
        ellipse(840, 440, 192, 190),
        rect(622, 415, 1058, 575),
        ellipse(845, 662, 205, 48),
        rect(668, 600, 1022, 668),
    ],
    # (d) the two middle cabins.
    "middle": [
        [
            (30, 296),
            (618, 292),
            (642, 330),
            (642, 560),
            (622, 580),
            (28, 580),
            (14, 545),
            (14, 330),
        ],
        [
            (1056, 292),
            (1640, 296),
            (1660, 330),
            (1660, 545),
            (1645, 580),
            (1052, 580),
            (1036, 560),
            (1036, 330),
        ],
    ],
    # (e) the lounge and the floor in front of the globe.
    "floor": [
        [(612, 712), (1070, 712), (1140, 760), (1150, 941), (530, 941), (540, 760)],
    ],
    # (f) the two front cabins.
    "front": [
        [(20, 575), (618, 572), (640, 610), (640, 905), (612, 925), (20, 925), (0, 880), (0, 610)],
        [
            (1052, 572),
            (1650, 575),
            (1672, 610),
            (1672, 880),
            (1650, 925),
            (1062, 925),
            (1040, 905),
            (1040, 610),
        ],
    ],
    # (g) the potted plants at the edges, nearest of all.
    "edge": [
        rect(0, 0, 128, 262),
        rect(1542, 0, 1672, 268),
        rect(0, 360, 146, 560),
        rect(1526, 362, 1672, 560),
        rect(0, 662, 170, 910),
        rect(1552, 700, 1672, 910),
    ],
}

TINT = {
    "upper": (255, 170, 60),
    "core": (0, 220, 255),
    "middle": (120, 255, 120),
    "floor": (255, 80, 200),
    "front": (255, 255, 0),
    "edge": (255, 60, 60),
}


def mask(polys: list[Poly]) -> Image.Image:
    m = Image.new("L", SIZE, 0)
    draw = ImageDraw.Draw(m)
    for p in polys:
        draw.polygon(p, fill=255)
    return m.filter(ImageFilter.GaussianBlur(FEATHER))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--debug", type=Path, help="also save a tinted check of every cut")
    args = parser.parse_args()
    art = Image.open(ART).convert("RGBA")
    if art.size != SIZE:
        raise SystemExit(f"the art is {art.size}, the polygons are for {SIZE}")
    check = art.copy()
    for name, polys in LAYERS.items():
        m = mask(polys)
        layer = art.copy()
        layer.putalpha(m)
        out = DESIGN / f"office-depth-{name}.webp"
        layer.save(out, "WEBP", quality=88, method=6)
        sys.stdout.write(f"{out.name}: {out.stat().st_size // 1024} KB\n")
        if args.debug:
            tint = Image.new("RGBA", SIZE, (*TINT[name], 0))
            tint.putalpha(m.point(lambda v: v * 70 // 255))
            check = Image.alpha_composite(check, tint)
    if args.debug:
        check.convert("RGB").save(args.debug)


if __name__ == "__main__":
    main()
