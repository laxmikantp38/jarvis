"""Today's plan as JSON: what to do now, the day around it, and what is worth dropping.

The same advisor the old Today and Ranking pages read; this only reshapes its answers.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from aos.app.deciding import day_shape

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
ASSUMED_WINDOW_MINUTES = 60
"""The window assumed when nobody has said how long they have."""
RANKING_SHOWN = 15


def today_of(runtime: Runtime) -> dict[str, Any]:
    on = runtime.clock.now_local().date()
    advisor = runtime.advisor
    now = advisor.what_now(ASSUMED_WINDOW_MINUTES)
    plan = advisor.plan_today(
        commitments=day_shape.for_day(on),
        day_start=day_shape.DAY_START,
        day_end=day_shape.DAY_END,
        protected=frozenset({"railzy"}),
        on=on,
    )
    task, score = now.task, now.score
    return {
        "date": on.isoformat(),
        "now": {
            "title": task.title if task else "",
            "project": task.project_key if task else "",
            "reason": now.reason,
            "band": score.band.value if score else "",
            "score": round(float(score.value), 2) if score else None,
            "window_minutes": ASSUMED_WINDOW_MINUTES,
        },
        "plan": [
            {
                "start": f"{p.start:%H:%M}",
                "title": p.candidate.title,
                "band": p.candidate.band.value,
                "minutes": p.candidate.minutes,
            }
            for p in plan.placements
        ],
        "not_today": [{"title": d.candidate.title, "why": d.reason} for d in plan.dropped],
        "capacity": {
            "available": plan.available_minutes,
            "planned": plan.planned_minutes,
            "held_back": plan.buffer_minutes,
        },
        "worth_dropping": [
            {"title": c.task.title, "why": c.reason, "suggestion": c.disposition}
            for c in advisor.stop_doing()
        ],
        "ranking": [
            {
                "title": t.title,
                "project": t.project_key,
                "band": r.band.value,
                "score": round(float(r.value), 2),
                "why": r.why(),
            }
            for t, r in advisor.scored()[:RANKING_SHOWN]
        ],
    }


def register_today_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/today")
    def today() -> JSONResponse:
        return JSONResponse(today_of(runtime), headers=NO_STORE)
