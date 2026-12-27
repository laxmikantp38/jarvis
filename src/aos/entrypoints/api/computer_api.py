"""Quick computer commands and the Desktop Control page.

`POST /api/computer/act` is the one entry the voice tools use. Every change takes only this
interface's own requests; the reads answer only on a loopback address.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aos.app.computer.control import ComputerControl
from aos.entrypoints.api.guard import json_body, local_host, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def _on_another(
    runtime: Runtime, name: str, tool: str, inputs: dict[str, str]
) -> dict[str, object] | None:
    """The result from the computer he named; None when that is this one."""
    devices = getattr(runtime, "devices", None)
    if devices is None:
        raise HTTPException(503, "Other computers are not available in this run.")
    done = devices.act_on(name, tool, inputs)
    if done is None:
        return None
    where, outcome = done
    evidence = f"{where}: {outcome.evidence}" if where else outcome.evidence
    return {**outcome.as_json(), "evidence": evidence, "computer": where}


def register_computer_api(app: FastAPI, runtime: Runtime) -> None:
    read = [Depends(local_host(runtime))]
    write = [Depends(local_only(runtime))]

    def control() -> ComputerControl:
        found: ComputerControl | None = getattr(runtime, "computer", None)
        if found is None:
            raise HTTPException(503, "Computer control is not available in this run.")
        return found

    @app.get("/api/computer", dependencies=read)
    async def computer() -> JSONResponse:
        return JSONResponse(await run_in_threadpool(control().view), headers=NO_STORE)

    @app.get("/api/computer/running", dependencies=read)
    async def running() -> JSONResponse:
        """Small and cheap: the header indicator asks often."""
        return JSONResponse({"running": control().running()}, headers=NO_STORE)

    @app.get("/api/computer/indicator", dependencies=read)
    async def indicator() -> JSONResponse:
        """The top bar's computer control chip: off, ready or acting."""
        view = control()
        body = {"enabled": view.switch.on, "held": view.held() or "", "running": view.running()}
        return JSONResponse(body, headers=NO_STORE)

    @app.post("/api/computer/act", dependencies=write)
    async def act(http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        tool, inputs = text(body, "tool").strip(), body.get("inputs") or {}
        if not tool or not isinstance(inputs, dict):
            raise HTTPException(400, "Give a tool and its inputs.")
        source = text(body, "source").strip()[:40] or "app"
        elsewhere = text(body, "computer").strip()[:60]
        if elsewhere:  # "on my mac": never done here when that computer is not clear
            found = await run_in_threadpool(_on_another, runtime, elsewhere, tool, inputs)
            if found is not None:
                return JSONResponse(found, headers=NO_STORE)
        done = await run_in_threadpool(control().act, tool, inputs, source)
        return JSONResponse(done.as_json(), headers=NO_STORE)

    @app.post("/api/computer/switch", dependencies=write)
    async def switch(http: HttpRequest) -> JSONResponse:
        on = (await json_body(http)).get("on")
        if not isinstance(on, bool):
            raise HTTPException(400, 'Say "on": true or false.')
        found = control()
        if on and not runtime.settings.computer.enabled:
            raise HTTPException(409, "[computer] enabled = false in the configuration.")
        await run_in_threadpool(found.switch.set, on)
        if not on:
            await run_in_threadpool(found.stop)
        message = f"Computer control is {'on' if on else 'off'}."
        return JSONResponse({"ok": True, "enabled": on, "message": message}, headers=NO_STORE)

    @app.post("/api/computer/stop", dependencies=write)
    async def stop() -> JSONResponse:
        message = await run_in_threadpool(control().stop)
        return JSONResponse({"ok": True, "message": message}, headers=NO_STORE)

    @app.post("/api/computer/duck", dependencies=write)
    async def duck(http: HttpRequest) -> JSONResponse:
        """A talk opened (on) or ended: lower the player's volume, or put it back."""
        on = (await json_body(http)).get("on") is True
        changed = await run_in_threadpool(control().duck, on)
        return JSONResponse({"ok": True, "changed": changed}, headers=NO_STORE)
