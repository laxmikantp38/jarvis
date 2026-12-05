"""Personal Creator Studio: Explore The Unmapped's reels, footage, pipeline and channel numbers.

Only the personal workspace is read. The reel calendar, the footage reserve and the content
pipeline are that channel's own tables; a business workspace never appears here. Channel
statistics are shown only for a connected account, and the hand-entered performance readings
are labelled as such: nothing is inferred.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from aos.app.intake.content_commands import HORIZON_DAYS, TRAVEL_DAYS
from aos.domain.content import calendar
from aos.domain.content.performance import by_format, by_platform, compare
from aos.domain.work.project import Division, Project
from aos.entrypoints.api.project_pages import accounts_json, job_json, jobs_of
from aos.entrypoints.api.workspace_api import analytics_of

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
PERSONAL_KEY = "etu"
SHORT_PLATFORMS = {"youtube", "instagram"}
EARLY = {"idea", "concept"}


def personal_workspace(runtime: Runtime) -> Project | None:
    found = runtime.projects.get(PERSONAL_KEY)
    return found if found is not None and found.division is Division.PERSONAL else None


def _item(item: Any) -> dict[str, Any]:
    return {
        "id": item.id,
        "idea": item.idea,
        "format": item.content_format.value,
        "stage": item.stage.value,
        "concept": item.concept,
        "publish_on": item.publish_on.isoformat() if item.publish_on else None,
        "platforms": [p.value for p in item.platforms],
        "missing_copy": [p.value for p in item.missing_copy],
        "thumbnail_idea": item.thumbnail_idea,
        "footage_ref": item.footage_ref,
        "learnings": item.learnings,
        "copy": [
            {
                "platform": c.platform.value,
                "title": c.title,
                "hook": c.hook,
                "description": c.description,
                "tags": list(c.tags),
                "caption": c.caption,
            }
            for c in item.copy
        ],
    }


def _reading(reading: Any) -> dict[str, Any]:
    return {
        "item_id": reading.item_id,
        "platform": reading.platform.value,
        "measured_on": reading.measured_on.isoformat(),
        "views": reading.views,
        "likes": reading.likes,
        "comments": reading.comments,
        "shares": reading.shares,
        "followers_gained": reading.followers_gained,
    }


def creator_of(runtime: Runtime, project: Project) -> dict[str, Any]:
    today = runtime.clock.now_local().date()
    items = runtime.reels.all()
    readings = runtime.reels.readings()
    clips = runtime.footage.get().clips_available
    plan = calendar.build(
        items=items,
        from_day=today,
        horizon_days=HORIZON_DAYS,
        footage_clips=clips,
        travel_days=TRAVEL_DAYS,
    )
    gap = calendar.supply_gap(items=items, days_to_fill=HORIZON_DAYS, clips=clips)
    rows = [_item(i) for i in items]
    opened, recent = jobs_of(runtime, project.key)
    seen = {j.id for j in opened}
    findings = [
        found.describe()
        for cohorts in (by_format(items, readings), by_platform(readings))
        if (found := compare(cohorts)) is not None
    ]
    analytics = analytics_of(runtime, project)
    return {
        "workspace": {"key": project.key, "name": project.name, "site": project.site},
        "accounts": accounts_json(runtime, project.key),
        "calendar": {
            "days": [
                {
                    "on": d.on.isoformat(),
                    "items": [
                        {"id": i.id, "idea": i.idea, "stage": i.stage.value} for i in d.items
                    ],
                }
                for d in plan.days
            ],
            "gaps": [
                {"on": g.on.isoformat(), "reason": g.reason, "suggestion": g.suggestion}
                for g in plan.gaps
            ],
            "ready": plan.ready_count,
            "thin": plan.is_thin,
        },
        "footage": {
            "clips": clips,
            "days_to_fill": gap.days_to_fill,
            "shortfall": gap.shortfall,
            "short": gap.is_short,
            "summary": gap.describe(),
        },
        "pipeline": rows,
        "ideas": [r for r in rows if r["stage"] in EARLY],
        "tasks": [job_json(j) for j in opened]
        + [job_json(j) for j in recent if j.id not in seen and not j.status.is_open],
        "seo": [{"item_id": r["id"], "idea": r["idea"], **c} for r in rows for c in r["copy"]],
        "thumbnails": [
            {"item_id": r["id"], "idea": r["idea"], "thumbnail_idea": r["thumbnail_idea"]}
            for r in rows
            if r["thumbnail_idea"]
        ],
        "shorts": [r for r in rows if SHORT_PLATFORMS & set(r["platforms"])],
        "performance": {
            "note": "Entered by hand; nothing here is read from a platform.",
            "readings": [_reading(r) for r in readings],
            "findings": findings,
            "totals": analytics["content"],
        },
        "channels": analytics["platforms"],
    }


def register_creator_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/creator")
    def creator() -> JSONResponse:
        project = personal_workspace(runtime)
        if project is None:
            raise HTTPException(404, "there is no personal workspace")
        return JSONResponse(creator_of(runtime, project), headers=NO_STORE)
