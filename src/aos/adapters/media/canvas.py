"""Pillow primitives the media adapters share: fonts, fitting, wrapping, shapes.

Kept apart from the layouts so the post compositor and the video editor draw
text, logos and rounded shapes the same way, and so neither outgrows its line
budget. Nothing here knows about a brand; callers pass colours in.
"""

from __future__ import annotations

import functools
import hashlib
import logging
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from aos.platforms import part
from aos.ports.media import MediaError

log = logging.getLogger(__name__)

type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
type RGB = tuple[int, int, int]
type Box = tuple[int, int, int, int]

_machine = part("machine")
FONT_DIRS: tuple[Path, ...] = _machine.FONT_DIRS
FONT_NAMES: dict[str, str] = _machine.FONT_NAMES
SERIF_BOLD = ("georgiab.ttf", "palab.ttf", "cambriab.ttf", "timesbd.ttf", "DejaVuSerif-Bold.ttf")
SERIF = ("georgia.ttf", "pala.ttf", "times.ttf", "DejaVuSerif.ttf")
SANS_BOLD = ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")
SANS = ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")

DOWNLOAD_TIMEOUT = 60
# Shapes are drawn this many times larger and shrunk, because ImageDraw does
# not anti-alias curves and a jagged pill edge is what makes a post look cheap.
SUPERSAMPLE = 4


@functools.lru_cache(maxsize=64)
def font(family: tuple[str, ...], size: int) -> Font:
    """The first installed face in `family`, or Pillow's own at that size."""
    for name in (FONT_NAMES.get(each, each) for each in family):
        for candidate in (*(str(folder / name) for folder in FONT_DIRS), name):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    log.warning("no font from %s is installed; using the built-in face", family)
    return ImageFont.load_default(size)


def rgb(hex_colour: str) -> RGB:
    value = hex_colour.strip().lstrip("#")
    if len(value) == 3:  # noqa: PLR2004 - the short #abc form
        value = "".join(part * 2 for part in value)
    try:
        return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))
    except ValueError as failure:
        msg = f"not a hex colour: {hex_colour!r}"
        raise MediaError(msg) from failure


def mix(a: RGB, b: RGB, t: float) -> RGB:
    """`t` of the way from a to b."""
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def width_of(text: str, face: Font) -> int:
    left, _, right, _ = face.getbbox(text)
    return int(right - left)


def line_height(face: Font) -> int:
    """Cap-to-descender height, so stacked lines never collide."""
    _, top, _, bottom = face.getbbox("ÅHgjy")
    return int(bottom - top)


def wrap(text: str, face: Font, width: int) -> list[str]:
    """Greedy word wrap. A single word wider than `width` keeps its own line."""
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and width_of(trial, face) > width:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    return lines


def fit(
    text: str, family: tuple[str, ...], sizes: tuple[int, int], width: int, max_lines: int
) -> tuple[Font, list[str]]:
    """The largest size in `sizes` (max, min) at which `text` fits the box."""
    largest, smallest = sizes
    size = largest
    while True:
        face = font(family, size)
        lines = wrap(text, face, width)
        fits = len(lines) <= max_lines and all(width_of(line, face) <= width for line in lines)
        if fits or size <= smallest:
            return face, balance(text, face, width)
        size = max(smallest, size - 4)


def balance(text: str, face: Font, width: int) -> list[str]:
    """Wrap to the narrowest column that keeps the line count, so no orphan word."""
    lines = wrap(text, face, width)
    if len(lines) < 2:  # noqa: PLR2004 - one line has nothing to balance
        return lines
    low, high = width // 2, width
    while low < high:
        middle = (low + high) // 2
        if len(wrap(text, face, middle)) <= len(lines):
            high = middle
        else:
            low = middle + 1
    return wrap(text, face, high)


def tracked_width(text: str, face: Font, tracking: int) -> int:
    return sum(width_of(char, face) for char in text) + tracking * max(0, len(text) - 1)


def draw_tracked(  # noqa: PLR0913 - the spacing rides along with a normal text call
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    face: Font,
    fill: RGB,
    *,
    tracking: int,
) -> None:
    """Letter-spaced caps: the small-label look of a fashion house."""
    x, y = xy
    for char in text:
        draw.text((x, y), char, font=face, fill=fill)
        x += width_of(char, face) + tracking


def open_image(path: Path) -> Image.Image:
    try:
        with Image.open(path) as raw:
            return ImageOps.exif_transpose(raw).convert("RGB")
    except (OSError, ValueError) as failure:
        msg = f"cannot read the image {path}: {failure}"
        raise MediaError(msg) from failure


