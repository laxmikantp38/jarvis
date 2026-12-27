"""Alarms & Scheduler over HTTP: the list, a new alarm, edits, snooze and acknowledge.

Every change is accepted only from this interface itself (the same guard as the
other JSON APIs). A refusal is a sentence the page shows under the form.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.app.events.bus import announcer
from aos.app.scheduling.alarms import SNOOZE_MINUTES, AlarmError, AlarmService, flag
from aos.app.scheduling.routine_tools import Day
from aos.app.scheduling.spoken import NotUnderstood, save_spoken
from aos.common.timeutil import utc_now
from aos.entrypoints.api.guard import json_body, local_only

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}


def alarms_of(runtime: Runtime, service: AlarmService) -> dict[str, Any]:
    views = [service.view(t) for t in service.all()]
    return {
        "zone": getattr(runtime.zone, "key", "UTC"),
        "now": utc_now().isoformat(),
        "snooze_minutes": list(SNOOZE_MINUTES),
        "alarms": views,
        "ringing": [v["key"] for v in views if v["ringing"] and v["enabled"]],
    }


def _answer(work: Callable[[], Any], message: str) -> JSONResponse:
    try:
        work()
    except AlarmError as refusal:
        return JSONResponse({"ok": False, "message": str(refusal)}, status_code=400)
    except LookupError as missing:
        return JSONResponse({"ok": False, "message": str(missing)}, status_code=404)
    return JSONResponse({"ok": True, "message": message})


def _standby_note(runtime: Runtime) -> str:
    """Said with a saved reminder on a computer that does not run the schedule."""
    role = getattr(runtime, "role", None)
    if role is None or role.active:
        return ""
    return (
        "this computer is on standby, so it will not go off here until it is the main "
        "computer; tell him"
    )


def register_alarms_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]
    service = AlarmService(
        runtime.triggers,
        runtime.zone,
        utc_now,
        waking=getattr(runtime, "waking", None),
        announce=announcer(runtime.bus) if getattr(runtime, "bus", None) else None,
        lock=getattr(getattr(runtime, "scheduler", None), "lock", None),
    )

    @app.get("/api/alarms")
    def alarms() -> JSONResponse:
        return JSONResponse(alarms_of(runtime, service), headers=NO_STORE)

    @app.post("/api/alarms", dependencies=guard)
    async def create(http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return _answer(lambda: service.create(body), "Alarm added.")

    @app.post("/api/reminders/spoken", dependencies=guard)
    async def spoken(http: HttpRequest) -> JSONResponse:
        """A reminder in his own words. A refusal is an answer (200): the voice says why."""
        body = await json_body(http)
        day = Day(alarms=service, zone=runtime.zone, now=utc_now)
        text, when = str(body.get("text") or ""), str(body.get("when") or "")
        try:
            saved = save_spoken(day, text, when, call=body.get("call") is True)
        except NotUnderstood:
            return JSONResponse({"ok": False, "understood": False})
        except AlarmError as refusal:
            return JSONResponse({"ok": False, "understood": True, "message": str(refusal)})
        note = " ".join(part for part in (saved.note, _standby_note(runtime)) if part)
        return JSONResponse(
            {"ok": True, "item": saved.item, "already": saved.already, "note": note}
        )

    @app.post("/api/alarms/{key}", dependencies=guard)
    async def edit(key: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        return _answer(lambda: service.update(key, body), "Alarm saved.")

    @app.delete("/api/alarms/{key}", dependencies=guard)
    def remove(key: str) -> JSONResponse:
        return _answer(lambda: service.delete(key), "Alarm deleted.")

    @app.post("/api/alarms/{key}/enabled", dependencies=guard)
    async def enabled(key: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        try:
            on = flag(body.get("enabled"), "enabled", default=True)
        except AlarmError as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, status_code=400)
        return _answer(lambda: service.set_enabled(key, on), "Turned on." if on else "Turned off.")

    @app.post("/api/alarms/{key}/snooze", dependencies=guard)
    async def snooze(key: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        try:
            minutes = int(body.get("minutes", 0))
        except (TypeError, ValueError):
            minutes = 0
        return _answer(lambda: service.snooze(key, minutes), f"Snoozed for {minutes} minutes.")

    @app.post("/api/alarms/{key}/acknowledge", dependencies=guard)
    def acknowledge(key: str) -> JSONResponse:
        return _answer(lambda: service.acknowledge(key), "Acknowledged.")
