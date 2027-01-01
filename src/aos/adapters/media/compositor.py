"""The local post renderer: the real product photo in a branded, finished layout.

No model paints anything here, so the garment in the post is the garment on
the site - which is the point for a shop. Three looks share one typesetter:
editorial (photo full-bleed, a paper fade carrying the words), bold (a brand
colour block with the photo framed) and minimal (paper, a rounded card, air).
The fourth, poster (the model beside a festive brand column), lives in poster.py.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from aos.adapters.media import photo_clean
from aos.adapters.media.canvas import (
    RGB,
    SANS,
    SANS_BOLD,
    SERIF,
    SERIF_BOLD,
    Font,
    balance,
    cover,
    draw_tracked,
    drop_shadow,
    fade,
    fetch,
    fit,
    font,
    load_logo,
    mix,
    open_image,
    paste_round,
    rgb,
    rounded,
    site_host,
    tracked_width,
    width_of,
    wrap,
)
from aos.adapters.media.motion_regions import LOOKBOOK, RegionFinder
from aos.adapters.media.poster import is_model_shot, poster
from aos.ports.media import BrandKit, MediaError, PostDesign, Product, Rendered

log = logging.getLogger(__name__)

NAME = "local-compositor"
SIZES = {"portrait": (1080, 1350), "square": (1080, 1080), "story": (1080, 1920)}
JPEG_QUALITY = 92
MARGIN = 72
BUTTON_HEIGHT = 78
STORY_HEIGHT = 1600
POSTER_CANDIDATES = 3


@dataclass(frozen=True, slots=True)
class Palette:
    primary: RGB
    secondary: RGB
    paper: RGB
    ink: RGB

    @classmethod
    def of(cls, kit: BrandKit) -> Palette:
        return cls(rgb(kit.primary), rgb(kit.secondary), rgb(kit.background), rgb(kit.ink))


@dataclass(frozen=True, slots=True)
class Copy:
    """Headline and subline already broken into lines for one column width."""

    headline_font: Font
    headline: tuple[str, ...]
    body_font: Font
    body: tuple[str, ...]
    width: int

    @property
    def height(self) -> int:
        top = _block_height(self.headline_font, len(self.headline), 1.12)
        if not self.body:
            return top
        return top + 26 + _block_height(self.body_font, len(self.body), 1.35)


class PostCompositor:
    """Implements ImageMaker with Pillow alone; needs no key and no network but the photo."""

    def __init__(self, finder: RegionFinder | None = None) -> None:
        self._finder = finder

    @property
    def name(self) -> str:
        return NAME

    def make_post(self, product: Product, design: PostDesign, kit: BrandKit, out: Path) -> Rendered:
        if not product.images:
            msg = f"{product.title or product.url} has no image to compose"
            raise MediaError(msg)
        cache = out.parent / ".cache"
        photo = fetch(product.images[0], cache)
        if design.style == "poster":
            photo = self._model_shot(product.images, cache) or photo
        return compose_on(photo, design, kit, out)

    def _model_shot(self, images: tuple[str, ...], cache: Path) -> Path | None:
        """The first photo showing the garment worn, full height, with no supplier's print on it;
        with print only when every such photo has some."""
        printed: Path | None = None
        for source in images[:POSTER_CANDIDATES]:
            try:
                path = fetch(source, cache)
                if not is_model_shot(open_image(path)):
                    continue
                path, bare = self._bare(path)
            except MediaError as failure:
                log.debug("poster photo %s skipped: %s", source, failure)
                continue
            if bare:
                return path
            printed = printed or path
        return printed

    def _bare(self, path: Path) -> tuple[Path, bool]:
        """The photo without a catalogue page's print and panels, and whether none is left."""
        if self._finder is None:
            return path, True
        photo, found = open_image(path), self._finder.regions(path, LOOKBOOK)
        cut, left = photo_clean.clean(photo, found)
        if cut is not photo:
            path = path.with_name(f"{path.stem}-bare.png")
            cut.save(path)
        return path, not left.text and not any(d.inset for d in left.details)