def cover(image: Image.Image, size: tuple[int, int], focus_y: float = 0.2) -> Image.Image:
    """Fill `size` without distortion, cropping the overflow.

    Fashion shots are tall and the face and neckline are near the top, so the
    vertical crop leans upward by `focus_y` rather than cutting the centre.
    """
    width, height = size
    scale = max(width / image.width, height / image.height)
    scaled = image.resize(
        (max(width, round(image.width * scale)), max(height, round(image.height * scale))),
        Image.Resampling.LANCZOS,
    )
    left = (scaled.width - width) // 2
    top = round((scaled.height - height) * focus_y)
    return scaled.crop((left, top, left + width, top + height))


def round_mask(size: tuple[int, int], radius: int) -> Image.Image:
    big = (size[0] * SUPERSAMPLE, size[1] * SUPERSAMPLE)
    mask = Image.new("L", big, 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, big[0] - 1, big[1] - 1), radius=radius * SUPERSAMPLE, fill=255
    )
    return mask.resize(size, Image.Resampling.LANCZOS)


def paste_round(base: Image.Image, box: Box, radius: int, fill: RGB, alpha: int = 255) -> None:
    """A smooth-edged rounded rectangle painted onto an RGBA `base`."""
    left, top, right, bottom = box
    size = (max(1, right - left), max(1, bottom - top))
    mask = round_mask(size, min(radius, size[0] // 2, size[1] // 2))
    if alpha < 255:  # noqa: PLR2004 - fully opaque needs no scaling
        mask = mask.point(lambda value: value * alpha // 255)
    base.paste(Image.new("RGBA", size, (*fill, 255)), (left, top), mask)


def rounded(image: Image.Image, radius: int) -> Image.Image:
    card = image.convert("RGBA")
    card.putalpha(round_mask(card.size, radius))
    return card


def drop_shadow(base: Image.Image, box: Box, radius: int, blur: int, opacity: int) -> None:
    """A soft shadow under a card, so it sits on the page rather than in it."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    paste_round(layer, box, radius, (0, 0, 0), opacity)
    base.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur)))


def fade(size: tuple[int, int], colour: RGB, ramp: int, max_alpha: int) -> Image.Image:
    """A band transparent at the top, easing to `max_alpha` over `ramp` pixels."""
    _, height = size
    column = Image.new("L", (1, height))
    for y in range(height):
        t = min(1.0, y / max(1, ramp))
        column.putpixel((0, y), round(max_alpha * t * t * (3 - 2 * t)))
    band = Image.new("RGBA", size, (*colour, 255))
    band.putalpha(column.resize(size))
    return band


def load_logo(path: Path | None, max_size: tuple[int, int]) -> Image.Image | None:
    """The logo trimmed to its ink and shrunk to fit - never stretched or enlarged."""
    if path is None or not path.is_file():
        return None
    with Image.open(path) as raw:
        logo = raw.convert("RGBA")
    bounds = logo.getchannel("A").getbbox()
    if bounds:
        logo = logo.crop(bounds)
    scale = min(max_size[0] / logo.width, max_size[1] / logo.height, 1.0)
    target = (max(1, round(logo.width * scale)), max(1, round(logo.height * scale)))
    return logo.resize(target, Image.Resampling.LANCZOS) if scale < 1 else logo


def site_host(site: str) -> str:
    """'https://www.ghumr.in/' -> 'ghumr.in': the address as a shopper would type it."""
    host = urllib.parse.urlparse(site if "//" in site else f"//{site}").netloc or site
    return host.removeprefix("www.")


def fetch(source: str, cache: Path) -> Path:
    """A local copy of an image: a path as given, a URL downloaded once and kept."""
    parsed = urllib.parse.urlparse(source)
    if parsed.scheme not in ("http", "https"):
        local = Path(source)
        if not local.is_file():
            msg = f"no image at {source}"
            raise MediaError(msg)
        return local
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / hashlib.sha256(source.encode()).hexdigest()[:32]
    if target.is_file() and target.stat().st_size > 0:
        return target
    # The scheme is checked above; file:// and friends never reach here.
    request = urllib.request.Request(source, headers={"User-Agent": "aos-media/1.0"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response:  # noqa: S310
            data = response.read()
    except (urllib.error.URLError, TimeoutError) as failure:
        msg = f"could not download {source}: {failure}"
        raise MediaError(msg) from failure
    partial = target.with_suffix(".part")
    partial.write_bytes(data)
    partial.replace(target)
    return target
