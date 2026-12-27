"""Talking mode for the app: what it is doing, and the owner's hand on it.

GET  /api/talking -> {talking, paused, forced, reason, since, held, not_paused, text}
POST /api/talking {do: "typing" | "pause" | "resume"} -> the same, after the change

`typing` says that the owner is writing a message now. Changes arrive as `talking.state`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from aos.entrypoints.api.guard import json_body, local_host, local_only

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def register_talking_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/talking", dependencies=[Depends(local_host(runtime))])
    async def read() -> JSONResponse:
        return JSONResponse(await run_in_threadpool(runtime.talking.as_json), headers=NO_STORE)

    @app.post("/api/talking", dependencies=[Depends(local_only(runtime))])
    async def change(http: HttpRequest) -> JSONResponse:
        talking = runtime.talking
        verbs = {
            "typing": lambda: talking.heard("typing in the app"),
            "pause": lambda: talking.pause_team("the owner"),
            "resume": lambda: talking.resume_team("the owner"),
        }
        do = (await json_body(http)).get("do")
        if not isinstance(do, str) or do not in verbs:
            raise HTTPException(400, "do is typing, pause or resume")
        await run_in_threadpool(verbs[do])
        return JSONResponse(await run_in_threadpool(talking.as_json), headers=NO_STORE)
