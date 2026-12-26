"""The blocks of a poster's brand column, each measured before it is drawn.

poster.py stacks these top to bottom - logo, tagline, ornament, headline,
subline, pill, points - and, because every block knows its own height first,
it can shrink the whole stack until it fits and then centre it with even air.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from aos.adapters.media.canvas import (
    RGB,
    SANS,
    SANS_BOLD,
    SERIF_BOLD,
    SUPERSAMPLE,
    Font,
    balance,
    draw_tracked,
    drop_shadow,
    font,
    load_logo,
    mix,
    rgb,
    round_mask,
    tracked_width,
    width_of,
    wrap,
)
from aos.ports.media import BrandKit

DARK = "dark"
SERIF_ITALIC = ("palai.ttf", "georgiai.ttf", "timesi.ttf", "DejaVuSerif-Italic.ttf")
SANS_SEMI = ("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf")
HEADLINE_STEPS = ((2, 72), (3, 52), (4, 44))
"""(most lines, smallest size) tried in turn: two big lines first, more and smaller after."""
POINT_LINES = 2
SUBLINE_LINES = 2


@dataclass(frozen=True, slots=True)
class Colours:
    panel: RGB
    glow: RGB
    headline: tuple[RGB, RGB]
    """Top and bottom of the headline's gentle gradient."""
    label: RGB
    copy: RGB
    rule: RGB
    pill: RGB
    pill_text: RGB
    dark: bool

    @classmethod
    def of(cls, kit: BrandKit, tone: str) -> Colours:
        """Light is cream with maroon type; dark is deep maroon with gold and cream."""
        primary, paper, ink = rgb(kit.primary), rgb(kit.background), rgb(kit.ink)
        accent = rgb(kit.accent) if kit.accent else mix(paper, primary, 0.3)
        if tone.strip().lower() == DARK:
            panel = mix(primary, ink, 0.42)
            gold = mix(accent, paper, 0.18)
            return cls(
                panel=panel,
                glow=mix(primary, accent, 0.08),
                headline=(mix(accent, paper, 0.6), gold),
                label=mix(paper, accent, 0.2),
                copy=mix(paper, panel, 0.06),
                rule=accent,
                pill=mix(paper, accent, 0.5),
                pill_text=mix(primary, ink, 0.15),
                dark=True,
            )
        cream = mix(paper, accent, 0.16)
        return cls(
            panel=cream,
            glow=paper,
            headline=(primary, mix(primary, ink, 0.12)),
            label=primary,
            copy=mix(ink, cream, 0.12),
            rule=accent,
            pill=primary,
            pill_text=paper,
            dark=False,
        )


@dataclass(frozen=True, slots=True)
class Column:
    """Where the column sits, how big this attempt draws, and in which colours."""

    left: int
    right: int
    scale: float
    colours: Colours

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def centre(self) -> int:
        return (self.left + self.right) // 2

    def px(self, value: float) -> int:
        return max(1, round(value * self.scale))


@dataclass(frozen=True, slots=True)
class Piece:
    """One centred block: how tall it is, how to draw it at a top y, and the air after it."""

    height: int
    draw: Callable[[Image.Image, int], None]
    gap: int


# --- brand -------------------------------------------------------------------------


