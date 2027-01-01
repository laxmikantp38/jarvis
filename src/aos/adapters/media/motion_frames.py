"""Frames for the motion edit: each shot's camera move, its cut, its caption.

A frame shot samples a plate - the photo around the shot's views at the largest scale the move
needs, with a blurred copy of the photo wherever a view runs past its edges - through a 9:16
window that moves, and may turn, a little every frame. A card shot puts the close-up on a
rounded card with a soft shadow over a blurred, slowly drifting copy of its own surroundings.
Pillow resamples with sub-pixel boxes, so the moves are smooth where ffmpeg's zoompan steps.
The cuts are drawn here too: a flash through white, a whip pan with motion blur, a punch zoom.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageEnhance, ImageFilter

from aos.adapters.media.canvas import round_mask
from aos.adapters.media.motion_plan import (
    CARD_H,
    CARD_W,
    FLASH,
    HEIGHT,
    MAX_UPSCALE,
    WHIP,
    WIDTH,
    Shot,
)
from aos.adapters.media.motion_plan import ZOOM as PUNCH
from aos.adapters.media.motion_regions import Box
from aos.adapters.media.reel_text import PosterLayer

FPS = 30
WORKERS = 1
"""One: with three, and an encoder on every core, a reel took the whole computer."""
"""Frames drawn at once; leaves a core for ffmpeg and the rest of the machine."""
LANCZOS, BILINEAR, BICUBIC = (
    Image.Resampling.LANCZOS,
    Image.Resampling.BILINEAR,
    Image.Resampling.BICUBIC,
)
TURN_MARGIN = 1.08
"""How much wider a turning frame is drawn, so its corners never show the edge."""
CARD_RADIUS, CARD_DROP = 30, 22
CARD_CENTRE = 0.47
"""A card sits a little above the middle of the picture, clear of the platform's own caption."""
CAPTION_FADE = 7
# Each cut as frames before it (out) and after it (in): (zoom, sideways shift, blur, white).
OUT = {
    FLASH: ((1, 0, 0, 0.3), (1, 0, 0, 0.7)),
    WHIP: ((1, 0.04, 14, 0), (1, 0.12, 34, 0), (1, 0.26, 70, 0), (1, 0.44, 110, 0)),
    PUNCH: ((1.04, 0, 0, 0), (1.1, 0, 1, 0), (1.2, 0, 3, 0), (1.34, 0, 6, 0)),
}
IN = {
    FLASH: ((1, 0, 0, 0.95), (1, 0, 0, 0.6), (1, 0, 0, 0.3), (1, 0, 0, 0.1)),
    WHIP: ((1, -0.44, 110, 0), (1, -0.26, 70, 0), (1, -0.12, 34, 0), (1, -0.04, 14, 0)),
    PUNCH: ((1.2, 0, 4, 0), (1.08, 0, 2, 0), (1.02, 0, 0, 0)),
}

type Kick = tuple[float, float, float, float]


@dataclass(frozen=True)
class Prepared:
    """A shot ready to draw: its plate or card, and its caption layer."""

    shot: Shot
    plate: Image.Image
    origin: tuple[float, float] = (0.0, 0.0)
    """A frame shot: where the plate's top-left corner sits in the photo."""
    scale: float = 1.0
    """A frame shot: plate pixels per photo pixel."""
    card: Image.Image | None = None
    shadow: Image.Image | None = None
    overlay: Image.Image | PosterLayer | None = None


def prepare(
    shot: Shot, photo: Image.Image, overlay: Image.Image | PosterLayer | None
) -> Prepared:
    if shot.card:
        return _prepare_card(shot, photo, overlay)
    margin = TURN_MARGIN if shot.turn else 1.0
    union = _grow(_union(shot.start, shot.end), margin)
    scale = min(MAX_UPSCALE, WIDTH / min(_w(shot.start), _w(shot.end)))
    size = (max(1, math.ceil(_w(union) * scale)), max(1, math.ceil(_h(union) * scale)))
    plate = _fill(photo, size)
    inside = (
        max(0.0, union[0]),
        max(0.0, union[1]),
        min(float(photo.width), union[2]),
        min(float(photo.height), union[3]),
    )
    if _w(inside) > 1 and _h(inside) > 1:
        at = (round((inside[0] - union[0]) * scale), round((inside[1] - union[1]) * scale))
        part = photo.resize(
            (round(_w(inside) * scale), round(_h(inside) * scale)), LANCZOS, box=inside
        )
        plate.paste(_crisp(part, scale), at)
    return Prepared(shot, plate, (union[0], union[1]), scale, overlay=overlay)


