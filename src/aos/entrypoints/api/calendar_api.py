"""The unified calendar: one read-only view over records that stay in their own tables.

Business plan items (campaigns and posts), scheduled, published and failed social posts (each
can be rescheduled while it waits), the personal channel's scheduled reels, job deadlines
and the scheduler's triggers are gathered for a date range and tagged with the workspace they
belong to. Nothing is copied or stored here. A trigger has no workspace, so a workspace filter
leaves it out, and so is a deadline on work that belongs to no workspace.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

from aos.domain.scheduling.recurrence import occurrences_between
from aos.domain.work.project import Project, resolve_key
from aos.entrypoints.api.creator_api import personal_workspace
from aos.entrypoints.api.project_pages import ordered
from aos.entrypoints.api.social_insight_api import calendar_items

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
ALL = "all"
MAX_SPAN_DAYS = 93
JOB_SCAN = 1000
PLAN_SCAN = 50
OCCURRENCE_CAP = 200


def _day(value: str, name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as bad:
        raise HTTPException(400, f"{name} must be a date like 2026-11-28") from bad


def _range(runtime: Runtime, start: str, end: str) -> tuple[date, date]:
    if bool(start) != bool(end):
        raise HTTPException(400, "give both from and to, or neither")
    if start and end:
        first, last = _day(start, "from"), _day(end, "to")
    else:
        today = runtime.clock.now_local().date()
        first = today.replace(day=1)
        last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    if last < first:
        raise HTTPException(400, "to is before from")
    if (last - first).days >= MAX_SPAN_DAYS:
        raise HTTPException(400, f"ask for at most {MAX_SPAN_DAYS} days at a time")
    return first, last


def _item(
    kind: str, key: str, title: str, day: date, workspace: str, **more: Any
) -> dict[str, Any]:
    """One calendar entry; `more` may carry status, detail and at (a datetime)."""
    at: datetime | None = more.get("at")
    return {
        "id": f"{kind}:{key}",
        "kind": kind,
        "title": title,
        "detail": more.get("detail", ""),
        "day": day.isoformat(),
        "at": at.isoformat() if at else None,
        "workspace": workspace,
        "workspace_name": "",
        "status": more.get("status", ""),
    }


def _plans(
    runtime: Runtime, first: date, last: date, brands: dict[str, str], limits: list[str]
) -> list[dict[str, Any]]:
    studio = getattr(runtime, "studio", None)
    if studio is None:
        return []
    found = []
    plans = studio.plans.recent(PLAN_SCAN, "")
    if len(plans) >= PLAN_SCAN:
        limits.append("plans")  # only the newest plans were looked at
    for plan in plans:
        owner = brands.get(plan.brand, "")
        for index, item in enumerate(plan.items):
            if first <= item.day <= last:
                found.append(
                    _item(
                        "post",
                        f"{plan.id}:{index}",
                        item.angle or f"{item.format} post",
                        item.day,
                        owner,
                        status=item.status,
                        detail=f"{plan.title} · {item.format} · {'/'.join(item.platforms)}",
                    )
                )
    return found


def _reels(runtime: Runtime, first: date, last: date) -> list[dict[str, Any]]:
    personal = personal_workspace(runtime)
    reels = getattr(runtime, "reels", None)
    if personal is None or reels is None:
        return []
    return [
        _item(
            "reel",
            i.id,
            i.idea,
            i.publish_on,
            personal.key,
            status=i.stage.value,
            detail=f"{i.content_format.value} · {'/'.join(p.value for p in i.platforms)}",
        )
        for i in reels.all()
        if i.publish_on is not None and first <= i.publish_on <= last
    ]


def _deadlines(
    runtime: Runtime, first: date, last: date, limits: list[str]
) -> list[dict[str, Any]]:
    team = getattr(runtime, "team", None)
    if team is None:
        return []
    repository = team.wiring.jobs
    newest = repository.recent(JOB_SCAN)
    if len(newest) >= JOB_SCAN:
        limits.append("deadlines")  # older finished jobs were not looked at
    jobs = {j.id: j for j in [*newest, *repository.open()]}
    found = []
    for job in jobs.values():
        if job.deadline is None or job.status.value == "cancelled":
            continue
        local = job.deadline.astimezone(runtime.zone)
        if first <= local.date() <= last:
            found.append(
                _item(
                    "deadline",
                    job.id,
                    job.title[:140],
                    local.date(),
                    resolve_key(job.project) if job.project else "",
                    status=job.status.value,
                    detail=f"for {job.member}",
                    at=local,
                )
            )
    return found


def _triggers(runtime: Runtime, first: date, last: date) -> list[dict[str, Any]]:
    zone = runtime.zone
    start = datetime.combine(first, time.min, tzinfo=zone)
    end = datetime.combine(last, time.max, tzinfo=zone)
    found = []
    for trigger in runtime.triggers.all():
        if not trigger.enabled:
            continue
        moments = occurrences_between(start - timedelta(seconds=1), end, trigger.recurrence, zone)
        for moment in moments[:OCCURRENCE_CAP]:
            local = moment.astimezone(zone)
            found.append(
                _item(
                    "trigger",
                    f"{trigger.key}:{local.isoformat()}",
                    trigger.title,
                    local.date(),
                    "",
                    detail=trigger.recurrence.describe(),
                    at=local,
                )
            )
    return found


def calendar_of(
    runtime: Runtime, start: str = "", end: str = "", workspace: str = ALL
) -> dict[str, Any]:
    first, last = _range(runtime, start, end)
    spaces: list[Project] = ordered([p for p in runtime.projects.all() if p.is_workspace])
    names = {p.key: p.name for p in spaces}
    brands = {p.brand: p.key for p in spaces if p.brand}
    asked = workspace.strip().lower()
    chosen = ""
    if asked and asked != ALL:
        found = runtime.projects.get(resolve_key(asked))
        if found is None or not found.is_workspace:
            raise HTTPException(404, f"no workspace {workspace!r}")
        chosen = found.key
    limits: list[str] = []
    items = [
        *_plans(runtime, first, last, brands, limits),
        *calendar_items(runtime, first, last),
        *_reels(runtime, first, last),
        *_deadlines(runtime, first, last, limits),
        *_triggers(runtime, first, last),
    ]
    if chosen:
        items = [i for i in items if i["workspace"] == chosen]
    for entry in items:
        entry["workspace_name"] = names.get(entry["workspace"], "")
    items.sort(key=lambda i: (i["day"], i["at"] or "", i["kind"], i["title"]))
    return {
        "from": first.isoformat(),
        "to": last.isoformat(),
        "workspace": chosen or ALL,
        "workspaces": [
            {"key": p.key, "name": p.name, "division": p.division.value if p.division else ""}
            for p in spaces
        ],
        "truncated": limits,
        "items": items,
    }


def register_calendar_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/calendar")
    def calendar(
        workspace: str = ALL,
        start: Annotated[str, Query(alias="from")] = "",
        end: Annotated[str, Query(alias="to")] = "",
    ) -> JSONResponse:
        return JSONResponse(calendar_of(runtime, start, end, workspace), headers=NO_STORE)
