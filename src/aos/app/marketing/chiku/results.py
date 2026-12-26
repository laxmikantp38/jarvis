"""result.json: what happened to a job, written atomically beside job.json for Chiku to read.

Fields: status, mode (test|live), music {track, reason}, asset_id, approval_id, version, urls and,
per platform, {url, post_id, comment {...}, story {...}}, pin_comment, errors, timestamps. It is
rewritten only when something real changed, so Chiku polling it sees a stable file.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from aos.app.marketing.chiku.files import read_json, write_json

PIN_MANUAL = "manual_required"
"""The Instagram, Facebook and YouTube APIs cannot pin a comment, so it is always his to do."""
AI_DISCLOSURE = {
    "youtube": "synthetic media label set to yes on upload",
    "instagram": "no API field for an AI label; add it in the app if it asks",
    "facebook": "no API field for an AI label; add it on the Page if it asks",
}
PLATFORMS = ("instagram", "facebook", "youtube")


def music_summary(plan: dict[str, Any] | None) -> dict[str, Any] | None:
    if not plan:
        return None
    return {
        "track": plan.get("track_path") or plan.get("track") or "",
        "title": plan.get("title") or "",
        "reason": plan.get("reason") or plan.get("selection_reason") or "",
        "candidates": plan.get("candidates", plan.get("candidate_count", 0)),
        "matched": plan.get("matched", plan.get("matched_count", 0)),
        "mode": plan.get("mode", ""),
        "suggested": {"type": plan.get("type", ""), "mood": plan.get("mood", ""),
                      "category": plan.get("category", ""),
                      "keywords": list(plan.get("keywords") or [])},
        "start_seconds": plan.get("start_seconds", 0),
        "volume": plan.get("volume", 1.0),
    }


def split_published(value: str) -> tuple[str, str]:
    """The studio keeps `url|post_id`; either half may be the whole thing."""
    url, _, post_id = value.partition("|")
    return url, post_id or url


def platform_rows(
    targets: tuple[str, ...], published: dict[str, str], follow: dict[str, Any],
    live: bool,
) -> dict[str, dict[str, Any]]:
    """Per platform: url and post_id (live posts only), and what the follow-ups did."""
    rows: dict[str, dict[str, Any]] = {}
    for platform in targets:
        row: dict[str, Any] = {}
        if published.get(platform):
            url, post_id = split_published(published[platform])
            if live:
                row.update({"url": url, "post_id": post_id})
            else:
                row.update({"test_post_id": post_id, "note": "test mode: nothing was posted"})
        steps = follow.get(platform) if isinstance(follow.get(platform), dict) else {}
        for key in ("comment", "story", "community_post"):
            if key in steps:
                row[key] = steps[key]
        comment = steps.get("comment")
        if isinstance(comment, dict) and comment.get("status") != "skipped_test_mode":
            row["pin_comment"] = PIN_MANUAL  # the APIs cannot pin: it is his, in the app
        rows[platform] = row
    return rows


def write_result(folder: Path, result: dict[str, Any], now: datetime) -> bool:
    """Write result.json only when something real changed (updated_at aside)."""
    old = read_json(folder / "result.json") or {}
    if {k: v for k, v in old.items() if k not in {"updated_at", "created_at"}} == result:
        return False
    created = old.get("created_at") or now.isoformat()
    write_json(folder / "result.json", {**result, "created_at": created,
                                        "updated_at": now.isoformat()})
    return True