def compose_on(image_path: Path, design: PostDesign, kit: BrandKit, out: Path) -> Rendered:
    """The branded layout over any local image - also used after a model paints a scene."""
    notes: list[str] = []
    size = SIZES.get(design.layout)
    if size is None:
        notes.append(f"unknown layout {design.layout!r}; used portrait")
        size = SIZES["portrait"]
    style = STYLES.get(design.style)
    if style is None:
        notes.append(f"unknown style {design.style!r}; used editorial")
        style = STYLES["editorial"]
    if not design.cta:
        lead = "Shop Now at" if style is poster else "Shop at"
        design = replace(design, cta=f"{lead} {site_host(kit.site)}")
    page = style(open_image(image_path), design, kit, size)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() == ".png":
        page.convert("RGB").save(out, "PNG", optimize=True)
        return Rendered(out, NAME, "image/png", tuple(notes))
    # 4:4:4 chroma keeps thin red serifs from bleeding into the paper.
    page.convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY, subsampling=0, optimize=True)
    return Rendered(out, NAME, "image/jpeg", tuple(notes))


def render_card(
    text_lines: tuple[str, ...] | list[str], kit: BrandKit, size: tuple[int, int], out: Path
) -> Path:
    """A plain branded card: paper, the logo, a line or two. For video end cards."""
    pal = Palette.of(kit)
    width, height = size
    page = Image.new("RGBA", size, (*pal.paper, 255))
    draw = ImageDraw.Draw(page)
    logo = load_logo(kit.logo, (round(width * 0.72), round(height * 0.22)))
    y = round(height * 0.42)
    if logo is not None:
        page.alpha_composite(logo, ((width - logo.width) // 2, y - logo.height))
    else:
        face, lines = fit(kit.name, SERIF_BOLD, (120, 60), width - 2 * MARGIN, 1)
        draw.text(
            (width // 2, y),
            lines[0] if lines else kit.name,
            font=face,
            fill=pal.primary,
            anchor="ms",
        )
    y += 70
    draw.rectangle((width // 2 - 40, y, width // 2 + 40, y + 3), fill=pal.secondary)
    y += 60
    for index, line in enumerate(text_lines):
        face = font(SERIF_BOLD, 60) if index == 0 else font(SANS, 40)
        colour = pal.primary if index == 0 else mix(pal.ink, pal.paper, 0.2)
        for part in wrap(line, face, width - 2 * MARGIN):
            draw.text((width // 2, y), part, font=face, fill=colour, anchor="ma")
            y += round(_pitch(face, 1.3))
        y += 14
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.suffix.lower() in (".jpg", ".jpeg"):
        page.convert("RGB").save(out, "JPEG", quality=JPEG_QUALITY, subsampling=0)
    else:
        page.save(out, "PNG")
    return out


# --- typesetting -------------------------------------------------------------


def _pitch(face: Font, leading: float) -> float:
    if isinstance(face, ImageFont.FreeTypeFont):
        return face.size * leading
    _, top, _, bottom = face.getbbox("Hg")
    return float(bottom - top) * leading


def _block_height(face: Font, lines: int, leading: float) -> int:
    if lines == 0:
        return 0
    if isinstance(face, ImageFont.FreeTypeFont):
        ascent, descent = face.getmetrics()
    else:
        ascent, descent = round(_pitch(face, 1.0)), 0
    return round((lines - 1) * _pitch(face, leading)) + ascent + descent


def _set_copy(design: PostDesign, width: int, height: int, serif: tuple[str, ...]) -> Copy:
    if height >= STORY_HEIGHT:
        sizes, body_size, body_lines = (108, 60), 40, 3
    elif height >= 1300:  # noqa: PLR2004 - portrait
        sizes, body_size, body_lines = (92, 54), 35, 2
    else:
        sizes, body_size, body_lines = (68, 44), 29, 2
    head_face, head = fit(design.headline, serif, sizes, width, 3)
    body_face = font(SANS, body_size)
    body = balance(design.subline, body_face, width)[:body_lines]
    return Copy(head_face, tuple(head), body_face, tuple(body), width)


def _draw_copy(
    page: Image.Image, copy: Copy, xy: tuple[int, int], colours: tuple[RGB, RGB], centred: bool
) -> None:
    draw = ImageDraw.Draw(page)
    x, y = xy

    def place(line: str, face: Font) -> int:
        return x + (copy.width - width_of(line, face)) // 2 if centred else x

    for index, line in enumerate(copy.headline):
        top = y + round(index * _pitch(copy.headline_font, 1.12))
        draw.text(
            (place(line, copy.headline_font), top), line, font=copy.headline_font, fill=colours[0]
        )
    y += _block_height(copy.headline_font, len(copy.headline), 1.12) + 26
    for index, line in enumerate(copy.body):
        top = y + round(index * _pitch(copy.body_font, 1.35))
        draw.text((place(line, copy.body_font), top), line, font=copy.body_font, fill=colours[1])


def _button_width(text: str) -> int:
    return width_of(text, font(SANS_BOLD, 30)) + 88


def _draw_button(
    page: Image.Image, text: str, xy: tuple[int, int], colours: tuple[RGB, RGB]
) -> None:
    """A pill CTA; colours are (fill, text)."""
    x, y = xy
    box = (x, y, x + _button_width(text), y + BUTTON_HEIGHT)
    paste_round(page, box, BUTTON_HEIGHT // 2, colours[0])
    centre = ((box[0] + box[2]) // 2, (box[1] + box[3]) // 2 + 1)
    ImageDraw.Draw(page).text(centre, text, font=font(SANS_BOLD, 30), fill=colours[1], anchor="mm")


def _draw_badge(
    page: Image.Image, text: str, xy: tuple[int, int], colours: tuple[RGB, RGB]
) -> None:
    """A small tracked-caps label in a pill; colours are (fill, text)."""
    label = text.upper()
    face = font(SANS_BOLD, 24)
    inner = tracked_width(label, face, 4)
    x, y = xy
    paste_round(page, (x, y, x + inner + 48, y + 52), 26, colours[0])
    _, top, _, bottom = face.getbbox(label)
    draw_tracked(
        ImageDraw.Draw(page),
        (x + 24, y + int(52 - (bottom - top)) // 2 - int(top)),
        label,
        face,
        colours[1],
        tracking=4,
    )


def _safe(height: int) -> tuple[int, int]:
    """Extra top and bottom clearance: a story's own UI sits over those bands."""
    if height >= STORY_HEIGHT:
        return round(height * 0.08), round(height * 0.1)
    return 0, 0


# --- the three looks -----------------------------------------------------------


def _editorial(
    photo: Image.Image, design: PostDesign, kit: BrandKit, size: tuple[int, int]
) -> Image.Image:
    """Full-bleed photo; a paper fade from below carries serif words and the logo."""
    pal = Palette.of(kit)
    width, height = size
    top_safe, bottom_safe = _safe(height)
    page = cover(photo, size, 0.1).convert("RGBA")
    copy = _set_copy(design, width - 2 * MARGIN, height, SERIF_BOLD)
    logo = load_logo(kit.logo, (300, 100))
    footer = max(BUTTON_HEIGHT, logo.height if logo else 0)
    footer_top = height - MARGIN - bottom_safe - footer
    copy_top = footer_top - 52 - copy.height
    rule_top = copy_top - 40
    band_top = max(0, rule_top - 300)
    page.alpha_composite(fade((width, height - band_top), pal.paper, 330, 246), (0, band_top))
    draw = ImageDraw.Draw(page)
    draw.rectangle((MARGIN, rule_top, MARGIN + 64, rule_top + 4), fill=pal.secondary)
    _draw_copy(page, copy, (MARGIN, copy_top), (pal.primary, mix(pal.ink, pal.paper, 0.15)), False)
    if logo is not None:
        page.alpha_composite(logo, (MARGIN, footer_top + (footer - logo.height) // 2))
    button_x = width - MARGIN - _button_width(design.cta)
    _draw_button(
        page,
        design.cta,
        (button_x, footer_top + (footer - BUTTON_HEIGHT) // 2),
        (pal.primary, pal.paper),
    )
    if design.badge:
        _draw_badge(page, design.badge, (MARGIN, MARGIN + top_safe), (pal.primary, pal.paper))
    return page


def _bold(
    photo: Image.Image, design: PostDesign, kit: BrandKit, size: tuple[int, int]
) -> Image.Image:
    """A brand-colour field; the photo framed over an offset block; a paper footer."""
    pal = Palette.of(kit)
    width, height = size
    top_safe, bottom_safe = _safe(height)
    page = Image.new("RGBA", size, (*pal.primary, 255))
    footer = 136 + bottom_safe
    page.paste((*pal.paper, 255), (0, height - footer, width, height))
    logo = load_logo(kit.logo, (340, 104))
    if logo is not None:
        page.alpha_composite(
            logo, ((width - logo.width) // 2, height - footer + (136 - logo.height) // 2)
        )
    copy = _set_copy(design, width - 2 * MARGIN, height, SERIF_BOLD)
    button_top = height - footer - 56 - BUTTON_HEIGHT
    copy_top = button_top - 44 - copy.height
    _draw_copy(page, copy, (MARGIN, copy_top), (pal.paper, mix(pal.paper, pal.primary, 0.22)), True)
    _draw_button(
        page,
        design.cta,
        ((width - _button_width(design.cta)) // 2, button_top),
        (pal.paper, pal.primary),
    )
    offset = 26
    card_top = MARGIN + top_safe
    card_h = copy_top - 64 - card_top - offset
    card_w = min(width - 2 * MARGIN - offset, round(card_h * 0.8))
    card_x = (width - card_w - offset) // 2
    page.paste(
        (*pal.secondary, 255),
        (card_x + offset, card_top + offset, card_x + offset + card_w, card_top + offset + card_h),
    )
    page.paste(cover(photo, (card_w, card_h), 0.08), (card_x, card_top))
    ImageDraw.Draw(page).rectangle(
        (card_x + 16, card_top + 16, card_x + card_w - 17, card_top + card_h - 17),
        outline=pal.paper,
        width=2,
    )
    if design.badge:
        _draw_badge(page, design.badge, (card_x - 20, card_top - 18), (pal.paper, pal.primary))
    return page


def _minimal(
    photo: Image.Image, design: PostDesign, kit: BrandKit, size: tuple[int, int]
) -> Image.Image:
    """Paper and air: logo above, the photo in a rounded card, quiet centred type."""
    pal = Palette.of(kit)
    width, height = size
    top_safe, bottom_safe = _safe(height)
    page = Image.new("RGBA", size, (*pal.paper, 255))
    top = MARGIN - 8 + top_safe
    logo = load_logo(kit.logo, (270, 86))
    if logo is not None:
        page.alpha_composite(logo, ((width - logo.width) // 2, top))
        top += logo.height
    copy = _set_copy(design, width - 2 * MARGIN - 40, height, SERIF)
    button_top = height - MARGIN - bottom_safe - BUTTON_HEIGHT
    copy_top = button_top - 44 - copy.height
    _draw_copy(
        page, copy, (MARGIN + 20, copy_top), (pal.primary, mix(pal.ink, pal.paper, 0.3)), True
    )
    _draw_button(
        page,
        design.cta,
        ((width - _button_width(design.cta)) // 2, button_top),
        (pal.primary, pal.paper),
    )
    card_bottom = copy_top - 52
    if design.badge:
        label, face = design.badge.upper(), font(SANS_BOLD, 24)
        label_x = (width - tracked_width(label, face, 6)) // 2
        draw_tracked(
            ImageDraw.Draw(page), (label_x, copy_top - 54), label, face, pal.secondary, tracking=6
        )
        card_bottom -= 50
    card_top = top + 44
    card_h = card_bottom - card_top
    card_w = min(width - 2 * (MARGIN + 48), round(card_h * 0.8))
    box = ((width - card_w) // 2, card_top, (width + card_w) // 2, card_bottom)
    drop_shadow(page, (box[0], box[1] + 14, box[2], box[3] + 14), 36, 22, 70)
    card = cover(photo, (box[2] - box[0], card_h), 0.08)
    page.alpha_composite(rounded(card, 36), box[:2])
    return page


type Style = Callable[[Image.Image, PostDesign, BrandKit, tuple[int, int]], Image.Image]

STYLES: dict[str, Style] = {
    "editorial": _editorial,
    "bold": _bold,
    "minimal": _minimal,
    "poster": poster,
}
