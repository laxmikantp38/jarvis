"""Where the person and the details sit in a product photo, for the motion edit's crops.

The vision model is asked once per photo for boxes - the person (or the product), up to five
details worth a close-up, and any printed words - and the answer is kept beside the photo so
the same photo is never asked about twice. Without a vision model, or when its answer does not
hold together, fixed proportions of a person-shaped frame stand in: neckline about 12-35 %
from the top, print 35-60 %, a sleeve on the side, the hem 70-90 %.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from aos.ports.media import MediaError, Vision

log = logging.getLogger(__name__)

type Box = tuple[float, float, float, float]
"""x0, y0, x1, y1 in the photo's own pixels."""

LOOKBOOK, FLATLAY = "lookbook", "flatlay"
SCALE = 1000.0
"""The vision model answers boxes on a 0-1000 grid (seen 2026-12-09); the question asks for it."""
MIN_SIDE = 0.06
"""A box narrower or shorter than this share of the photo is noise, not a detail."""
QUESTION = (
    "Find regions in this product photo. Answer with JSON only, no prose: "
    '{"person": [x0, y0, x1, y1] or null, "product": [x0, y0, x1, y1] or null, '
    '"details": [{"kind": "neckline" | "print" | "embroidery" | "sleeve" | "hem" | "buttons" '
    '| "texture" | "product", "box": [x0, y0, x1, y1]}], "text": [[x0, y0, x1, y1]]}. '
    "Coordinates are on a 0-1000 scale of the image width and height. person is the main "
    "person's (or mannequin's) whole body; product is the whole garment or item when no "
    "one wears it. details "
    "are up to 5 regions worth a close-up; on a catalogue collage include each inset close-up "
    "panel as its own detail. text lists areas with printed words or logos."
)
_JSON = re.compile(r"\{.*\}", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Detail:
    kind: str
    box: Box
    inset: bool = False
    """A separate close-up panel of a catalogue collage: shown alone, never with its neighbours."""


@dataclass(frozen=True, slots=True)
class Regions:
    size: tuple[int, int]
    subject: Box
    """The person wearing it, or the product itself."""
    details: tuple[Detail, ...]
    text: tuple[Box, ...] = ()
    found_by: str = "heuristic"
    person: bool = False
    """Someone wears it (seen by the vision model, never assumed)."""


class RegionFinder:
    def __init__(self, vision: Vision | None = None) -> None:
        self._vision = vision

    def regions(self, still: Path, style: str) -> Regions:
        size = image_size(still)
        sidecar = still.with_name(f"{still.name}.regions.json")
        answer = _read(sidecar)
        if answer is None and self._vision is not None:
            try:
                answer = self._vision.describe((still,), QUESTION)
            except MediaError as failure:
                log.info("vision could not read %s: %s", still.name, failure)
            else:
                if parse(answer, size) is not None:  # a muddled answer is asked for again
                    _write(sidecar, answer)
        found = parse(answer, size) if answer else None
        return found or heuristic(size, style)


def image_size(still: Path) -> tuple[int, int]:
    try:
        with Image.open(still) as opened:
            return opened.size
    except (OSError, UnidentifiedImageError):
        msg = f"{still.name} is not a picture"
        raise MediaError(msg) from None


def heuristic(size: tuple[int, int], style: str) -> Regions:
    """Fixed proportions: a person-shaped frame for a lookbook, the middle for a flat-lay."""
    w, h = size
    if style == FLATLAY:
        subject = (w * 0.04, h * 0.04, w * 0.96, h * 0.96)
        details: tuple[Detail, ...] = (
            Detail("texture", _part(subject, (0.30, 0.30), (0.40, 0.30))),
            Detail("print", _part(subject, (0.08, 0.10), (0.40, 0.32))),
            Detail("texture", _part(subject, (0.52, 0.58), (0.40, 0.32))),
        )
        return Regions(size, subject, details)
    body_w = min(w, h * 0.62)
    subject = ((w - body_w) / 2, 0.0, (w + body_w) / 2, float(h))
    details = (
        Detail("neckline", _part(subject, (0.28, 0.12), (0.44, 0.23))),
        Detail("print", _part(subject, (0.22, 0.35), (0.56, 0.25))),
        Detail("sleeve", _part(subject, (0.0, 0.25), (0.40, 0.30))),
        Detail("hem", _part(subject, (0.18, 0.70), (0.64, 0.20))),
    )
    return Regions(size, subject, details)


def parse(answer: str, size: tuple[int, int]) -> Regions | None:
    """The model's JSON as regions in pixels; None when it does not hold together."""
    found = _JSON.search(answer)
    if found is None:
        return None
    try:
        raw = json.loads(found.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(raw, dict):
        return None
    person = _box(raw.get("person"), size)
    subject = person or _box(raw.get("product"), size)
    details_raw = raw.get("details")
    if subject is None or not isinstance(details_raw, list):
        return None
    details: list[Detail] = []
    for item in details_raw[:6]:
        if not isinstance(item, dict):
            continue
        box = _box(item.get("box"), size)
        if box is None or _covers(box, subject):
            continue
        kind = str(item.get("kind") or "detail").strip().lower()[:20]
        details.append(Detail(kind, box, inset=not _inside(_centre(box), subject)))
    texts = raw.get("text")
    lines = texts if isinstance(texts, list) else []
    text = tuple(b for t in lines if (b := _box(t, size, smallest=0.005)))
    return Regions(size, subject, tuple(details), text, "vision", person is not None)


# --- geometry ------------------------------------------------------------------------------


def _part(box: Box, at: tuple[float, float], span: tuple[float, float]) -> Box:
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return (x0 + w * at[0], y0 + h * at[1], x0 + w * (at[0] + span[0]), y0 + h * (at[1] + span[1]))


def _box(raw: object, size: tuple[int, int], smallest: float = MIN_SIDE) -> Box | None:
    if isinstance(raw, dict):
        raw = [raw.get(side) for side in ("left", "top", "right", "bottom")]
    if not isinstance(raw, list) or len(raw) != 4:  # noqa: PLR2004 - four corners
        return None
    try:
        x0, y0, x1, y1 = (min(max(float(v), 0.0), SCALE) / SCALE for v in raw)
    except (TypeError, ValueError):
        return None
    if x1 - x0 < smallest or y1 - y0 < smallest:
        return None
    w, h = size
    return (x0 * w, y0 * h, x1 * w, y1 * h)


def _centre(box: Box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _inside(point: tuple[float, float], box: Box) -> bool:
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def _covers(box: Box, subject: Box) -> bool:
    """A 'detail' as big as the whole subject is no close-up."""
    area = (box[2] - box[0]) * (box[3] - box[1])
    whole = (subject[2] - subject[0]) * (subject[3] - subject[1])
    return whole > 0 and area > whole * 0.7


def _read(sidecar: Path) -> str | None:
    try:
        return sidecar.read_text("utf-8") if sidecar.is_file() else None
    except OSError:
        return None


def _write(sidecar: Path, answer: str) -> None:
    try:
        sidecar.write_text(answer, "utf-8")
    except OSError:
        log.info("could not keep the regions of %s", sidecar.name)
