"""Where a poster text block goes on a shot, and what colour it is.

The rules, in the order they bite:

1. The text sits in the photo's free area: a block is tried top-centre under the logo, then
   beside the model on the left or the right, at a few heights, large and compact. Each try is
   scored by how much of it covers the person's head zone (very heavy), the rest of the person
   (heavy), and a busy part of the photo (light). The best one wins, with a small lean towards
   the top-centre of the reference posters.
2. If even the best place would cover the head, the shot gets no words, only the logo.
3. Instagram Reels and Shorts keep their buttons and caption at the bottom (about 20 %) and down
   the right edge, so text stays out of both.
4. The ink is chosen by measuring the photo behind the block: deep maroon on light, gold and
   cream on dark. If neither reaches a readable contrast, a soft scrim in the opposite tone is
   added behind the block - only then.

Everything here is plain geometry on a small copy of the shot's middle frame; no model is asked.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from PIL import Image, ImageFilter, ImageStat

from aos.adapters.media import reel_text
from aos.adapters.media.canvas import RGB
from aos.adapters.media.motion_plan import HEIGHT, WIDTH, Shot
from aos.adapters.media.motion_regions import Box, Regions

GRID = 10
"""Analysis pixels are this many frame pixels wide."""
MARGIN_X = 64
BOTTOM_LIMIT = round(HEIGHT * 0.80)
BUTTON_EDGE = WIDTH - 140
"""Below this height the right edge is the platform's button column."""
BUTTONS_FROM = 900
LOGO_TOP, LOGO_BOX = 180, (380, 140)
LOGO_SHRINK = 0.62
"""The smaller logo used when the full-size one would meet the model's head."""
HEAD_SHARE = 0.24
"""How much of the person's height, from the top, is the head and hair zone."""
HEAD_WIDTH = 0.64
MIN_CONTRAST = 4.5
LIGHT_INK = 0.35
"""Ink brighter than this (relative luminance) counts as a light tone."""
MAX_BODY_NOTE = 0.5
BODY_TRIM = 0.12
"""Share of the person box trimmed off each side to get the garment zone."""
MAX_HEAD_COVER = 0.02
"""A block covering more than this share of its own area with the head is dropped."""
DARK_DEFAULT, GOLD_DEFAULT, CREAM = (122, 16, 32), (232, 193, 112), (255, 243, 214)
SIDE_WIDTH, CENTRE_WIDTH = 470, 900
HEIGHTS = (None, 560, 800, 1050)
"""Top of the block: None is just under the logo."""


@dataclass(frozen=True)
class Zones:
    """What must stay clear on a shot, in frame pixels."""

    head: Box | None
    body: Box | None


@dataclass(frozen=True)
class Look:
    """A measured picture of one shot's middle frame."""

    luminance: Image.Image
    """Linear-light brightness (0-255) on the analysis grid."""
    edges: Image.Image
    zones: Zones


@dataclass(frozen=True)
class Placement:
    block: reel_text.Block | None
    at: tuple[int, int] = (0, 0)
    anchor: str = ""
    ink: RGB = DARK_DEFAULT
    accent: RGB = DARK_DEFAULT
    contrast: float = 0.0
    scrim: bool = False
    logo_at: tuple[int, int] = (0, 0)
    logo_size: tuple[int, int] = LOGO_BOX
    logo_anchor: str = "centre"
    head_cover: float = 0.0
    body_cover: float = 0.0
    note: str = ""

    @property
    def box(self) -> Box | None:
        if self.block is None:
            return None
        return (
            float(self.at[0]),
            float(self.at[1]),
            float(self.at[0] + self.block.width),
            float(self.at[1] + self.block.height),
        )


# --- looking at the shot -------------------------------------------------------------------


def look(shot: Shot, photo: Image.Image, regions: Regions, *, person: bool) -> Look:
    """The shot's middle frame on a small grid, and the zones to keep clear."""
    middle = tuple((a + b) / 2 for a, b in zip(shot.start, shot.end, strict=True))
    small = _window(photo, middle)
    lum = small.convert("L").point(_LINEAR)
    edges = small.convert("L").filter(ImageFilter.FIND_EDGES)
    views = (shot.start, middle, shot.end)
    return Look(lum, edges, _zones(regions.subject, views, person=person))


