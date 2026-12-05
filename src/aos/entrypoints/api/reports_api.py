"""Reports & Analytics over HTTP: the range, the charts, and the old features that moved here.

`GET /api/reports` is the numbers for a range and a workspace. Goals, money, decisions,
experiments and the weekly review each have their own reads and changes in the two
sibling modules, so a tab only loads what it shows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from aos.app.reports.analytics import Person, range_of, report, window_start
from aos.common.timeutil import utc_now
from aos.domain.work.project import resolve_key
from aos.entrypoints.api.overview_pages import ALL, _selection, _workspaces
from aos.entrypoints.api.reports_judgement_api import register_judgement_api
from aos.entrypoints.api.reports_ledger_api import register_ledger_api

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
ASSET_SCAN = 1000


def reports_of(runtime: Runtime, asked_range: int = 30, asked_project: str = ALL) -> dict[str, Any]:
    now = utc_now()
    days = range_of(asked_range)
    project = _selection(runtime, asked_project)
    team = getattr(runtime, "team", None)
    start = window_start(now, runtime.zone, days)
    # Jobs by when they finished (a long one still counts), plus what is open for its model calls.
    jobs = [*team.wiring.jobs.finished_since(start), *team.wiring.jobs.open()] if team else []
    usage = getattr(runtime, "usage", None)
    attempts = usage.attempts_since(start) if usage else []
    studio = getattr(runtime, "studio", None)
    assets = studio.assets.recent(ASSET_SCAN) if studio else []
    chosen = runtime.projects.get(project) if project != ALL else None
    people = [Person(m.key, m.name, m.initials, m.colour) for m in (team.members if team else ())]
    body = report(
        jobs=jobs,
        attempts=attempts,
        assets=assets,
        people=people,
        project=project,
        brand_of=chosen.brand if chosen else "",
        projects={resolve_key(p.key): p.name for p in runtime.projects.all()},
        now=now,
        zone=runtime.zone,
        days=days,
    )
    body["projects"] = [{"key": p.key, "name": p.name} for p in _workspaces(runtime)]
    body["zone"] = getattr(runtime.zone, "key", "UTC")
    return body


def register_reports_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/reports")
    def reports(days: int = 30, project: str = ALL) -> JSONResponse:
        return JSONResponse(reports_of(runtime, days, project), headers=NO_STORE)

    register_ledger_api(app, runtime)
    register_judgement_api(app, runtime)
