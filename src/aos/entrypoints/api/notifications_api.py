"""Notifications over HTTP: what happened (the stored event log) and the rules for what reaches him.

The feed is the event log, newest first, each entry labelled with its workspace and the
filter groups it belongs to. The page keeps itself current from the live stream; this
document is what it reads on arrival and after each change.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from aos.domain.events.entry import LogEvent

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

NO_STORE = {"Cache-Control": "no-store"}
MAX_LIMIT = 300
DEFAULT_LIMIT = 100
CATEGORIES = ("tasks", "approvals", "development", "marketing", "videos", "alarms", "system")
DEVELOPMENT = {"engineer", "qa"}
MARKETING = {"manager"}
VIDEOS = {"producer"}
VIDEO_WORDS = ("video", "reel", "short")


def categories_of(event: LogEvent) -> list[str]:
    """The filter groups an event belongs to; it can be in several (a developer's task is both)."""
    kind = event.type.split(".", 1)[0]
    found: list[str] = []
    if kind in {"task", "agent"}:
        found.append("tasks")
    if kind == "approval":
        found.append("approvals")
    if kind == "alarm":
        found.append("alarms")
    if kind in {"system", "project"}:
        found.append("system")
    if kind in {"task", "agent", "approval"}:
        if event.member in DEVELOPMENT:
            found.append("development")
        if event.member in MARKETING:
            found.append("marketing")
        said = " ".join(str(v) for v in event.data.values()).lower()
        if event.member in VIDEOS or any(w in said for w in VIDEO_WORDS):
            found.append("videos")
    return found


def feed_of(runtime: Runtime, limit: int = DEFAULT_LIMIT) -> dict[str, Any]:
    bus = getattr(runtime, "bus", None)
    team = getattr(runtime, "team", None)
    names = {p.key: p.name for p in runtime.projects.all()}
    people = {m.key: m.name for m in (team.members if team else [])}
    events = bus.newest(max(1, min(limit, MAX_LIMIT))) if bus else []
    items = [
        {
            **e.as_json(),
            "categories": categories_of(e),
            "workspace": names.get(e.project, e.project),
            "member_name": people.get(e.member, e.member),
        }
        for e in sorted(events, key=lambda e: e.id, reverse=True)
    ]
    policy = runtime.settings.notifications
    tally = runtime.notifier.tally
    return {
        "items": items,
        "last_id": int(bus.last_id()) if bus else 0,
        "categories": list(CATEGORIES),
        "policy": {
            "daily_budget": policy.daily_budget,
            "quiet_hours": policy.quiet_hours,
            "blackouts": list(policy.blackouts),
            "keys": {
                "daily_budget": "notifications.daily_budget",
                "quiet_hours": "notifications.quiet_hours",
                "blackouts": "notifications.blackouts",
            },
        },
        "today": {
            "delivered": tally.delivered,
            "held": tally.deferred,
            "batched": tally.batched,
            "duplicates": tally.suppressed_duplicate,
            "failed": tally.failed,
            "still_held": runtime.notifier.pending,
        },
        "zone": getattr(runtime.zone, "key", "UTC"),
    }


def register_notifications_api(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/notifications")
    def notifications(limit: int = DEFAULT_LIMIT) -> JSONResponse:
        return JSONResponse(feed_of(runtime, limit), headers=NO_STORE)
