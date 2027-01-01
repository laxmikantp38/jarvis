"""The header every reel shot wears: the logo, always top-centre, and the shot's words under it.

A product photo is filled by the garment, so words laid on the photo end up on the clothes. The
header is its own cream strip across the top of the frame instead, and the photo starts where it
ends (`motion_plan.under`). Nothing is ever drawn over the photo, so the words and the logo cannot
cover the garment or the face, whatever the picture. A shot without words has a shorter header.

Words too long for the strip are set in two lines, then smaller; they always fit or are dropped.
"""

from __future__ import annotations

from dataclasses import dataclass

from aos.adapters.media import reel_text
from aos.adapters.media.motion_plan import HEIGHT, WIDTH
from aos.adapters.media.motion_regions import Box

LOGO_TOP, LOGO_BOX = 130, (420, 146)
"""Under the platform's own top bar, and about 40% of the width."""
LOGO_GAP, WORDS_GAP, FOOT = 30, 26, 34
WORDS_WIDTH = 920
MAX_HEADER = round(HEIGHT * 0.38)
"""The photo keeps at least the other 62% of the frame."""
SCALES = ((True, 0.78), (True, 0.62), (False, 0.62), (False, 0.5))
"""(headline on one line, size): tried in turn until the words fit the strip."""
DARK_DEFAULT, GOLD_DEFAULT, CREAM = (122, 16, 32), (232, 193, 112), (255, 249, 238)


@dataclass(frozen=True)
class Placement:
    logo_at: tuple[int, int]
    header: int
    """How tall the strip is: the photo starts at this row."""
    block: reel_text.Block | None = None
    at: tuple[int, int] = (0, 0)
    note: str = ""

    @property
    def box(self) -> Box | None:
        if self.block is None:
            return None
        x, y = self.at
        return (float(x), float(y), float(x + self.block.width), float(y + self.block.height))


def place(headline: str, tagline: str, logo_size: tuple[int, int] = LOGO_BOX) -> Placement:
    """Where the logo and the words sit, and how tall the strip is that holds them."""
    logo_at = ((WIDTH - logo_size[0]) // 2, LOGO_TOP)
    below = LOGO_TOP + logo_size[1]
    plain = below + LOGO_GAP
    if not headline.strip():
        return Placement(logo_at, plain)
    top = below + WORDS_GAP
    for one_line, scale in SCALES:
        block = reel_text.measure(headline, tagline, WORDS_WIDTH, scale, one_line=one_line)
        header = top + block.height + FOOT
        if block.width <= WORDS_WIDTH and header <= MAX_HEADER:
            return Placement(logo_at, header, block, ((WIDTH - block.width) // 2, top))
    return Placement(logo_at, plain, note="words dropped: too long for the header")
