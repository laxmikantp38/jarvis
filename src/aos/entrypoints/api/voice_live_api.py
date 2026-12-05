"""The service voice for the header mic icon: read its state, mute or unmute it.

GET  /api/voice/live -> {state, muted, member, mic_ok, enabled, power, level, text}
POST /api/voice/live {muted: bool} -> the same, after the change

Muting closes the mic stream. Live changes arrive on the event stream as `voice.state`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from aos.entrypoints.api.guard import json_body, local_only

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def register_voice_live_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/voice/live")
    async def voice_live() -> JSONResponse:
        body = await run_in_threadpool(runtime.voice_live.snapshot)
        return JSONResponse(body, headers=NO_STORE)

    @app.post("/api/voice/live", dependencies=guard)
    async def set_voice_live(http: HttpRequest) -> JSONResponse:
        muted = (await json_body(http)).get("muted")
        if not isinstance(muted, bool):
            raise HTTPException(400, "send muted: true or false")
        body = await run_in_threadpool(runtime.voice_live.set_muted, muted)
        return JSONResponse(body, headers=NO_STORE)
