"""A vertical story picture for a reel: a frame of the reel with the price and the shop line on it.

Instagram and Facebook stories made through the API are a plain picture: the API cannot add a
link sticker, so the words are baked into the picture itself ("Shop at ghumr.in"). The frame is
taken from the reel; the text is drawn with the same serif faces as the poster text, on a dark
fade so it reads over any footage. Rendered on the machine, nothing is downloaded.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from aos.adapters.media import ffmpeg_tools
from aos.adapters.media.canvas import cover, font, open_image, width_of, wrap
from aos.adapters.media.reel_text import HEADLINE_FONTS, TAGLINE_FONTS
from aos.ports.media import MediaError

SIZE = (1080, 1920)
SHOP_LINE = "Shop at ghumr.in"
MARGIN = 80
RUPEE = "\u20b9"


def story_picture(video: Path, out: Path, *, name: str, price: str, sizes: str = "") -> Path:
    """Write a 1080x1920 JPEG story for `video` and return its path."""
    frame = out.with_suffix(".frame.png")
    try:
        seconds = max(0.0, min(1.0, ffmpeg_tools.duration(video) / 2))
        ffmpeg_tools.run("-ss", f"{seconds:.2f}", "-i", str(video), "-frames:v", "1", str(frame))
        if not frame.is_file():
            raise MediaError("could not take a frame from the reel for the story")
        picture = compose(open_image(frame), name=name, price=price, sizes=sizes)
    finally:
        frame.unlink(missing_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    picture.save(out, "JPEG", quality=92)
    return out


def compose(base: Image.Image, *, name: str, price: str, sizes: str = "") -> Image.Image:
    """The picture itself (testable without ffmpeg): fade at the foot, name, price, shop line."""
    canvas = cover(base, SIZE, focus_y=0.25).convert("RGBA")
    fade = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    top = int(SIZE[1] * 0.52)
    drawing = ImageDraw.Draw(fade)
    for y in range(top, SIZE[1]):
        alpha = int(235 * ((y - top) / (SIZE[1] - top)) ** 1.4)
        drawing.line([(0, y), (SIZE[0], y)], fill=(12, 10, 10, alpha))
    canvas = Image.alpha_composite(canvas, fade)
    draw = ImageDraw.Draw(canvas)
    width = SIZE[0] - 2 * MARGIN
    headline = font(HEADLINE_FONTS, 70)
    body = font(TAGLINE_FONTS, 64)
    shop = font(TAGLINE_FONTS, 58)
    symbol = RUPEE if _has_glyph(body, RUPEE) else "Rs "
    money = f"{symbol}{price}" + (f"  |  {sizes}" if sizes else "")
    lines = [(line, headline, (255, 253, 249)) for line in wrap(name, headline, width)[:3]]
    lines += [(money, body, (233, 200, 120)), (SHOP_LINE, shop, (255, 253, 249))]
    y = SIZE[1] - 150 - sum(_height(face) + 26 for _, face, _ in lines)
    for text, face, colour in lines:
        draw.text(((SIZE[0] - width_of(text, face)) // 2, y), text, font=face, fill=colour)
        y += _height(face) + 26
    bar_y = SIZE[1] - 128
    middle = SIZE[0] // 2
    draw.line([(middle - 90, bar_y), (middle + 90, bar_y)], fill=(201, 164, 92), width=3)
    return canvas.convert("RGB")


def _height(face: object) -> int:
    _, top, _, bottom = face.getbbox("\u00c5Hgjy")  # type: ignore[attr-defined]
    return int(bottom - top)


def _has_glyph(face: object, char: str) -> bool:
    """False when the face would draw its blank box for this character."""
    try:
        drawn = face.getmask(char).tobytes()  # type: ignore[attr-defined]
        blank = face.getmask("\U0010fffe").tobytes()  # type: ignore[attr-defined]
    except (AttributeError, OSError, ValueError):
        return False
    return drawn != blank
