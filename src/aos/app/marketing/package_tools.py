"""The manager's make and caption tools, writing the content package as they go.

Making an image sets the link by the coded rule (the product's own page on the brand's own
site) and the format; a story is the poster look at 1080x1920 with the shop link printed on
it, because a link sticker cannot be added through Meta's API. Writing the caption sets any
package field named. Each change is a new content version, which QA must pass again and
which no earlier approval covers.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any

from aos.app.marketing.package import link_for, package_changes, story_cta, version_of
from aos.app.marketing.studio import Studio
from aos.domain.marketing.asset import INSTAGRAM, Asset
from aos.ports.media import PostDesign

OpenApprovals = Callable[[str], list[str]]
Out = Callable[[Studio, Asset], dict[str, str]]


def make_image(studio: Studio, inputs: dict[str, str], out: Out) -> dict[str, str]:
    fmt = inputs.get("format", "").strip().lower() or "image"
    story = fmt == "story"
    kit = studio.brand(inputs["brand"]).kit
    product = studio.product(inputs["product_url"])
    link = link_for([product], kit.site)
    cta = inputs.get("cta", "").strip()
    design = PostDesign(
        headline=inputs["headline"],
        subline=inputs.get("subline", ""),
        cta=story_cta(link, kit.site) if story else cta,
        badge=inputs.get("badge", ""),
        layout="story" if story else (inputs.get("layout") or "portrait"),
        style=inputs.get("style") or "poster",
        tone=inputs.get("tone", "").strip().lower(),
        points=_points(inputs.get("points", "")),
    )
    asset = studio.make_image(inputs["brand"], inputs["product_url"], design)
    package: dict[str, Any] = {"link": link, "format": fmt, "cta": cta or asset.cta}
    if story:
        package["platforms"] = (INSTAGRAM,)
    asset = asset.with_package(**package)
    studio.assets.save(asset)
    made = out(studio, asset)
    made["link"] = link
    made["version"] = version_of(studio.root, asset)
    if story:
        made["note"] = (
            "A story: the link is printed on the image. Instagram's API cannot add a link "
            "sticker; the owner adds it by hand in the app."
        )
    return made


def caption(
    studio: Studio,
    inputs: dict[str, str],
    out: Out,
    open_approvals: OpenApprovals | None,
    now: datetime,
) -> dict[str, str]:
    """Caption, title and any package field; allowed after an approval, which then lapses."""
    asset = studio.assets.get(inputs["asset_id"].strip())
    if asset is None:
        msg = f"there is no asset {inputs['asset_id']!r}"
        raise ValueError(msg)
    site = studio.brand(asset.brand).kit.site if inputs.get("link", "").strip() else ""
    changes = package_changes(inputs, site, now)
    before = version_of(studio.root, asset)
    asset = asset.with_copy(inputs.get("caption", ""), inputs.get("title", ""))
    asset = asset.with_package(**changes) if changes else asset
    studio.assets.save(asset)
    made = out(studio, asset)
    version = version_of(studio.root, asset)
    made["version"] = version
    stale = open_approvals(asset.id) if open_approvals and version != before else []
    if stale:
        made["note"] = (
            f"publish approval {', '.join(stale)} was for the earlier version and will be "
            "refused; QA checks the new version, then ask for a new approval"
        )
    return made


def _points(text: str) -> tuple[str, ...]:
    """'Curated Ethnic Wear | India's Craft Traditions' - split on bars or line breaks."""
    parts = (part.strip() for part in text.replace("\n", "|").split("|"))
    return tuple(part for part in parts if part)[:3]
