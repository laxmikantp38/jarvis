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
from datetime import date, datetime
from typing import Any

from aos.app.execution.approval_context import running_approval
from aos.app.marketing import package_tools, youtube_post
from aos.app.marketing.destinations import OWNER, owner_is_publishing
from aos.app.marketing.post_snapshot import platforms_of
from aos.app.marketing.reel_words import parse_lines
from aos.app.marketing.studio import Studio, StudioError
from aos.domain.marketing.asset import Asset, PlanItem
from aos.ports.execution import ToolResult
from aos.ports.media import MediaError, Scene, VideoBrief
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
        error = outputs.pop("error", "")
        missed = tuple(line for line in outputs.pop("not_landed", "").splitlines() if line)
        if missed:  # a publish: one landed line per platform that went out
            landed = tuple(line for line in outputs.get("landed", "").splitlines() if line)
        else:
            landed = (outputs.get("landed", ""),)
        return ToolResult(
            ok=not error,
            outputs=outputs,
            landed=landed,
            not_landed=missed,
            error=error,
            stage="publish" if error else "",
        )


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
        "marketing.make_image": lambda i: package_tools.make_image(studio, i, _asset_out),
        "marketing.make_video": lambda i: _make_video(studio, i),
        "marketing.caption": lambda i: package_tools.caption(
            studio, i, _asset_out, open_approvals, studio.now().astimezone()
        ),
        "marketing.youtube": lambda i: youtube_post.set_details(
            studio, i, _asset_out, open_approvals, studio.now()
        ),
        "marketing.publish": lambda i: _publish(studio, i, scope),
        "marketing.assets": lambda i: _assets(studio, i),
        "marketing.insights": lambda i: {"metrics": json.dumps(studio.insights(i["asset_id"]))},
        "marketing.what_works": lambda i: {"report": studio.what_works(i["brand"])},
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


def _make_video(studio: Studio, inputs: dict[str, str]) -> dict[str, str]:
    raw = json.loads(inputs["scenes"])
    if not isinstance(raw, list) or not raw:
        raise ValueError("scenes must be a JSON list of {caption, seconds, prompt}")
    scenes = tuple(
        Scene(
            caption=str(s.get("caption", "")),
            seconds=float(s.get("seconds", 3)),
            prompt=str(s.get("prompt", "")),
            headline=str(s.get("headline", "")),
            tagline=str(s.get("tagline", "")),
        )
        for s in raw
        if isinstance(s, dict)
    )
    brief = VideoBrief(
        title=inputs.get("title", ""),
        scenes=scenes,
        voiceover=inputs.get("voiceover", ""),
        end_card_text=inputs.get("end_card", ""),
        style=inputs.get("style", "").strip().lower(),
        voice=inputs.get("voice", "").strip(),
        music=inputs.get("music", "").strip(),
        headlines=parse_lines(inputs.get("headlines", "")),
    )
    animate = inputs.get("animate", "yes").lower() not in {"no", "false", "0"}
    return _asset_out(
        studio, studio.make_video(inputs["brand"], inputs["product_url"], brief, animate)
    )


def _publish(studio: Studio, inputs: dict[str, str], scope: Scope | None) -> dict[str, str]:
    """Every platform's outcome, honestly: the tool fails when no platform went out."""
    platforms = platforms_of(inputs.get("platforms", ""))
    project, member = scope() if scope else ("", "")
    if not (project or member) and owner_is_publishing():
        member = OWNER
    approval = running_approval()
    results = studio.publishing.publish(
        inputs["asset_id"],
        platforms,
        approval.id if approval else "",
        approved_by=approval.decided_by.value if approval and approval.decided_by else "",
        project=project,
        member=member,
        workspace=inputs.get("workspace", ""),
        scheduled_for=_when(inputs.get("scheduled_for", "")),
    )
    out = _asset_out(studio, studio.assets.get(inputs["asset_id"].strip()) or _missing(inputs))
    out["results"] = "\n".join(r.line() for r in results)
    out["live"] = "\n".join(r.line() for r in results if r.ok)
    out["errors"] = "\n".join(r.line() for r in results if not r.ok)
    out["landed"] = "\n".join(r.line() for r in results if r.settled)
    out["not_landed"] = "\n".join(r.line() for r in results if not r.settled)
    if not any(r.settled for r in results):
        out["error"] = "nothing was published: " + "; ".join(r.line() for r in results)
    return out


def _when(text: str) -> datetime | None:
    """The time he picked on the card (ISO, with its zone); empty means now."""
    if not text.strip():
        return None
    moment = datetime.fromisoformat(text.strip())
    return moment if moment.tzinfo else moment.astimezone()


def _missing(inputs: dict[str, str]) -> Asset:
    raise StudioError(f"there is no asset {inputs.get('asset_id', '')!r}")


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
            platforms=_planned_for(i),
            product_url=str(i.get("product_url", "")),
            angle=str(i.get("angle", "")),
            owner=str(i.get("owner", "")),
        )
        for i in raw
        if isinstance(i, dict)
    ]
    plan = studio.save_plan(inputs["brand"], inputs["title"], inputs.get("strategy", ""), items)
    return {"plan_id": plan.id, "plan": plan.describe(), "landed": f"plan {plan.id} saved"}


def _planned_for(item: dict[str, Any]) -> tuple[str, ...]:
    """Where a planned post goes: a reel always goes to YouTube too (his rule); YouTube takes
    no pictures, so the other formats keep the platforms they name."""
    named = tuple(str(p).lower() for p in item.get("platforms") or ("instagram", "facebook"))
    reel = str(item.get("format", "")).lower() in {"video", "reel"}
    return (*named, "youtube") if reel and "youtube" not in named else named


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
