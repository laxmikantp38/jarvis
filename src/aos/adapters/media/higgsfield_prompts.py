"""What each Higgsfield clip is asked to show, per style.

The framing follows the still, so a prompt only says what moves and how the camera behaves.
Every prompt insists on the same garment with its exact print and colours: an AI clip that
changes the product is worse than no clip.
"""

from __future__ import annotations

KEEP = (
    "Same garment, exact print and colours as in the photo, nothing added or removed. "
    "Natural light, realistic fabric movement, no text, no logos changing."
)
LOOKBOOK = (
    "The model turns slowly on the spot to show the outfit from the side and back to front. "
    "The camera is static.",
    "The model walks gently towards the camera with a soft smile. The camera slowly pushes in.",
    "The model's hand lightly touches the print near the neckline and lets the fabric fall. "
    "The camera slowly pushes in on the detail.",
)
FLATLAY = (
    "A hand slides slowly over the folded fabric, smoothing it, while the camera pans gently "
    "across the print.",
    "The camera pans slowly across the item, then gently pushes in on the buttons and the "
    "colours. A hand rests on the fabric for a moment.",
)
LOOKBOOK_SECONDS = (5, 5, 4)
FLATLAY_SECONDS = (5, 5)


def prompts(style: str) -> tuple[tuple[str, int], ...]:
    """(prompt, seconds) for each clip of this style, in order."""
    lines, seconds = (
        (FLATLAY, FLATLAY_SECONDS) if style == "flatlay" else (LOOKBOOK, LOOKBOOK_SECONDS)
    )
    return tuple((f"{line} {KEEP}", length) for line, length in zip(lines, seconds, strict=True))
