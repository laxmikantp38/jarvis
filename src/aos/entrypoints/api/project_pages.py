"""Projects as JSON: one document per project and the list the selector reads.

Each document shows the project's linked site, repository and marketing brand, its
jobs, its latest events, its marketing assets and its memory. Nothing from another
project is mixed in. The pages are the single-page app's; changes to memory go through
`workspace_api`, behind the same-origin guard.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from aos.domain.work.project import Project, resolve_key

if TYPE_CHECKING:
    from aos.app.work.project_memory import ProjectMemory
    from aos.entrypoints.service.wiring import Runtime

WORKSPACE_ORDER = ("ghumr", "bazaar", "railzy", "etu")
"""The order the selector and the navigation list the workspaces in."""
EVENT_LIMIT = 30
JOB_LIMIT = 20
OPEN_SCAN = 200
MEMORY_PAGE = 100
ASSET_LIMIT = 12
log = logging.getLogger(__name__)


def memory_of(runtime: Runtime) -> ProjectMemory | None:
    return getattr(runtime, "project_memory", None)


def project_json(project: Project) -> dict[str, Any]:
    return {
        "key": project.key,
        "name": project.name,
        "objective": project.objective,
        "status": project.status.value,
        "site": project.site,
        "repo": project.repo,
        "brand": project.brand,
        "summary": project.summary,
        "division": project.division.value if project.division else "",
        "workspace": project.is_workspace,
    }


def accounts_json(runtime: Runtime, key: str) -> list[dict[str, Any]]:
    """The workspace's social accounts. Names and links only; tokens are never here."""
    repository = getattr(runtime, "social_accounts", None)
    if repository is None:
        return []
    return [
        {
            "platform": a.platform,
            "handle": a.handle,
            "url": a.url,
            "connected": a.connected,
            "credential": a.credential,
            **(_channel(runtime, key) if a.platform == "youtube" else {}),
        }
        for a in repository.for_project(key)
    ]


def _channel(runtime: Runtime, key: str) -> dict[str, str]:
    """The connected YouTube channel's name and id (no secrets), when there is one."""
    project = runtime.projects.get(key) if getattr(runtime, "projects", None) else None
    watch = getattr(getattr(runtime, "social_health", None), "youtube", None)
    brand = getattr(project, "brand", "") or key
    entry = watch.get(brand) if watch is not None else None
    if not entry:
        return {}
    return {
        "channel_title": entry.get("channel_title", ""),
        "channel_id": entry.get("channel_id", ""),
    }


def jobs_of(runtime: Runtime, key: str) -> tuple[list[Any], list[Any]]:
    """(open jobs, recent jobs) of one project; empty when the team is not running."""
    team = getattr(runtime, "team", None)
    if team is None:
        return [], []
    repository = team.wiring.jobs
    found = repository.for_project(key, OPEN_SCAN)
    return [j for j in found if j.status.is_open], found[:JOB_LIMIT]


def job_json(job: Any) -> dict[str, Any]:
    return {
        "id": job.id,
        "member": job.member,
        "title": job.title,
        "status": job.status.value,
        "open": job.status.is_open,
        "priority": job.priority.value,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "result": job.result[:300],
        "deadline": job.deadline.isoformat() if job.deadline else None,
        "tokens": job.tokens,
    }


def assets_of(runtime: Runtime, project: Project) -> list[Any]:
    studio = getattr(runtime, "studio", None)
    if studio is None or not project.brand:
        return []
    return list(studio.assets.recent(ASSET_LIMIT, project.brand))


def asset_json(asset: Any) -> dict[str, Any]:
    return {
        "id": asset.id,
        "brand": asset.brand,
        "kind": asset.kind.value,
        "title": asset.title or asset.product_title,
        "status": asset.status.value,
        "created_at": asset.created_at.isoformat(),
        "published": dict(asset.published),
        "path": asset.path,
        "caption": asset.caption,
        "plan_id": asset.plan_id,
        "errors": dict(asset.errors),
    }


def workspace(runtime: Runtime, project: Project, offset: int = 0) -> dict[str, Any]:
    """Everything one project's page and API document show."""
    opened, recent = jobs_of(runtime, project.key)
    bus = getattr(runtime, "bus", None)
    memory = memory_of(runtime)
    return {
        "project": project_json(project),
        "social_accounts": accounts_json(runtime, project.key),
        "jobs": {
            "open": [job_json(j) for j in opened],
            "recent": [job_json(j) for j in recent],
        },
        "events": [e.as_json() for e in bus.for_project(project.key, EVENT_LIMIT)] if bus else [],
        "assets": [asset_json(a) for a in assets_of(runtime, project)],
        "memory": (
            [e.as_json() for e in memory.entries(project.key, MEMORY_PAGE, offset)]
            if memory
            else []
        ),
        "memory_total": memory.count(project.key) if memory else 0,
        "memory_offset": max(offset, 0),
    }


def summary(runtime: Runtime, project: Project) -> dict[str, Any]:
    opened, _ = jobs_of(runtime, project.key)
    memory = memory_of(runtime)
    return {
        **project_json(project),
        "social_accounts": accounts_json(runtime, project.key),
        "open_jobs": len(opened),
        "memory_entries": memory.count(project.key) if memory else 0,
    }


def ordered(projects: list[Project]) -> list[Project]:
    """The four workspaces in their fixed order, then any other project by key."""
    rank = {key: i for i, key in enumerate(WORKSPACE_ORDER)}
    return sorted(projects, key=lambda p: (rank.get(p.key, len(rank)), p.key))


def register_project_pages(app: FastAPI, runtime: Runtime) -> None:
    def project_of(key: str) -> Project:
        found = runtime.projects.get(resolve_key(key))
        if found is None:
            raise HTTPException(404, f"no project {key!r}")
        return found

    @app.get("/api/projects")
    def api_projects(all: bool = False) -> JSONResponse:
        """The workspaces for the selector; `?all=1` adds the plain projects too."""
        shown = [p for p in runtime.projects.all() if all or p.is_workspace]
        return JSONResponse({"projects": [summary(runtime, p) for p in ordered(shown)]})

    @app.get("/api/projects/{key}")
    def api_project(key: str, offset: int = 0) -> JSONResponse:
        return JSONResponse(workspace(runtime, project_of(key), offset))
