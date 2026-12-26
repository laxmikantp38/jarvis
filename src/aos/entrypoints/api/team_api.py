"""Team Management over HTTP: one card per employee, one page of detail, and holding their work.

Every number is counted from the stored jobs and today's model ledger; with no jobs the
counts are zero and the success rate is absent, never invented.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import JSONResponse

from aos.app.team.shared import TeamError
from aos.common.timeutil import utc_now
from aos.domain.team.job import Job, JobStatus
from aos.domain.team.members import ANY, Member
from aos.entrypoints.api.floor import STATIC
from aos.entrypoints.api.floor_state import _members
from aos.entrypoints.api.guard import local_only
from aos.entrypoints.api.overview_pages import JOB_SCAN, RUNNING, _workspaces
from aos.entrypoints.api.tasks_api import job_json

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
HISTORY = 50
LOG_SCAN = 500
LOG_LIMIT = 60
PHOTO_MOODS = ("idle", "working", "thinking", "waiting", "blocked")
VERBS = ("pause", "resume")
IDLE = {"state": "idle", "doing": ""}
"""What a card shows for someone the presence tracker has not seen yet."""


def _photo(key: str) -> str:
    """A cast photo when there is one; the card shows initials otherwise."""
    for mood in PHOTO_MOODS:
        if (STATIC / "people" / f"{key}-{mood}.png").is_file():
            return f"/static/people/{key}-{mood}.png"
    return ""


def _today(runtime: Runtime) -> dict[str, tuple[int, float]]:
    """Member key -> (tokens, cost in dollars) so far today. A ledger problem leaves it empty."""
    try:
        lines = runtime.usage.board().by_member
    except Exception:
        log.warning("could not read today's usage by member", exc_info=True)
        return {}
    return {x.key: (x.input_tokens + x.output_tokens, round(x.cost_usd, 6)) for x in lines}


def _models(runtime: Runtime, key: str) -> list[dict[str, str]]:
    ai = getattr(runtime, "ai", None)
    if ai is None:
        return []
    try:
        return [
            {
                "ref": f"{r.provider.id}:{r.model.model_id}",
                "provider": r.provider.name,
                "model": r.model.model_id,
            }
            for r in ai.ladder(key)
        ]
    except Exception:
        log.warning("could not read the model list of %s", key, exc_info=True)
        return []


def _workspaces_of(runtime: Runtime, who: Member) -> list[dict[str, str]]:
    shown = _workspaces(runtime)
    names = {p.key: p.name for p in runtime.projects.all()}
    if ANY in who.workspaces:
        return [{"key": p.key, "name": p.name} for p in shown]
    return [{"key": k, "name": names.get(k, k)} for k in who.workspaces]


def _reason(runtime: Runtime, key: str) -> str:
    state = getattr(runtime.team, "member_state", None)
    return state(key).reason if callable(state) else ""


def _counts(jobs: list[Job]) -> dict[str, Any]:
    done = sum(1 for j in jobs if j.status.succeeded)
    failed = sum(1 for j in jobs if j.status is JobStatus.FAILED)
    return {
        "done": done,
        "failed": failed,
        "open": sum(1 for j in jobs if j.status.is_open),
        "success_rate": round(100 * done / (done + failed)) if done + failed else None,
    }


def _current(jobs: list[Job]) -> Job | None:
    mine = [j for j in jobs if j.status.is_open]
    return next((j for j in mine if j.status in RUNNING), mine[0] if mine else None)


def _card(
    runtime: Runtime,
    who: Member,
    live: dict[str, Any],
    jobs: list[Job],
    spend: dict[str, tuple[int, float]],
) -> dict[str, Any]:
    spent = spend.get(who.key, (0, 0.0))
    now = utc_now()
    current = _current(jobs)
    return {
        "key": who.key,
        "name": who.name,
        "title": who.title,
        "colour": who.colour,
        "initials": who.initials,
        "photo": _photo(who.key),
        "state": live["state"],
        "doing": live["doing"],
        "enabled": live.get("enabled", True),
        "disabled_reason": _reason(runtime, who.key),
        "workspaces": _workspaces_of(runtime, who),
        "current": job_json(runtime, current, now) if current else None,
        **_counts(jobs),
        "tokens_today": spent[0],
        "cost_today": spent[1],
    }


def _jobs_by_member(runtime: Runtime) -> dict[str, list[Job]]:
    out: dict[str, list[Job]] = {}
    for job in runtime.team.wiring.jobs.recent(JOB_SCAN):
        out.setdefault(job.member, []).append(job)
    return out


def team_of(runtime: Runtime) -> dict[str, Any]:
    team = getattr(runtime, "team", None)
    if team is None:
        return {"members": [], "online": False}
    live = {m["key"]: m for m in _members(team, utc_now())}
    spend = _today(runtime)
    by_member = _jobs_by_member(runtime)
    return {
        "online": True,
        "members": [
            _card(runtime, m, live.get(m.key, IDLE), by_member.get(m.key, []), spend)
            for m in team.members
        ],
    }


def _log_of(runtime: Runtime, key: str) -> list[dict[str, Any]]:
    bus = getattr(runtime, "bus", None)
    if bus is None:
        return []
    mine = [e for e in bus.newest(LOG_SCAN) if e.member == key]
    return [e.as_json() for e in sorted(mine, key=lambda e: e.id, reverse=True)[:LOG_LIMIT]]


def member_of(runtime: Runtime, key: str) -> dict[str, Any] | None:
    team = getattr(runtime, "team", None)
    who = team.member(key) if team else None
    if team is None or who is None:
        return None
    now: datetime = utc_now()
    live = next((m for m in _members(team, now) if m["key"] == who.key), IDLE)
    jobs = _jobs_by_member(runtime).get(who.key, [])
    return {
        **_card(runtime, who, live, jobs, _today(runtime)),
        "brief": who.brief,
        "tools": list(who.tools),
        "models": _models(runtime, who.key),
        "history": [job_json(runtime, j, now) for j in jobs[:HISTORY]],
        "log": _log_of(runtime, who.key),
        "stopped": [j.id for j in jobs if team.stopping(j.id)],
    }


def hold_work(runtime: Runtime, key: str, verb: str) -> tuple[dict[str, Any], int]:
    """Pause or resume every open job of one employee; one refusal does not stop the rest."""
    team = runtime.team
    who = team.member(key)
    if who is None:
        return {"ok": False, "message": "No such employee."}, 404
    mine = [j for j in team.wiring.jobs.open() if j.member == who.key]
    wanted = [j for j in mine if (j.status is JobStatus.PAUSED) == (verb == "resume")]
    changed, refused = 0, []
    for job in wanted:
        try:
            getattr(team, verb)(job.id)
            changed += 1
        except TeamError as refusal:
            refused.append(str(refusal))
    word = "Paused" if verb == "pause" else "Resumed"
    if not wanted:
        said = "Nothing to pause." if verb == "pause" else "Nothing is paused."
        return {
            "ok": True,
            "changed": 0,
            "message": f"{said} {who.name} has no matching work.",
        }, 200
    message = f"{word} {changed} of {len(wanted)} task{'s' if len(wanted) != 1 else ''}."
    if refused:
        message += f" Refused: {refused[0]}"
    return {"ok": changed > 0, "changed": changed, "message": message}, 200 if changed else 400


def register_team_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/team")
    def team() -> JSONResponse:
        return JSONResponse(team_of(runtime), headers=NO_STORE)

    @app.get("/api/team/{key}")
    def one(key: str) -> JSONResponse:
        found = member_of(runtime, key)
        if found is None:
            raise HTTPException(404, "no such employee")
        return JSONResponse(found, headers=NO_STORE)

    @app.post("/api/team/{key}/{verb}", dependencies=guard)
    def hold(key: str, verb: str) -> JSONResponse:
        if verb not in VERBS:
            raise HTTPException(404)
        if getattr(runtime, "team", None) is None:
            raise HTTPException(503, "the team is not running")
        body, status = hold_work(runtime, key, verb)
        return JSONResponse(body, status_code=status)
