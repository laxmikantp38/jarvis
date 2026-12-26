"""The owner's hand on his workforce over HTTP: switch an employee on or off, reassign a job.

Registered before the Team API, so `/api/team/{member}/enabled` is not read as a verb of the
pause-and-resume route. Changes come only from this interface itself (`local_only`); a refusal
comes back as a sentence, never a traceback.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.app.team.shared import TeamError
from aos.entrypoints.api.guard import json_body, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime


def _team(runtime: Runtime) -> Any:
    team = getattr(runtime, "team", None)
    if team is None:
        raise HTTPException(503, "the team is not running")
    return team


def _flag(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip().lower() in {"true", "false", "on", "off"}:
        return value.strip().lower() in {"true", "on"}
    return None


def switch(runtime: Runtime, key: str, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    team = _team(runtime)
    who = team.member(key)
    if who is None:
        return {"ok": False, "message": "No such employee."}, 404
    wanted = _flag(body.get("enabled"))
    if wanted is None:
        return {"ok": False, "message": "Say enabled: true or false."}, 400
    try:
        state = team.set_enabled(who.key, enabled=wanted, reason=text(body, "reason"))
    except TeamError as refusal:
        return {"ok": False, "message": str(refusal)}, 400
    waiting = sum(1 for j in team.wiring.jobs.open() if j.member == who.key and not j.started_at)
    if state.enabled:
        message = f"{who.name} is switched on."
    else:
        held = f" {waiting} queued task{'s' if waiting != 1 else ''} wait." if waiting else ""
        message = f"{who.name} is switched off: no new work reaches them.{held}"
    return {"ok": True, "enabled": state.enabled, "message": message}, 200


def reassign(runtime: Runtime, job_id: str, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    team = _team(runtime)
    member = text(body, "member").strip()
    if not member:
        return {"ok": False, "message": "Choose who takes it."}, 400
    try:
        moved = team.reassign(job_id, member)
    except TeamError as refusal:
        return {"ok": False, "message": str(refusal)}, 400
    who = team.member(moved.member)
    name = who.name if who else moved.member
    same = moved.id == job_id.strip()
    message = f"Moved to {name}." if same else f"Moved to {name} as task {moved.id}."
    return {"ok": True, "job": moved.id, "member": moved.member, "message": message}, 200


def register_workforce_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.post("/api/team/jobs/{job_id}/reassign", dependencies=guard)
    async def move(job_id: str, http: HttpRequest) -> JSONResponse:
        body, status = reassign(runtime, job_id, await json_body(http))
        return JSONResponse(body, status_code=status)

    @app.post("/api/team/{key}/enabled", dependencies=guard)
    async def enabled(key: str, http: HttpRequest) -> JSONResponse:
        body, status = switch(runtime, key, await json_body(http))
        return JSONResponse(body, status_code=status)
