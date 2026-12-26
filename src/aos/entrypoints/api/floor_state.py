"""Shared pieces of the office's live data: the machine, members, approvals and usage.

Read-only and cheap: every value comes from memory or a bounded query.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.domain.execution.approval import Outcome

if TYPE_CHECKING:
    from aos.app.team.team import Team
    from aos.entrypoints.service.wiring import Runtime


log = logging.getLogger(__name__)


def _machine() -> dict[str, float]:
    """Live diagnostics for the deck. cpu_percent(None) is the load since the last poll."""
    disk = psutil.disk_usage(Path.home().anchor or "/")
    return {
        "cpu": float(psutil.cpu_percent(interval=None)),
        "memory": float(psutil.virtual_memory().percent),
        "disk": float(disk.percent),
        "uptime_hours": round((time.time() - float(psutil.boot_time())) / 3600, 1),
    }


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
    shown = getattr(team, "states", None)
    states = shown() if callable(shown) else {}
    enabled = getattr(team, "enabled", None)
    for member in team.members:
        here = team.presence.presence(member.key)
        state = states.get(member.key, here.state)
        found.append(
            {
                "key": member.key,
                "name": member.name,
                "title": member.title,
                "seat": member.seat.value,
                "colour": member.colour,
                "initials": member.initials,
                "state": state.value,
                "enabled": enabled(member.key) if callable(enabled) else True,
                "doing": here.doing[:140],
                "for": _ago(here.since, now) if here.since else "",
                "today": here.jobs_today,
            }
        )
    return found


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


def _ago(moment: datetime, now: datetime) -> str:
    seconds = max(0, int((now - moment).total_seconds()))
    if seconds < 60:  # noqa: PLR2004 - a minute
        return f"{seconds}s"
    if seconds < 3600:  # noqa: PLR2004 - an hour
        return f"{seconds // 60}m"
    if seconds < 86400:  # noqa: PLR2004 - a day
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"
