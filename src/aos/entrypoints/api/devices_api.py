"""Settings > Devices: his computers, pairing, and their names.

GET    /api/devices                 -> this computer, the others, the listener, recent work
POST   /api/devices/pair            a new code (main computer); the only answer that carries it
POST   /api/devices/pair/cancel
POST   /api/devices/join            {address, code} (standby computer)
POST   /api/devices/{id}/names      {name, aliases: [..]}; id `here` is this computer
DELETE /api/devices/{id}            its key stops working at once

These are the interface's own routes, on this computer only, guarded like an L3 decision. The
other computers have none of them: they reach only the listener (`adapters/devices/listener.py`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aos.app.devices.book import BookError
from aos.app.devices.keys import fingerprint
from aos.entrypoints.api.guard import json_body, local_host, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.device_wiring import Devices
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
REMOVED = "{name} is removed and can do nothing here any more. Remove this computer there too."


def register_devices_api(app: FastAPI, runtime: Runtime) -> None:
    read = [Depends(local_host(runtime))]
    write = [Depends(local_only(runtime))]

    def devices() -> Devices:
        found: Devices | None = getattr(runtime, "devices", None)
        if found is None:
            raise HTTPException(503, "Other computers are not available in this run.")
        return found

    async def doing(work: Any, *given: Any) -> Any:
        try:
            return await run_in_threadpool(work, *given)
        except BookError as why:
            raise HTTPException(409, str(why)) from why

    def said(message: str, **extra: Any) -> JSONResponse:
        return JSONResponse({"ok": True, "message": message, **extra}, headers=NO_STORE)

    @app.get("/api/devices", dependencies=read)
    async def view() -> JSONResponse:
        return JSONResponse(await run_in_threadpool(devices().view), headers=NO_STORE)

    @app.post("/api/devices/pair", dependencies=write)
    async def pair() -> JSONResponse:
        shown = await doing(devices().center.open_pairing)
        return said("Enter this code on the other computer within five minutes.", **shown)

    @app.post("/api/devices/pair/cancel", dependencies=write)
    async def cancel() -> JSONResponse:
        devices().center.cancel_pairing()
        return said("The code no longer works.")

    @app.post("/api/devices/join", dependencies=write)
    async def join(http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        address, code = text(body, "address")[:80], text(body, "code")[:40]
        peer = await doing(devices().center.join, address, code)
        shown = fingerprint(peer.id)
        return said(f"Paired with {peer.name}. Its key is {shown}: compare it with the other "
                    "screen.", fingerprint=shown)  # fmt: skip

    @app.post("/api/devices/{ident}/names", dependencies=write)
    async def names(ident: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        listed = body.get("aliases") or []
        if not isinstance(listed, list) or any(not isinstance(a, str) for a in listed):
            raise HTTPException(400, "aliases is a list of names.")
        await doing(devices().center.book.call_it, ident, text(body, "name"), listed)
        return said("Saved.")

    @app.delete("/api/devices/{ident}", dependencies=write)
    async def remove(ident: str) -> JSONResponse:
        gone = await doing(devices().center.remove, ident)
        return said(REMOVED.format(name=gone.name))
