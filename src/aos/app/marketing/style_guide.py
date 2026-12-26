"""The GHUMR festive-poster style guide, kept in front of the agents who need it.

The full guide is `assets/design-refs/festive-posters/STYLE.md` (with the 10 reference posters
beside it). This loader reads its BRIEF block - a condensed version of at most about 1,200
characters - and adds one line for the role: the video editor, the content manager, the growth
lead or QA. A built-in copy stands in when the file is not there, so an agent never goes without.
"""

from __future__ import annotations

import re
from pathlib import Path

REFERENCE_DIR = Path("assets/design-refs/festive-posters")
"""Where the owner's reference posters and STYLE.md live, relative to the repository root."""
STYLE_FILE = REFERENCE_DIR / "STYLE.md"
MAX_CHARS = 1200
_BLOCK = re.compile(r"<!-- brief:start -->\n(.*?)<!-- brief:end -->", re.DOTALL)
FALLBACK = (
    "GHUMR POSTER STYLE: the real logo centred at the top; a large italic serif headline "
    "(1-3 words) and a small serif tagline (max 6 words), a thin divider with a star, text in the "
    "photo's empty area and never over the face or garment. Catchy, colour- or occasion-led "
    "(Party Pink, Christmas Red), different on every reel. No prices, discounts, false urgency, "
    "'AI' or 'UGC'. Festive season: Christmas and New Year, never Diwali."
)
ROLES = {
    "producer": (
        "Your part: pass a catchy headline and tagline for each scene to marketing.make_video, "
        "then check the first frame and the text with marketing.describe_video."
    ),
    "manager": (
        "Your part: the captions and hashtags echo the reel's headline in the same festive voice; "
        "call marketing.caption before any publish request."
    ),
    "growth": (
        "Your part: plan a different colour and mood for each reel, and brief Zoya and Meera with "
        "this style."
    ),
    "qa": (
        "Your part: fail a reel without the logo or a headline, or with a price, discount, urgency "
        "or 'AI'/'UGC' words; warn on a generic, over-long or repeated headline, or text over "
        "the face or garment."
    ),
}


def condensed(role: str = "", root: Path | None = None) -> str:
    """The brief block (at most MAX_CHARS) plus the role's line; the fallback if no file."""
    text = FALLBACK
    path = (root or _root()) / STYLE_FILE
    try:
        found = _BLOCK.search(path.read_text("utf-8").replace("\r\n", "\n"))
    except OSError:
        found = None
    if found:
        text = " ".join(found.group(1).split())
    text = text[:MAX_CHARS]
    part = ROLES.get(role, "")
    return f"{text}\n{part}".strip()


def _root() -> Path:
    return Path(__file__).resolve().parents[4]
