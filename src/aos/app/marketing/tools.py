"""The studio, as tools the team can call.

Each tool is a name and a function from string inputs to string outputs; the
executor treats them like any other, so a publish is permission-checked and
audited exactly as a shell command is. Inputs arrive as strings because that
is what the model reliably produces; anything structured is JSON in a string.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from aos.app.marketing.destinations import OWNER, owner_is_publishing
from aos.app.marketing.post_snapshot import platforms_of
from aos.app.marketing.studio import Studio, StudioError
from aos.domain.marketing.asset import Asset, PlanItem
from aos.ports.execution import ToolResult
from aos.ports.media import MediaError, PostDesign, Scene, VideoBrief
from aos.ports.web import WebError

Handler = Callable[[dict[str, str]], dict[str, str]]
EXPECTED = (StudioError, MediaError, WebError, ValueError, KeyError, json.JSONDecodeError)


@dataclass(frozen=True)
class StudioTool:
    tool_name: str
    handler: Handler

    @property
    def name(self) -> str:
        return self.tool_name

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            outputs = self.handler(inputs)
        except EXPECTED as failure:
            return ToolResult(
                ok=False, error=str(failure) or type(failure).__name__, stage="studio"
            )
        return ToolResult(ok=True, outputs=outputs, landed=(outputs.get("landed", ""),))


Scope = Callable[[], tuple[str, str]]
"""() -> (the running job's project or empty, the running job's member or empty)."""


OpenApprovals = Callable[[str], list[str]]
"""asset id -> its publish approvals still pending, or granted and not yet spent."""


def studio_tools(
    studio: Studio, scope: Scope | None = None, open_approvals: OpenApprovals | None = None
) -> list[StudioTool]:
    handlers: dict[str, Handler] = {
        "marketing.products": lambda i: _products(studio, i),
        "marketing.product": lambda i: _product(studio, i),
        "marketing.describe_product": lambda i: {
            "description": studio.understand_product(i["product_url"], i.get("question", ""))
        },
        "marketing.describe_video": lambda i: {
            "description": studio.understand_video(i["asset_id"], i.get("question", ""))
        },
        "marketing.make_image": lambda i: _make_image(studio, i),
        "marketing.make_video": lambda i: _make_video(studio, i),
        "marketing.caption": lambda i: _caption(studio, i, open_approvals),
        "marketing.publish": lambda i: _publish(studio, i, scope),
        "marketing.assets": lambda i: _assets(studio, i),
        "marketing.insights": lambda i: {"metrics": json.dumps(studio.insights(i["asset_id"]))},
        "marketing.reject": lambda i: _asset_out(studio, studio.reject(i["asset_id"])),
        "marketing.plan_save": lambda i: _plan_save(studio, i),
        "marketing.plans": lambda i: _plans(studio, i),
    }
    return [StudioTool(name, handler) for name, handler in handlers.items()]


def _products(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    limit = int(inputs.get("limit") or 12)
    urls = studio.products(inputs["brand"], inputs.get("words", ""), limit)
    return {"count": str(len(urls)), "products": "\n".join(urls)}


def _product(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    product = studio.product(inputs["url"])
    return {
        "title": product.title,
        "price": product.price,
        "category": product.category,
        "description": product.description[:1500],
        "images": "\n".join(product.images[:6]),
    }


def _make_image(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    design = PostDesign(
        headline=inputs["headline"],
        subline=inputs.get("subline", ""),
        cta=inputs.get("cta", ""),
        badge=inputs.get("badge", ""),
        layout=inputs.get("layout") or "portrait",
        style=inputs.get("style") or "editorial",
    )
    return _asset_out(studio, studio.make_image(inputs["brand"], inputs["product_url"], design))


def _make_video(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    raw = json.loads(inputs["scenes"])
    if not isinstance(raw, list) or not raw:
        raise ValueError("scenes must be a JSON list of {caption, seconds, prompt}")
    scenes = tuple(
        Scene(
            caption=str(s.get("caption", "")),
            seconds=float(s.get("seconds", 3)),
            prompt=str(s.get("prompt", "")),
        )
        for s in raw
        if isinstance(s, dict)
    )
    brief = VideoBrief(
        title=inputs.get("title", ""),
        scenes=scenes,
        voiceover=inputs.get("voiceover", ""),
        end_card_text=inputs.get("end_card", ""),
    )
    animate = inputs.get("animate", "yes").lower() not in {"no", "false", "0"}
    return _asset_out(
        studio, studio.make_video(inputs["brand"], inputs["product_url"], brief, animate)
    )


def _caption(
    studio: Studio, inputs: dict[str, str], open_approvals: OpenApprovals | None
) -> dict[str, str]:
    """Allowed even after a publish was approved; that approval then no longer matches."""
    asset = studio.caption(inputs["asset_id"], inputs["caption"], inputs.get("title", ""))
    out = _asset_out(studio, asset)
    stale = open_approvals(asset.id) if open_approvals else []
    if stale:
        out["note"] = (
            f"publish approval {', '.join(stale)} was for the earlier caption and will be "
            "refused; ask for a new approval before publishing"
        )
    return out


def _publish(studio: Studio, inputs: dict[str, str], scope: Scope | None) -> dict[str, str]:
    platforms = platforms_of(inputs.get("platforms", ""))
    project, member = scope() if scope else ("", "")
    if not (project or member) and owner_is_publishing():
        member = OWNER
    asset = studio.publish(
        inputs["asset_id"],
        platforms,
        project=project,
        member=member,
        workspace=inputs.get("workspace", ""),
    )
    out = _asset_out(studio, asset)
    out["live"] = "\n".join(f"{p}: {u.split('|')[0]}" for p, u in asset.published.items())
    out["errors"] = "\n".join(f"{p}: {e}" for p, e in asset.errors.items())
    return out


def _assets(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    status = inputs.get("status", "").strip().lower()
    found = [
        a
        for a in studio.assets.recent(int(inputs.get("limit") or 20), inputs.get("brand", ""))
        if not status or a.status.value == status
    ]
    return {"assets": "\n".join(a.describe() for a in found) or "none yet"}


def _plan_save(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    raw = json.loads(inputs["items"])
    if not isinstance(raw, list):
        raise ValueError("items must be a JSON list")
    items = [
        PlanItem(
            day=date.fromisoformat(str(i["day"])),
            format=str(i.get("format", "image")),
            platforms=tuple(str(p) for p in i.get("platforms", ["instagram", "facebook"])),
            product_url=str(i.get("product_url", "")),
            angle=str(i.get("angle", "")),
            owner=str(i.get("owner", "")),
        )
        for i in raw
        if isinstance(i, dict)
    ]
    plan = studio.save_plan(inputs["brand"], inputs["title"], inputs.get("strategy", ""), items)
    return {"plan_id": plan.id, "plan": plan.describe(), "landed": f"plan {plan.id} saved"}


def _plans(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    plans = studio.plans.recent(3, inputs.get("brand", ""))
    return {"plans": "\n\n".join(p.describe() for p in plans) or "no plan yet"}


def _asset_out(studio: Studio, asset: Asset) -> dict[str, str]:
    return {
        "asset_id": asset.id,
        "status": asset.status.value,
        "file": str(studio.file_of(asset)),
        "provider": asset.provider,
        "generator": asset.generator or "n/a",
        "caption": asset.caption,
        "notes": "; ".join(asset.notes),
        "landed": f"{asset.kind.value} {asset.id}",
    }
