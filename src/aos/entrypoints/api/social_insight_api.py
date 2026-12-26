"""The social calendar (scheduled, published and failed posts per day, with reschedule) and the
post numbers.

Numbers are only read here, from `social_insight`; the daily run is what fetches them. A metric
the platform would not give is null with its reason, so the page can say "not available"
instead of showing 0. A test post was never sent, so it has no numbers and says why.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from aos.common.timeutil import utc_now
from aos.domain.marketing.publication import PublicationStatus
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.entrypoints.api.social_data import (
    TEST_NOTE,
    asset_of,
    insights_of,
    latest_by_stage,
    media_json,
    publication_json,
    publications,
    readings,
)

if TYPE_CHECKING:
    from aos.domain.marketing.publication import Publication
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
MAX_DAYS = 93
INSIGHT_ROWS = 100
STATS_POSTS = 5
NOT_YET = "not measured yet: the first reading is taken about 48 hours after publishing"


def _local_day(runtime: Runtime, p: Publication) -> date:
    moment = p.published_at or p.scheduled_for or p.created_at
    return moment.astimezone(runtime.zone).date()


def _when(p: Publication) -> datetime:
    return p.published_at or p.scheduled_for or p.created_at


def calendar_items(runtime: Runtime, first: date, last: date) -> list[dict[str, Any]]:
    """Publications as entries of the unified calendar, one per post and platform."""
    found = []
    for p in publications(runtime):
        day = _local_day(runtime, p)
        if not first <= day <= last:
            continue
        asset = asset_of(runtime, p.asset_id)
        title = (asset.title or asset.product_title) if asset is not None else p.asset_id
        test = "TEST · " if p.is_test else ""
        found.append(
            {
                "id": f"publication:{p.id}",
                "kind": "post",
                "title": title or "Post",
                "detail": f"{test}{p.status.value.replace('_', ' ')} · {p.platform}",
                "day": day.isoformat(),
                "at": _when(p).astimezone(runtime.zone).isoformat(),
                "workspace": _workspace_of(runtime, asset.brand if asset is not None else ""),
                "workspace_name": "",
                "status": p.status.value,
                "publication": p.id,
                "test": p.is_test,
                "can_reschedule": _movable(p),
            }
        )
    return found


def _workspace_of(runtime: Runtime, brand: str) -> str:
    if not brand:
        return ""
    return next((p.key for p in runtime.projects.all() if p.is_workspace and p.brand == brand), "")


def _movable(p: Publication) -> bool:
    return p.status is PublicationStatus.PENDING and p.scheduled_for is not None


def social_calendar(runtime: Runtime, start: str, end: str) -> dict[str, Any]:
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as bad:
        raise HTTPException(400, "from and to must be dates like 2026-12-01") from bad
    if last < first or (last - first).days >= MAX_DAYS:
        raise HTTPException(400, f"ask for 1 to {MAX_DAYS} days, from before to")
    days: dict[str, list[dict[str, Any]]] = {}
    for p in sorted(publications(runtime), key=_when):
        day = _local_day(runtime, p)
        if first <= day <= last:
            row = {
                **publication_json(runtime, p),
                "asset": media_json(asset_of(runtime, p.asset_id)),
                "can_reschedule": _movable(p),
            }
            days.setdefault(day.isoformat(), []).append(row)
    return {"from": first.isoformat(), "to": last.isoformat(), "days": days}


def reschedule(runtime: Runtime, publication_id: str, raw: str) -> dict[str, Any]:
    """Move a scheduled post, and its other platforms of the same version, to a new time."""
    insights = insights_of(runtime)
    rows = publications(runtime)
    chosen = next((p for p in rows if p.id == publication_id), None)
    if insights is None or chosen is None:
        return {"ok": False, "message": f"There is no scheduled post {publication_id}."}
    if not _movable(chosen):
        return {
            "ok": False,
            "message": f"That post is {chosen.status.value}; only a scheduled one can move.",
        }
    try:
        moment = datetime.fromisoformat(raw.strip())
    except ValueError:
        return {"ok": False, "message": "Give the time like 2026-12-10T19:00."}
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=runtime.zone)
    now = utc_now()
    if moment <= now:
        return {"ok": False, "message": "That time has already passed."}
    schedule = getattr(getattr(runtime, "posts", None), "schedule", None)
    if schedule is not None:  # the scheduler's own move, which also forgets a "missed" ask
        said = str(schedule.move(chosen.asset_id, moment))
        return {"ok": said.startswith("Moved"), "message": said}
    moved = [
        p
        for p in rows
        if p.asset_id == chosen.asset_id
        and p.content_version == chosen.content_version
        and _movable(p)
    ]
    try:
        for p in moved:
            insights.publications.save(replace(p, scheduled_for=moment, updated_at=now))
    except SQLAlchemyError:
        return {"ok": False, "message": "The new time could not be saved; nothing was changed."}
    local = moment.astimezone(runtime.zone)
    where = ", ".join(sorted(p.platform for p in moved))
    return {"ok": True, "message": f"Moved to {local:%a %d %b, %H:%M} ({where})."}


def insights_view(runtime: Runtime, brand: str = "") -> dict[str, Any]:
    """Every published post with its latest reading at each stage."""
    sent = [p for p in publications(runtime) if p.status is PublicationStatus.PUBLISHED]
    assets = {p.asset_id: asset_of(runtime, p.asset_id) for p in sent}
    if brand:
        sent = [p for p in sent if getattr(assets.get(p.asset_id), "brand", "") == brand]
    sent = sent[:INSIGHT_ROWS]
    found = readings(runtime, [p.id for p in sent if not p.is_test])
    rows = []
    for p in sent:
        mine = found.get(p.id, [])
        rows.append(
            {
                **publication_json(runtime, p),
                "asset": media_json(assets.get(p.asset_id)),
                "stages": latest_by_stage(mine),
                "note": TEST_NOTE if p.is_test else ("" if mine else NOT_YET),
            }
        )
    return {"posts": rows}


def stored_stats(runtime: Runtime, brand: str, platform: str) -> dict[str, Any] | None:
    """The stored numbers of the newest live posts on one platform, summed per metric.

    `unavailable` names the metrics the platform would not give and why. None when no live
    post on this platform has a reading yet.
    """
    live = [
        p
        for p in publications(runtime)
        if p.status is PublicationStatus.PUBLISHED
        and not p.is_test
        and p.platform == platform
        and getattr(asset_of(runtime, p.asset_id), "brand", "") == brand
    ][:STATS_POSTS]
    found = readings(runtime, [p.id for p in live])
    totals: dict[str, int] = {}
    unavailable: dict[str, str] = {}
    counted = 0
    for p in live:
        mine = found.get(p.id, [])
        if not mine:
            continue
        counted += 1
        latest = next((r for r in reversed(mine) if r.measured), mine[-1])
        for name, value in latest.metrics.items():
            if value is None:
                unavailable.setdefault(name, latest.reason or "not given by the platform")
            else:
                totals[name] = totals.get(name, 0) + value
    if not counted:
        return None
    for name in totals:
        unavailable.pop(name, None)
    return {"posts_counted": counted, "metrics": totals, "unavailable": unavailable}


def register_social_insight_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/social/calendar")
    def calendar(
        start: Annotated[str, Query(alias="from")] = "",
        end: Annotated[str, Query(alias="to")] = "",
        day: str = "",
    ) -> JSONResponse:
        if day:
            start = end = day
        if not start or not end:
            today = runtime.clock.now_local().date()
            start, end = today.isoformat(), (today + timedelta(days=30)).isoformat()
        return JSONResponse(social_calendar(runtime, start, end), headers=NO_STORE)

    @app.post("/api/social/publications/{publication_id}/reschedule", dependencies=guard)
    async def move(publication_id: str, http: HttpRequest) -> JSONResponse:
        body = await json_body(http)
        result = reschedule(runtime, publication_id, text(body, "at"))
        return JSONResponse(result, status_code=200 if result["ok"] else 409)

    @app.get("/api/social/insights")
    def numbers(brand: str = "") -> JSONResponse:
        return JSONResponse(insights_view(runtime, brand.strip().lower()), headers=NO_STORE)
