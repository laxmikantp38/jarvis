"""The Command Center's one document, and the built interface served from the root.

`GET /api/overview` gathers what the page shows in a single read: counts, the
team, project cards, the recent events, today's model usage, what is scheduled
and how the machine is. Everything is real data; an empty system returns empty
lists and zeros, which the page says plainly. The interface itself is a built
single-page app (see `frontend/`); this module only serves its files.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response

from aos.common.company import company
from aos.common.timeutil import utc_now
from aos.domain.team.job import Job, JobStatus
from aos.entrypoints.api.floor_state import _approvals, _machine, _members, _usage
from aos.platforms import os_name

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

ALL = "all"
FRONTEND_DIST = Path(__file__).resolve().parents[4] / "frontend" / "dist"
FEED_LIMIT = 40
PROJECT_EVENTS = 3
COMPLETED_LIMIT = 6
UPCOMING_LIMIT = 5
JOB_SCAN = 1000
"""How many of the newest jobs the completed counts look at."""
RUNNING = {JobStatus.IN_PROGRESS, JobStatus.PLANNING, JobStatus.AWAITING_SERVICE}
BUSY = {"working", "thinking", "reviewing"}
OFFLINE = {"blocked", "paused"}
IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}
NO_STORE = {"Cache-Control": "no-store"}
APP_ROUTES = frozenset(
    {"approvals", "ai", "office", "projects", "team", "tasks", "content", "calendar"}
    | {"dev", "development", "desktop", "reports", "alarms", "notifications", "settings"}
    | {"activity"}
)
"""First path segments the single-page app routes itself, so a dotted name below them is a page."""
RESERVED = ("api/", "assets/", "media/", "static/", "legacy/")
"""Paths the interface never answers: a miss under them is a 404, not the app."""


def _safe[T](read: Callable[[], T], fallback: T, what: str) -> T:
    """One failing section never blanks the whole overview."""
    try:
        return read()
    except Exception:
        log.warning("overview: could not read %s", what, exc_info=True)
        return fallback


PREFERRED = ("ghumr", "bazaar")


def _workspaces(runtime: Runtime) -> list[Any]:
    """The projects with a site, repository or brand, the two stores first."""
    found = [
        p
        for p in runtime.projects.all()
        if getattr(p, "site", "") or getattr(p, "repo", "") or getattr(p, "brand", "")
    ]
    rank = {key: i for i, key in enumerate(PREFERRED)}
    return sorted(found, key=lambda p: rank.get(p.key, len(rank)))


def _selection(runtime: Runtime, asked: str) -> str:
    """The project asked for, or `all` when it is empty or does not exist."""
    key = asked.strip().lower()
    if key and key != ALL and any(p.key == key for p in runtime.projects.all()):
        return key
    return ALL


def _jobs_in(runtime: Runtime, selected: str) -> list[Job]:
    team = getattr(runtime, "team", None)
    if team is None:
        return []
    repository = team.wiring.jobs
    jobs: list[Job] = (
        repository.recent(JOB_SCAN)
        if selected == ALL
        else repository.for_project(selected, JOB_SCAN)
    )
    return jobs


def _open_jobs(runtime: Runtime, selected: str) -> list[Job]:
    team = getattr(runtime, "team", None)
    if team is None:
        return []
    found: list[Job] = team.wiring.jobs.open()
    return found if selected == ALL else [j for j in found if j.project == selected]


def _team_cards(runtime: Runtime, selected: str, open_jobs: list[Job]) -> list[dict[str, Any]]:
    """Every member with their state; `doing` and `job` only for work inside the selection."""
    team = getattr(runtime, "team", None)
    if team is None:
        return []
    by_id = {j.id: j for j in open_jobs}
    cards = []
    for card in _members(team, utc_now()):
        mine = [j for j in open_jobs if j.member == card["key"]]
        running = next((j for j in mine if j.status in RUNNING), mine[0] if mine else None)
        presence = team.presence.presence(card["key"])
        in_view = selected == ALL or presence.job_id in by_id
        cards.append(
            {
                "key": card["key"],
                "name": card["name"],
                "title": card["title"],
                "colour": card["colour"],
                "initials": card["initials"],
                "state": card["state"],
                "doing": card["doing"] if in_view else "",
                "job": running.title[:140] if running else "",
                "today": card["today"],
            }
        )
    return cards


def _project_cards(runtime: Runtime, selected: str) -> list[dict[str, Any]]:
    team = getattr(runtime, "team", None)
    bus = getattr(runtime, "bus", None)
    still_open: list[Job] = team.wiring.jobs.open() if team else []
    cards = []
    for project in _workspaces(runtime):
        if selected not in (ALL, project.key):
            continue
        done: list[Job] = team.wiring.jobs.for_project(project.key, JOB_SCAN) if team else []
        mine = [j for j in still_open if j.project == project.key]
        found = bus.for_project(project.key, 20) if bus else []
        recent = sorted(found, key=lambda e: e.id, reverse=True)
        cards.append(
            {
                "key": project.key,
                "name": project.name,
                "open": len(mine),
                "in_progress": sum(1 for j in mine if j.status in RUNNING),
                "completed": sum(1 for j in done if j.status.succeeded),
                "recent": [e.as_json() for e in recent[:PROJECT_EVENTS]],
            }
        )
    return cards


def _completed(runtime: Runtime, jobs: list[Job]) -> list[dict[str, Any]]:
    team = getattr(runtime, "team", None)
    done = sorted(
        (j for j in jobs if j.status.succeeded),
        key=lambda j: j.finished_at or j.created_at,
        reverse=True,
    )[:COMPLETED_LIMIT]
    out = []
    for job in done:
        who = team.member(job.member) if team else None
        out.append(
            {
                "id": job.id,
                "member": job.member,
                "member_name": who.name if who else job.member,
                "title": job.title[:140],
                "status": job.status.value,
                "project": job.project,
                "result": job.result[:200],
                "finished_at": job.finished_at.isoformat() if job.finished_at else None,
            }
        )
    return out


def _completed_today(runtime: Runtime, jobs: list[Job], now: datetime) -> int:
    today = now.astimezone(runtime.zone).date()
    return sum(
        1
        for j in jobs
        if j.status.succeeded
        and j.finished_at is not None
        and j.finished_at.astimezone(runtime.zone).date() == today
    )


def _feed(runtime: Runtime, selected: str) -> tuple[list[dict[str, Any]], int]:
    bus = getattr(runtime, "bus", None)
    if bus is None:
        return [], 0
    events = bus.newest(FEED_LIMIT) if selected == ALL else bus.for_project(selected, FEED_LIMIT)
    return [e.as_json() for e in events], int(bus.last_id())


def _upcoming(runtime: Runtime) -> list[dict[str, Any]]:
    due = [t for t in runtime.triggers.all() if t.enabled and t.next_due_at is not None]
    due.sort(key=lambda t: t.next_due_at or utc_now())
    return [
        {
            "key": t.key,
            "title": t.title,
            "when": t.recurrence.describe(),
            "next": (t.next_due_at.astimezone(runtime.zone).strftime("%a %H:%M"))
            if t.next_due_at
            else "",
        }
        for t in due[:UPCOMING_LIMIT]
    ]


def _paused(runtime: Runtime) -> bool:
    system = getattr(runtime, "system", None)
    return bool(system is not None and system.state.paused)


def overview_of(runtime: Runtime, asked: str = ALL) -> dict[str, Any]:
    now = utc_now()
    selected = _selection(runtime, asked)
    team = getattr(runtime, "team", None)
    jobs = _jobs_in(runtime, selected)
    opened = _open_jobs(runtime, selected)
    cards = _team_cards(runtime, selected, opened)
    events, last_id = _feed(runtime, selected)
    return {
        "name": runtime.settings.agent_name,
        "company": asdict(company()),
        "system": os_name(),
        "owner": getattr(runtime.settings, "owner_name", "") or "Owner",
        "now": now.isoformat(),
        "zone": getattr(runtime.zone, "key", "UTC"),
        "online": team is not None,
        "paused": _paused(runtime),
        "project": selected,
        "projects": [{"key": p.key, "name": p.name} for p in _workspaces(runtime)],
        "kpis": {
            "active": len(opened),
            "in_progress": sum(1 for j in opened if j.status in RUNNING),
            "completed_today": _completed_today(runtime, jobs, now),
            "approvals": len(
                _safe(lambda: _approvals(runtime, now), list[dict[str, Any]](), "approvals")
            ),
            "employees_online": sum(1 for c in cards if c["state"] not in OFFLINE),
            "employees_working": sum(
                1 for c in cards if c["state"] in BUSY and (c["doing"] or c["job"])
            ),
        },
        "project_cards": _project_cards(runtime, selected),
        "team": cards,
        "completed": _completed(runtime, jobs),
        "events": events,
        "last_event_id": last_id,
        "usage": _usage(runtime),
        "triggers": _safe(lambda: _upcoming(runtime), list[dict[str, Any]](), "triggers"),
        "machine": _safe(
            _machine, {"cpu": 0.0, "memory": 0.0, "disk": 0.0, "uptime_hours": 0.0}, "machine"
        ),
    }


NOT_BUILT = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width,initial-scale=1">'
    "<title>{name}</title>"
    "<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#071321;"
    "color:#f5f8fc;font:16px system-ui,sans-serif}}main{{max-width:30rem;padding:2rem}}"
    "a{{color:#00bfff}}</style></head><body><main><h1>Interface not built yet</h1>"
    "<p>The new interface has not been built on this machine. Install Node, then run "
    "<code>python run.py --setup-only</code> to build it.</p>"
    "</main></body></html>"
)


def register_overview(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/overview")
    def overview(project: str = ALL) -> JSONResponse:
        return JSONResponse(overview_of(runtime, project), headers=NO_STORE)


def register_interface(app: FastAPI, runtime: Runtime, dist: Path | None = None) -> None:
    """Serve the built interface from the root. Register this last: it answers every other path."""
    root = (dist or FRONTEND_DIST).resolve()

    @app.get("/app", include_in_schema=False)
    @app.get("/app/{path:path}", include_in_schema=False)
    def old_prefix(http: Request, path: str = "") -> RedirectResponse:
        query = f"?{http.url.query}" if http.url.query else ""
        target = "/" + quote(path.lstrip("/\\"))  # never a second slash: that is another host
        return RedirectResponse(f"{target}{query}", status_code=301)

    @app.get("/", include_in_schema=False)
    @app.get("/{path:path}", include_in_schema=False)
    def interface(path: str = "") -> Response:
        first = path.split("/", 1)[0]
        if path.startswith("assets/"):
            # hashed build output only: whatever the path says, it must resolve under assets/
            target = (root / path).resolve()
            if target.is_file() and target.is_relative_to(root / "assets"):
                return FileResponse(target, headers=IMMUTABLE)
            return Response(status_code=404)
        if (path + "/").startswith(RESERVED):
            return Response(status_code=404)  # a missing API or media path is not a page
        if "." in path.rsplit("/", 1)[-1]:
            target = (root / path).resolve()
            if path != "index.html" and target.is_file() and target.is_relative_to(root):
                return FileResponse(target, headers=NO_STORE)
            if first not in APP_ROUTES:
                return Response(status_code=404)  # a missing file is not a page
        index = root / "index.html"
        if index.is_file():
            return FileResponse(index, media_type="text/html", headers=NO_STORE)
        return HTMLResponse(NOT_BUILT.format(name=escape(runtime.settings.agent_name)))
