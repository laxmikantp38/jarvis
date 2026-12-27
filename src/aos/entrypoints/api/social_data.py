"""What the social dashboard reads: publications, their numbers, post approvals, test or live.

Read-only helpers shared by the dashboard endpoints. Each reads defensively: a store that is not
there yet (no table, no studio) is an empty list, never an error page. No token is ever read.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy.exc import SQLAlchemyError

from aos.app.marketing.chiku.words import after_the_post
from aos.app.marketing.package import version_of as package_version
from aos.app.marketing.post_snapshot import TOOL as PUBLISH
from aos.app.marketing.youtube_post import YOUTUBE
from aos.domain.execution.brief import CHECK_PREFIX, EXTRA_MARK, POST_MARK
from aos.domain.marketing.insight import STAGES, SocialInsight
from aos.domain.marketing.publication import LIVE, TEST, Publication

if TYPE_CHECKING:
    from aos.app.marketing.insights import SocialInsights
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

SCAN = 500
APPROVAL_SCAN = 400
TEST_NOTE = "test post: nothing was published, so there are no numbers"


def insights_of(runtime: Runtime) -> SocialInsights | None:
    results = getattr(getattr(runtime, "studio", None), "results", None)
    return getattr(results, "insights", None)


def publications(runtime: Runtime) -> list[Publication]:
    """Every recorded publication, newest first; empty while the table does not exist."""
    studio = getattr(runtime, "studio", None)
    insights = insights_of(runtime)
    store = getattr(studio, "publications", None) or getattr(insights, "publications", None)
    if store is None:
        return []
    try:
        return list(store.recent(SCAN))
    except SQLAlchemyError:
        log.warning("publications could not be read", exc_info=True)
        return []


def readings(runtime: Runtime, ids: list[str]) -> dict[str, list[SocialInsight]]:
    insights = insights_of(runtime)
    if insights is None or not ids:
        return {}
    try:
        return insights.readings(ids)
    except SQLAlchemyError:
        log.warning("post numbers could not be read", exc_info=True)
        return {}


def asset_of(runtime: Runtime, asset_id: str) -> Any:
    studio = getattr(runtime, "studio", None)
    return studio.assets.get(asset_id) if studio is not None and asset_id else None


def mode_of(runtime: Runtime, brand: str) -> str:
    """'test' or 'live' for a brand. Anything but an explicit "live" is test."""
    chosen = getattr(getattr(runtime, "studio", None), "publish_mode", None)
    said = chosen(brand) if callable(chosen) else TEST
    return LIVE if str(said).lower() == LIVE else TEST


def publish_approvals(runtime: Runtime) -> list[Any]:
    """Recent approval requests for a post, newest first."""
    repo = runtime.executor.approvals
    found = [r for r in repo.recent(APPROVAL_SCAN) if r.tool == PUBLISH]
    found.sort(key=lambda r: r.requested_at, reverse=True)
    return found


def asset_id_of(request: Any) -> str:
    return str(request.target).split(EXTRA_MARK)[0].strip()


def post_lines(request: Any) -> dict[str, str]:
    """The pinned post on an approval card ("platform", "scheduled", ...), read back."""
    text = str(request.consequences)
    if POST_MARK not in text:
        return {}
    found: dict[str, str] = {}
    for line in text.split(POST_MARK, 1)[1].splitlines():
        if line.startswith(CHECK_PREFIX):
            found["check"] = line[len(CHECK_PREFIX) :].strip()
        elif ":" in line:
            name, value = line.strip().split(":", 1)
            found.setdefault(name.strip(), value.strip())
    return found


def version_of(runtime: Runtime, asset: Any, request: Any = None) -> str:
    """A short id of the content version: the package digest the approval and QA use, else a
    hash of what the approval pinned."""
    root = getattr(getattr(runtime, "studio", None), "root", None)
    if asset is not None and root is not None and callable(getattr(asset, "version", None)):
        try:
            return str(package_version(root, asset))[:8]
        except OSError:
            log.warning("version of %s could not be read", asset.id, exc_info=True)
    check = post_lines(request).get("check", "") if request is not None else ""
    return hashlib.sha256(check.encode()).hexdigest()[:8] if check else ""


def package_of(asset: Any) -> dict[str, Any]:
    """The content package: per-platform captions, hashtags, CTA, link, platforms and so on.

    An asset made before the package existed falls back to its one caption.
    """
    caption = str(getattr(asset, "caption", "") or "")

    def field(name: str, default: Any = "") -> Any:
        value = getattr(asset, name, None)
        return value if value not in (None, "") else default

    return {
        "campaign": field("campaign"),
        "ig_caption": field("ig_caption", caption),
        "fb_caption": field("fb_caption", caption),
        "hashtags": list(field("hashtags", ())),
        "cta": field("cta"),
        "link": field("link", getattr(asset, "product_url", "")),
        "platforms": list(field("platforms", ())),
        "proposed_time": _stamp(field("proposed_time", None)),
        "format": getattr(asset, "post_format", "") or field("format"),
        "also_public": also_public(asset),
    }


def also_public(asset: Any) -> list[dict[str, str]]:
    """The words beside the two captions that go out on the same approval (a Chiku reel's
    YouTube title, first comments and story), in full."""
    if not getattr(asset, "followups", None):
        return []
    platforms = (*asset.platforms, *((YOUTUBE,) if asset.youtube else ()))
    return [{"label": label, "text": text} for label, text in after_the_post(asset, platforms)]


def media_json(asset: Any) -> dict[str, Any]:
    if asset is None:
        return {"id": "", "kind": "", "title": "Missing asset", "url": "", "product_url": ""}
    return {
        "id": asset.id,
        "brand": asset.brand,
        "kind": asset.kind.value,
        "title": asset.title or asset.product_title or "Untitled",
        "product_title": asset.product_title,
        "product_url": asset.product_url,
        "status": asset.status.value,
        "url": f"/media/{asset.path}",
        "slides": [f"/media/{slide}" for slide in getattr(asset, "slides", ())],
        "made_by": asset.made_by,
    }


def publication_json(runtime: Runtime, p: Publication) -> dict[str, Any]:
    zone = runtime.zone
    return {
        "id": p.id,
        "asset_id": p.asset_id,
        "platform": p.platform,
        "mode": p.mode,
        "test": p.is_test,
        "status": p.status.value,
        "version": p.content_version[:8],
        "attempts": p.attempts,
        "url": p.url,
        "error": p.error,
        "approval_id": p.approval_id,
        "scheduled_for": _stamp(p.scheduled_for, zone),
        "published_at": _stamp(p.published_at, zone),
        "created_at": _stamp(p.created_at, zone),
    }


def reading_json(reading: SocialInsight) -> dict[str, Any]:
    return {
        "stage": reading.stage,
        "fetched_at": reading.fetched_at.isoformat(),
        "metrics": dict(reading.metrics),
        "reason": reading.reason,
    }


def latest_by_stage(found: list[SocialInsight]) -> dict[str, dict[str, Any]]:
    """The newest reading of each stage, preferring one that has numbers."""
    best: dict[str, SocialInsight] = {}
    for reading in found:
        held = best.get(reading.stage)
        if held is None or reading.measured or not held.measured:
            best[reading.stage] = reading
    return {stage: reading_json(best[stage]) for stage in STAGES if stage in best}


def _stamp(moment: Any, zone: Any = None) -> str | None:
    if not isinstance(moment, datetime):
        return str(moment) if moment else None
    return (moment.astimezone(zone) if zone is not None else moment).isoformat()
