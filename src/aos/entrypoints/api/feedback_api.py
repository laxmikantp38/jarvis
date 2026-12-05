"""The owner's ratings of replies over HTTP: rate one, and the poor rate per member.

A rating is a change, so it is accepted only from this interface itself. Rating a reply
never changes a prompt, a tool, a permission or a model; a poor mark with a reason only
adds one owner entry to that job's workspace memory.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.domain.team.feedback import FeedbackError
from aos.entrypoints.api.guard import json_body, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
MISSING = "Feedback is not set up; restart the service."


def _message_id(body: dict[str, Any]) -> int | None:
    value = body.get("message_id")
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError) as bad:
        msg = f"message_id must be a number, not {value!r}"
        raise FeedbackError(msg) from bad


def stats_of(runtime: Runtime) -> dict[str, Any]:
    service = getattr(runtime, "feedback", None)
    team = getattr(runtime, "team", None)
    names = {m.key: m.name for m in (team.members if team else [])}
    members = service.stats() if service is not None else []
    return {"members": [{**m, "name": names.get(str(m["member"]), m["member"])} for m in members]}


def register_feedback_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.post("/api/feedback", dependencies=guard)
    async def rate(http: HttpRequest) -> JSONResponse:
        service = getattr(runtime, "feedback", None)
        if service is None:
            return JSONResponse({"ok": False, "message": MISSING}, status_code=503)
        body = await json_body(http)
        try:
            recorded = service.record(
                text(body, "rating"),
                text(body, "reason"),
                message_id=_message_id(body),
                job_id=text(body, "job_id").strip(),
                correction=bool(body.get("correction")),
            )
        except FeedbackError as refused:
            return JSONResponse({"ok": False, "message": str(refused)}, status_code=400)
        return JSONResponse(
            {
                "ok": True,
                "message": recorded.note,
                "feedback": recorded.feedback.as_json(),
                "lesson_in": recorded.lesson_in,
            }
        )

    @app.get("/api/feedback/stats")
    def stats() -> JSONResponse:
        return JSONResponse(stats_of(runtime), headers=NO_STORE)
