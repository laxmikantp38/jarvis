"""The Meta health check and the content QA result, as the dashboard shows them.

Both are written by other parts: the health check at service start and in the daily run (kept
in a state file, no secrets), QA by the content checker. This only reads what they stored;
when nothing is stored yet the answer is None, which the page shows as "not checked yet",
never as healthy or passed.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from aos.common.timeutil import utc_now

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NOT_ON_FACEBOOK = ("instagram", "instagram-link")


def health_of(runtime: Runtime, brand: str, platform: str) -> dict[str, Any] | None:
    """{ok, summary, missing, expires_at, checked_at} of one account; None when never checked."""
    if platform == "youtube":
        return youtube_health_of(runtime, brand)
    watch = getattr(runtime, "social_health", None)
    if watch is None:
        return None
    try:
        held = watch.last()
    except Exception:  # an unreadable state file is "not checked", never "healthy"
        log.warning("Meta health could not be read", exc_info=True)
        return None
    found = next((h for h in held.values() if brand in h.brands), None)
    if found is None:
        return None
    now = utc_now()
    problems = [
        text
        for code, text in found.problems(now)
        if not (platform == "facebook" and code in NOT_ON_FACEBOOK)
    ]
    expiry = (
        "never expires"
        if found.expires_at is None
        else f"expires {found.expires_at.astimezone(runtime.zone):%d %b %Y}"
    )
    insights = [
        s for s in found.missing_insights if platform == "instagram" or s == "read_insights"
    ]
    lacking = [*found.missing_publish, *insights]
    return {
        "ok": not problems,
        "summary": "; ".join(problems) if problems else f"token valid, {expiry}",
        "missing": lacking,
        "expires_at": found.expires_at.isoformat() if found.expires_at else None,
        "checked_at": found.checked_at.isoformat(),
    }


def youtube_health_of(runtime: Runtime, brand: str) -> dict[str, Any] | None:
    """The same shape for a YouTube channel, from its own state file; None when unknown."""
    watch = getattr(getattr(runtime, "social_health", None), "youtube", None)
    try:
        entry = watch.get(brand) if watch is not None else None
    except Exception:
        log.warning("YouTube health could not be read", exc_info=True)
        return None
    if not entry:
        return None
    title, channel = entry.get("channel_title", ""), entry.get("channel_id", "")
    ok = bool(entry.get("healthy"))
    return {
        "ok": ok,
        "summary": f"{title} ({channel})" if ok else str(entry.get("problem", "")),
        "missing": [],
        "expires_at": None,
        "checked_at": entry.get("checked_at"),
    }


def qa_of(runtime: Runtime, asset: Any) -> dict[str, Any] | None:
    """{passed, reasons, notes, version, checked_at} of the asset's current version's QA; None
    when that version has never been checked."""
    checker = getattr(getattr(runtime, "posts", None), "qa", None)
    if checker is None or asset is None:
        return None
    try:
        result = checker.current(asset)
    except Exception:  # a QA store that cannot be read is "not checked", never "passed"
        log.warning("QA of %s could not be read", getattr(asset, "id", "?"), exc_info=True)
        return None
    if result is None:
        return None
    return {
        "passed": bool(result.passed),
        "reasons": list(result.problems),
        "notes": list(result.notes),
        "version": result.content_version[:8],
        "checked_at": result.checked_at.isoformat(),
    }