def frames(ready: list[Prepared], workers: int = WORKERS) -> Iterator[Image.Image]:
    """Every frame of every shot, in order, cuts included; drawn a few at a time in parallel
    (Pillow lets go of the interpreter while it resamples), never more than a window ahead."""
    jobs: list[tuple[Prepared, int, int, str]] = []
    for index, item in enumerate(ready):
        count = max(1, round(item.shot.seconds * FPS))
        after = ready[index + 1].shot.into if index + 1 < len(ready) else ""
        jobs += [(item, frame, count, after) for frame in range(count)]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        window: deque[Future[Image.Image]] = deque()
        for job in jobs:
            window.append(pool.submit(_one, *job))
            if len(window) > workers * 2:
                yield window.popleft().result()
        while window:
            yield window.popleft().result()


def _one(item: Prepared, frame: int, count: int, after: str) -> Image.Image:
    t = frame / max(1, count - 1)
    image = _draw(item, _ease(t))
    kick = _kick(item.shot.into, after, frame, count)
    if kick is not None:
        image = _apply(image, kick)
    if item.overlay is not None:
        image = _caption(image, item.overlay, frame)
    return image


# --- frame shots ---------------------------------------------------------------------------


def _draw(item: Prepared, e: float) -> Image.Image:
    shot = item.shot
    if item.card is not None:
        return _draw_card(item, e)
    view = [a + (b - a) * e for a, b in zip(shot.start, shot.end, strict=True)]
    ox, oy = item.origin
    box = (
        (view[0] - ox) * item.scale,
        (view[1] - oy) * item.scale,
        (view[2] - ox) * item.scale,
        (view[3] - oy) * item.scale,
    )
    angle = math.radians(shot.turn * e)
    if not angle:
        pw, ph = item.plate.size  # rounding can put a corner a hair outside the plate
        inside = (max(0.0, box[0]), max(0.0, box[1]), min(pw, box[2]), min(ph, box[3]))
        return item.plate.resize((WIDTH, HEIGHT), LANCZOS, box=inside)
    # One affine step from the plate: turned and scaled about the view's centre.
    k = (box[2] - box[0]) / WIDTH
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    cos, sin = math.cos(angle) * k, math.sin(angle) * k
    hw, hh = WIDTH / 2, HEIGHT / 2
    coefficients = (cos, -sin, cx - cos * hw + sin * hh, sin, cos, cy - sin * hw - cos * hh)
    return item.plate.transform((WIDTH, HEIGHT), Image.Transform.AFFINE, coefficients, BILINEAR)


def _fill(photo: Image.Image, size: tuple[int, int]) -> Image.Image:
    """A blurred, dimmed copy of the photo covering `size`: the fill, never black bars."""
    small = photo.copy()
    small.thumbnail((96, 96))
    scale = max(size[0] / small.width, size[1] / small.height)
    grown = small.filter(ImageFilter.GaussianBlur(3)).resize(
        (math.ceil(small.width * scale), math.ceil(small.height * scale)), BILINEAR
    )
    left, top = (grown.width - size[0]) // 2, (grown.height - size[1]) // 2
    blurred = grown.crop((left, top, left + size[0], top + size[1]))
    return ImageEnhance.Brightness(blurred).enhance(0.84)


def _crisp(part: Image.Image, scale: float) -> Image.Image:
    """Enlarged photo pixels get a light unsharp mask, so 1.6x still reads sharp."""
    if scale <= 1.05:  # noqa: PLR2004 - at its own size it needs nothing
        return part
    return part.filter(ImageFilter.UnsharpMask(radius=1.6, percent=70, threshold=2))


# --- card shots ----------------------------------------------------------------------------


def _prepare_card(
    shot: Shot, photo: Image.Image, overlay: Image.Image | PosterLayer | None
) -> Prepared:
    region = shot.start
    scale = min(MAX_UPSCALE, WIDTH * CARD_W / _w(region), (HEIGHT - shot.top) * CARD_H / _h(region))
    size = (max(1, round(_w(region) * scale)), max(1, round(_h(region) * scale)))
    card = _crisp(photo.resize(size, LANCZOS, box=region), scale).convert("RGBA")
    card.putalpha(round_mask(size, CARD_RADIUS))
    shadow = Image.new("RGBA", (size[0] + 120, size[1] + 120), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 150), (60, 60 + CARD_DROP), round_mask(size, CARD_RADIUS))
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))
    around = _grow(region, 2.2)
    x0, y0, x1, y1 = _clip(around, photo)
    back = _fill(photo.crop((round(x0), round(y0), round(x1), round(y1))), _bg_size())
    return Prepared(shot, back, card=card, shadow=shadow, overlay=overlay)