def logo(kit: BrandKit, col: Column) -> Piece:
    """The brand's own logo file; with none, its name set in type - never an invented mark."""
    found = load_logo(kit.logo, (round(col.width * 0.86), col.px(150)))
    if found is None:
        face = font(SERIF_BOLD, col.px(64))

        def name(page: Image.Image, y: int) -> None:
            ImageDraw.Draw(page).text(
                (col.centre, y), kit.name, font=face, fill=col.colours.label, anchor="ma"
            )

        return Piece(col.px(76), name, col.px(18))
    mark = without_tagline(found) if kit.tagline else found
    if col.colours.dark:
        mark = _gilded(mark, col.colours)

    def draw(page: Image.Image, y: int) -> None:
        page.alpha_composite(mark, (col.centre - mark.width // 2, y))

    return Piece(mark.height, draw, col.px(16))


def without_tagline(image: Image.Image) -> Image.Image:
    """The lockup without a tagline line of its own, so the poster does not say it twice.

    A tagline under a wordmark shows as a thin band of ink low in the middle of
    the logo, below a clear gap. Found, it is erased right of the emblem; not
    found, the logo comes back as it is.
    """
    alpha = image.getchannel("A").point(lambda value: 255 if value > 40 else 0)  # noqa: PLR2004
    left, right = round(image.width * 0.35), round(image.width * 0.85)
    inked = [alpha.crop((left, y, right, y + 1)).getbbox() is not None for y in range(image.height)]
    bottom = len(inked) - 1
    while bottom > 0 and not inked[bottom]:
        bottom -= 1
    top = bottom
    while top > 0 and inked[top - 1]:
        top -= 1
    gap = top
    while gap > 0 and not inked[gap - 1]:
        gap -= 1
    thin = bottom - top < image.height * 0.16
    clear = top - gap >= image.height * 0.04
    low = top > image.height * 0.6
    if not (thin and clear and low and gap > 0):
        return image
    trimmed = image.copy()
    trimmed.paste((0, 0, 0, 0), (left - 12, top - 2, image.width, image.height))
    bounds = trimmed.getchannel("A").getbbox()
    return trimmed.crop(bounds) if bounds else image


def _gilded(image: Image.Image, colours: Colours) -> Image.Image:
    """The logo in the dark tone's gold and cream, keeping its drawing and transparency."""
    shades = ImageOps.colorize(image.convert("L"), colours.headline[1], colours.label)
    gilded = shades.convert("RGBA")
    gilded.putalpha(image.getchannel("A"))
    return gilded


def tagline(text: str, col: Column) -> Piece:
    label = text.upper()
    size, tracking = col.px(23), col.px(5)
    face = font(SANS, size)
    while tracked_width(label, face, tracking) > col.width and size > col.px(14):
        size -= 1
        tracking = max(1, tracking - 1)
        face = font(SANS, size)
    _, top, _, bottom = face.getbbox(label)

    def draw(page: Image.Image, y: int) -> None:
        x = col.centre - tracked_width(label, face, tracking) // 2
        pen = ImageDraw.Draw(page)
        draw_tracked(pen, (x, y - int(top)), label, face, col.colours.label, tracking=tracking)

    return Piece(int(bottom - top), draw, col.px(26))


def ornament(col: Column) -> Piece:
    """Two hairlines and a small lozenge with dots: the divider of a festive invitation."""
    tall = col.px(22)
    colour = col.colours.rule

    def draw(page: Image.Image, y: int) -> None:
        cx, cy = col.centre, y + tall // 2
        arm, inner, r, dot = col.px(110), col.px(22), col.px(8), col.px(3)
        pen = ImageDraw.Draw(page)
        line = max(1, col.px(2))
        pen.line((cx - inner - arm, cy, cx - inner, cy), fill=colour, width=line)
        pen.line((cx + inner, cy, cx + inner + arm, cy), fill=colour, width=line)
        pen.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)], fill=colour)
        for x in (cx - col.px(14), cx + col.px(14)):
            pen.ellipse((x - dot, cy - dot, x + dot, cy + dot), fill=colour)

    return Piece(tall, draw, col.px(34))


# --- words ----------------------------------------------------------------------------