def _window(photo: Image.Image, view: Box) -> Image.Image:
    cols, rows = WIDTH // GRID, HEIGHT // GRID
    out = Image.new("RGB", (cols, rows), (128, 128, 128))
    x0, y0, x1, y1 = view
    scale = cols / (x1 - x0)
    inside = (max(0.0, x0), max(0.0, y0), min(float(photo.width), x1), min(float(photo.height), y1))
    if inside[2] - inside[0] < 1 or inside[3] - inside[1] < 1:
        return out
    size = (
        max(1, round((inside[2] - inside[0]) * scale)),
        max(1, round((inside[3] - inside[1]) * scale)),
    )
    piece = photo.convert("RGB").resize(size, Image.Resampling.BOX, box=inside)
    out.paste(piece, (round((inside[0] - x0) * scale), round((inside[1] - y0) * scale)))
    return out


def _zones(subject: Box, views: tuple[Box, ...], *, person: bool) -> Zones:
    heads: list[Box] = []
    bodies: list[Box] = []
    for view in views:
        k = WIDTH / (view[2] - view[0])
        x0, y0, x1, y1 = subject
        box = ((x0 - view[0]) * k, (y0 - view[1]) * k, (x1 - view[0]) * k, (y1 - view[1]) * k)
        trim = (box[2] - box[0]) * BODY_TRIM  # the person box is loose: the garment is its core
        bodies.append((box[0] + trim, box[1], box[2] - trim, box[3]))
        if person:
            width, height = box[2] - box[0], box[3] - box[1]
            cx = (box[0] + box[2]) / 2
            heads.append(
                (
                    cx - width * HEAD_WIDTH / 2,
                    box[1],
                    cx + width * HEAD_WIDTH / 2,
                    box[1] + height * HEAD_SHARE,
                )
            )
    return Zones(_clip(_union(heads)) if heads else None, _clip(_union(bodies)))


def _union(boxes: list[Box]) -> Box:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _clip(box: Box) -> Box | None:
    clipped = (
        max(0.0, box[0]),
        max(0.0, box[1]),
        min(float(WIDTH), box[2]),
        min(float(HEIGHT), box[3]),
    )
    return clipped if clipped[2] > clipped[0] and clipped[3] > clipped[1] else None


def head_zone(look_: Look) -> Box | None:
    return look_.zones.head


# --- placing ---------------------------------------------------------------------------------


def place(  # noqa: PLR0913 - the words, the shot's look and the palette
    seen: Look,
    headline: str,
    tagline: str,
    dark: RGB = DARK_DEFAULT,
    gold: RGB = GOLD_DEFAULT,
    *,
    logo_size: tuple[int, int] = LOGO_BOX,
) -> Placement:
    """The logo's corner, the block's spot and size, its ink, and whether it needs a scrim."""
    logo_at, logo_size, logo_anchor = _logo_spot(seen, logo_size)
    logo = Placement(None, logo_at=logo_at, logo_size=logo_size, logo_anchor=logo_anchor)
    if not headline.strip():
        return logo
    under = LOGO_TOP + logo_size[1] + 44
    best: tuple[float, Placement] | None = None
    for compact in (False, True):
        for anchor in ("centre", "left", "right"):
            block = reel_text.measure(
                headline,
                tagline,
                (CENTRE_WIDTH if anchor == "centre" else SIDE_WIDTH) * (0.8 if compact else 1.0),
                0.8 if compact else 1.0,
            )
            for height in HEIGHTS:
                y = under if height is None else height
                spot = _spot(anchor, block, y)
                if spot is None:
                    continue
                score, head, body = _score(
                    seen, (*spot, spot[0] + block.width, spot[1] + block.height)
                )
                score += (
                    (0.4 if compact else 0.0) + (0.05 if anchor != "centre" else 0.0) + y * 0.00012
                )
                if best is None or score < best[0]:
                    best = (score, Placement(block, spot, anchor, head_cover=head, body_cover=body))
    if best is None or best[1].head_cover > MAX_HEAD_COVER:
        covered = "the model's face" if best else "no free area"
        return Placement(
            None,
            logo_at=logo_at,
            logo_size=logo_size,
            logo_anchor=logo_anchor,
            note=f"words dropped: {covered}",
        )
    return _inked(best[1], seen, (dark, gold), logo)


def _spot(anchor: str, block: reel_text.Block, y: int) -> tuple[int, int] | None:
    if anchor == "centre":
        x = (WIDTH - block.width) // 2
    elif anchor == "left":
        x = MARGIN_X
    else:
        reach = BUTTON_EDGE if y + block.height > BUTTONS_FROM else WIDTH - MARGIN_X
        x = reach - block.width
    right = x + block.width
    limit = BUTTON_EDGE if y + block.height > BUTTONS_FROM else WIDTH - MARGIN_X
    if x < MARGIN_X or right > limit or y + block.height > BOTTOM_LIMIT:
        return None
    return (x, y)


