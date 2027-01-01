"""One shot's poster layer: the cream header with the real logo, then the words arriving.

The logo is the brand kit's own file, only scaled; it is never redrawn. The header and the logo
are there from the first frame of every shot, so they stand still while the photos cut below.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from aos.adapters.media import reel_layout, reel_text
from aos.adapters.media.canvas import RGB, load_logo, rgb
from aos.adapters.media.motion_plan import WIDTH, Shot
from aos.ports.media import BrandKit

EDGE = 4
"""The thin gold line where the header meets the photo."""
WORDS_START = 3


def palette(kit: BrandKit) -> tuple[RGB, RGB]:
    """(dark ink, gold) from the brand kit, falling back to the poster maroon and gold."""
    dark, gold = reel_layout.DARK_DEFAULT, reel_layout.GOLD_DEFAULT
    for name, which in (("primary", "dark"), ("accent", "gold")):
        value = getattr(kit, name, "")
        if not value:
            continue
        try:
            colour = rgb(value)
        except Exception:  # noqa: S112 - a bad colour in the kit means the default
            continue
        if which == "dark" and reel_text.luminance(colour) < 0.12:  # noqa: PLR2004
            dark = colour
        if which == "gold" and reel_text.luminance(colour) > 0.3:  # noqa: PLR2004
            gold = colour
    return dark, gold


def build(shot: Shot, kit: BrandKit) -> tuple[reel_text.PosterLayer, reel_layout.Placement]:
    logo = load_logo(kit.logo, reel_layout.LOGO_BOX)
    size = logo.size if logo is not None else reel_layout.LOGO_BOX
    dark, gold = palette(kit)
    placed = reel_layout.place(shot.caption, shot.tagline, size)
    parts = [reel_text.Part(_header(placed.header, gold), (0, 0), 0, fade=1)]
    if logo is not None:
        parts.append(reel_text.Part(logo, placed.logo_at, 0, fade=1))
    if placed.block is not None:
        parts += reel_text.draw_parts(placed.block, placed.at, dark, gold, WORDS_START)
    return reel_text.PosterLayer(tuple(parts)), placed


def _header(height: int, gold: RGB) -> Image.Image:
    strip = Image.new("RGBA", (WIDTH, height), (*reel_layout.CREAM, 255))
    ImageDraw.Draw(strip).rectangle((0, height - EDGE, WIDTH, height), fill=(*gold, 255))
    return strip
