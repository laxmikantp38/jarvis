"""The poster look: the model photo on the left, a festive brand column on the right.

Made for the feed of an ethnic-wear shop: the real product photo fades softly
into a cream (light) or deep-maroon (dark) panel, and the panel carries, top to
bottom and centred, the brand's own logo, its tagline in spaced capitals, a thin
ornament, a two-line serif italic headline, a line of copy, a "Shop now" pill
and up to three value points. Every colour comes from the brand kit.

A photo that is not a model shot (too small, square, or a packshot on white)
is shown as a framed card instead, because a stretched or cut-off garment looks
worse than an honest product card.
"""

from __future__ import annotations

from PIL import Image, ImageOps

from aos.adapters.media import poster_pieces as parts
from aos.adapters.media.canvas import drop_shadow, rounded, site_host
from aos.adapters.media.poster_pieces import Colours, Column, Piece
from aos.ports.media import BrandKit, PostDesign

PHOTO_SHARE = 0.6
"""The photo owns this much of the width; the fade and the column share the rest."""
COLUMN = (0.585, 0.965)
"""Left and right edges of the text column, as shares of the width."""
MIN_PHOTO_SIDE = 560
MODEL_ASPECT = 1.15
"""A model shot is at least this much taller than wide."""
WHITE = 235
WHITE_EDGE = 0.8
"""Share of near-white border pixels that marks a packshot on a white sweep."""
MAX_POINTS = 3
SMALLEST_SCALE = 0.6
BASE_WIDTH = 1080
STORY_RATIO = 1.7
"""Taller than this (1080x1920 is 1.78) is a story."""
STORY_SAFE = 250 / 1920
"""A story keeps about 250 px clear at the top and bottom, where Instagram draws its own UI."""


def poster(
    photo: Image.Image, design: PostDesign, kit: BrandKit, size: tuple[int, int]
) -> Image.Image:
    colours = Colours.of(kit, design.tone)
    page = _backdrop(size, colours)
    split = round(size[0] * PHOTO_SHARE)
    if is_model_shot(photo):
        _place_photo(page, photo, split, colours)
    else:
        _place_card(page, photo, split)
    _draw_column(page, design, kit, colours)
    return page


def is_model_shot(photo: Image.Image) -> bool:
    """Big enough, clearly portrait, and not a garment alone on a white sweep."""
    if min(photo.size) < MIN_PHOTO_SIDE or photo.height < photo.width * MODEL_ASPECT:
        return False
    small = photo.convert("L").resize((64, 64))
    edges = [
        small.crop(box) for box in ((0, 0, 64, 1), (0, 63, 64, 64), (0, 0, 1, 64), (63, 0, 64, 64))
    ]
    white = sum(sum(edge.histogram()[WHITE + 1 :]) for edge in edges)
    return white < 4 * 64 * WHITE_EDGE


# --- the photo half ----------------------------------------------------------------


