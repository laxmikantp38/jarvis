"""The manager's making and writing tools, with the content package fields they set.

Kept out of the catalogue (at its size cap), as what_works.py is.
"""

from __future__ import annotations

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec

PACKAGE_GUIDANCE = (
    "ig_caption and fb_caption are per platform (caption is the shared fallback); hashtags "
    "space-separated; cta short ('Shop Now'); platforms instagram, facebook or both; "
    "proposed_time HH:MM or ISO local; campaign a short name; format "
    "image|carousel|reel|video|text|story. The link is set for you from the product (a page "
    "on the brand's own site); only give link to point at a category or collection page of "
    "the same site. Every change is a new version that QA checks again."
)

SPECS = (
    ToolSpec(
        "marketing.make_image",
        "make a branded social post image from a real product",
        "creates a local draft image",
        Level.SAFE,
        inputs=("brand", "product_url", "headline"),
        optional=("subline", "cta", "badge", "layout", "style", "tone", "points", "format"),
        reads_untrusted_content=False,
        guidance=(
            "style poster is the house look for product posts (the default); also "
            "editorial|bold|minimal. layout portrait|square|story. headline under 8 words; for "
            "poster two lines split by '/', e.g. 'Elegant / Anarkali'. poster only: tone "
            "light|dark, points up to 3 short phrases split by '|'. format story makes a "
            "1080x1920 story with the shop link on it (Instagram cannot add a link sticker by "
            "API; the owner adds it by hand). The post is laid out on the product's own photo."
        ),
    ),
    ToolSpec(
        "marketing.caption",
        "set the caption, title and content package (per-platform captions, hashtags, CTA, "
        "link, platforms, time, campaign, format) on an asset",
        "edits a local draft",
        Level.SAFE,
        inputs=("asset_id",),
        optional=(
            "caption",
            "title",
            "campaign",
            "ig_caption",
            "fb_caption",
            "hashtags",
            "cta",
            "link",
            "platforms",
            "proposed_time",
            "format",
        ),
        reads_untrusted_content=False,
        guidance=PACKAGE_GUIDANCE,
    ),
)
