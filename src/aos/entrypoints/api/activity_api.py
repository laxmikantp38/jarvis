"""The activity log over HTTP: lifecycles with filters, and one lifecycle's full tree.

Read-only. Everything comes from the database on each request, so it is all still there after
a restart; text is redacted before it leaves.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from aos.app.activity.timeline import STATUSES, Filters
from aos.domain.events.entry import MODULES

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
MISSING = "The activity log is not set up; restart the service."


class BadQuery(ValueError):
    pass


def _moment(value: str, name: str) -> datetime | None:
    """An ISO date or date-time; a bare date or a naive time is read as UTC."""
    if not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as bad:
        msg = f"{name} must be an ISO date or time, not {value[:40]!r}"
        raise BadQuery(msg) from bad
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _choice(value: str, allowed: tuple[str, ...], name: str) -> str:
    value = value.strip().lower()
    if value and value not in allowed:
        msg = f"{name} must be one of {', '.join(allowed)}"
        raise BadQuery(msg)
    return value


def _names(runtime: Runtime) -> dict[str, str]:
    team = getattr(runtime, "team", None)
    return {m.key: m.name for m in (team.members if team else [])}


def _options(runtime: Runtime) -> dict[str, Any]:
    ai = getattr(runtime, "ai", None)
    try:
        providers = [{"id": p.id, "name": p.name} for p in ai.providers()] if ai else []
    except Exception:  # the filter list only; the log itself still answers
        providers = []
    members = [{"key": k, "name": v} for k, v in _names(runtime).items()]
    return {
        "members": members,
        "modules": list(MODULES),
        "statuses": list(STATUSES),
        "providers": providers,
    }


def register_activity_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/activity")
    def lifecycles(  # noqa: PLR0913, PLR0917 - one query parameter per filter
        member: str = "",
        project: str = "",
        module: str = "",
        job: str = "",
        provider: str = "",
        status: str = "",
        q: str = "",
        since: str = "",
        until: str = "",
        before: str = "",
        limit: int = 30,
    ) -> JSONResponse:
        timeline = getattr(runtime, "activity", None)
        if timeline is None:
            return JSONResponse({"message": MISSING}, status_code=503)
        try:
            filters = Filters(
                member=member.strip().lower(),
                project=project.strip(),
                module=_choice(module, MODULES, "module"),
                job=job.strip(),
                provider=provider.strip(),
                status=_choice(status, STATUSES, "status"),
                text=q.strip()[:120],
                since=_moment(since, "since"),
                until=_moment(until, "until"),
            )
            cursor = _moment(before, "before")
        except BadQuery as bad:
            return JSONResponse({"message": str(bad)}, status_code=400)
        found = timeline.lifecycles(filters, limit=limit, before=cursor)
        return JSONResponse(
            {**found, "names": _names(runtime), "options": _options(runtime)}, headers=NO_STORE
        )

    @app.get("/api/activity/job/{job_id}")
    def lifecycle(job_id: str) -> JSONResponse:
        timeline = getattr(runtime, "activity", None)
        if timeline is None:
            return JSONResponse({"message": MISSING}, status_code=503)
        found = timeline.lifecycle(job_id.strip()[:32])
        if found is None:
            return JSONResponse({"message": f"No job {job_id[:32]!r}."}, status_code=404)
        return JSONResponse({**found, "names": _names(runtime)}, headers=NO_STORE)
