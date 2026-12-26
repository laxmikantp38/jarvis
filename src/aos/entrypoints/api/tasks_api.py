"""The Task Manager over HTTP: the board, a new task, one task in full, and the owner's own list.

Two kinds of work live here and stay apart. A job is work the team does (the durable
queue); an owner task is his personal to-do list. Changes are accepted only from this
interface itself, the same guard as the AI Control Center.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.app.team.shared import TeamError
from aos.common.timeutil import utc_now
from aos.domain.team.job import Job
from aos.domain.work.project import resolve_key
from aos.domain.work.task import Attention, Task
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.entrypoints.api.overview_pages import ALL, _jobs_in, _selection, _workspaces

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
FINISHED_SHOWN = 40
"""How many finished jobs the board lists; open work is always listed in full."""
CHAIN_LIMIT = 20
BRIEF_CARD = 400
RESULT_CARD = 300


def _name_of(runtime: Runtime, key: str) -> str:
    found = runtime.projects.get(key) if key else None
    return found.name if found else key


def _requester(team: Any, job: Job) -> Any:
    """The member who handed this job over (the job it hangs under), or Kabir for the work he
    proposed and the owner approved; None when the owner asked himself."""
    if team is None:
        return None
    finder = getattr(team, "requester_of", None)
    key = finder(job) if job.parent and finder else ("growth" if job.origin == "growth" else "")
    return team.member(key) if key else None


def job_json(runtime: Runtime, job: Job, now: datetime) -> dict[str, Any]:
    """One job as a board card. Progress is steps taken out of the step budget, nothing more."""
    team = getattr(runtime, "team", None)
    who = team.member(job.member) if team else None
    wiring = getattr(team, "wiring", None)
    budget = int(getattr(wiring, "max_steps", 0) or 0)
    longer = getattr(wiring, "step_budget_for", None)
    budget = max(budget, int(longer(job) or 0)) if callable(longer) else budget
    asked = _requester(team, job)
    return {
        "id": job.id,
        "title": job.title[:140],
        "brief": job.brief[:BRIEF_CARD],
        "status": job.status.value,
        "open": job.status.is_open,
        "member": job.member,
        "member_name": who.name if who else job.member,
        "initials": who.initials if who else job.member[:2].upper(),
        "colour": who.colour if who else "",
        "project": job.project,
        "project_name": _name_of(runtime, job.project),
        "priority": job.priority.value,
        "deadline": job.deadline.isoformat() if job.deadline else "",
        "overdue": job.is_overdue(now),
        "steps": len(job.steps),
        "step_budget": budget,
        "attempt": job.attempt,
        "retry_of": job.retry_of,
        "parent": job.parent,
        "requested_by": asked.key if asked else "",
        "requested_by_name": asked.name if asked else "",
        "depends_on": list(job.depends_on),
        "expected_output": job.expected_output[:200],
        "created_at": job.created_at.isoformat(),
        "started_at": job.started_at.isoformat() if job.started_at else "",
        "finished_at": job.finished_at.isoformat() if job.finished_at else "",
        "result": job.result[:RESULT_CARD],
        "verification": job.verification.value,
        "verification_note": job.verification_note[:RESULT_CARD],
        "qa_for": job.qa_for,
    }


def board_of(runtime: Runtime, asked: str = ALL) -> dict[str, Any]:
    now = utc_now()
    selected = _selection(runtime, asked)
    team = getattr(runtime, "team", None)
    jobs = _jobs_in(runtime, selected)
    opened = [j for j in jobs if j.status.is_open]
    finished = sorted(
        (j for j in jobs if not j.status.is_open),
        key=lambda j: j.finished_at or j.created_at,
        reverse=True,
    )
    return {
        "project": selected,
        "projects": [{"key": p.key, "name": p.name} for p in _workspaces(runtime)],
        "members": [
            {
                "key": m.key,
                "name": m.name,
                "title": m.title,
                "initials": m.initials,
                "colour": m.colour,
                "workspaces": list(m.workspaces),
            }
            for m in (team.members if team else [])
        ],
        "jobs": [job_json(runtime, j, now) for j in [*opened, *finished[:FINISHED_SHOWN]]],
        "finished_total": len(finished),
        "finished_shown": min(len(finished), FINISHED_SHOWN),
        "now": now.isoformat(),
        "zone": getattr(runtime.zone, "key", "UTC"),
    }


def _attempts(runtime: Runtime, job: Job) -> list[dict[str, Any]]:
    """Every attempt at the same work, the first one first."""
    team = runtime.team
    root = job
    for _ in range(CHAIN_LIMIT):
        parent = team.job(root.retry_of) if root.retry_of else None
        if parent is None:
            break
        root = parent
    found, frontier = [root], [root]
    for _ in range(CHAIN_LIMIT):
        frontier = [r for j in frontier for r in team.wiring.jobs.retries_of(j.id)]
        if not frontier:
            break
        found.extend(frontier)
    return [
        {
            "id": j.id,
            "attempt": j.attempt,
            "status": j.status.value,
            "at": j.created_at.isoformat(),
            "current": j.id == job.id,
        }
        for j in found
    ]


def _approvals(runtime: Runtime, job: Job) -> list[dict[str, Any]]:
    repository = runtime.executor.approvals
    now = utc_now()
    out = []
    for request_id in job.approvals:
        found = repository.get(request_id)
        if found is None:
            continue
        out.append(
            {
                "id": found.id,
                "action": found.action,
                "target": found.target,
                "level": found.level.value,
                "outcome": found.status(now).value,
                "requested_at": found.requested_at.isoformat(),
            }
        )
    return out


def detail_of(runtime: Runtime, job: Job) -> dict[str, Any]:
    team = runtime.team
    now = utc_now()
    needs = []
    for dep_id in job.depends_on:
        dep = team.job(dep_id)
        needs.append(
            {
                "id": dep_id,
                "title": dep.title[:140] if dep else "",
                "status": dep.status.value if dep else "missing",
            }
        )
    return {
        **job_json(runtime, job, now),
        "brief": job.brief[:4000],
        "result": job.result[:4000],
        "log": [{"at": s.at.isoformat(), "kind": s.kind, "detail": s.detail} for s in job.steps],
        "dependencies": needs,
        "attempts": _attempts(runtime, job),
        "approvals": _approvals(runtime, job),
        "tokens": job.tokens,
        "files": list(job.files),
    }


def _team(runtime: Runtime) -> Any:
    team = getattr(runtime, "team", None)
    if team is None:
        raise HTTPException(503, "the team is not running")
    return team


def _ids(value: Any) -> str:
    if isinstance(value, list):
        return ",".join(str(v) for v in value)
    return "" if value is None else str(value)


def create_job(runtime: Runtime, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Create a job from the form; a refusal comes back as a sentence, never a traceback."""
    title, brief = text(body, "title").strip(), text(body, "brief").strip()
    member = text(body, "member").strip()
    if not (title or brief):
        return {"ok": False, "message": "Say what needs doing: a title or a brief."}, 400
    if not member:
        return {"ok": False, "message": "Choose who does it."}, 400
    try:
        job = _team(runtime).assign(
            member,
            brief or title,
            title=title,
            origin="local-ui",
            project=text(body, "project"),
            priority=text(body, "priority"),
            deadline=text(body, "deadline"),
            depends_on=_ids(body.get("depends_on")),
            expected_output=text(body, "expected_output"),
        )
    except TeamError as refusal:
        return {"ok": False, "message": str(refusal)}, 400
    return {"ok": True, "job": job.id, "message": f"Task created: {job.title}"}, 200