def headline(text: str, col: Column) -> Piece:
    """Big serif italic; a '/' or a line break in the text decides where the lines break."""
    face, lines = _fit_headline(text, col)
    size, ascent, descent = _metrics(face)
    pitch = round(size * 1.04)
    tall = pitch * (len(lines) - 1) + ascent + round(descent * 0.5)
    weight = max(1, round(size / 56))

    def draw(page: Image.Image, y: int) -> None:
        mask = Image.new("L", page.size, 0)
        pen = ImageDraw.Draw(mask)
        for index, line in enumerate(lines):
            base = (col.centre, y + ascent + index * pitch)
            pen.text(base, line, font=face, fill=255, anchor="ms", stroke_width=weight // 2)
        _paint(page, mask, col.colours.headline, (y, y + tall))

    return Piece(tall, draw, col.px(24))


def _metrics(face: Font) -> tuple[int, int, int]:
    """Size, ascent and descent; the built-in bitmap face has no metrics, so estimate."""
    if isinstance(face, ImageFont.FreeTypeFont):
        ascent, descent = face.getmetrics()
        return round(face.size), ascent, descent
    _, top, _, bottom = face.getbbox("Hg")
    return int(bottom - top), int(bottom - top), 0


def _fit_headline(text: str, col: Column) -> tuple[Font, list[str]]:
    """The biggest size that keeps every word, in as few lines as will do."""
    given = [part.strip() for part in text.replace("\n", "/").split("/") if part.strip()]
    words = " ".join(given)
    face, lines = font(SERIF_ITALIC, col.px(124)), given
    for most, smallest in HEADLINE_STEPS:
        size = col.px(124)
        while size >= col.px(smallest):
            face = font(SERIF_ITALIC, size)
            lines = given if len(given) > 1 else balance(words, face, col.width)
            if len(lines) <= most and all(width_of(line, face) <= col.width for line in lines):
                return face, lines
            size -= 4
    last = HEADLINE_STEPS[-1][0]
    if len(lines) > last:  # far too long for a poster: say so visibly rather than drop words
        lines = [*lines[: last - 1], lines[last - 1] + " ..."]
    return face, lines


def _paint(
    page: Image.Image, mask: Image.Image, colours: tuple[RGB, RGB], span: tuple[int, int]
) -> None:
    """Fill the mask with a top-to-bottom gradient across `span`."""
    top, bottom = span
    ramp = Image.new("RGB", (1, 256))
    for index in range(256):
        ramp.putpixel((0, index), mix(colours[0], colours[1], index / 255))
    fill = Image.new("RGB", page.size, colours[1])
    fill.paste(colours[0], (0, 0, page.width, max(0, top)))
    fill.paste(ramp.resize((page.width, max(1, bottom - top))), (0, top))
    page.paste(fill, (0, 0), mask)


def subline(text: str, col: Column) -> Piece:
    room = round(col.width * 0.96)
    size = col.px(33)
    face = font(SERIF_ITALIC, size)
    lines = balance(text.strip(), face, room)
    while len(lines) > SUBLINE_LINES and size > col.px(24):
        size -= 2
        face = font(SERIF_ITALIC, size)
        lines = balance(text.strip(), face, room)
    _, ascent, descent = _metrics(face)
    pitch = round(size * 1.3)
    tall = pitch * (len(lines) - 1) + ascent + descent

    def draw(page: Image.Image, y: int) -> None:
        pen = ImageDraw.Draw(page)
        for index, line in enumerate(lines):
            xy = (col.centre, y + ascent + index * pitch)
            pen.text(xy, line, font=face, fill=col.colours.copy, anchor="ms")

    return Piece(tall, draw, col.px(46))


# --- the button and the points -------------------------------------------------------


def pill(cta: str, col: Column) -> Piece:
    """A pill with a drawn shopping bag; 'Shop Now at ghumr.in' sets the address big below."""
    words = cta.strip()
    lead, _, tail = words.rpartition(" at ")
    two_lines = bool(lead) and "." in tail and " " not in tail
    tall = col.px(98) if two_lines else col.px(84)
    icon, pad = col.px(42), col.px(46)
    small = font(SANS_SEMI, col.px(24))
    size = col.px(40 if two_lines else 32)
    big = font(SANS_BOLD, size)
    if two_lines:
        text_w = max(width_of(f"{lead} at", small), width_of(tail, big))
    else:
        while width_of(words, big) + icon + 2 * pad + col.px(20) > col.width and size > col.px(16):
            size -= 2
            big = font(SANS_BOLD, size)
        text_w = width_of(words, big)
    wide = min(col.width, text_w + icon + 2 * pad + col.px(20))
    ink = col.colours.pill_text

    def draw(page: Image.Image, y: int) -> None:
        x = col.centre - wide // 2
        shadow = (x + 6, y + col.px(10), x + wide - 6, y + tall + col.px(8))
        drop_shadow(page, shadow, tall // 2, col.px(14), 60 if col.colours.dark else 45)
        _gradient_pill(page, (x, y, x + wide, y + tall), col.colours.pill)
        _bag(page, (x + pad, y + (tall - icon) // 2 - col.px(2)), icon, ink)
        text_x, middle = x + pad + icon + col.px(20), y + tall // 2
        pen = ImageDraw.Draw(page)
        if two_lines:
            pen.text((text_x, middle - col.px(4)), f"{lead} at", font=small, fill=ink, anchor="ls")
            pen.text((text_x, middle + col.px(2)), tail, font=big, fill=ink, anchor="lt")
        else:
            pen.text((text_x, middle + 1), words, font=big, fill=ink, anchor="lm")

    return Piece(tall, draw, col.px(50))


def _gradient_pill(page: Image.Image, box: tuple[int, int, int, int], colour: RGB) -> None:
    left, top, right, bottom = box
    size = (right - left, bottom - top)
    lit, shade = mix(colour, (255, 255, 255), 0.14), mix(colour, (0, 0, 0), 0.1)
    ramp = Image.new("RGB", (1, size[1]))
    for y in range(size[1]):
        ramp.putpixel((0, y), mix(lit, shade, y / max(1, size[1] - 1)))
    page.paste(ramp.resize(size), (left, top), round_mask(size, size[1] // 2))


def _bag(page: Image.Image, xy: tuple[int, int], size: int, colour: RGB) -> None:
    """A shopping bag in outline, drawn large and shrunk so its curves are smooth."""
    big = size * SUPERSAMPLE
    layer = Image.new("L", (big, big), 0)
    pen = ImageDraw.Draw(layer)
    stroke = max(2, big // 11)
    pen.rounded_rectangle(
        (stroke, round(big * 0.32), big - stroke, big - stroke),
        radius=big // 8,
        outline=255,
        width=stroke,
    )
    handle = (round(big * 0.28), round(big * 0.04), round(big * 0.72), round(big * 0.56))
    pen.arc(handle, 180, 360, fill=255, width=stroke)
    for x in (handle[0] + stroke // 2, handle[2] - stroke // 2):
        pen.line((x, round(big * 0.29), x, round(big * 0.44)), fill=255, width=stroke)
    mask = layer.resize((size, size), Image.Resampling.LANCZOS).filter(ImageFilter.SMOOTH)
    page.paste(Image.new("RGBA", (size, size), (*colour, 255)), xy, mask)


def points(items: list[str], col: Column) -> Piece:
    """Up to three short points side by side, two lines each at most, hairlines between."""
    cell = (col.width - col.px(12) * (len(items) - 1)) // len(items)
    room = cell - col.px(10)
    size = col.px(21)
    face: Font = font(SANS, size)
    while any(len(wrap(item, face, room)) > POINT_LINES for item in items) and size > col.px(15):
        size -= 1
        face = font(SANS, size)
    cells = [balance(item, face, room) for item in items]
    pitch = round(size * 1.3)
    rows = max(len(lines) for lines in cells)
    tall = pitch * rows + col.px(8)
    step = (col.width - cell * len(items)) // max(1, len(items) - 1)

    def draw(page: Image.Image, y: int) -> None:
        pen = ImageDraw.Draw(page)
        for index, lines in enumerate(cells):
            x = col.left + index * (cell + step)
            offset = (rows - len(lines)) * pitch // 2
            for row, line in enumerate(lines):
                xy = (x + cell // 2, y + offset + row * pitch)
                pen.text(xy, line, font=face, fill=col.colours.copy, anchor="ma")
            if index:
                rule = x - step // 2
                pen.line(
                    (rule, y + col.px(2), rule, y + tall - col.px(4)),
                    fill=col.colours.rule,
                    width=max(1, col.px(1.5)),
                )

    return Piece(tall, draw, 0)
