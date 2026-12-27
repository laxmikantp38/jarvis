"""The service voice for the header mic icon: read its state, mute or unmute it.

GET  /api/voice/live -> {state, muted, member, mic_ok, enabled, power, level, text}
POST /api/voice/live {muted: bool} -> the same, after the change

POST /api/voice/live/talk {member?: str} -> {ok, message, ...the same}: a talk now, without the
wake word, on the service's microphone; 409 with the reason while it may not

Muting closes the mic stream. Live changes arrive on the event stream as `voice.state`.

GET  /api/voice/setup[?rescan=true] -> microphones, the wake engine, its names, the last wake
POST /api/voice/setup {input_device?: str, name?: str, sensitivity?: 0..1,
                       talk?: {barge_in?, follow_up_s?, wake_sound?, follow_up_sound?,
                               quiet_hours?}} -> the same
POST /api/voice/setup/forget {name: str} -> the same, his recordings of that word deleted
GET  /api/voice/setup/level -> {listening, level: 0..1} (the mic test; nothing is recorded)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeGuard

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from aos.entrypoints.api.guard import json_body, local_host, local_only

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

    @app.post("/api/voice/live/talk", dependencies=guard)
    async def talk_now(http: HttpRequest) -> JSONResponse:
        member = (await json_body(http)).get("member") or ""
        if not isinstance(member, str):
            raise HTTPException(400, "member must be a team member's key")
        refused = await run_in_threadpool(runtime.voice_live.talk, member.strip())
        state = await run_in_threadpool(runtime.voice_live.snapshot)
        body = {**state, "ok": not refused, "message": refused}
        return JSONResponse(body, status_code=409 if refused else 200, headers=NO_STORE)

    @app.get("/api/voice/setup", dependencies=[Depends(local_host(runtime))])
    async def voice_setup(rescan: bool = False) -> JSONResponse:
        body = await run_in_threadpool(runtime.voice_live.setup, rescan)
        return JSONResponse(body, headers=NO_STORE)

    @app.get("/api/voice/setup/level", dependencies=[Depends(local_host(runtime))])
    async def voice_level() -> JSONResponse:
        body = await run_in_threadpool(runtime.voice_live.mic_level)
        return JSONResponse(body, headers=NO_STORE)

    @app.post("/api/voice/setup/forget", dependencies=guard)
    async def forget_samples(http: HttpRequest) -> JSONResponse:
        name = (await json_body(http)).get("name")
        if not isinstance(name, str) or not name:
            raise HTTPException(400, "send the word's name")
        if not await run_in_threadpool(runtime.voice_live.forget_samples, name):
            raise HTTPException(409, "There are no voice samples of that word to delete.")
        body = await run_in_threadpool(runtime.voice_live.setup, False)
        return JSONResponse(body, headers=NO_STORE)

    @app.post("/api/voice/setup", dependencies=guard)
    async def set_voice_setup(http: HttpRequest) -> JSONResponse:
        sent = await json_body(http)
        device, name = sent.get("input_device"), sent.get("name")
        level, talk = sent.get("sensitivity"), sent.get("talk")
        if talk is not None:
            if not isinstance(talk, dict) or not await run_in_threadpool(
                runtime.voice_live.choose_talk, talk
            ):
                raise HTTPException(400, "Those talk settings could not be used.")
            if device is None and name is None and level is None:
                body = await run_in_threadpool(runtime.voice_live.setup, False)
                return JSONResponse(body, headers=NO_STORE)
        if device is not None and not isinstance(device, str):
            raise HTTPException(400, "input_device must be a device name, or empty")
        pick = None
        if name is not None or level is not None:
            if not isinstance(name, str) or not _fraction(level):
                raise HTTPException(400, "send name with sensitivity from 0 to 1")
            pick = (name, float(level))
        if device is None and pick is None:
            raise HTTPException(400, "nothing to change")
        if not await run_in_threadpool(runtime.voice_live.choose, device, pick):
            raise HTTPException(409, "The voice is not running, or that name is not listened for.")
        body = await run_in_threadpool(runtime.voice_live.setup, False)
        return JSONResponse(body, headers=NO_STORE)


def _fraction(value: object) -> TypeGuard[float]:
    number = isinstance(value, int | float) and not isinstance(value, bool)
    return number and 0.0 <= value <= 1.0  # type: ignore[operator]
