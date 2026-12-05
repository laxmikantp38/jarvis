"""Development Center over HTTP: each repository at a glance, and two ways to ask the team.

Reading is git's read-only commands through the repository tools' runner. Asking is a
developer or QA job on the team board; this page never pushes, deploys or commits, and
has no button that would.
"""

from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse

from aos.adapters.execution.repo_tools import read_state
from aos.app.team.shared import TeamError
from aos.domain.team.job import Job
from aos.domain.work.project import resolve_key
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.entrypoints.api.overview_pages import ALL, _selection

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
CACHE_SECONDS = 15.0
JOB_SCAN = 300
LAST_RUNS = 5
DEV_MEMBERS = ("engineer", "qa")
RESULT_CARD = 200
NOTE_LIMIT = 2000

TESTS_BRIEF = (
    "Run the tests for the {name} repository (repo key: {key}). Read it with repo.status first, "
    "then run its test, lint and build scripts with repo.run, whichever its package.json "
    "declares (if it has none, say so rather than guess). Report pass or fail with the command "
    "you ran and the lines that matter. You never change code, commit, push or deploy."
)
INVESTIGATE_BRIEF = (
    "Investigate this in the {name} repository (repo key: {key}): {note}\n\n"
    "Read before changing; find the cause and say where it is. Leave any fix uncommitted for QA "
    "to check. Never push to main and never deploy."
)

_cache: dict[str, tuple[float, dict[str, object]]] = {}


def _state(key: str, root: Path, *, fresh: bool) -> dict[str, object]:
    held = _cache.get(key)
    if held and not fresh and time.monotonic() - held[0] < CACHE_SECONDS:
        return held[1]
    state = read_state(root)
    _cache[key] = (time.monotonic(), state)
    return state


def _mentions(job: Job, key: str) -> bool:
    """The repository key as a whole word: "ghumr" is not in "ghumr-bazaar"."""
    pattern = rf"(?<![\w-]){re.escape(key.lower())}(?![\w-])"
    return re.search(pattern, f"{job.title} {job.brief}".lower()) is not None


def _related(job: Job, key: str, project: str) -> bool:
    """A developer or QA job is about a repository by its workspace, or by naming it."""
    if job.member not in DEV_MEMBERS:
        return False
    return bool(project and resolve_key(job.project) == project) or _mentions(job, key)


def _job_card(runtime: Runtime, job: Job) -> dict[str, Any]:
    team = getattr(runtime, "team", None)
    who = team.member(job.member) if team else None
    return {
        "id": job.id,
        "member": job.member,
        "member_name": who.name if who else job.member,
        "title": job.title[:140],
        "status": job.status.value,
        "created_at": job.created_at.isoformat(),
        "finished_at": job.finished_at.isoformat() if job.finished_at else "",
        "result": job.result[:RESULT_CARD],
    }


def _repos(runtime: Runtime) -> list[tuple[str, Path, str, str]]:
    """(repo key, folder, display name, linked project key) for every configured repository."""
    linked = {p.repo: p for p in runtime.projects.all() if p.repo}
    found = []
    for key, folder in runtime.settings.access.repos.items():
        project = linked.get(key)
        found.append(
            (
                key,
                Path(folder),
                project.name if project else key.title(),
                project.key if project else "",
            )
        )
    return found


def dev_of(runtime: Runtime, asked: str = ALL, *, fresh: bool = False) -> dict[str, Any]:
    selected = _selection(runtime, asked)
    chosen = [r for r in _repos(runtime) if selected == ALL or r[3] == selected]
    team = getattr(runtime, "team", None)
    jobs: list[Job] = team.wiring.jobs.recent(JOB_SCAN) if team else []
    with ThreadPoolExecutor(max_workers=max(1, len(chosen))) as pool:
        states = list(pool.map(lambda r: _state(r[0], r[1], fresh=fresh), chosen))
    cards = []
    for (key, _, name, project), state in zip(chosen, states, strict=True):
        mine = [j for j in jobs if _related(j, key, project)]
        runs = [j for j in mine if not j.status.is_open][:LAST_RUNS]
        cards.append(
            {
                "key": key,
                "name": name,
                "project": project,
                "state": state,
                "open_jobs": [_job_card(runtime, j) for j in mine if j.status.is_open],
                "last_runs": [_job_card(runtime, j) for j in runs],
            }
        )
    return {"project": selected, "repos": cards}


def create_dev_job(runtime: Runtime, body: dict[str, Any]) -> tuple[dict[str, Any], int]:
    key = text(body, "repo").strip().lower()
    repo = next((r for r in _repos(runtime) if r[0] == key), None)
    if repo is None:
        return {"ok": False, "message": "That repository is not configured."}, 400
    kind = text(body, "kind").strip().lower()
    note = text(body, "note").strip()[:NOTE_LIMIT]
    _, _, name, project = repo
    if kind == "tests":
        member, title = "qa", f"Run tests: {name}"
        brief = TESTS_BRIEF.format(name=name, key=key)
    elif kind == "investigate":
        if not note:
            return {"ok": False, "message": "Say what to investigate."}, 400
        member, title = "engineer", f"Investigate in {name}: {note.splitlines()[0][:70]}"
        brief = INVESTIGATE_BRIEF.format(name=name, key=key, note=note)
    else:
        return {"ok": False, "message": "Choose tests or investigate."}, 400
    team = getattr(runtime, "team", None)
    if team is None:
        return {"ok": False, "message": "The team is not running."}, 503
    try:
        job = team.assign(member, brief, title=title, origin="local-ui", project=project)
    except TeamError as refusal:
        return {"ok": False, "message": str(refusal)}, 400
    return {"ok": True, "job": job.id, "message": f"Asked {_who(team, member)}: {title}"}, 200


def _who(team: Any, member: str) -> str:
    found = team.member(member)
    return found.name if found else member


def register_dev_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/dev")
    def dev(project: str = ALL, fresh: bool = False) -> JSONResponse:
        return JSONResponse(dev_of(runtime, project, fresh=fresh), headers=NO_STORE)

    @app.post("/api/dev/jobs", dependencies=guard)
    async def ask(http: HttpRequest) -> JSONResponse:
        body, status = create_dev_job(runtime, await json_body(http))
        return JSONResponse(body, status_code=status)
