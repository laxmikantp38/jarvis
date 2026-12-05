"""Images as something the model can look at.

The manager checks her own render and the chief reads a screenshot, so a
file a tool produced goes back to the model as an image block. Downscaled
first: a 4K screenshot is several megabytes of base64 that buys no extra
judgement over 1568 pixels on the long edge.
"""

from __future__ import annotations

import base64
import io
import logging
from pathlib import Path

from PIL import Image, UnidentifiedImageError

log = logging.getLogger(__name__)

LONG_EDGE = 1568
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def image_block(path: Path) -> dict[str, object] | None:
    if path.suffix.lower() not in IMAGE_SUFFIXES or not path.is_file():
        return None
    try:
        with Image.open(path) as opened:
            picture = opened.convert("RGB")
    except (OSError, UnidentifiedImageError):
        log.warning("could not open %s to show the model", path)
        return None
    picture.thumbnail((LONG_EDGE, LONG_EDGE))
    buffer = io.BytesIO()
    picture.save(buffer, format="JPEG", quality=85)
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": "image/jpeg",
            "data": base64.standard_b64encode(buffer.getvalue()).decode("ascii"),
        },
    }
