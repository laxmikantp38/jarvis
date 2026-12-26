"""The social dashboard's overview and approval centre.

Overview: each business workspace's accounts with their health, test or live mode, and how many
posts are upcoming, waiting for his approval, published and failed. "Waiting for approval" is
counted from the post approvals themselves, so it is never stuck at 0.

Approval centre: every post waiting on him with its media, both captions, version, QA result and
history. Deciding goes through the same guarded local path as the Approvals page: the executor's
`decide` via the local interface, so a yes here counts as his and nothing else can give one.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.app.marketing.post_snapshot import TOOL as PUBLISH
from aos.common.timeutil import utc_now
from aos.domain.execution.approval import Outcome
from aos.domain.marketing.publication import PublicationStatus
from aos.domain.work.project import Project, resolve_key
from aos.entrypoints.api.approvals_api import decide_approval
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.entrypoints.api.project_pages import accounts_json
from aos.entrypoints.api.social_api import business_workspaces
from aos.entrypoints.api.social_data import (
    asset_id_of,
    asset_of,
    media_json,
    mode_of,
    package_of,
    post_lines,
    publication_json,
    publications,
    publish_approvals,
    version_of,
)
from aos.entrypoints.api.social_health import health_of, qa_of

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
ALL = "all"
HISTORY_LIMIT = 50
BOTH = ("instagram", "facebook")
PLATFORMS = {"approve": BOTH, "instagram": ("instagram",), "facebook": ("facebook",)}
VERBS = {"approve", "instagram", "facebook", "reject", "schedule"}
LOCAL = "local-ui"
"""The channel name the post commands read as the local interface."""


def _spaces(runtime: Runtime, workspace: str) -> list[Project]:
    business = [p for p in business_workspaces(runtime) if p.brand]
    asked = workspace.strip().lower()
    if not asked or asked == ALL:
        return business
    found = runtime.projects.get(resolve_key(asked))
    if found is None or found not in business:
        raise HTTPException(404, f"{workspace!r} is not a business workspace")
    return [found]


def _brand_of_request(runtime: Runtime, request: Any) -> str:
    asset = asset_of(runtime, asset_id_of(request))
    return asset.brand if asset is not None else ""


def overview_of(runtime: Runtime, workspace: str = ALL) -> dict[str, Any]:
    now = utc_now()
    rows = publications(runtime)
    brand_of = {p.asset_id: getattr(asset_of(runtime, p.asset_id), "brand", "") for p in rows}
    waiting = [r for r in publish_approvals(runtime) if r.status(now) is Outcome.PENDING]
    spaces = []
    for project in _spaces(runtime, workspace):
        mine = [p for p in rows if brand_of.get(p.asset_id) == project.brand]
        mode = mode_of(runtime, project.brand)
        accounts = [
            {**account, "health": health_of(runtime, project.brand, account["platform"])}
            for account in accounts_json(runtime, project.key)
        ]
        spaces.append(
            {
                "key": project.key,
                "name": project.name,
                "brand": project.brand,
                "mode": mode,
                "test": mode != "live",
                "accounts": accounts,
                "counts": {
                    "upcoming": sum(1 for p in mine if _upcoming(p, now)),
                    "pending_approval": sum(
                        1 for r in waiting if _brand_of_request(runtime, r) == project.brand
                    ),
                    "published": sum(1 for p in mine if p.status is PublicationStatus.PUBLISHED),
                    "failed": sum(1 for p in mine if p.status is PublicationStatus.FAILED),
                },
            }
        )
    return {"workspaces": spaces}


def _upcoming(publication: Any, now: datetime) -> bool:
    return publication.status is PublicationStatus.PENDING and (
        publication.scheduled_for is None or publication.scheduled_for >= now
    )


def _job(runtime: Runtime, request_id: str) -> dict[str, str] | None:
    team = getattr(runtime, "team", None)
    job = team.job_waiting_on(request_id) if team is not None else None
    if job is None:
        return None
    return {"id": job.id, "title": job.title[:140], "member": job.member}


def _pending(runtime: Runtime, request: Any, now: datetime) -> dict[str, Any]:
    asset = asset_of(runtime, asset_id_of(request))
    pinned = post_lines(request)
    brand = asset.brand if asset is not None else ""
    mode = mode_of(runtime, brand)
    return {
        "id": request.id,
        "action": request.action,
        "requested_at": request.requested_at.isoformat(),
        "expires_at": request.expires_at.isoformat(),
        "left_minutes": max(0, int((request.expires_at - now).total_seconds() // 60)),
        "asset": media_json(asset),
        "package": package_of(asset) if asset is not None else {},
        "asked_platforms": [p.strip() for p in pinned.get("platform", "").split(",") if p.strip()],
        "scheduled": pinned.get("scheduled", "now"),
        "version": version_of(runtime, asset, request),
        "qa": qa_of(runtime, asset),
        "mode": mode,
        "test": mode != "live",
        "job": _job(runtime, request.id),
    }


def _decided(runtime: Runtime, request: Any, now: datetime, rows: list[Any]) -> dict[str, Any]:
    asset = asset_of(runtime, asset_id_of(request))
    outcome = request.status(now)
    return {
        "id": request.id,
        "outcome": outcome.value,
        "requested_at": request.requested_at.isoformat(),
        "decided_at": request.decided_at.isoformat() if request.decided_at else "",
        "decided_by": request.decided_by.value if request.decided_by else "",
        "asset": media_json(asset),
        "version": version_of(runtime, asset, request),
        "publications": [publication_json(runtime, p) for p in rows if p.approval_id == request.id],
    }


def approval_centre(runtime: Runtime, workspace: str = ALL) -> dict[str, Any]:
    now = utc_now()
    brands = {p.brand for p in _spaces(runtime, workspace)}
    mine = [r for r in publish_approvals(runtime) if _brand_of_request(runtime, r) in brands]
    rows = publications(runtime)
    pending = [r for r in mine if r.status(now) is Outcome.PENDING]
    decided = [r for r in mine if r.status(now) is not Outcome.PENDING]
    decided.sort(key=lambda r: r.decided_at or r.expires_at, reverse=True)
    return {
        "pending": [_pending(runtime, r, now) for r in pending],
        "history": [_decided(runtime, r, now, rows) for r in decided[:HISTORY_LIMIT]],
    }


def _when(runtime: Runtime, raw: str) -> datetime:
    """A time he picked, read in his own zone when it carries none; must be in the future."""
    try:
        moment = datetime.fromisoformat(raw.strip())
    except ValueError as bad:
        msg = "Give the time like 2026-12-10T19:00."
        raise ValueError(msg) from bad
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=runtime.zone)
    if moment <= utc_now():
        msg = "That time has already passed."
        raise ValueError(msg)
    return moment


def decide_post(
    runtime: Runtime, request_id: str, verb: str, body: dict[str, Any]
) -> dict[str, Any]:
    """Approve (both, Instagram only or Facebook only), schedule or reject one post.

    Every branch is the executor's `decide` through the local interface: the same single-use,
    version-bound, expiring approval the Approvals page and Telegram use. The platforms and time
    he picks ride on the approval (`chosen`), so the publish uses exactly those, and never a
    platform the post was not asked for.
    """
    request = runtime.executor.approvals.get(request_id)
    if request is None or request.tool != PUBLISH:
        return {"ok": False, "message": f"No post approval {request_id} is waiting."}
    commands = getattr(getattr(runtime, "posts", None), "commands", None)
    if commands is not None:
        return _through_post_commands(runtime, commands, request_id, verb, body)
    if verb == "reject":
        return decide_approval(runtime, request_id, granted=False)
    asked = [p.strip() for p in post_lines(request).get("platform", "").split(",") if p.strip()]
    platforms = PLATFORMS.get(verb, BOTH)
    chosen: list[tuple[str, str]] = []
    if verb == "schedule":
        try:
            chosen.append(("scheduled_for", _when(runtime, text(body, "at")).isoformat()))
        except ValueError as bad:
            return {"ok": False, "message": str(bad)}
        picked = body.get("platforms")
        platforms = tuple(p for p in BOTH if p in picked) if isinstance(picked, list) else BOTH
    if asked:
        if verb in {"instagram", "facebook"} and platforms[0] not in asked:
            return {"ok": False, "message": f"This post was not asked for {verb}."}
        platforms = tuple(p for p in platforms if p in asked)
    if not platforms:
        return {"ok": False, "message": "Choose Instagram, Facebook or both."}
    chosen.insert(0, ("platforms", ",".join(platforms)))
    return decide_approval(runtime, request_id, granted=True, chosen=tuple(chosen))


def _through_post_commands(
    runtime: Runtime, commands: Any, request_id: str, verb: str, body: dict[str, Any]
) -> dict[str, Any]:
    """The same decision the Telegram card's buttons make, given here as the local interface:
    it checks the post did not change, rejects the asset with the approval, and publishes."""
    if verb == "reject":
        said = commands.reject(request_id, LOCAL)
        wanted: tuple[Outcome, ...] = (Outcome.REFUSED,)
    else:
        when = None
        if verb == "schedule":
            try:
                when = _when(runtime, text(body, "at"))
            except ValueError as bad:
                return {"ok": False, "message": str(bad)}
        picked = body.get("platforms")
        listed = tuple(p for p in BOTH if p in picked) if isinstance(picked, list) else ()
        platforms = PLATFORMS[verb] if verb in {"instagram", "facebook"} else listed
        said = commands.approve(request_id, platforms, LOCAL, when)
        wanted = (Outcome.GRANTED, Outcome.USED)
    after = runtime.executor.approvals.get(request_id)
    return {"ok": after is not None and after.outcome in wanted, "message": str(said)}


def register_social_review_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/social/overview")
    def overview(workspace: str = ALL) -> JSONResponse:
        return JSONResponse(overview_of(runtime, workspace), headers=NO_STORE)

    @app.get("/api/social/approvals")
    def approvals(workspace: str = ALL) -> JSONResponse:
        return JSONResponse(approval_centre(runtime, workspace), headers=NO_STORE)

    @app.post("/api/social/approvals/{request_id}/{verb}", dependencies=guard)
    async def decide(request_id: str, verb: str, http: HttpRequest) -> JSONResponse:
        if verb not in VERBS:
            raise HTTPException(404)
        body = await json_body(http) if verb == "schedule" else {}
        result = decide_post(runtime, request_id, verb, body)
        return JSONResponse(result, status_code=200 if result.get("ok") else 409)
