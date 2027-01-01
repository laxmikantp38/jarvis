"""The motion edit's shot list: which photo, which crop, which move, which cut.

Two recipes, both from the product's own photos. A lookbook opens on the full look with a push
in, then punches into the details - neckline, print, sleeve, hem - cutting back to wider frames
of the other photos between them, the way a model turns or walks. A flat-lay pans slowly
across the fabric, pushes in on a detail and pulls back to the whole item, photo by photo.

A crop is never shown larger than MAX_UPSCALE times its own pixels. A detail too small to fill
the frame at that size becomes a card over a blurred copy of its own surroundings, never a
letterbox.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import cycle

from aos.adapters.media.motion_regions import Box, Detail, Regions

WIDTH, HEIGHT = 1080, 1920
MAX_UPSCALE = 1.6
MIN_VIEW = WIDTH / MAX_UPSCALE
"""The narrowest crop, in source pixels, that may fill the frame's width."""
CARD_W, CARD_H = 0.84, 0.78
"""The largest a close-up card may be, as a share of the picture under the header."""
HEAD_ROOM = 0.03
"""Space left above a head, as a share of the picture's height."""
WHOLE_LOOK = 0.95
"""A view this wide beside the person is a look, not a close-up: it shows the head."""
CUT, FLASH, WHIP, ZOOM = "cut", "flash", "whip", "zoom"
PUSH, PULL, PAN, TURN = "push", "pull", "pan", "turn"
DETAIL_ORDER = ("neckline", "embroidery", "print", "sleeve", "hem", "buttons", "texture")
OPENING_SECONDS, CLOSE_SECONDS, WIDE_SECONDS, LAST_SECONDS = 1.5, 1.05, 1.25, 1.6
FLATLAY_SHOTS_SECONDS = 9.2


@dataclass(frozen=True, slots=True)
class Shot:
    photo: int
    seconds: float
    start: Box
    """A frame shot: the 9:16 view at the first frame, in source pixels. A card: its region."""
    end: Box
    card: bool = False
    """A close-up card over a blurred copy of its surroundings, rather than a full-frame view."""
    grow: tuple[float, float] = (1.0, 1.0)
    """A card's size at the first and last frame, as a share of its largest allowed size."""
    turn: float = 0.0
    """Degrees the frame has turned by the last frame (a rotate-zoom)."""
    into: str = CUT
    caption: str = ""
    """The poster headline shown on this shot (empty: no words)."""
    tagline: str = ""
    top: int = 0
    """The row the photo starts at: above it is the header with the logo and the words."""


