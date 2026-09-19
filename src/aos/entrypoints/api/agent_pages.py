"""What the agent can do, what it is waiting on, and what it has already done.

This is the page that makes the permission model real rather than a claim in a
document. Every tool and its level, every approval still open, every action
taken and who authorised it.

L3 approvals are granted here and nowhere else (AD-7, FR-40).
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from datetime import datetime
from html import escape
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi import Request as HttpRequest
from fastapi.responses import HTMLResponse, RedirectResponse

from aos.domain.execution.approval import ApprovalError, Channel, Outcome, Request
from aos.domain.execution.permission import Level
from aos.entrypoints.api.render import Chrome, empty, instrument, kv, page, table

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

_STRIPE = {Level.OBSERVE: "ok", Level.SAFE: "ok", Level.APPROVAL: "warn", Level.HIGH_RISK: "crit"}


def register_agent_pages(app: FastAPI, runtime: Runtime, chrome: Callable[[], Chrome]) -> None:
    @app.get("/agent", response_class=HTMLResponse)
    def agent() -> str:
        now = runtime.clock.now_utc()
        pending = [
            request
            for request in runtime.executor.approvals.pending()
            if request.status(now) is Outcome.PENDING
        ]

        waiting = (
            instrument(
                "Waiting on you",
                "".join(_approval_form(request, now) for request in pending),
                stripe="warn",
                pill=f"{len(pending)}",
            )
            if pending
            else instrument(
                "Waiting on you",
                empty("Nothing pending", "Approvals appear here and can be granted from here."),
                stripe="ok",
            )
        )

        recent = runtime.executor.actions.recent(25)
        history = (
            table(
                ["When", "Tool", "Level", "Result", "Detail", "Authorised by"],
                [
                    [
                        action.finished_at.astimezone(runtime.zone).strftime("%d %b %H:%M"),
                        action.tool,
                        f"L{action.level.value}",
                        action.result.value,
                        action.error or ", ".join(action.landed) or "-",
                        action.approved_by.value if action.approved_by else "not required",
                    ]
                    for action in recent
                ],
            )
            if recent
            else empty(
                "Nothing done yet", "Every action will be recorded here, including failures."
            )
        )

        return page(
            chrome(),
            "/agent",
            "Agent",
            "What it can do, what it is asking, and everything it has done.",
            '<div class="grid">'
            + waiting
            + instrument("Everything it has done", history)
            + _capabilities(runtime)
            + "</div>",
        )

    @app.post("/agent/decide")
    async def decide(http: HttpRequest) -> RedirectResponse:
        """The only place an L3 approval can be granted.

        The body is read directly rather than through `Form(...)`, which would
        pull in python-multipart for a two-field urlencoded post. Starlette
        parses that shape on its own.
        """
        submitted = await http.form()
        request_id = str(submitted.get("request_id", ""))
        verdict = str(submitted.get("verdict", ""))

        # An expired or already-decided request is not an error worth a page:
        # the redirect re-renders whatever is actually true now.
        with suppress(ApprovalError):
            runtime.executor.decide(request_id, granted=verdict == "approve", via=Channel.LOCAL_UI)
        return RedirectResponse("/agent", status_code=303)


def _approval_form(request: Request, now: datetime) -> str:
    left = int((request.expires_at - now).total_seconds() // 60)
    prompt = escape(request.prompt()).replace("\n", "<br>")
    return (
        f'<form method="post" action="/agent/decide" style="margin:0 0 14px">'
        f'<input type="hidden" name="request_id" value="{escape(request.id)}">'
        f'<div class="sub" style="margin-bottom:6px">{prompt}<br>'
        f"<b>{left} minutes left</b></div>"
        f'<button name="verdict" value="approve">Approve</button> '
        f'<button name="verdict" value="deny">Refuse</button>'
        f"</form>"
    )


def _capabilities(runtime: Runtime) -> str:
    specs = runtime.executor.registry.all()
    by_level: dict[Level, list[str]] = {}
    for spec in specs:
        by_level.setdefault(spec.level, []).append(spec.describe())

    panels = []
    for level in sorted(by_level, reverse=True):
        panels.append(
            instrument(
                f"L{level.value} - {level.describe()}",
                "".join(kv(line.split()[0], line.split("  ", 2)[-1]) for line in by_level[level]),
                stripe=_STRIPE[level],
                pill="needs approval" if level.needs_approval else "",
            )
        )
    return "".join(panels)
