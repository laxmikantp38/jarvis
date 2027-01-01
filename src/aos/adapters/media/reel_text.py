"""Poster-style words for the motion edit: a serif headline, a divider with a star, a tagline.

The look follows GHUMR's festive posters: a large italic serif headline in two lines, a thin rule
with a small star in the middle, a lighter upright serif tagline under it. This module measures
and draws that text block and animates it (headline rises and fades in, the rule draws out from
the centre, the tagline follows). Where the block goes and what colour it is are decided in
`reel_layout`.

Fonts: Georgia (Windows) first, then Cambria, then Times, then DejaVu Serif where the machine has
it (Linux); when none is installed `canvas.font` falls back to Pillow's built-in face, so a render
never fails for want of a font. Nothing is downloaded. Romanised text only: Devanagari would draw
as boxes in these faces.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFilter

from aos.adapters.media.canvas import RGB, balance, font, width_of

HEADLINE_FONTS = ("georgiai.ttf", "cambriai.ttf", "timesi.ttf", "DejaVuSerif-Italic.ttf")
TAGLINE_FONTS = ("georgia.ttf", "cambria.ttc", "times.ttf", "DejaVuSerif.ttf")
"""The fallback chains, best first; `canvas.font` tries each in the system font folders."""
HEADLINE_SIZES = (148, 70)
"""Largest and smallest headline size, in pixels of the 1080 x 1920 frame."""
GAP_RULE, GAP_TAG = 30, 24
RULE_HEIGHT = 30
FADE_FRAMES, RISE_PIXELS = 8, 26
"""Frames a part takes to fade in, and how far it slides up while doing so."""


@dataclass(frozen=True)
class Block:
    """A measured text block: where each piece sits inside it, nothing drawn yet."""

    headline: tuple[str, ...]
    tagline: tuple[str, ...]
    head_size: int
    tag_size: int
    width: int
    height: int
    rule_y: int = -1
    """Top of the divider inside the block, or -1 when there is no tagline (no divider)."""
    tag_y: int = 0

    @property
    def has_rule(self) -> bool:
        return self.rule_y >= 0


@dataclass(frozen=True)
class Part:
    """One animated piece of the layer: a small RGBA image placed on the frame."""

    image: Image.Image
    at: tuple[int, int]
    start: int
    """First frame it shows."""
    fade: int = FADE_FRAMES
    rise: int = 0
    wipe: bool = False
    """The divider: drawn out from its centre instead of faded."""


@dataclass(frozen=True)
class PosterLayer:
    """What goes over one shot: the logo, the scrim and the text, each arriving in turn."""

    parts: tuple[Part, ...]

    def apply(self, base: Image.Image, frame: int) -> None:
        """Composite every part that has started onto `base` (RGBA), for this frame."""
        for part in self.parts:
            if frame < part.start:
                continue
            _paste(base, part, min(1.0, (frame - part.start + 1) / max(1, part.fade)))


def _paste(base: Image.Image, part: Part, progress: float) -> None:
    eased = 1 - (1 - progress) ** 2
    image = part.image
    x, y = part.at
    if part.wipe:
        keep = max(2, round(image.width * eased))
        left = (image.width - keep) // 2
        image = image.crop((left, 0, left + keep, image.height))
        x += left
    elif eased < 1.0:
        faded = image.getchannel("A").point(lambda v: round(v * eased))
        image = image.copy()
        image.putalpha(faded)
    y += round(part.rise * (1 - eased))
    base.alpha_composite(image, (max(0, x), max(0, y)))


# --- measuring -----------------------------------------------------------------------------


def split_headline(text: str) -> list[str]:
    """Two balanced lines for two or more words ('Party / Pink'), one line for a single word."""
    words = text.split()
    if len(words) < 2:  # noqa: PLR2004 - one word has nothing to split
        return words
    best = min(
        range(1, len(words)),
        key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))),
    )
    return [" ".join(words[:best]), " ".join(words[best:])]


def measure(
    headline: str, tagline: str, max_width: int, scale: float = 1.0, *, one_line: bool = False
) -> Block:
    """The block for these words, its headline as large as fits `max_width` (times `scale`)."""
    lines = [" ".join(headline.split())] if one_line else split_headline(headline.strip())
    size = round(HEADLINE_SIZES[0] * scale)
    smallest = round(HEADLINE_SIZES[1] * scale)
    while size > smallest and max(width_of(line, font(HEADLINE_FONTS, size)) for line in lines) > (
        max_width
    ):
        size -= 4
    face = font(HEADLINE_FONTS, size)
    pitch = round(size * 1.04)
    head_w = max((width_of(line, face) for line in lines), default=0)
    head_h = pitch * len(lines) + round(size * 0.18)
    tag_lines: list[str] = []
    tag_size = 0
    rule_y, tag_y, height, width = -1, 0, head_h, head_w
    if tagline.strip():
        tag_size = max(34, min(54, round(size * 0.36)))
        tag_face = font(TAGLINE_FONTS, tag_size)
        tag_lines = balance(tagline.strip(), tag_face, max(head_w, round(max_width * 0.8)))
        tag_w = max(width_of(line, tag_face) for line in tag_lines)
        width = max(head_w, tag_w)
        rule_y = head_h + GAP_RULE
        tag_y = rule_y + RULE_HEIGHT + GAP_TAG
        height = tag_y + round(tag_size * 1.3) * len(tag_lines)
    return Block(tuple(lines), tuple(tag_lines), size, tag_size, width, height, rule_y, tag_y)


# --- drawing -------------------------------------------------------------------------------


def draw_parts(
    block: Block, origin: tuple[int, int], ink: RGB, accent: RGB, start: int
) -> list[Part]:
    """The headline, rule and tagline as animated parts, in the order they should arrive."""
    ox, oy = origin
    parts = [Part(_headline_image(block, ink), (ox, oy), start, rise=RISE_PIXELS)]
    if block.has_rule:
        parts.append(
            Part(_rule_image(block, accent), (ox, oy + block.rule_y), start + 7, 9, wipe=True)
        )
        parts.append(
            Part(
                _tagline_image(block, ink),
                (ox, oy + block.tag_y),
                start + 12,
                rise=round(RISE_PIXELS * 0.7),
            )
        )
    return parts


def _headline_image(block: Block, ink: RGB) -> Image.Image:
    face = font(HEADLINE_FONTS, block.head_size)
    pitch = round(block.head_size * 1.04)
    height = pitch * len(block.headline) + round(block.head_size * 0.18)
    image = Image.new("RGBA", (block.width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    stroke = max(1, round(block.head_size / 70))  # a touch of weight: italic Georgia is light
    for index, line in enumerate(block.headline):
        draw.text(
            (block.width // 2, round(block.head_size * 0.85) + index * pitch),
            line,
            font=face,
            fill=(*ink, 255),
            anchor="ms",
            stroke_width=stroke,
            stroke_fill=(*ink, 255),
        )
    return _with_halo(image, ink)


def _tagline_image(block: Block, ink: RGB) -> Image.Image:
    face = font(TAGLINE_FONTS, block.tag_size)
    pitch = round(block.tag_size * 1.3)
    image = Image.new("RGBA", (block.width, pitch * len(block.tagline)), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(block.tagline):
        draw.text(
            (block.width // 2, round(block.tag_size * 1.0) + index * pitch),
            line,
            font=face,
            fill=(*ink, 255),
            anchor="ms",
        )
    return _with_halo(image, ink)


def _rule_image(block: Block, colour: RGB) -> Image.Image:
    """A thin line each side of a small six-point star, the poster's divider."""
    image = Image.new("RGBA", (block.width, RULE_HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    cx, cy = block.width // 2, RULE_HEIGHT // 2
    reach = min(block.width // 2, 300)
    gap = 26
    draw.line((cx - reach, cy, cx - gap, cy), fill=(*colour, 235), width=3)
    draw.line((cx + gap, cy, cx + reach, cy), fill=(*colour, 235), width=3)
    star = [
        (cx + math.sin(a * math.pi / 6) * (13 if a % 2 == 0 else 5.5),
         cy - math.cos(a * math.pi / 6) * (13 if a % 2 == 0 else 5.5))
        for a in range(12)
    ]  # fmt: skip
    draw.polygon(star, fill=(*colour, 255))
    return image


def _with_halo(image: Image.Image, ink: RGB) -> Image.Image:
    """A faint soft shadow in the opposite tone lifts the letters off a busy photo."""
    light = _luminance(ink) > 0.35  # noqa: PLR2004 - light ink gets a dark halo, dark ink a light one
    halo_colour = (20, 8, 8) if light else (255, 246, 232)
    halo = Image.new("RGBA", image.size, (*halo_colour, 0))
    halo.putalpha(
        image.getchannel("A").filter(ImageFilter.GaussianBlur(7)).point(lambda v: round(v * 0.45))
    )
    halo.alpha_composite(image)
    return halo


# --- colour --------------------------------------------------------------------------------


def _luminance(colour: RGB) -> float:
    """WCAG relative luminance of an sRGB colour."""
    r, g, b = (_linear(c / 255) for c in colour)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _linear(value: float) -> float:
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4  # noqa: PLR2004


def luminance(colour: RGB) -> float:
    return _luminance(colour)


def contrast(ink: RGB, background_luminance: float) -> float:
    """WCAG contrast ratio of `ink` over a background of the given relative luminance."""
    a, b = _luminance(ink), background_luminance
    high, low = max(a, b), min(a, b)
    return (high + 0.05) / (low + 0.05)
