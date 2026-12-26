"""Render checks for the poster words: one middle frame per beat, and what it shows.

After a render, `extract_mid_frames` takes the middle frame of each shot with ffmpeg;
`measured_contrast` reads the real contrast of the words against the photo in that frame, and
`covers` says how much of a zone (the face) the words' box covers. QA and the tests use them.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from PIL import Image

from aos.adapters.media import reel_text
from aos.adapters.media.canvas import RGB
from aos.adapters.media.ffmpeg_tools import run
from aos.adapters.media.motion_plan import Shot
from aos.adapters.media.motion_regions import Box

INK_DISTANCE = 70
"""How far (sum of channel differences) a pixel may be from the ink and still count as ink."""


def mid_times(shots: Sequence[Shot]) -> list[float]:
    """The time in seconds of the middle of each shot."""
    times: list[float] = []
    start = 0.0
    for shot in shots:
        times.append(round(start + shot.seconds / 2, 3))
        start += shot.seconds
    return times


def extract_mid_frames(video: Path, times: Sequence[float], out_dir: Path) -> list[Path]:
    """One PNG per time, taken from `video` with ffmpeg, named mid-1.png, mid-2.png..."""
    out_dir.mkdir(parents=True, exist_ok=True)
    frames = []
    for index, moment in enumerate(times, 1):
        target = out_dir / f"mid-{index}.png"
        run("-ss", f"{moment:.3f}", "-i", str(video), "-frames:v", "1", str(target))
        frames.append(target)
    return frames


def measured_contrast(frame: Image.Image, box: Box, ink: RGB) -> float:
    """The WCAG contrast of the ink-coloured pixels against the rest of the pixels in `box`.

    1.0 when there is no ink in the box (nothing was drawn there)."""
    crop = frame.convert("RGB").crop(tuple(round(v) for v in box))  # type: ignore[arg-type]
    pixels = list(crop.get_flattened_data())
    background = [
        p for p in pixels if sum(abs(a - b) for a, b in zip(p, ink, strict=True)) > INK_DISTANCE
    ]
    inked = len(pixels) - len(background)
    if not background or inked == 0:
        return 1.0
    mean = [sum(p[i] for p in background) / len(background) for i in range(3)]
    light = reel_text.luminance((round(mean[0]), round(mean[1]), round(mean[2])))
    return reel_text.contrast(ink, light)


def covers(box: Box, zone: Box | None) -> float:
    """The share of `box` that lies inside `zone`."""
    if zone is None:
        return 0.0
    w = min(box[2], zone[2]) - max(box[0], zone[0])
    h = min(box[3], zone[3]) - max(box[1], zone[1])
    area = (box[2] - box[0]) * (box[3] - box[1])
    return max(0.0, w) * max(0.0, h) / area if area else 0.0
