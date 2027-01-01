"""A supplier's catalogue page cut down to the model wearing the product.

Many product photos are catalogue pages: the model on one side, close-up panels and the
supplier's own series name and size list on the other. Shown whole, a reel carries another
company's words. This keeps the column with the person and leaves the panels and the print out.
"""

from __future__ import annotations

from dataclasses import replace

from PIL import Image

from aos.adapters.media.motion_plan import MIN_VIEW
from aos.adapters.media.motion_regions import Box, Regions

PAD = 0.06
"""Room left beside the person, as a share of the photo's width."""
KEEP = 0.7
"""A cut that would take more than the rest of the person's width is not made."""
MAX_GROW = 2.0
"""The kept column may be enlarged this much to fill the frame."""


def clean(photo: Image.Image, regions: Regions) -> tuple[Image.Image, Regions]:
    """The photo and its regions without the printed column; unchanged when there is none."""
    panels = [d.box for d in regions.details if d.inset]
    if not regions.person or not (panels or regions.text):
        return photo, regions
    left, right = _column(regions, [*regions.text, *panels])
    if right - left >= photo.width - 1:
        return photo, regions
    box = (round(left), 0, round(right), photo.height)
    grow = min(MAX_GROW, max(1.0, MIN_VIEW / (box[2] - box[0])))
    size = (round((box[2] - box[0]) * grow), round(photo.height * grow))
    cut = photo.crop(box).resize(size, Image.Resampling.LANCZOS)

    def moved(old: Box) -> Box | None:
        x0, x1 = max(old[0], left), min(old[2], right)
        if x1 - x0 < (old[2] - old[0]) * 0.5:
            return None
        return ((x0 - left) * grow, old[1] * grow, (x1 - left) * grow, old[3] * grow)

    details = tuple(
        replace(d, box=box_) for d in regions.details if not d.inset and (box_ := moved(d.box))
    )
    text = tuple(
        (
            (max(t[0], left) - left) * grow,
            t[1] * grow,
            (min(t[2], right) - left) * grow,
            t[3] * grow,
        )
        for t in regions.text
        if min(t[2], right) - max(t[0], left) > 1
    )
    subject = moved(regions.subject) or (0.0, 0.0, float(size[0]), float(size[1]))
    return cut, replace(regions, size=size, subject=subject, details=details, text=text)


def usable(found: list[Regions]) -> list[int]:
    """The photos to use, in order: those with print still on them only if nothing else is left."""
    bare = [i for i, r in enumerate(found) if not r.text and not any(d.inset for d in r.details)]
    return bare or list(range(len(found)))


def _column(regions: Regions, others: list[Box]) -> tuple[float, float]:
    """The person's column, pulled in from each side past the print and panels beside them."""
    width = regions.size[0]
    x0, _, x1, _ = regions.subject
    middle, least = (x0 + x1) / 2, (x1 - x0) * KEEP
    left, right = max(0.0, x0 - width * PAD), min(float(width), x1 + width * PAD)
    for box in sorted(others, key=lambda b: abs((b[0] + b[2]) / 2 - middle)):
        if box[2] <= middle and right - box[2] >= least:
            left = max(left, box[2])
        elif box[0] >= middle and box[0] - left >= least:
            right = min(right, box[0])
    return left, right
