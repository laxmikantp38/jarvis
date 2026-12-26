"""One shot's poster layer: the real logo at the top, the soft scrim if needed, the words.

The logo is the brand kit's own file, only scaled; it is never redrawn. The layer is a
`PosterLayer`: parts that arrive one after another and then hold until the shot ends.
"""

from __future__ import annotations

from PIL import Image, ImageFilter

from aos.adapters.media import reel_layout, reel_text
from aos.adapters.media.canvas import RGB, load_logo, rgb
from aos.adapters.media.motion_plan import Shot
from aos.adapters.media.motion_regions import Regions
from aos.ports.media import BrandKit

GLOW_PAD = 34
SCRIM_PAD = 60
SCRIM_ALPHA = 150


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


def build(
    shot: Shot,
    photo: Image.Image,
    regions: Regions,
    kit: BrandKit,
    *,
    person: bool,
) -> tuple[reel_text.PosterLayer, reel_layout.Placement]:
    logo = load_logo(kit.logo, reel_layout.LOGO_BOX)
    size = logo.size if logo is not None else reel_layout.LOGO_BOX
    seen = reel_layout.look(shot, photo, regions, person=person)
    dark, gold = palette(kit)
    placed = reel_layout.place(seen, shot.caption, shot.tagline, dark, gold, logo_size=size)
    parts: list[reel_text.Part] = []
    if logo is not None:
        if placed.logo_size != size:  # the placement chose a smaller logo to clear the head
            logo = load_logo(kit.logo, placed.logo_size) or logo
        x, y = placed.logo_at
        parts.append(_glow(logo.size, (x, y)))
        parts.append(reel_text.Part(logo, (x, y), 0))
    box = placed.box
    if placed.block is not None and box is not None:
        if placed.scrim:
            parts.append(_scrim(box, placed.ink))
        parts += reel_text.draw_parts(placed.block, placed.at, placed.ink, placed.accent, 3)
    return reel_text.PosterLayer(tuple(parts)), placed


def _glow(size: tuple[int, int], at: tuple[int, int]) -> reel_text.Part:
    """A soft cream haze behind the maroon logo so it reads on any photo."""
    w, h = size[0] + GLOW_PAD * 2, size[1] + GLOW_PAD * 2
    mask = Image.new("L", (w, h), 0)
    mask.paste(150, (GLOW_PAD // 2, GLOW_PAD // 2, w - GLOW_PAD // 2, h - GLOW_PAD // 2))
    image = Image.new("RGBA", (w, h), (*reel_layout.CREAM, 0))
    image.putalpha(mask.filter(ImageFilter.GaussianBlur(GLOW_PAD * 0.6)))
    return reel_text.Part(image, (at[0] - GLOW_PAD, at[1] - GLOW_PAD), 0)


def _scrim(box: tuple[float, float, float, float], ink: RGB) -> reel_text.Part:
    """A very soft patch in the opposite tone, only where the words would not be readable."""
    w = round(box[2] - box[0]) + SCRIM_PAD * 2
    h = round(box[3] - box[1]) + SCRIM_PAD * 2
    tone = (24, 10, 10) if reel_text.luminance(ink) > 0.35 else reel_layout.CREAM  # noqa: PLR2004
    mask = Image.new("L", (w, h), 0)
    mask.paste(
        SCRIM_ALPHA, (SCRIM_PAD // 2, SCRIM_PAD // 2, w - SCRIM_PAD // 2, h - SCRIM_PAD // 2)
    )
    image = Image.new("RGBA", (w, h), (*tone, 0))
    image.putalpha(mask.filter(ImageFilter.GaussianBlur(SCRIM_PAD * 0.55)))
    return reel_text.Part(image, (round(box[0]) - SCRIM_PAD, round(box[1]) - SCRIM_PAD), 0)
