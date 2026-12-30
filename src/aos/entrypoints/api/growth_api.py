"""The Growth tab over HTTP: the latest reports, the recommendations, the budget, and his decisions.

Reading is open to the local interface like the other report pages. A decision (approve, decline,
done) and "run now" change only Zara's own records; approving a recommendation that names an
employee hands that employee a plan-only job. Nothing here can reach the shop.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.app.growth.service import GrowthError, GrowthService
from aos.app.growth.spoken import SpokenDecisions
from aos.common.timeutil import utc_now
from aos.domain.execution.approval import Channel
from aos.domain.growth.recommendation import Status
from aos.entrypoints.api.guard import json_body, local_only, text

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
DECISIONS = {"approve": Status.APPROVED, "decline": Status.DECLINED, "done": Status.DONE}


def growth_of(service: GrowthService) -> dict[str, Any]:
    now = utc_now()
    return {
        "daily": service.latest("daily"),
        "weekly": service.latest("weekly"),
        "days": service.days(),
        "recommendations": [r.to_dict() for r in service.recommendations()],
        "budget": service.budget_status(now),
        "entries": [e.to_dict() for e in reversed(service.budget().entries)][:20],
    }


def register_growth_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    def service() -> GrowthService | None:
        return getattr(runtime, "growth", None)

    @app.get("/api/growth")
    def growth() -> JSONResponse:
        found = service()
        if found is None:
            return JSONResponse({"ok": False, "message": "Growth is not running."}, 503)
        lead = getattr(runtime, "lead", None)
        reels = lead.status() if lead is not None else None
        return JSONResponse({"ok": True, **growth_of(found), "reels": reels}, headers=NO_STORE)

    @app.post("/api/growth/run/{kind}", dependencies=guard)
    def run(kind: str) -> JSONResponse:
        found = service()
        if found is None:
            return JSONResponse({"ok": False, "message": "Growth is not running."}, 503)
        try:
            report = found.run(kind, send=False)
        except GrowthError as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, 400)
        return JSONResponse({"ok": True, "report": report}, headers=NO_STORE)

    spoken: list[SpokenDecisions] = []

    def spoken_decisions() -> SpokenDecisions:
        if not spoken:
            executor, team = runtime.executor, runtime.team

            def decide(approval_id: str, granted: bool) -> object:
                return executor.decide(approval_id, granted=granted, via=Channel.TELEGRAM)

            spoken.append(
                SpokenDecisions(
                    executor.approvals.pending,
                    decide,
                    lambda ref, granted: team.decided(ref, granted=granted),
                    lambda ref, note: team.request_changes(ref, note),
                    utc_now,
                )
            )
        return spoken[0]

    @app.post("/api/growth/spoken-decision", dependencies=guard)
    async def spoken_decision(http: HttpRequest) -> JSONResponse:
        """A decision spoken on Zara's call; an approval counts only after read-back and confirm."""
        body = await json_body(http)
        done = spoken_decisions().decide(
            text(body, "decision"),
            text(body, "note"),
            confirmed=bool(body.get("confirmed", False)) if isinstance(body, dict) else False,
        )
        return JSONResponse(done, 200 if done.get("ok") else 400, headers=NO_STORE)

    @app.post("/api/growth/recommendations/{rec_id}/{verb}", dependencies=guard)
    async def decide(rec_id: str, verb: str, http: HttpRequest) -> JSONResponse:
        found = service()
        if found is None or verb not in DECISIONS:
            return JSONResponse({"ok": False, "message": "Not available."}, 404)
        body = await json_body(http)
        try:
            done = found.decide(rec_id, DECISIONS[verb], text(body, "note"))
        except GrowthError as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, 400)
        return JSONResponse({"ok": True, "recommendation": done.to_dict()})