def _backdrop(size: tuple[int, int], colours: Colours) -> Image.Image:
    """The panel colour with a soft glow behind the column, so it is never a flat fill."""
    width, height = size
    page = Image.new("RGBA", size, (*colours.panel, 255))
    glow = (round(width * 0.75), round(height * 0.95))
    strength = 150 if colours.dark else 210
    halo = ImageOps.invert(Image.radial_gradient("L")).resize(glow)
    layer = Image.new("RGBA", glow, (*colours.glow, 255))
    layer.putalpha(halo.point(lambda value: value * strength // 255))
    page.alpha_composite(
        layer, (round(width * 0.79) - glow[0] // 2, round(height * 0.42) - glow[1] // 2)
    )
    return page


def _ramp(size: tuple[int, int], start: int, end: int) -> Image.Image:
    """An alpha mask: opaque left of `start`, easing to clear at `end`."""
    width, height = size
    row = Image.new("L", (width, 1), 0)
    for x in range(width):
        t = min(1.0, max(0.0, (x - start) / max(1, end - start)))
        row.putpixel((x, 0), round(255 * (1 - t * t * (3 - 2 * t))))
    return row.resize((width, height))


def _place_photo(page: Image.Image, photo: Image.Image, split: int, colours: Colours) -> None:
    """The model at full height, a little left of centre, fading into the panel - no edge."""
    width, height = page.size
    reach = split + round(width * 0.05)
    scale = max(reach / photo.width, height / photo.height)
    scaled = photo.resize(
        (round(photo.width * scale), round(photo.height * scale)), Image.Resampling.LANCZOS
    )
    left = min(0, max(round(width * 0.3 - scaled.width / 2), reach - scaled.width))
    top = round((height - scaled.height) * 0.12)
    layer = Image.new("RGBA", page.size, (0, 0, 0, 0))
    layer.paste(scaled.convert("RGBA"), (left, top))
    layer.putalpha(_ramp(page.size, split - round(width * 0.17), reach))
    page.alpha_composite(layer)
    if colours.dark:  # a whisper of the panel over the photo's far side, so the seam melts
        veil = Image.new("RGBA", page.size, (*colours.panel, 255))
        reach_in = ImageOps.invert(_ramp(page.size, split - round(width * 0.3), reach))
        veil.putalpha(reach_in.point(lambda value: value * 70 // 255))
        page.alpha_composite(veil)


def _place_card(page: Image.Image, photo: Image.Image, split: int) -> None:
    """A product that is not a model shot: framed whole on the panel, never stretched."""
    width, height = page.size
    room_w, room_h = split - round(width * 0.1), height - round(height * 0.16)
    scale = min(room_w / photo.width, room_h / photo.height, 1.6)
    card_w, card_h = round(photo.width * scale), round(photo.height * scale)
    x, y = (split - card_w) // 2 + round(width * 0.02), (height - card_h) // 2
    drop_shadow(page, (x, y + 16, x + card_w, y + card_h + 16), 26, 24, 80)
    card = photo.resize((card_w, card_h), Image.Resampling.LANCZOS)
    page.alpha_composite(rounded(card, 26), (x, y))


# --- the column ----------------------------------------------------------------------


def _draw_column(page: Image.Image, design: PostDesign, kit: BrandKit, colours: Colours) -> None:
    """Build the stack at the largest scale that fits, then spread the air and centre it."""
    width, height = page.size
    safe = round(height * STORY_SAFE) if height > width * STORY_RATIO else 0
    room = height - round(height * 0.11) - 2 * safe
    scale = min(1.0, width / BASE_WIDTH)
    while True:
        col = Column(round(width * COLUMN[0]), round(width * COLUMN[1]), scale, colours)
        pieces = _pieces(design, kit, col)
        if _total(pieces) <= room or scale <= SMALLEST_SCALE:
            break
        scale -= 0.05
    spare = max(0, room - _total(pieces))
    air = sum(piece.gap for piece in pieces[:-1]) or 1
    stretch = min(1.6, 1 + spare * 0.6 / air)
    gaps = [round(piece.gap * stretch) for piece in pieces]
    total = sum(piece.height for piece in pieces) + sum(gaps[:-1])
    y = max(round(height * 0.05), safe + round((height - 2 * safe - total) * 0.48))
    for piece, gap in zip(pieces, gaps, strict=True):
        piece.draw(page, y)
        y += piece.height + gap


def _total(pieces: list[Piece]) -> int:
    return sum(piece.height for piece in pieces) + sum(piece.gap for piece in pieces[:-1])


def _pieces(design: PostDesign, kit: BrandKit, col: Column) -> list[Piece]:
    pieces = [parts.logo(kit, col)]
    if kit.tagline:
        pieces.append(parts.tagline(kit.tagline, col))
    pieces += [parts.ornament(col), parts.headline(design.headline, col)]
    if design.subline.strip():
        pieces.append(parts.subline(design.subline, col))
    pieces.append(parts.pill(design.cta or f"Shop Now at {site_host(kit.site)}", col))
    points = [point.strip() for point in design.points if point.strip()][:MAX_POINTS]
    if points:
        pieces.append(parts.points(points, col))
    return pieces
