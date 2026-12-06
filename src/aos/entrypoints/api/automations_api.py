"""Automations over HTTP: the list, make one, edit, pause or resume, delete, run now, history.

Every change is accepted only from this interface itself. A refusal is a sentence the page
shows under the form. Firing makes an ordinary team job, so nothing here bypasses approvals.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aos.app.scheduling.alarms import AlarmError, flag
from aos.app.scheduling.automations import SEEDED, AutomationError, AutomationService
from aos.common.timeutil import utc_now
from aos.domain.scheduling.automation import Automation, Notify, Outcome, Run
from aos.entrypoints.api.guard import json_body, local_only

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
MISSING = "Automations are not set up; restart the service."
HISTORY_LIMIT = 50


def service_of(runtime: Runtime) -> AutomationService | None:
    return getattr(runtime, "automations", None)


def _local(moment: datetime | None, service: AutomationService) -> str:
    if moment is None:
        return ""
    local = moment.astimezone(service.zone)
    return f"{local:%a} {local.day} {local:%b}, {local:%H:%M}"


def _iso(moment: datetime | None) -> str:
    return moment.isoformat().replace("+00:00", "Z") if moment else ""


def run_view(run: Run, service: AutomationService) -> dict[str, Any]:
    return {
        "id": run.id,
        "fired_at": _iso(run.fired_at),
        "fired_local": _local(run.fired_at, service),
        "due_local": _local(run.due_at, service),
        "trigger": run.trigger.value,
        "job_id": run.job_id,
        "outcome": run.outcome.value,
        "outcome_label": run.outcome.label,
        "ok": run.outcome.ok,
        "error": run.error,
        "finished_local": _local(run.finished_at, service),
    }


def _status(automation: Automation, last: Run | None) -> str:
    if not automation.enabled:
        return "paused"
    if last is not None and last.outcome is Outcome.RUNNING:
        return "running"
    return "scheduled" if automation.next_due_at else "done"


def view(automation: Automation, last: Run | None, service: AutomationService) -> dict[str, Any]:
    who = next((m for m in service.members if m.key == automation.member), None)
    rule = automation.recurrence
    return {
        "id": automation.id,
        "name": automation.name,
        "member": automation.member,
        "member_name": who.name if who else automation.member,
        "workspace": automation.workspace,
        "instructions": automation.instructions,
        "trigger": "schedule",
        "schedule": {
            "type": rule.kind,
            "time": rule.at.strftime("%H:%M"),
            "date": rule.on.isoformat() if rule.on else "",
            "days": sorted(rule.days),
            "month_day": rule.month_day,
        },
        "describe": rule.describe(),
        "enabled": automation.enabled,
        "notify": automation.notify.value,
        "catch_up": automation.catch_up,
        "catch_up_pending": automation.catch_up_pending,
        "seeded": automation.id in SEEDED,
        "tools": list(who.tools) if who else [],
        "status": _status(automation, last),
        "next_due_at": _iso(automation.next_due_at),
        "next_local": _local(automation.next_due_at, service) if automation.enabled else "",
        "last_run": run_view(last, service) if last else None,
    }


def automations_of(runtime: Runtime, service: AutomationService) -> dict[str, Any]:
    latest = service.latest()
    projects = getattr(runtime, "projects", None)
    return {
        "available": True,
        "zone": getattr(service.zone, "key", "UTC"),
        "now": _iso(utc_now()),
        "automations": [view(a, latest.get(a.id), service) for a in service.all()],
        "members": [
            {"key": m.key, "name": m.name, "title": m.title, "workspaces": list(m.workspaces)}
            for m in service.members
        ],
        "workspaces": [
            {"key": p.key, "name": p.name}
            for p in (projects.all() if projects is not None else [])
            if p.is_workspace
        ],
        "notify": [n.value for n in Notify],
    }


def _answer(work: Callable[[], str]) -> JSONResponse:
    try:
        message = work()
    except (AutomationError, AlarmError) as refusal:
        return JSONResponse({"ok": False, "message": str(refusal)}, status_code=400)
    except LookupError as missing:
        return JSONResponse({"ok": False, "message": str(missing)}, status_code=404)
    return JSONResponse({"ok": True, "message": message})


def _missing() -> JSONResponse:
    return JSONResponse({"ok": False, "message": MISSING}, status_code=503)


def _ran(run: Run) -> str:
    if run.outcome is Outcome.RUNNING:
        return f"Started: job {run.job_id}."
    return f"Not started: {run.outcome.label}{f' ({run.error})' if run.error else ''}."


def register_automations_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/automations")
    async def automations() -> JSONResponse:
        service = service_of(runtime)
        if service is None:
            return JSONResponse({"available": False, "automations": []}, headers=NO_STORE)
        body = await run_in_threadpool(automations_of, runtime, service)
        return JSONResponse(body, headers=NO_STORE)

    @app.post("/api/automations", dependencies=guard)
    async def create(http: HttpRequest) -> JSONResponse:
        service = service_of(runtime)
        if service is None:
            return _missing()
        body = await json_body(http)

        def made() -> str:
            automation = service.create(body)
            when = _local(automation.next_due_at, service)
            return f"Automation saved. Next run: {when}." if when else "Automation saved."

        return await run_in_threadpool(_answer, made)

    @app.post("/api/automations/{automation_id}", dependencies=guard)
    async def edit(automation_id: str, http: HttpRequest) -> JSONResponse:
        service = service_of(runtime)
        if service is None:
            return _missing()
        body = await json_body(http)

        def saved() -> str:
            service.update(automation_id, body)
            return "Automation saved."

        return await run_in_threadpool(_answer, saved)

    @app.delete("/api/automations/{automation_id}", dependencies=guard)
    async def remove(automation_id: str) -> JSONResponse:
        service = service_of(runtime)
        if service is None:
            return _missing()

        def deleted() -> str:
            service.delete(automation_id)
            return "Automation deleted."

        return await run_in_threadpool(_answer, deleted)

    @app.post("/api/automations/{automation_id}/enabled", dependencies=guard)
    async def enabled(automation_id: str, http: HttpRequest) -> JSONResponse:
        service = service_of(runtime)
        if service is None:
            return _missing()
        body = await json_body(http)

        def toggled() -> str:
            on = flag(body.get("enabled"), "enabled", default=True)
            service.set_enabled(automation_id, on)
            return "Resumed." if on else "Paused."

        return await run_in_threadpool(_answer, toggled)

    @app.post("/api/automations/{automation_id}/run", dependencies=guard)
    async def run(automation_id: str) -> JSONResponse:
        service = service_of(runtime)
        if service is None:
            return _missing()
        return await run_in_threadpool(_answer, lambda: _ran(service.run_now(automation_id)))

    @app.get("/api/automations/{automation_id}/history")
    async def history(automation_id: str) -> JSONResponse:
        service = service_of(runtime)
        if service is None:
            return _missing()
        try:
            runs = await run_in_threadpool(service.history, automation_id, HISTORY_LIMIT)
        except LookupError as missing:
            return JSONResponse({"ok": False, "message": str(missing)}, status_code=404)
        body = {"id": automation_id, "runs": [run_view(r, service) for r in runs]}
        return JSONResponse(body, headers=NO_STORE)
