"""Approvals as JSON: what is waiting on the owner, what was decided, and deciding.

L3 may be granted from here because this is the local interface; the
loopback same-origin guard is what makes that true (AD-7, FR-40).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse

from aos.common.timeutil import utc_now
from aos.domain.execution.approval import ApprovalError, Channel, Outcome, Request
from aos.entrypoints.api.guard import local_only

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

HISTORY_LIMIT = 50
HISTORY_SCAN = 400
"""Newest rows looked at to find the last decided ones; pending ones are few."""
NO_STORE = {"Cache-Control": "no-store"}


def decide_approval(
    runtime: Runtime,
    request_id: str,
    *,
    granted: bool,
    chosen: tuple[tuple[str, str], ...] = (),
) -> dict[str, Any]:
    """Granted here counts as the local interface, the one place L3 may be granted.

    `chosen` is what he fixed with his yes (a post's platforms, its time); it wins at run time.
    """
    try:
        if chosen:
            decided = runtime.executor.decide(
                request_id, granted=granted, via=Channel.LOCAL_UI, chosen=chosen
            )
        else:
            decided = runtime.executor.decide(request_id, granted=granted, via=Channel.LOCAL_UI)
    except ApprovalError as refusal:
        return {"ok": False, "message": str(refusal)}
    team = getattr(runtime, "team", None)
    resumed = team.decided(request_id, granted=granted) if team is not None else False
    verb = "Approved" if granted else "Refused"
    tail = " - carrying on with the job." if resumed else "."
    return {"ok": True, "message": f"{verb}: {decided.action}{tail}"}


def _job_of(runtime: Runtime, request_id: str) -> dict[str, str] | None:
    team = getattr(runtime, "team", None)
    job = team.job_waiting_on(request_id) if team is not None else None
    if team is None or job is None:
        return None
    who = team.member(job.member)
    return {
        "id": job.id,
        "title": job.title[:140],
        "member": job.member,
        "member_name": who.name if who else job.member,
        "project": job.project,
    }


def _pending(runtime: Runtime, r: Request, now: Any) -> dict[str, Any]:
    job = _job_of(runtime, r.id)
    return {
        "id": r.id,
        "tool": r.tool,
        "action": r.action,
        "target": r.target,
        "consequences": r.consequences,
        "level": r.level.value,
        "requested_at": r.requested_at.isoformat(),
        "expires_at": r.expires_at.isoformat(),
        "left_minutes": max(0, int((r.expires_at - now).total_seconds() // 60)),
        "job": job,
        "project": job["project"] if job else "",
    }


def _decided(r: Request, outcome: Outcome) -> dict[str, Any]:
    return {
        "id": r.id,
        "tool": r.tool,
        "action": r.action,
        "target": r.target,
        "level": r.level.value,
        "outcome": outcome.value,
        "requested_at": r.requested_at.isoformat(),
        "decided_at": r.decided_at.isoformat() if r.decided_at else "",
        "decided_by": r.decided_by.value if r.decided_by else "",
    }


def approvals_of(runtime: Runtime) -> dict[str, Any]:
    now = utc_now()
    repo = runtime.executor.approvals
    pending = [r for r in repo.pending() if r.status(now) is Outcome.PENDING]
    # A request nobody answered in time reads "expired"; one that was decided keeps
    # the outcome it was stored with, however long ago its window closed.
    decided = [
        r
        for r in repo.recent(HISTORY_SCAN)
        if r.outcome is not Outcome.PENDING or r.has_expired(now)
    ]
    decided.sort(key=lambda r: r.decided_at or r.requested_at, reverse=True)
    history = [
        _decided(r, r.outcome if r.outcome is not Outcome.PENDING else Outcome.EXPIRED)
        for r in decided
    ]
    return {
        "pending": [_pending(runtime, r, now) for r in pending],
        "history": history[:HISTORY_LIMIT],
    }


ACTION_LIMIT = 100


def actions_of(runtime: Runtime) -> list[dict[str, Any]]:
    """What the agent has done, newest first, with who authorised each one."""
    return [
        {
            "id": a.id,
            "at": a.finished_at.isoformat(),
            "tool": a.tool,
            "level": a.level.value,
            "result": a.result.value,
            "detail": a.error or ", ".join(a.landed) or "",
            "authorised_by": a.approved_by.value if a.approved_by else "",
        }
        for a in runtime.executor.actions.recent(ACTION_LIMIT)
    ]


def tools_of(runtime: Runtime) -> list[dict[str, Any]]:
    """Every tool, highest permission level first."""
    return [
        {
            "name": t.name,
            "capability": t.capability,
            "side_effects": t.side_effects,
            "level": t.level.value,
            "level_name": t.level.describe(),
            "needs_approval": t.level.needs_approval,
            "enabled": t.enabled,
        }
        for t in runtime.executor.registry.all()
    ]


def register_approvals(app: FastAPI, runtime: Runtime) -> None:
    guard = Depends(local_only(runtime))

    @app.get("/agent", include_in_schema=False)
    @app.get("/agent/{rest:path}", include_in_schema=False)
    def old_page(rest: str = "") -> RedirectResponse:
        return RedirectResponse("/approvals", status_code=302)

    @app.get("/api/approvals")
    def approvals() -> JSONResponse:
        return JSONResponse(approvals_of(runtime), headers=NO_STORE)

    @app.get("/api/approvals/actions")
    def actions() -> JSONResponse:
        return JSONResponse({"actions": actions_of(runtime)}, headers=NO_STORE)

    @app.get("/api/approvals/tools")
    def tools() -> JSONResponse:
        return JSONResponse({"tools": tools_of(runtime)}, headers=NO_STORE)

    @app.post("/api/approvals/{request_id}/{verb}", dependencies=[guard])
    def decide(request_id: str, verb: str) -> JSONResponse:
        if verb not in {"approve", "deny"}:
            raise HTTPException(404)
        body = decide_approval(runtime, request_id, granted=verb == "approve")
        return JSONResponse(body, status_code=200 if body["ok"] else 409)