def _score(seen: Look, box: Box) -> tuple[float, float, float]:
    head = _share(box, seen.zones.head)
    body = _share(box, seen.zones.body)
    busy = _mean(seen.edges, box) / 255
    return head * 14 + body * 8 + busy * 6, head, body


def _share(box: Box, zone: Box | None) -> float:
    """The part of `box` that lies inside `zone`."""
    if zone is None:
        return 0.0
    w = min(box[2], zone[2]) - max(box[0], zone[0])
    h = min(box[3], zone[3]) - max(box[1], zone[1])
    area = (box[2] - box[0]) * (box[3] - box[1])
    return max(0.0, w) * max(0.0, h) / area if area else 0.0


def _logo_spot(seen: Look, size: tuple[int, int]) -> tuple[tuple[int, int], tuple[int, int], str]:
    """Top-centre like the posters; where the model's head is there, a top corner, and a smaller
    logo if the full size still meets the head. Returns (corner, size, which)."""
    scored = []
    for shrink in (1.0, LOGO_SHRINK):
        wide, tall = round(size[0] * shrink), round(size[1] * shrink)
        options = (
            ("centre", (WIDTH - wide) // 2),
            ("left", MARGIN_X),
            ("right", WIDTH - MARGIN_X - wide),
        )
        for name, x in options:
            box = (float(x), float(LOGO_TOP), float(x + wide), float(LOGO_TOP + tall))
            cost = _share(box, seen.zones.head) * 10 + _share(box, seen.zones.body)
            scored.append((round(cost, 3), shrink < 1.0, name != "centre", name, x, (wide, tall)))
    *_, name, x, final = min(scored)
    return (x, LOGO_TOP), final, name


# --- colour ----------------------------------------------------------------------------------


def _inked(chosen: Placement, seen: Look, colours: tuple[RGB, RGB], logo: Placement) -> Placement:
    """The ink for the measured background; a scrim when neither tone reaches MIN_CONTRAST."""
    dark, gold = colours
    box = chosen.box
    assert box is not None  # noqa: S101 - a block was placed
    mean, spread = _stats(seen.luminance, box)
    light_spots = min(1.0, mean + spread * 0.5)  # the bright patches are what hurt dark ink
    dark_spots = max(0.0, mean - spread * 0.5)  # and the dark patches what hurt light ink
    on_dark = reel_text.contrast(dark, light_spots)
    on_gold = reel_text.contrast(gold, dark_spots)
    on_cream = reel_text.contrast(CREAM, dark_spots)
    if on_dark >= max(on_gold, on_cream):
        ink, accent, ratio, behind = dark, dark, on_dark, light_spots
    else:
        ink, ratio = (gold, on_gold) if on_gold >= MIN_CONTRAST else (CREAM, on_cream)
        accent, behind = gold, dark_spots
    scrim = ratio < MIN_CONTRAST
    if scrim:  # a half-strength scrim in the opposite tone moves the background towards it
        target = 0.0 if reel_text.luminance(ink) > LIGHT_INK else 0.9
        ratio = reel_text.contrast(ink, behind * 0.45 + target * 0.55)
    note = "words sit over the garment" if chosen.body_cover >= MAX_BODY_NOTE else ""
    return replace(
        chosen,
        ink=ink,
        accent=accent,
        contrast=ratio,
        scrim=scrim,
        logo_at=logo.logo_at,
        logo_size=logo.logo_size,
        logo_anchor=logo.logo_anchor,
        note=note,
    )


def _stats(luminance: Image.Image, box: Box) -> tuple[float, float]:
    stat = ImageStat.Stat(luminance.crop(_cells(box, luminance.size)))
    return stat.mean[0] / 255, stat.stddev[0] / 255


def _mean(image: Image.Image, box: Box) -> float:
    return float(ImageStat.Stat(image.crop(_cells(box, image.size))).mean[0])


def _cells(box: Box, size: tuple[int, int]) -> tuple[int, int, int, int]:
    x0, y0 = max(0, int(box[0] // GRID)), max(0, int(box[1] // GRID))
    x1, y1 = min(size[0], int(box[2] // GRID) + 1), min(size[1], int(box[3] // GRID) + 1)
    return (x0, y0, max(x0 + 1, x1), max(y0 + 1, y1))


_LINEAR = [round(255 * (v / 255) ** 2.2) for v in range(256)]
"""Gamma 2.2 as a lookup, so averaging brightness is averaging light."""
