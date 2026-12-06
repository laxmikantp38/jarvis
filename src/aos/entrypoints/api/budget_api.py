"""AI budgets over HTTP: list them with this month's spend, add or change one, remove one,
and switch free-only mode.

Every change is accepted only from this interface itself. Nothing here buys anything or
changes a plan: a budget only stops paid model calls, and free models always go on.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from aos.domain.ai.budget import BudgetError, Scope
from aos.domain.team.members import roster
from aos.entrypoints.api.guard import json_body, local_only, text

if TYPE_CHECKING:
    from aos.app.ai.budget import BudgetGate
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
MISSING = "Budgets are not set up; restart the service."


def gate_of(runtime: Runtime) -> BudgetGate | None:
    usage = getattr(runtime, "usage", None)
    return getattr(usage, "budget", None)


def _choices(runtime: Runtime) -> dict[str, list[dict[str, str]]]:
    """What each scope can be set on, for the form."""
    ai = getattr(runtime, "ai", None)
    projects = getattr(runtime, "projects", None)
    return {
        Scope.PROVIDER.value: [
            {"key": p.id, "name": p.name} for p in (ai.providers() if ai else []) if p.kind.talks
        ],
        Scope.MODEL.value: [
            {"key": m.ref, "name": m.label or m.model_id, "pricing": m.pricing}
            for m in (ai.models() if ai else [])
            if m.chats
        ],
        Scope.MEMBER.value: [
            {"key": m.key, "name": m.name} for m in roster(runtime.settings.agent_name)
        ],
        Scope.WORKSPACE.value: [
            {"key": p.key, "name": p.name}
            for p in (projects.all() if projects else [])
            if p.is_workspace
        ],
    }


def budgets_of(runtime: Runtime) -> dict[str, Any]:
    gate = gate_of(runtime)
    if gate is None:
        return {"available": False, "free_only": False, "budgets": [], "choices": {}}
    return {
        "available": True,
        **gate.board(),
        "spend": gate.month_spend(),
        "choices": _choices(runtime),
    }


def register_budget_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/ai/budgets")
    def budgets() -> JSONResponse:
        return JSONResponse(budgets_of(runtime), headers=NO_STORE)

    @app.post("/api/ai/budgets", dependencies=guard)
    async def save(http: HttpRequest) -> JSONResponse:
        gate = gate_of(runtime)
        if gate is None:
            return JSONResponse({"ok": False, "message": MISSING}, status_code=503)
        body = await json_body(http)
        try:
            saved = await run_in_threadpool(
                gate.add,
                text(body, "scope"),
                text(body, "key"),
                text(body, "limit_usd"),
                body.get("alert_pct"),
            )
        except BudgetError as refused:
            return JSONResponse({"ok": False, "message": str(refused)}, status_code=400)
        except SQLAlchemyError as failure:
            message = f"The budget could not be saved ({type(failure).__name__})."
            return JSONResponse({"ok": False, "message": message}, status_code=500)
        return JSONResponse(
            {"ok": True, "message": f"Budget saved: {saved.name}, ${saved.limit_usd:g} a month."}
        )

    @app.delete("/api/ai/budgets/{budget_id}", dependencies=guard)
    async def remove(budget_id: int) -> JSONResponse:
        gate = gate_of(runtime)
        if gate is None:
            return JSONResponse({"ok": False, "message": MISSING}, status_code=503)
        if not await run_in_threadpool(gate.delete, budget_id):
            return JSONResponse({"ok": False, "message": "No such budget."}, status_code=404)
        return JSONResponse({"ok": True, "message": "Budget removed."})

    @app.post("/api/ai/budgets/free-only", dependencies=guard)
    async def free_only(http: HttpRequest) -> JSONResponse:
        gate = gate_of(runtime)
        if gate is None:
            return JSONResponse({"ok": False, "message": MISSING}, status_code=503)
        body = await json_body(http)
        value = body.get("on")
        if not isinstance(value, bool):
            return JSONResponse({"ok": False, "message": "on must be true or false"}, 400)
        gate.set_free_only(value)
        said = (
            "Free-only mode is on: only models priced $0 are used."
            if value
            else "Free-only mode is off: paid models may be used within their budgets."
        )
        return JSONResponse({"ok": True, "message": said, "free_only": value})
