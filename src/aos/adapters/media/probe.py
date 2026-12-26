"""How big a media file is, and how long: for content QA, read locally, never uploaded."""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from aos.adapters.media import ffmpeg_tools
from aos.ports.media import MediaError

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm"}
_SIZE = re.compile(r"Video:.*?(\d{2,5})x(\d{2,5})")


def probe_media(path: Path) -> tuple[int, int, float]:
    """(width, height, seconds); seconds is 0 for an image."""
    if path.suffix.lower() in VIDEO_SUFFIXES:
        found = _SIZE.search(ffmpeg_tools.banner(path))
        if found is None:
            msg = f"cannot tell the size of {path.name}"
            raise MediaError(msg)
        return int(found.group(1)), int(found.group(2)), ffmpeg_tools.duration(path)
    try:
        with Image.open(path) as image:
            width, height = image.size
    except (UnidentifiedImageError, OSError) as failure:
        msg = f"{path.name} is not a readable image: {failure}"
        raise MediaError(msg) from failure
    return width, height, 0.0