def _draw_card(item: Prepared, e: float) -> Image.Image:
    shot = item.shot
    assert item.card is not None  # noqa: S101 - only card shots get here
    assert item.shadow is not None  # noqa: S101
    drift = 1.0 + 0.07 * (1 - e)  # the background settles while the card grows: depth
    bw, bh = item.plate.size
    cw, ch = bw / drift, bh / drift
    frame = item.plate.resize(
        (WIDTH, HEIGHT), BILINEAR, box=((bw - cw) / 2, (bh - ch) / 2, (bw + cw) / 2, (bh + ch) / 2)
    )
    grow = shot.grow[0] + (shot.grow[1] - shot.grow[0]) * e
    card, shadow = item.card, item.shadow
    if abs(grow - 1.0) > 0.002:  # noqa: PLR2004 - a no-op resize is a wasted frame
        card = card.resize((round(card.width * grow), round(card.height * grow)), LANCZOS)
        shadow = shadow.resize((round(shadow.width * grow), round(shadow.height * grow)), BILINEAR)
    if shot.turn:
        card = card.rotate(shot.turn * e, BICUBIC, expand=True)
        shadow = shadow.rotate(shot.turn * e, BICUBIC, expand=True)
    cy = shot.top + round((HEIGHT - shot.top) * CARD_CENTRE)
    frame.paste(shadow, ((WIDTH - shadow.width) // 2, cy - shadow.height // 2), shadow)
    frame.paste(card, ((WIDTH - card.width) // 2, cy - card.height // 2), card)
    return frame


def _bg_size() -> tuple[int, int]:
    return (round(WIDTH * 1.08), round(HEIGHT * 1.08))


# --- cuts and captions ---------------------------------------------------------------------


def _kick(into: str, after: str, frame: int, count: int) -> Kick | None:
    leading = IN.get(into, ())
    if frame < len(leading):
        return leading[frame]
    trailing = OUT.get(after, ())
    from_end = count - 1 - frame
    if from_end < len(trailing):
        return trailing[len(trailing) - 1 - from_end]
    return None


def _apply(image: Image.Image, kick: Kick) -> Image.Image:
    zoom, shift, blur, white = kick
    if zoom > 1.0:
        w, h = WIDTH / zoom, HEIGHT / zoom
        box = ((WIDTH - w) / 2, (HEIGHT - h) / 2, (WIDTH + w) / 2, (HEIGHT + h) / 2)
        image = image.resize((WIDTH, HEIGHT), BILINEAR, box=box)
    if shift:
        image = ImageChops.offset(image, round(WIDTH * shift), 0)
        factor = max(1.0, blur / 3)
        narrow = image.resize((max(1, round(WIDTH / factor)), HEIGHT), Image.Resampling.BOX)
        image = narrow.resize((WIDTH, HEIGHT), BILINEAR)
    elif blur:
        image = image.filter(ImageFilter.BoxBlur(blur))
    if white:
        image = Image.blend(image, Image.new("RGB", image.size, (255, 255, 255)), white)
    return image


def _caption(image: Image.Image, overlay: Image.Image | PosterLayer, frame: int) -> Image.Image:
    if isinstance(overlay, PosterLayer):  # the poster words arrive part by part
        poster = image.convert("RGBA")
        overlay.apply(poster, frame)
        return poster.convert("RGB")
    layer = overlay
    if frame < CAPTION_FADE:
        share = (frame + 1) / (CAPTION_FADE + 1)
        alpha = overlay.getchannel("A").point(lambda v: round(v * share))
        layer = overlay.copy()
        layer.putalpha(alpha)
    base = image.convert("RGBA")
    base.alpha_composite(layer)
    return base.convert("RGB")


# --- geometry ------------------------------------------------------------------------------


def _ease(t: float) -> float:
    """Quick off the mark, gently settling: a hand-held operator's push, not a robot's."""
    return float(1 - (1 - t) ** 1.7)


def _w(box: Box) -> float:
    return box[2] - box[0]


def _h(box: Box) -> float:
    return box[3] - box[1]


def _union(a: Box, b: Box) -> Box:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _grow(box: Box, factor: float) -> Box:
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    w, h = _w(box) * factor / 2, _h(box) * factor / 2
    return (cx - w, cy - h, cx + w, cy + h)


def _clip(box: Box, photo: Image.Image) -> Box:
    return (
        max(0.0, box[0]),
        max(0.0, box[1]),
        min(float(photo.width), box[2]),
        min(float(photo.height), box[3]),
    )
