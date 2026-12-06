"""Escalations over HTTP: what is chasing the owner now, flag an item important, or dismiss it.

Flagging and dismissing are changes, so they are accepted only from this interface itself. A job
is flagged on the job he asked for (the top of its chain); `critical` lets it ring in quiet hours.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.app.notification.escalation import JOB, KINDS
from aos.app.notification.important_tool import top_level
from aos.entrypoints.api.guard import json_body, local_only

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def escalations_of(runtime: Runtime) -> dict[str, Any]:
    rules = runtime.escalation.rules
    return {
        "enabled": rules.enabled,
        "reminders": rules.reminders,
        "calls": rules.calls,
        "active": [
            {
                "kind": e.item_kind,
                "id": e.item_id,
                "title": item.title,
                "step": e.step,
                "next_at": e.next_at.isoformat() if e.next_at else "",
                "started_at": e.started_at.isoformat(),
                "critical": e.critical,
                "waiting_on_work": e.armed,
            }
            for e, item in runtime.escalation.active()
        ],
    }


def _item_id(runtime: Runtime, kind: str, item_id: str) -> str:
    if kind != JOB:
        return item_id
    root = top_level(runtime.team.job, item_id)
    return root.id if root is not None else ""


def register_escalation_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/escalations", dependencies=guard)
    def listed() -> JSONResponse:
        return JSONResponse(escalations_of(runtime), headers=NO_STORE)

    @app.post("/api/escalations/{kind}/{item_id}", dependencies=guard)
    async def flag(kind: str, item_id: str, http: HttpRequest) -> JSONResponse:
        if kind not in KINDS:
            return JSONResponse({"ok": False, "message": f"unknown kind {kind!r}"}, 400)
        body = await json_body(http) if await http.body() else {}  # the body is optional
        target = _item_id(runtime, kind, item_id)
        if not target:
            return JSONResponse({"ok": False, "message": f"no job {item_id}"}, 404)
        flagged = runtime.escalation.flag(kind, target, critical=bool(body.get("critical")))
        return JSONResponse({"ok": True, "kind": kind, "id": target, "step": flagged.step})

    @app.delete("/api/escalations/{kind}/{item_id}", dependencies=guard)
    def dismiss(kind: str, item_id: str) -> JSONResponse:
        stopped = runtime.escalation.stop(kind, item_id, "dismissed")
        message = "No more reminders or calls about it." if stopped else "Nothing was escalating."
        return JSONResponse({"ok": stopped, "message": message})