# --- the owner's own list ----------------------------------------------------------------------


def owner_task_json(runtime: Runtime, task: Task) -> dict[str, Any]:
    return {
        "id": task.id,
        "title": task.title,
        "project": task.project_key,
        "project_name": _name_of(runtime, task.project_key),
        "attention": task.attention.value,
        "notes": task.notes,
        "created_at": task.created_at.isoformat(),
    }


def _owner_tasks(runtime: Runtime, selected: str) -> list[Task]:
    found: list[Task] = runtime.tasks.open_tasks(None if selected == ALL else selected)
    return found


def add_owner_task(runtime: Runtime, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    title = text(body, "title").strip()
    project = resolve_key(text(body, "project"))
    if not title:
        return {"ok": False, "message": "A task needs a title."}, 400
    if not project or runtime.projects.get(project) is None:
        return {"ok": False, "message": "Choose the project this belongs to."}, 400
    try:
        attention = Attention(text(body, "attention").strip().lower() or Attention.SHALLOW.value)
    except ValueError:
        return {"ok": False, "message": "Attention must be deep, shallow or audio."}, 400
    task = Task(
        id=uuid4().hex[:8],
        project_key=project,
        title=title[:200],
        created_at=utc_now(),
        attention=attention,
        notes=text(body, "notes").strip()[:2000],
    )
    runtime.tasks.save(task)
    return {"ok": True, "id": task.id, "message": f"Added: {task.title}"}, 200


def settle_owner_task(runtime: Runtime, task_id: str, verb: str) -> tuple[dict[str, Any], int]:
    task = runtime.tasks.get(task_id)
    if task is None:
        return {"ok": False, "message": "No such task."}, 404
    if not task.is_open:
        return {"ok": False, "message": f"That task is already {task.status.value}."}, 409
    now = utc_now()
    runtime.tasks.save(task.completed(now) if verb == "done" else task.dropped(now))
    word = "Marked done" if verb == "done" else "Dropped"
    return {"ok": True, "message": f"{word}: {task.title}"}, 200


def edit_owner_task(
    runtime: Runtime, task_id: str, body: dict[str, Any]
) -> tuple[dict[str, Any], int]:
    task = runtime.tasks.get(task_id)
    if task is None:
        return {"ok": False, "message": "No such task."}, 404
    title = text(body, "title").strip() or task.title
    notes = text(body, "notes").strip()[:2000] if "notes" in body else task.notes
    runtime.tasks.save(replace(task, title=title[:200], notes=notes))
    return {"ok": True, "message": f"Updated: {title[:200]}"}, 200


def delete_owner_task(runtime: Runtime, task_id: str) -> tuple[dict[str, Any], int]:
    if not runtime.tasks.remove(task_id):
        return {"ok": False, "message": "No such task."}, 404
    return {"ok": True, "message": "Deleted."}, 200


def register_tasks_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/tasks/board")
    def board(project: str = ALL) -> JSONResponse:
        return JSONResponse(board_of(runtime, project), headers=NO_STORE)

    @app.get("/api/tasks/job/{job_id}")
    def one(job_id: str) -> JSONResponse:
        job = _team(runtime).job(job_id)
        if job is None:
            raise HTTPException(404, "no such task")
        return JSONResponse(detail_of(runtime, job), headers=NO_STORE)

    @app.post("/api/tasks", dependencies=guard)
    async def create(http: HttpRequest) -> JSONResponse:
        body, status = create_job(runtime, await json_body(http))
        return JSONResponse(body, status_code=status)

    @app.get("/api/owner-tasks")
    def owner_tasks(project: str = ALL) -> JSONResponse:
        selected = _selection(runtime, project)
        found = _owner_tasks(runtime, selected)
        return JSONResponse(
            {
                "project": selected,
                "tasks": [owner_task_json(runtime, t) for t in found],
                "projects": [{"key": p.key, "name": p.name} for p in runtime.projects.all()],
            },
            headers=NO_STORE,
        )

    @app.post("/api/owner-tasks", dependencies=guard)
    async def add(http: HttpRequest) -> JSONResponse:
        body, status = add_owner_task(runtime, await json_body(http))
        return JSONResponse(body, status_code=status)

    @app.post("/api/owner-tasks/{task_id}/edit", dependencies=guard)
    async def edit(task_id: str, http: HttpRequest) -> JSONResponse:
        body, status = edit_owner_task(runtime, task_id, await json_body(http))
        return JSONResponse(body, status_code=status)

    @app.delete("/api/owner-tasks/{task_id}", dependencies=guard)
    def delete(task_id: str) -> JSONResponse:
        body, status = delete_owner_task(runtime, task_id)
        return JSONResponse(body, status_code=status)

    @app.post("/api/owner-tasks/{task_id}/{verb}", dependencies=guard)
    def settle(task_id: str, verb: str) -> JSONResponse:
        if verb not in {"done", "drop"}:
            raise HTTPException(404)
        body, status = settle_owner_task(runtime, task_id, verb)
        return JSONResponse(body, status_code=status)
