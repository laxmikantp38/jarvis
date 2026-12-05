"""The team meeting over HTTP: call it, end it, and see whether one is on.

Calling and ending change things, so only this interface itself may do them. The meeting changes
nobody's work; it is shown in the Virtual Office and its minutes go into the conversation.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aos.app.meeting.meeting import MeetingError
from aos.entrypoints.api.guard import json_body, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}


def register_meeting_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    def meetings() -> Any:
        found = getattr(runtime, "meetings", None)
        if found is None:
            raise HTTPException(503, "Meetings are not set up.")
        return found

    @app.get("/api/meeting")
    def current() -> JSONResponse:
        now = meetings().current()
        return JSONResponse({"meeting": now.as_json() if now else None}, headers=NO_STORE)

    @app.post("/api/meeting", dependencies=guard)
    async def call(http: HttpRequest) -> JSONResponse:
        asked = await json_body(http)
        members = asked.get("members")
        if members is not None and not (
            isinstance(members, list) and all(isinstance(m, str) for m in members)
        ):
            raise HTTPException(400, "members must be a list of keys")
        try:
            started = await run_in_threadpool(
                lambda: meetings().call(text(asked, "topic"), members)
            )
        except MeetingError as problem:
            raise HTTPException(409, str(problem)) from problem
        return JSONResponse({"ok": True, "meeting": started.as_json()}, headers=NO_STORE)

    @app.post("/api/meeting/end", dependencies=guard)
    def end() -> JSONResponse:
        try:
            ended = meetings().end()
        except MeetingError as problem:
            raise HTTPException(409, str(problem)) from problem
        return JSONResponse({"ok": True, "meeting": ended.as_json()}, headers=NO_STORE)
