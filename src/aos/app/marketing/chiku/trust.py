"""What this service accepts as true about a job: whose approval it is, and jobs from before.

An approval counts for a job only when this service asked it for that job's own reel. A job with
no state file but with a result.json is an older one (or one whose state was lost). Its ids are
taken from result.json, which only this service writes, and checked against the approval store;
the `studio` block an old job.json carries is never read, because anyone could have posted it.
What is already live is marked as settled, so nothing is ever posted or commented on again.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from aos.app.marketing.chiku.files import Job, read_json, save_state, state_path
from aos.app.marketing.chiku.jobspec import STORY_PLATFORMS, asset_id_for
from aos.app.marketing.destinations import TOOL
from aos.app.marketing.studio import Studio
from aos.domain.execution.approval import Request
from aos.ports.execution import ApprovalRepository

log = logging.getLogger(__name__)

STEPS = ("comment", "story", "community_post")
NOT_AGAIN = "the reel was live before this was recorded, so nothing more is posted from here"
MISMATCH = ("the recorded approval does not belong to this job, so it counts as not approved; "
            "send a new job id")


def asked_for(job_id: str) -> str:
    """How the approval of a job's reel begins; written by approval.py, read by `belongs`."""
    return f"Chiku bridge job {job_id}: "


def belongs(request: Request, job_id: str, asset_id: str) -> bool:
    """This service asked the approval for this job's own reel, never for another job's."""
    return (request.tool == TOOL and request.target == asset_id
            and request.consequences.startswith(asked_for(job_id)))


def settled(followups: dict[str, Any], published: dict[str, str]) -> dict[str, Any]:
    """The follow-ups with every missing step of a live platform closed instead of open."""
    found = {p: dict(steps) for p, steps in followups.items()}
    for platform in published:
        steps = found.setdefault(platform, {})
        for step in ("comment", "story") if platform in STORY_PLATFORMS else ("comment",):
            steps.setdefault(step, {"status": "manual_required", "reason": NOT_AGAIN})
    return found


def adopt_old(folder: Path, job: Job, studio: Studio, approvals: ApprovalRepository) -> bool:
    """Give an older job its state file. False: it must be left alone for now."""
    result = read_json(folder / "result.json")
    if state_path(folder).exists() or result is None:
        if result is None and (folder / "result.json").exists():
            log.error("chiku job %s: result.json cannot be read; left alone", folder.name)
            return False
        return True
    job["status"] = str(result.get("status") or job.get("status") or "")
    approval_id = str(result.get("approval_id") or "")
    if not approval_id:  # it stopped before he was asked: only where it stopped matters
        save_state(folder, job, {})
        return True
    version = _version(result)
    asset_id = asset_id_for(folder.name, version)
    asset, request = studio.assets.get(asset_id), approvals.get(approval_id)
    if asset is None or request is None:
        log.warning("chiku job %s: its approval or reel is not in this database", folder.name)
        return False
    if result.get("asset_id") != asset_id or not belongs(request, folder.name, asset_id):
        job["status"] = "blocked"
        save_state(folder, job, {"refused": MISMATCH})
        log.error("chiku job %s: %s", folder.name, MISMATCH)
        return True
    if isinstance(result.get("targets"), list):
        job["targets"] = result["targets"]
    save_state(folder, job, {
        "asset_id": asset_id, "approval_id": approval_id, "version": version,
        "targets": job.get("targets"), "music": _music(result.get("music")),
        "card": {"version": version, "approval_id": approval_id},
        "followups": settled(_steps(result.get("platforms")), asset.published),
        "adopted": True,
    })
    return True


def _version(result: dict[str, Any]) -> int:
    try:
        return max(1, int(result.get("version") or 1))
    except (TypeError, ValueError):
        return 1


def _steps(rows: object) -> dict[str, Any]:
    """The follow-ups result.json recorded, per platform; a platform with none is left out."""
    found: dict[str, Any] = {}
    for platform, row in rows.items() if isinstance(rows, dict) else ():
        steps = {s: row[s] for s in STEPS if isinstance(row, dict) and isinstance(row.get(s), dict)}
        if steps:
            found[platform] = steps
    return found


def _music(summary: object) -> dict[str, Any] | None:
    """The plan behind a result's music summary, enough to name the song and never repeat it."""
    if not isinstance(summary, dict):
        return None
    suggested = summary.get("suggested")
    return {**(suggested if isinstance(suggested, dict) else {}),
            **{k: v for k, v in summary.items() if k != "suggested"},
            "track_path": summary.get("track", "")}
