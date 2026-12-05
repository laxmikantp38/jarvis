"""The command bar's path in: free text through the same intake a phone message takes.

Intake reads the workspace from the words, asks "Which workspace?" when it is unclear and
knows every command (approve, pause, status and the rest), so nothing typed or spoken here
skips any of that. Only this interface itself may send it, as for every change.
"""

from __future__ import annotations

import logging
from functools import partial
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from aos.app.intake.activity import logged_channel
from aos.common.timeutil import utc_now
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.ports.channel import InboundMessage

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)

CHANNEL = "local-ui"
LOGGED_AS = frozenset({"voice-app"})
"""Clients that use this path but are named in the activity log as themselves."""
NO_STORE = {"Cache-Control": "no-store"}


def _job_ids(runtime: Runtime) -> set[str]:
    team = getattr(runtime, "team", None)
    return {j.id for j in team.wiring.jobs.recent(20)} if team is not None else set()


def _conversation(runtime: Runtime) -> Any:
    return getattr(getattr(getattr(runtime, "team", None), "wiring", None), "conversation", None)


def _top(runtime: Runtime, thread: str) -> int:
    conversation = _conversation(runtime)
    return conversation.repo.top_id(thread) if conversation is not None else 0


def _drew_cards(runtime: Runtime, top: int, thread: str) -> bool:
    """Whether the thread gained an approval card or suggestion chips while this was handled."""
    conversation = _conversation(runtime)
    if conversation is None:
        return False
    added = conversation.repo.between(thread, top, 20)
    return any(m.kind != "text" for m in added)


def run_command(
    runtime: Runtime, said: str, *, voice: bool = False, member: str = "", via: str = ""
) -> dict[str, Any]:
    """Hand the text to intake; return what it answered and the job it started, if any.

    `member` is whose thread the owner has open: commands behave as ever, free text goes to
    that member with their own thread as context.
    """
    before = _job_ids(runtime)
    thread = member or "chief"
    top = _top(runtime, thread)
    lines: list[str] = []
    message = InboundMessage(
        channel=CHANNEL,
        external_id=uuid4().hex,
        sender="owner",
        text=said,
        received_at=utc_now(),
        voice=voice,
        member=member,
    )
    label = logged_channel.set(via if via in LOGGED_AS else "")
    try:
        runtime.intake.handle(message, lines.append)
    finally:
        logged_channel.reset(label)
    started = sorted(_job_ids(runtime) - before)
    if _drew_cards(runtime, top, thread):  # cards and chips are in the thread already
        lines = []
    return {"ok": True, "lines": lines, "job": started[0] if started else ""}


def register_command_api(app: FastAPI, runtime: Runtime) -> None:
    @app.post("/api/command", dependencies=[Depends(local_only(runtime))])
    async def command(http: HttpRequest) -> JSONResponse:
        asked = await json_body(http)
        said = text(asked, "text").strip()
        if not said:
            raise HTTPException(400, "say something")
        member = text(asked, "member").strip().lower()
        if member and (team := getattr(runtime, "team", None)) is not None:
            found = team.member(member)
            if found is None:
                raise HTTPException(404, "no such member")
            member = "" if found.key == "chief" else found.key
        try:
            body = await run_in_threadpool(
                partial(
                    run_command,
                    runtime,
                    said,
                    voice=asked.get("voice") is True,
                    member=member,
                    via=text(asked, "channel").strip(),
                )
            )
        except Exception:
            log.exception("command failed: %s", said[:80])
            return JSONResponse(
                {"ok": False, "message": "That command could not be carried out."},
                status_code=500,
            )
        return JSONResponse(body, headers=NO_STORE)
