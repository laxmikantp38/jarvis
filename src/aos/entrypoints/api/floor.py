"""The team's live endpoints: the conversation and holding or approving work.

The page itself is the single-page app; this module only serves its JSON.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import FileResponse, JSONResponse

from aos.app.marketing.destinations import as_owner
from aos.app.system.power import OFF_LINE
from aos.app.team.conversation import TEAM
from aos.app.team.team import TeamError
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import ApprovalError, Channel
from aos.domain.marketing.asset import AssetStatus
from aos.domain.team.chat_brief import brief_of
from aos.entrypoints.api.guard import local_host, local_only, same_origin

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

STATIC = Path(__file__).parent / "static"
PERSON = re.compile(r"[a-z]+-(idle|working|thinking|waiting|blocked)\.png")
CACHE_A_DAY = {"Cache-Control": "public, max-age=86400"}
JOB_VERBS = ("pause", "resume", "cancel", "retry")


def register_floor(app: FastAPI, runtime: Runtime) -> None:  # noqa: PLR0915 - one handler per endpoint
    @app.get("/static/people/{name}")
    def people(name: str) -> FileResponse:
        # Only the cast, by exact shape: nothing else in the folder is served.
        if not PERSON.fullmatch(name):
            raise HTTPException(404)
        target = STATIC / "people" / name
        if not target.is_file():
            raise HTTPException(404)
        return FileResponse(target, media_type="image/png", headers=CACHE_A_DAY)

    @app.get("/api/talk")
    def conversation(member: str = "chief") -> JSONResponse:
        """Only the conversation with one member, for the command bar."""
        who = _team(runtime).member(member)
        if who is None:
            raise HTTPException(404, "no such member")
        tz = runtime.zone
        lines = _team(runtime).talk_lines(who.key)
        return JSONResponse(
            {
                "talk": [
                    {
                        "at": line.at.astimezone(tz).strftime("%H:%M"),
                        "speaker": line.speaker,
                        "text": line.text,
                        "job": line.job_id,
                    }
                    for line in lines
                ]
            }
        )

    @app.get("/api/conversation", dependencies=[Depends(local_host(runtime))])
    def stored_conversation(
        member: str = "chief", before: int | None = None, limit: int = 50
    ) -> JSONResponse:
        """The stored thread, oldest first; `before` walks back past it, archived messages too.

        `team` is every member's thread as one chat, each message with whose thread it is in.
        """
        team = _team(runtime)
        who = team.member(member)
        conversation = team.wiring.conversation
        if who is None and member != TEAM:
            raise HTTPException(404, "no such member")
        if conversation is None:
            raise HTTPException(503, "the conversation is not stored")
        if who is None:
            keys = [m.key for m in team.members]
            found, more, cursor = conversation.team_history(keys, before, limit)
        else:
            found, more, cursor = conversation.history(who.key, before, limit)
        tz = runtime.zone
        return JSONResponse(
            {
                "messages": [
                    {
                        "id": m.id,
                        "at": m.at.astimezone(tz).strftime("%H:%M"),
                        "day": m.at.astimezone(tz).strftime("%d %b"),
                        "speaker": "you" if m.speaker == "owner" else m.member,
                        "member": m.member,
                        "text": m.text,
                        "job": m.job_id,
                        "channel": m.channel,
                        "archived": m.archived,
                        "kind": m.kind,
                        "payload": m.payload,
                        **_brief(m),
                    }
                    for m in found
                ],
                "more": more,
                "cursor": cursor,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/conversation/new", dependencies=[Depends(local_only(runtime))])
    async def new_conversation(http: HttpRequest) -> JSONResponse:
        """Archive the thread so the next message starts fresh; nothing is deleted."""
        body = await _json(http)
        who = _team(runtime).member(str(body.get("member", "chief")))
        conversation = _team(runtime).wiring.conversation
        if who is None:
            raise HTTPException(404, "no such member")
        if conversation is None:
            raise HTTPException(503, "the conversation is not stored")
        return JSONResponse({"ok": True, "archived": conversation.new_conversation(who.key)})

    @app.post("/api/talk")
    async def talk(http: HttpRequest) -> JSONResponse:
        body = await _json(http)
        team = _team(runtime)
        text = str(body.get("text", "")).strip()
        if not text:
            raise HTTPException(400, "say something")
        system = getattr(runtime, "system", None)
        if system is not None and system.state.paused:  # no model call while switched off
            return JSONResponse({"ok": False, "message": OFF_LINE}, status_code=409)
        if (talking := getattr(runtime, "talking", None)) is not None:
            talking.heard("a message to the team")
        job = team.talk(str(body.get("member", "chief")), text, origin="local-ui")
        return JSONResponse({"job": job.id})

    @app.post("/api/jobs/{job_id}/{verb}")
    def job_action(job_id: str, verb: str, http: HttpRequest) -> JSONResponse:
        if verb not in JOB_VERBS:
            raise HTTPException(404)
        if not same_origin(
            http.headers.get("origin"),
            http.headers.get("referer"),
            http.headers.get("host"),
            runtime.settings.server.port,
        ):
            raise HTTPException(403, "Cross-site request refused.")
        try:
            job = getattr(_team(runtime), verb)(job_id)
        except TeamError as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, status_code=400)
        tail = " will stop after its current step" if _team(runtime).stopping(job.id) else ""
        return JSONResponse(
            {
                "ok": True,
                "job": job.id,
                "status": job.status.value,
                "message": f"{verb}: {job.id}{tail}",
            }
        )

    # Granting here counts as the local screen (L3 allowed), so a change from any
    # other origin must be refused - the same guard as /api/approvals.
    guarded = [Depends(local_only(runtime))]

    @app.post("/api/marketing/run")
    def run_marketing() -> JSONResponse:
        jobs = [
            getattr(j, "id", "") for j in runtime.autopilot.run(datetime.now(runtime.zone).date())
        ]
        return JSONResponse({"job": jobs[0] if jobs else "", "jobs": jobs})

    @app.post("/api/assets/{asset_id}/{verb}", dependencies=guarded)
    def asset_action(asset_id: str, verb: str) -> JSONResponse:
        try:
            return JSONResponse(_asset_action(runtime, asset_id, verb))
        except ApprovalError as refusal:  # a QA failure or gate refusal: say why, not a 500
            return JSONResponse({"ok": False, "message": str(refusal)}, status_code=422)

    @app.get("/media/{path:path}")
    def media(path: str) -> FileResponse:
        root = runtime.studio.root.resolve()
        target = (root / path).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise HTTPException(404)
        return FileResponse(target)


def _brief(message: Any) -> dict[str, str]:
    """A job's result in the chat gets a short human version, shown before "Details".

    The stored text is never changed."""
    if message.speaker == "owner" or message.kind != "text" or not message.job_id:
        return {}
    short = brief_of(message.text)
    return {"brief": short} if short else {}


def _team(runtime: Runtime) -> Any:
    team = getattr(runtime, "team", None)
    if team is None:
        raise HTTPException(503, "the team is not running")
    return team


async def _json(http: HttpRequest) -> dict[str, Any]:
    try:
        body = await http.json()
    except json.JSONDecodeError as bad:
        raise HTTPException(400, "expected JSON") from bad
    return body if isinstance(body, dict) else {}


def _asset_action(runtime: Runtime, asset_id: str, verb: str) -> dict[str, Any]:
    """Publishing from here still goes through the executor, so it is audited."""
    if verb == "reject":
        runtime.studio.reject(asset_id)
        return {"ok": True, "message": "Marked as not good enough."}
    if verb != "publish":
        raise HTTPException(404)
    found = runtime.studio.assets.get(asset_id)
    if found is not None and found.status is AssetStatus.PUBLISHED:
        where = ", ".join(found.published) or "a platform"
        return {
            "ok": False,
            "message": f"Already live on {where}; publishing again would post twice.",
        }
    # Partial: publishing again sends it only where it is missing; a platform it is already
    # live on answers "already published" from the idempotency key and is never sent twice.
    executor = runtime.executor
    inputs = {"asset_id": asset_id}
    connected = runtime.studio.platforms_for(found.brand) if found is not None else []
    live = found.published if found is not None else {}
    youtube = found is not None and "youtube" in connected and "youtube" not in live
    if youtube:  # YouTube needs his tap on Telegram: the others go now, YouTube gets a card
        now = [p for p in connected if p != "youtube" and p not in live]
        if not now:
            return {"ok": True, "message": _youtube_card(runtime, asset_id)}
        inputs["platforms"] = ",".join(now)
    spec = executor.registry.get("marketing.publish")
    approval_id = None
    if spec.level.needs_approval:
        try:
            request = executor.request("marketing.publish", inputs, target=asset_id)
        except ApprovalError as held:  # e.g. the post did not pass its check
            return {"ok": False, "message": f"Not published: {held}"}
        executor.decide(request.id, granted=True, via=Channel.LOCAL_UI)
        approval_id = request.id
    with as_owner():  # his own click: still through the guard, never a free pass
        outcome = executor.run(
            "marketing.publish", inputs, target=asset_id, approval_id=approval_id
        )
    done = isinstance(outcome, Action) and outcome.result is Result.SUCCEEDED
    message = outcome.describe()
    if youtube:
        message += " " + _youtube_card(runtime, asset_id)
    return {"ok": done, "message": message}


def _youtube_card(runtime: Runtime, asset_id: str) -> str:
    """Ask for YouTube on Telegram: the request goes out as a card with Approve YouTube."""
    try:
        runtime.executor.request(
            "marketing.publish", {"asset_id": asset_id, "platforms": "youtube"}, target=asset_id
        )
    except ApprovalError as held:
        return f"YouTube was not asked for: {held}"
    asset = runtime.studio.assets.get(asset_id)
    if asset is not None and "youtube" in asset.errors:  # asked now: no longer a failure
        errors = {k: v for k, v in asset.errors.items() if k != "youtube"}
        runtime.studio.assets.save(replace(asset, errors=errors))
    return "YouTube: the approval card is on Telegram; it uploads when you tap Approve there."
