"""Settings > Mona: her mode, greetings, pet names, playfulness, voice and a test line.

GET  /api/companion -> the settings, plus {voices, default_voice}
POST /api/companion {mode?, flirting?, greetings?, greet_hours?, pet_names?, playfulness?,
                     voice?} -> the same, after the change
POST /api/companion/say -> she says something, in her own words (the voice must be listening)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from aos.app.team.companion import Companion
from aos.domain.team.members import ASSISTANT
from aos.entrypoints.api.guard import json_body, local_host, local_only
from aos.voice_app.live import PREBUILT_VOICES

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def register_companion_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    def companion() -> Companion:
        return Companion.of(runtime.settings.environment)

    def shown() -> dict[str, Any]:
        return {
            **companion().settings(),
            "voices": sorted(PREBUILT_VOICES),
            "default_voice": runtime.settings.voice_app.voices.get(ASSISTANT, ""),
        }

    @app.get("/api/companion", dependencies=[Depends(local_host(runtime))])
    async def read() -> JSONResponse:
        return JSONResponse(await run_in_threadpool(shown), headers=NO_STORE)

    @app.post("/api/companion", dependencies=guard)
    async def change(http: HttpRequest) -> JSONResponse:
        picks = await json_body(http)
        voice = picks.get("voice")
        if voice and voice not in PREBUILT_VOICES:
            raise HTTPException(400, "That voice is not one the live model has.")
        if not await run_in_threadpool(companion().update, dict(picks)):
            raise HTTPException(400, "Those settings could not be used.")
        return JSONResponse(await run_in_threadpool(shown), headers=NO_STORE)

    @app.post("/api/companion/say", dependencies=guard)
    async def say() -> JSONResponse:
        if not await run_in_threadpool(runtime.voice_live.say_something):
            raise HTTPException(
                409, "The voice cannot speak now: it is off, muted, busy or not to disturb."
            )
        return JSONResponse({"said": True}, headers=NO_STORE)
