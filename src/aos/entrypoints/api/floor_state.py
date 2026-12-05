"""The office as one JSON document, for the page to poll.

Read-only and cheap: every value comes from memory or a bounded query, so a
tab left open all day costs a handful of small reads every two seconds.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.common.timeutil import utc_now
from aos.domain.execution.approval import Outcome

if TYPE_CHECKING:
    from aos.app.team.team import Team
    from aos.entrypoints.service.wiring import Runtime


log = logging.getLogger(__name__)


def state_of(runtime: Runtime, selected: str) -> dict[str, Any]:
    now = utc_now()
    team: Team | None = getattr(runtime, "team", None)
    body: dict[str, Any] = {
        "name": runtime.settings.agent_name,
        "now": now.astimezone(runtime.zone).strftime("%a %d %b, %H:%M:%S"),
        "approvals": _approvals(runtime, now),
        "members": [],
        "jobs": [],
        "activity": [],
        "talk": [],
        "assets": [],
        "ready": False,
        "usage": {"calls": 0, "tokens": 0, "cost_usd": 0.0},
        "machine": _machine(),
        "model": runtime.settings.model.model,
    }
    if team is None:
        return body
    body["members"] = _members(team, now)
    body["jobs"] = _jobs(team, runtime, now)
    body["activity"] = [
        {
            "at": e.at.astimezone(runtime.zone).strftime("%H:%M:%S"),
            "member": e.member,
            "kind": e.kind,
            "detail": e.detail[:160],
        }
        for e in team.presence.events(40)
    ]
    who = team.member(selected)
    if who is not None:
        body["talk"] = [
            {
                "at": line.at.astimezone(runtime.zone).strftime("%H:%M"),
                "speaker": line.speaker,
                "text": line.text,
                "job": line.job_id,
            }
            for line in team.talk_lines(who.key)
        ]
    body["assets"] = _assets(runtime)
    body["studio"] = _studio(runtime)
    body["plan"] = _plan(runtime)
    body["ready"] = _model_ready(runtime, team)
    body["usage"] = _usage(runtime)
    return body


def _machine() -> dict[str, float]:
    """Live diagnostics for the deck. cpu_percent(None) is the load since the last poll."""
    disk = psutil.disk_usage(Path.home().anchor or "/")
    return {
        "cpu": float(psutil.cpu_percent(interval=None)),
        "memory": float(psutil.virtual_memory().percent),
        "disk": float(disk.percent),
        "uptime_hours": round((time.time() - float(psutil.boot_time())) / 3600, 1),
    }


def _model_ready(runtime: Runtime, team: Team) -> bool:
    """Ready when the global model is, or any employee's list has a rung with a key."""
    if runtime.settings.model.model != "" and getattr(team.wiring.talk, "ready", True):
        return True
    ai = getattr(runtime, "ai", None)
    if ai is None:
        return False
    try:
        return any(ai.has_key(rung.provider) for m in team.members for rung in ai.ladder(m.key))
    except Exception:
        log.warning("could not check the employees' model lists", exc_info=True)
        return False


def _usage(runtime: Runtime) -> dict[str, Any]:
    """Today's calls, tokens and cost. A ledger problem never blanks the office."""
    try:
        total = runtime.usage.totals()
    except Exception:
        log.warning("could not read today's model usage", exc_info=True)
        return {"calls": 0, "tokens": 0, "cost_usd": 0.0}
    return {"calls": total.calls, "tokens": total.tokens, "cost_usd": round(total.cost_usd, 6)}


def _members(team: Team, now: datetime) -> list[dict[str, Any]]:
    found = []
    for member in team.members:
        here = team.presence.presence(member.key)
        found.append(
            {
                "key": member.key,
                "name": member.name,
                "title": member.title,
                "seat": member.seat.value,
                "colour": member.colour,
                "initials": member.initials,
                "state": here.state.value,
                "doing": here.doing[:140],
                "for": _ago(here.since, now) if here.since else "",
                "today": here.jobs_today,
            }
        )
    return found


def _jobs(team: Team, runtime: Runtime, now: datetime) -> list[dict[str, Any]]:
    return [
        {
            "id": job.id,
            "member": job.member,
            "title": job.title,
            "status": job.status.value,
            "age": _ago(job.created_at, now),
            "doing": job.doing[:140],
            "result": job.result[:600],
            "parent": job.parent,
            "project": job.project,
            "priority": job.priority.value,
            "deadline": job.deadline.astimezone(runtime.zone).strftime("%d %b %H:%M")
            if job.deadline
            else "",
            "overdue": job.is_overdue(now),
            "attempt": job.attempt,
            "retry_of": job.retry_of,
            "depends_on": list(job.depends_on),
            "expected_output": job.expected_output[:200],
        }
        for job in team.board(25)
    ]


def _approvals(runtime: Runtime, now: datetime) -> list[dict[str, Any]]:
    return [
        {
            "id": r.id,
            "action": r.action,
            "target": r.target,
            "level": r.level.value,
            "consequences": r.consequences,
            "left": int((r.expires_at - now).total_seconds() // 60),
            "tool": r.tool,
        }
        for r in runtime.executor.approvals.pending()
        if r.status(now) is Outcome.PENDING
    ]


def _assets(runtime: Runtime) -> list[dict[str, Any]]:
    studio = getattr(runtime, "studio", None)
    if studio is None:
        return []
    return [
        {
            "id": a.id,
            "brand": a.brand,
            "kind": a.kind.value,
            "status": a.status.value,
            "url": f"/media/{a.path}",
            "title": a.product_title or a.title,
            "caption": a.caption[:300],
            "live": {p: u.split("|")[0] for p, u in a.published.items()},
        }
        for a in studio.assets.recent(12)
    ]


def _studio(runtime: Runtime) -> dict[str, Any]:
    studio = runtime.studio
    animator = studio.makers.animator
    return {
        "animator": animator.name if animator is not None and animator.available else "",
        "connected": {key: studio.platforms_for(key) for key in studio.brands},
    }


def _ago(moment: datetime, now: datetime) -> str:
    seconds = max(0, int((now - moment).total_seconds()))
    if seconds < 60:  # noqa: PLR2004 - a minute
        return f"{seconds}s"
    if seconds < 3600:  # noqa: PLR2004 - an hour
        return f"{seconds // 60}m"
    if seconds < 86400:  # noqa: PLR2004 - a day
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


def _plan(runtime: Runtime) -> dict[str, Any]:
    """The latest plan, for the manager's whiteboard."""
    plans = runtime.studio.plans.recent(1)
    if not plans:
        return {}
    plan = plans[0]
    return {
        "title": plan.title,
        "brand": plan.brand,
        "items": [
            {
                "day": item.day.strftime("%a"),
                "format": item.format,
                "angle": item.angle,
                "done": item.status != "planned" or bool(item.asset_id),
            }
            for item in plan.items[:6]
        ],
    }