def lookbook(
    photos: list[Regions], captions: tuple[str, ...], taglines: tuple[str, ...] = ()
) -> list[Shot]:
    """Full look, then close-ups with wider frames between them, then the look again."""
    lead = opening_photo(photos)
    first = photos[lead]
    shots = [
        Shot(lead, OPENING_SECONDS, fit_view(first.size), cover_view(first), into=CUT),
    ]
    others = [i for i in range(len(photos)) if i != lead] or [lead]
    wides = cycle(others)
    moves = cycle((PUSH, TURN, PAN, PULL))
    cuts = cycle((ZOOM, WHIP, FLASH, ZOOM, WHIP))
    closes = pick_details(photos, 4)
    for index, (photo, detail) in enumerate(closes):
        shots.append(close_up(photos[photo], photo, detail, next(moves), next(cuts)))
        if index < len(closes) - 1:
            which = next(wides)
            shots.append(wide(photos[which], which, next(moves), next(cuts), index))
    last = others[-1] if len(others) > 1 else lead
    end = cover_view(photos[last])
    shots.append(Shot(last, LAST_SECONDS, _scaled(end, 1.12, photos[last]), end, into=FLASH))
    # The feature line goes on a wider frame, never over the close-up it would hide.
    middle = next((i for i in range(len(shots) // 2, len(shots) - 1) if not _is_close(shots[i])), 0)
    return _captioned(shots, captions, (0, middle, len(shots) - 1), taglines)


def opening_photo(photos: list[Regions]) -> int:
    """The photo the reel opens on: a clean full look, never a catalogue collage or a size chart.

    The first frame is the whole photo, so a collage of insets (or one covered in printed words)
    showed up as a grid on frame 1. Prefer a photo with no inset panels, then one with a model in
    it, then the least text; the product page's own order breaks ties."""
    return min(
        range(len(photos)),
        key=lambda i: (
            any(d.inset for d in photos[i].details),
            not photos[i].person,
            _text_share(photos[i]),
            i,
        ),
    )


def flatlay(
    photos: list[Regions], captions: tuple[str, ...], taglines: tuple[str, ...] = ()
) -> list[Shot]:
    """Pan across the fabric, push in on a detail, pull out to the whole item; photo by photo,
    the photos with the least printed text first."""
    order = sorted(range(len(photos)), key=lambda i: (_text_share(photos[i]), i))
    shots: list[Shot] = []
    cuts = cycle((CUT, FLASH, CUT, ZOOM))
    beat = 0
    while sum(s.seconds for s in shots) < FLATLAY_SHOTS_SECONDS:
        index = order[(beat // 3) % len(order)]
        regions = photos[index]
        details = [d for d in regions.details if not d.inset] or [Detail("item", regions.subject)]
        detail = details[(beat // 3 + beat // 2) % len(details)]
        kind = ("pan", "push", "pull")[beat % 3]
        shots.append(_flat_beat(kind, regions, index, detail, CUT if not shots else next(cuts)))
        beat += 1
    return _captioned(shots, captions, (0, len(shots) // 2, len(shots) - 1), taglines)


def single(regions: Regions, seconds: float) -> list[Shot]:
    """One photo as one moving shot: a clip standing in for a missing AI clip."""
    start = fit_view(regions.size)
    return [Shot(0, seconds, start, cover_view(regions))]


# --- choosing ------------------------------------------------------------------------------


def pick_details(photos: list[Regions], wanted: int) -> list[tuple[int, Detail]]:
    """Up to `wanted` close-ups, the garment's best parts first, spread over the photos."""
    pool = [(i, d) for i, regions in enumerate(photos) for d in regions.details]
    chosen: list[tuple[int, Detail]] = []
    used_kinds: set[str] = set()
    for kind in DETAIL_ORDER:
        found = [p for p in pool if p[1].kind == kind and p not in chosen]
        if found and len(chosen) < wanted:
            # Prefer a photo not used yet, then a crop of the garment itself over a collage's
            # small inset panel, then the biggest: more of its own pixels, less enlarging.
            seen = {i for i, _ in chosen}
            found.sort(key=lambda p: (p[0] in seen, p[1].inset, -_area(p[1].box)))
            chosen.append(found[0])
            used_kinds.add(kind)
    for item in pool:
        if len(chosen) >= wanted:
            break
        if item not in chosen and item[1].kind not in used_kinds:
            chosen.append(item)
    return chosen


def close_up(regions: Regions, photo: int, detail: Detail, move: str, into: str) -> Shot:
    padded = _padded(detail.box, 0.0 if detail.inset else 0.14, regions.size)
    if not detail.inset:  # as close as the photo's own pixels allow, full frame
        width = max(padded[2] - padded[0], (padded[3] - padded[1]) * WIDTH / HEIGHT)
        view = frame_view(_centre(padded), width, regions.size)
        return _frame_move(regions, photo, view, (move, into), CLOSE_SECONDS)
    grow = {PUSH: (0.92, 1.0), PULL: (1.0, 0.92), TURN: (0.94, 1.0), PAN: (0.96, 1.0)}[move]
    turn = 1.6 if move == TURN else 0.0
    return Shot(photo, CLOSE_SECONDS, padded, padded, True, grow, turn, into)


def wide(regions: Regions, photo: int, move: str, into: str, index: int) -> Shot:
    view = cover_view(regions)
    if index % 2:  # every other wide frame sits a little lower, as if she has stepped closer
        view = frame_view(
            (_centre(view)[0], _centre(view)[1] + (view[3] - view[1]) * 0.08),
            view[2] - view[0],
            regions.size,
        )
    return _frame_move(regions, photo, view, (move, into), WIDE_SECONDS)


def _flat_beat(beat: str, regions: Regions, photo: int, detail: Detail, into: str) -> Shot:
    subject = regions.subject
    if beat == "pan":
        width = max(MIN_VIEW, (subject[2] - subject[0]) * 0.6)
        start = frame_view((subject[0], subject[1]), width, regions.size)
        end = frame_view((subject[2], subject[3]), width, regions.size)
        if abs(start[0] - end[0]) + abs(start[1] - end[1]) < width * 0.08:
            # The photo is too small to travel across: drift in with a slight turn instead.
            return Shot(photo, 1.8, _scaled(start, 1.22, regions), start, turn=2.0, into=into)
        return Shot(photo, 1.8, start, end, into=into)
    if beat == "push":
        return close_up(regions, photo, detail, PUSH, into)
    tight = frame_view(_centre(detail.box), MIN_VIEW, regions.size)
    whole = fit_view(regions.size)
    return Shot(photo, 1.6, tight, _scaled(whole, 1.15, regions), into=into)


def _frame_move(
    regions: Regions, photo: int, view: Box, how: tuple[str, str], seconds: float
) -> Shot:
    move, into = how
    if move == PUSH:
        return Shot(photo, seconds, _scaled(view, 1.1, regions), view, into=into)
    if move == PULL:
        return Shot(photo, seconds, view, _scaled(view, 1.1, regions), into=into)
    if move == TURN:
        return Shot(photo, seconds, _scaled(view, 1.12, regions), view, turn=-2.0, into=into)
    width = view[2] - view[0]
    wider = _scaled(view, 1.06, regions)
    shift = width * 0.07
    left = frame_view(
        (_centre(wider)[0] - shift, _centre(wider)[1]), wider[2] - wider[0], regions.size
    )
    right = frame_view(
        (_centre(wider)[0] + shift, _centre(wider)[1]), wider[2] - wider[0], regions.size
    )
    if left == right:  # nowhere to pan in a narrow photo: a push says it instead
        return Shot(photo, seconds, _scaled(view, 1.1, regions), view, into=into)
    return Shot(photo, seconds, left, right, into=into)


def _is_close(shot: Shot) -> bool:
    return shot.card or shot.seconds == CLOSE_SECONDS


def _captioned(
    shots: list[Shot],
    captions: tuple[str, ...],
    where: tuple[int, ...],
    taglines: tuple[str, ...] = (),
) -> list[Shot]:
    """Headlines (and their taglines) on the chosen beats; never on a close-up card, whose
    blurred surround is no place for a poster line: the next frame shot takes it."""
    pairs = [(c, taglines[i] if i < len(taglines) else "") for i, c in enumerate(captions)]
    pairs = [(c, t) for c, t in pairs if c.strip()]
    taken: set[int] = set()
    for (line, tag), at in zip(pairs, where, strict=False):
        found = _frame_beat(shots, at, taken)
        if found is not None:
            taken.add(found)
            shots[found] = replace(shots[found], caption=line, tagline=tag.strip())
    return shots


def _frame_beat(shots: list[Shot], at: int, taken: set[int]) -> int | None:
    for index in [*range(at, len(shots)), *range(at - 1, -1, -1)]:
        if 0 <= index < len(shots) and not shots[index].card and index not in taken:
            return index
    return None


# --- views ---------------------------------------------------------------------------------


def under(shot: Shot, regions: Regions, top: int) -> Shot:
    """The same shot in the part of the frame below a header `top` pixels tall."""
    if shot.card:
        return replace(shot, top=top)
    start, end = (_below(view, regions, top) for view in (shot.start, shot.end))
    return replace(shot, start=start, end=end, top=top)


def _below(view: Box, regions: Regions, top: int) -> Box:
    """A view whose visible part (under the header) is as wide as before, never cutting off a head
    the view had in it. The rest reaches up behind the header, where nothing is seen."""
    wide_, high = view[2] - view[0], float(regions.size[1])
    tall = wide_ * (HEIGHT - top) / WIDTH
    y = _centre(view)[1] - tall / 2
    x0, head, x1, _ = regions.subject
    whole = regions.person and wide_ >= (x1 - x0) * WHOLE_LOOK
    if whole or view[1] <= head:
        y = min(y, head - tall * HEAD_ROOM)
    y = 0.0 if tall >= high else min(max(y, 0.0), high - tall)
    return (view[0], y + tall - wide_ * HEIGHT / WIDTH, view[2], y + tall)


def frame_view(centre: tuple[float, float], width: float, size: tuple[int, int]) -> Box:
    """A 9:16 view this wide around `centre`, kept inside the photo along each side it fits."""
    w, h = size
    width = max(width, MIN_VIEW)
    height = width * HEIGHT / WIDTH
    cx = _clamp(centre[0], width, w)
    cy = _clamp(centre[1], height, h)
    return (cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)


def fit_view(size: tuple[int, int]) -> Box:
    """The whole photo in view, centred; what is left over is blurred fill."""
    w, h = size
    return frame_view((w / 2, h / 2), max(w, h * WIDTH / HEIGHT), size)


def cover_view(regions: Regions) -> Box:
    """The largest 9:16 view inside the photo, centred on the person or product."""
    w, h = regions.size
    return frame_view(_centre(regions.subject), min(w, h * WIDTH / HEIGHT), regions.size)


def _scaled(view: Box, factor: float, regions: Regions | tuple[int, int]) -> Box:
    size = regions.size if isinstance(regions, Regions) else regions
    return frame_view(_centre(view), (view[2] - view[0]) * factor, size)


def _text_share(regions: Regions) -> float:
    w, h = regions.size
    return sum(_area(t) for t in regions.text) / max(1.0, float(w * h))


def _area(box: Box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def _clamp(centre: float, span: float, limit: int) -> float:
    if span >= limit:
        return limit / 2
    return min(max(centre, span / 2), limit - span / 2)


def _centre(box: Box) -> tuple[float, float]:
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


def _padded(box: Box, share: float, size: tuple[int, int]) -> Box:
    w, h = size
    pad_x, pad_y = (box[2] - box[0]) * share, (box[3] - box[1]) * share
    return (
        max(0.0, box[0] - pad_x),
        max(0.0, box[1] - pad_y),
        min(float(w), box[2] + pad_x),
        min(float(h), box[3] + pad_y),
    )
