"""Is it running properly, and the owner's hand on the whole system.

`GET /api/health` only reads. Pause, resume, quit and the emergency stop are changes, so only
this interface itself may send them (the same-origin guard every change goes through). Quit and
the emergency stop must also say they are confirmed: a stray request cannot stop the service or
cancel the team's work.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aos.app.system.presence import presence
from aos.entrypoints.api.floor_state import _machine
from aos.entrypoints.api.guard import json_body, local_host, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
CHANGED = "That could not be carried out. It is in the log."


def register_system_api(app: FastAPI, runtime: Runtime) -> None:  # noqa: PLR0915
    guard = [Depends(local_only(runtime))]

    @app.get("/api/health")
    async def health() -> JSONResponse:
        body = await run_in_threadpool(runtime.health.report)
        return JSONResponse(body, headers=NO_STORE)

    @app.get("/api/machine", dependencies=[Depends(local_host(runtime))])
    async def machine() -> JSONResponse:
        """This PC's load for the meter on every page: CPU, memory, system disk."""
        return JSONResponse(await run_in_threadpool(_machine), headers=NO_STORE)

    @app.get("/api/presence", dependencies=[Depends(local_host(runtime))])
    async def owner_presence() -> JSONResponse:
        """Whether the owner is at this PC (desk / break / away), to seat him in the office."""
        return JSONResponse((await run_in_threadpool(presence)).as_json(), headers=NO_STORE)

    @app.get("/api/system/role")
    async def role() -> JSONResponse:
        """Whether this is the main computer: active, standby or checking."""
        return JSONResponse(runtime.role.as_json(), headers=NO_STORE)

    @app.post("/api/system/role/take-over", dependencies=guard)
    async def take_over() -> JSONResponse:
        """Make this the main computer; the other one steps down by itself."""
        ok, message = await run_in_threadpool(runtime.role.take_over)
        body = {"ok": ok, "message": message, **runtime.role.as_json()}
        return JSONResponse(body, headers=NO_STORE)

    @app.get("/api/system/power")
    async def power() -> JSONResponse:
        """The header switch: on, pausing (still finishing a step) or off."""
        return JSONResponse(
            (await run_in_threadpool(runtime.system.power)).as_json(), headers=NO_STORE
        )

    @app.post("/api/system/power", dependencies=guard)
    async def set_power(http: HttpRequest) -> JSONResponse:
        """Turn on or off through the same pause and resume the rest of the system uses."""
        wanted = (await json_body(http)).get("state")
        if wanted == "off":
            # Off means off: alarms are held too, and reported as skipped when turned on.
            result = await run_in_threadpool(lambda: runtime.system.pause(pause_alarms=True))
        elif wanted == "on":
            result = await run_in_threadpool(runtime.system.resume)
        else:
            raise HTTPException(400, 'Say "on" or "off".')
        body = {**result.as_json(), **(await run_in_threadpool(runtime.system.power)).as_json()}
        return JSONResponse(body, headers=NO_STORE)

    @app.post("/api/system/pause", dependencies=guard)
    async def pause(http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        result = await run_in_threadpool(
            lambda: runtime.system.pause(pause_alarms=body.get("pause_alarms") is True)
        )
        return JSONResponse(result.as_json(), headers=NO_STORE)

    @app.post("/api/system/resume", dependencies=guard)
    async def resume() -> JSONResponse:
        result = await run_in_threadpool(runtime.system.resume)
        return JSONResponse(result.as_json(), headers=NO_STORE)

    @app.post("/api/system/quit", dependencies=guard)
    async def quit_everything(http: HttpRequest) -> JSONResponse:
        """Stop the whole service until the app is opened again; must say it is confirmed."""
        body = await json_body(http)
        if body.get("confirm") is not True:
            raise HTTPException(400, "Quitting must be confirmed.")
        switch = getattr(runtime, "quit", None)
        if switch is None:
            raise HTTPException(503, "Quitting is not available in this run.")
        source = text(body, "source") or "app"
        await run_in_threadpool(lambda: switch.request(source))
        name = runtime.settings.agent_name
        message = f"{name} is shutting down. Open {name} again to start it."
        return JSONResponse({"ok": True, "message": message}, headers=NO_STORE)

    @app.post("/api/system/restart", dependencies=guard)
    async def restart_everything(http: HttpRequest) -> JSONResponse:
        """Stop the service and the window, then open both again; must say it is confirmed."""
        body = await json_body(http)
        if body.get("confirm") is not True:
            raise HTTPException(400, "Restarting must be confirmed.")
        switch = getattr(runtime, "quit", None)
        if switch is None:
            raise HTTPException(503, "Restarting is not available in this run.")
        try:
            await run_in_threadpool(lambda: switch.restart(text(body, "source") or "app"))
        except OSError as failure:
            why = "The restart could not begin; nothing was stopped."
            raise HTTPException(503, why) from failure
        message = f"{runtime.settings.agent_name} is restarting. It opens again by itself."
        return JSONResponse({"ok": True, "message": message}, headers=NO_STORE)

    @app.post("/api/system/stop", dependencies=guard)
    async def stop(http: HttpRequest) -> JSONResponse:
        if (await json_body(http)).get("confirm") is not True:
            raise HTTPException(400, "The emergency stop must be confirmed.")
        result = await run_in_threadpool(runtime.system.emergency_stop)
        return JSONResponse(result.as_json(), headers=NO_STORE)
