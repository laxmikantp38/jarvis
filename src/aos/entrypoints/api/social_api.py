"""Business Social Media: the business workspaces' accounts, campaigns, posts, videos and captions.

Only workspaces in the business division are ever listed. The personal channel is not hidden by
a filter that could be switched off; it is simply never selected, and asking for it by name is a
404. Publishing is not done here: the page's buttons use the guarded asset endpoint, which goes
through the executor's approval and the publish guard.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

from aos.domain.marketing.asset import AssetStatus
from aos.domain.work.project import Division, Project, resolve_key
from aos.entrypoints.api.project_pages import accounts_json, asset_json, ordered

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
ALL = "all"
PLAN_LIMIT = 20
ASSET_LIMIT = 80
PUBLISHABLE = {AssetStatus.DRAFT, AssetStatus.QUEUED, AssetStatus.FAILED}
"""Never `partial`: publishing again would post a second time where it is already live."""
STAGE = {
    AssetStatus.DRAFT: "created",
    AssetStatus.QUEUED: "waiting_approval",
    AssetStatus.PUBLISHED: "published",
    AssetStatus.PARTIAL: "published",
    AssetStatus.FAILED: "failed",
    AssetStatus.REJECTED: "rejected",
}
"""Where a post stands. `queued` waits on the owner's approval, so it is not called approved."""


def business_workspaces(runtime: Runtime) -> list[Project]:
    return ordered(
        [p for p in runtime.projects.all() if p.is_workspace and p.division is Division.BUSINESS]
    )


def _post(asset: Any) -> dict[str, Any]:
    return {
        **asset_json(asset),
        "stage": STAGE.get(asset.status, asset.status.value),
        "can_publish": asset.status in PUBLISHABLE,
        "blocked": (
            f"Live on {', '.join(asset.published)}; failed on "
            f"{', '.join(asset.errors) or 'another platform'}. Publishing again would post twice."
            if asset.status is AssetStatus.PARTIAL
            else ""
        ),
        "product_url": asset.product_url,
        "made_by": asset.made_by,
    }


def _planned(plan: Any) -> list[dict[str, Any]]:
    """Plan items nothing has been made for yet."""
    return [
        {
            "stage": "planned",
            "day": item.day.isoformat(),
            "format": item.format,
            "platforms": list(item.platforms),
            "angle": item.angle,
            "plan_id": plan.id,
            "status": item.status,
        }
        for item in plan.items
        if not item.asset_id
    ]


def _campaign(plan: Any) -> dict[str, Any]:
    return {
        "id": plan.id,
        "title": plan.title,
        "strategy": plan.strategy,
        "created_at": plan.created_at.isoformat(),
        "posts": len(plan.items),
        "first": min((i.day for i in plan.items), default=None),
        "last": max((i.day for i in plan.items), default=None),
    }


def _one(runtime: Runtime, project: Project) -> dict[str, Any]:
    studio = getattr(runtime, "studio", None)
    plans = list(studio.plans.recent(PLAN_LIMIT, project.brand)) if studio and project.brand else []
    assets = (
        list(studio.assets.recent(ASSET_LIMIT, project.brand)) if studio and project.brand else []
    )
    posts = [_post(a) for a in assets]
    planned = [row for plan in plans for row in _planned(plan)]
    campaigns = [
        {
            **c,
            "first": c["first"].isoformat() if c["first"] else None,
            "last": c["last"].isoformat() if c["last"] else None,
        }
        for c in (_campaign(p) for p in plans)
    ]
    counts = {
        "planned": len(planned),
        "created": sum(1 for p in posts if p["stage"] == "created"),
        "waiting_approval": sum(1 for p in posts if p["stage"] == "waiting_approval"),
        "published": sum(1 for p in posts if p["stage"] == "published"),
    }
    return {
        "key": project.key,
        "name": project.name,
        "site": project.site,
        "division": Division.BUSINESS.value,
        "accounts": accounts_json(runtime, project.key),
        "campaigns": campaigns,
        "planned": planned,
        "posts": posts,
        "videos": [p for p in posts if p["kind"] == "video"],
        "captions": [
            {
                "asset_id": p["id"],
                "title": p["title"],
                "caption": p["caption"],
                "status": p["status"],
            }
            for p in posts
            if p["caption"]
        ],
        "counts": counts,
    }


def register_social_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/social")
    def social(workspace: str = ALL) -> JSONResponse:
        business = business_workspaces(runtime)
        asked = workspace.strip().lower()
        if asked and asked != ALL:
            found = runtime.projects.get(resolve_key(asked))
            if found is None or found not in business:
                raise HTTPException(404, f"{workspace!r} is not a business workspace")
            business = [found]
        return JSONResponse(
            {"workspaces": [_one(runtime, p) for p in business]},
            headers=NO_STORE,
        )
