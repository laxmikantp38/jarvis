"""One light read for the chat's member picker: who posted last, and who is busy answering."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from aos.entrypoints.api.guard import local_host

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime


def live_of(runtime: Runtime) -> dict[str, Any]:
    """Per member: the newest message (id and who said it) and whether a chat job is running."""
    team = getattr(runtime, "team", None)
    conversation = getattr(getattr(team, "wiring", None), "conversation", None)
    if team is None or conversation is None:
        return {"members": {}}
    working = {
        j.member
        for j in team.wiring.jobs.recent(30)
        if j.status.is_in_flight and not j.parent and conversation.repo.for_job(j.id) is not None
    }
    found: dict[str, Any] = {}
    for member in team.members:
        last = conversation.repo.last(member.key)
        found[member.key] = {
            "last": last.id if last else 0,
            "speaker": ("you" if last.speaker == "owner" else member.key) if last else "",
            "busy": member.key in working,
        }
    return {"members": found}


def register_conversation_live(app: FastAPI, runtime: Runtime) -> None:
    @app.get("/api/conversation/live", dependencies=[Depends(local_host(runtime))])
    def live() -> JSONResponse:
        return JSONResponse(live_of(runtime), headers={"Cache-Control": "no-store"})
