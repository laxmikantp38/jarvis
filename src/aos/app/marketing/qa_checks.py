"""The coded content checks: plain functions over the package, its media and the catalogue.

Each returns the problems it found, one plain line each, empty when the check passed. No
model is involved here; spelling and grammar are the only model check, in `qa`.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from aos.domain.marketing.asset import FACEBOOK, INSTAGRAM, Asset

IG_MIN_WIDTH, IG_MAX_WIDTH = 320, 1440
IG_MIN_RATIO, IG_MAX_RATIO = 4 / 5, 1.91
VERTICAL = 9 / 16
RATIO_SLACK = 0.02
IG_CAPTION_MAX = 2200
IG_HASHTAGS_MAX = 30
FB_CAPTION_MAX = 5000
REEL_SECONDS = (3.0, 90.0)
STORY_VIDEO_MAX = 60.0
FB_VIDEO_MAX = 240 * 60.0
_HASHTAG = re.compile(r"#\w+")
_PRICE = re.compile(r"(?:₹|\brs\.?|\binr)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_CLAIMS = (
    (re.compile(r"\d+\s*%|percent off|\b\d+\s*off\b", re.IGNORECASE), "a discount or % off"),
    (re.compile(r"\bdiscount|\bsale\b|\bflat\s+\d", re.IGNORECASE), "a discount or sale"),
    (re.compile(r"\bonly\s+\d+\s+left|\blimited stock|\bfew left", re.IGNORECASE), "a stock claim"),
    (re.compile(r"\bin stock\b|\bout of stock\b|\bselling fast", re.IGNORECASE), "a stock claim"),
)
_INTERNAL = (
    "as an ai",
    "language model",
    "asset_id",
    "approval id",
    "tool call",
    "marketing.",
    "lorem ipsum",
    "todo",
    "{{",
    "[insert",
)


def image_problems(fmt: str, size: tuple[int, int], platforms: Sequence[str]) -> list[str]:
    """Size and shape per platform: IG feed 4:5 to 1.91:1 and 320-1440 wide; stories 9:16."""
    width, height = size
    ratio = width / height if height else 0.0
    problems: list[str] = []
    if fmt == "story":
        if abs(ratio - VERTICAL) > RATIO_SLACK:
            problems.append(f"a story must be 9:16; this image is {width}x{height}")
        return problems
    if INSTAGRAM in platforms:
        if not IG_MIN_WIDTH <= width <= IG_MAX_WIDTH:
            problems.append(
                f"Instagram needs an image {IG_MIN_WIDTH}-{IG_MAX_WIDTH} px wide; this is {width}"
            )
        if not IG_MIN_RATIO - 0.005 <= ratio <= IG_MAX_RATIO + 0.005:
            problems.append(
                f"Instagram needs 4:5 to 1.91:1; this image is {width}x{height} ({ratio:.2f})"
            )
    return problems


def video_problems(
    fmt: str, size: tuple[int, int], seconds: float, platforms: Sequence[str]
) -> list[str]:
    width, height = size
    ratio = width / height if height else 0.0
    problems: list[str] = []
    vertical = fmt in {"reel", "story"} or INSTAGRAM in platforms
    if vertical and abs(ratio - VERTICAL) > RATIO_SLACK:
        problems.append(f"a reel or story must be 9:16; this video is {width}x{height}")
    if fmt == "story" and seconds > STORY_VIDEO_MAX:
        problems.append(f"a story video can run {STORY_VIDEO_MAX:.0f} s; this is {seconds:.0f} s")
    elif fmt != "story" and (INSTAGRAM in platforms or fmt == "reel"):
        low, high = REEL_SECONDS
        if not low <= seconds <= high:
            problems.append(f"a reel must run {low:.0f}-{high:.0f} s; this is {seconds:.0f} s")
    if FACEBOOK in platforms and seconds > FB_VIDEO_MAX:
        problems.append("the video is longer than Facebook allows")
    return problems


def caption_problems(asset: Asset) -> list[str]:
    problems: list[str] = []
    platforms = asset.platforms or (INSTAGRAM, FACEBOOK)
    if asset.post_format == "story":
        return problems  # a story carries no caption
    if INSTAGRAM in platforms:
        text = asset.text_for(INSTAGRAM)
        if not text.strip():
            problems.append("there is no Instagram caption; call marketing.caption on this asset first")
        if len(text) > IG_CAPTION_MAX:
            problems.append(f"the Instagram caption is {len(text)} characters; the limit is 2200")
        tags = len(set(_HASHTAG.findall(text)))
        if tags > IG_HASHTAGS_MAX:
            problems.append(f"the Instagram caption has {tags} hashtags; the limit is 30")
    if FACEBOOK in platforms:
        text = asset.text_for(FACEBOOK)
        words = _HASHTAG.sub("", text).strip()
        if len(words) < 10:  # noqa: PLR2004 - a sentence, not a hashtag dump
            problems.append("the Facebook caption needs a real sentence, not only hashtags")
        if len(text) > FB_CAPTION_MAX:
            problems.append(f"the Facebook caption is {len(text)} characters; keep it shorter")
    return problems


def words_of(asset: Asset) -> str:
    """Everything a viewer reads, in one block, for the claim and proofreading checks."""
    parts = [
        asset.caption,
        asset.ig_caption,
        asset.fb_caption,
        asset.cta,
        asset.title,
        asset.campaign,
    ]
    return "\n".join(p for p in parts if p.strip())


def claim_problems(text: str, catalogue_price: str) -> list[str]:
    """Prices must match the live catalogue; discounts and stock claims have no data behind them."""
    problems: list[str] = []
    known = _digits(catalogue_price)
    for found in _PRICE.findall(text):
        if not known or _digits(found) != known:
            shown = catalogue_price or "no price"
            problems.append(f"the price {found} does not match the catalogue ({shown})")
    seen: set[str] = set()
    for pattern, what in _CLAIMS:
        if pattern.search(text) and what not in seen:
            seen.add(what)
            problems.append(f"it makes {what}, which the live catalogue does not show")
    return problems


def internal_problems(text: str) -> list[str]:
    lowered = text.lower()
    hits = [phrase for phrase in _INTERNAL if phrase in lowered]
    return [f"it contains internal text ({', '.join(hits)})"] if hits else []


def _digits(price: str) -> str:
    whole = price.replace(",", "").split(".")[0]
    return "".join(ch for ch in whole if ch.isdigit())
