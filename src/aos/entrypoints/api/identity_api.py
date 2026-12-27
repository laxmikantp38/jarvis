"""Settings > People and voices: who has enrolled, enrolling, testing and forgetting.

GET    /api/identity                    -> status, the people (never their templates)
GET    /api/identity/camera             -> {on, wanted, problem}
GET    /api/identity/camera/picture     what the camera sees now (JPEG); 204 when nothing
POST   /api/identity/camera             {on: bool}: the camera icon
POST   /api/identity/enrol              {name, role, consent: {given_by, version, voice, face}}
POST   /api/identity/enrol/phrase       records one phrase from the service's own microphone
POST   /api/identity/enrol/face         takes one picture, where there is a camera
POST   /api/identity/enrol/finish | /api/identity/enrol/cancel
POST   /api/identity/test               records one phrase and says who it sounds like
POST   /api/identity/people/{id}/rename {name}
POST   /api/identity/people/{id}/note   {note}: the owner's words; it changes no permission
POST   /api/identity/people/{id}/withdraw {kind: voice | face}
DELETE /api/identity/people/{id}
DELETE /api/identity                    {confirm: "delete all"}: also when the store is locked

Reads need this computer's own address, changes also this interface's origin, like an L3
decision. No route takes a recording or a picture: they come from this computer's devices only.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from functools import cache
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

from aos.domain.identity.decision import Identity
from aos.domain.identity.people import (
    CONSENT_TEXT,
    CONSENT_VERSION,
    NO_LIVENESS,
    STATEMENT,
    IdentityRefused,
    People,
    Profile,
    Role,
)
from aos.entrypoints.api.guard import json_body, local_host, local_only, text
from aos.entrypoints.service.identity_wiring import (
    IdentityParts,
    identity_for,
    microphone_problem,
)
from aos.ports.identity import StoreLocked

if TYPE_CHECKING:
    from aos.entrypoints.service.wiring import Runtime

NO_STORE = {"Cache-Control": "no-store"}
CONFIRM_ALL = "delete all"
LOCKED = 423


def _person(parts: IdentityParts, profile: Profile) -> dict[str, Any]:
    seen = parts.engine.last_seen.get(profile.id)
    consent = profile.consent
    return {
        "id": profile.id,
        "name": profile.name,
        "role": profile.role.value,
        "voice": profile.voice is not None,
        "face": profile.face is not None,
        "outdated": profile.voice is not None
        and profile.voice.model != parts.engine.voice.model,
        "consent": {
            "given_by": consent.given_by,
            "at": consent.at.isoformat(),
            "version": consent.version,
            "voice": consent.voice,
            "face": consent.face,
        },
        "enrolled_at": profile.enrolled_at.isoformat(),
        "last_recognised": seen.isoformat() if seen else None,
        "note": profile.note,
    }


def overview(parts: IdentityParts, guard_private: bool, face_on: bool) -> dict[str, Any]:
    engine = parts.engine
    problem, people = "", People()
    try:
        people = engine.people()
    except StoreLocked as locked:
        problem = str(locked)
    return {
        "statement": STATEMENT,
        "locked": bool(problem),
        "problem": problem,
        "people": [_person(parts, p) for p in people.profiles],
        "deleted": len(people.deletions),
        "roles": [r.value for r in Role],
        "guard_private": guard_private,
        "guard_ready": people.owner() is not None,
        "microphone": parts.tap.problem(),
        "recording": parts.tap.recording,
        "camera_on": engine.camera.on,
        "voice": {"model_installed": engine.voice.installed()},
        "face": {
            "state": "ready" if face_on and engine.camera.available() else "not available",
            "note": NO_LIVENESS,
        },
        "consent": {
            "version": CONSENT_VERSION,
            "voice": CONSENT_TEXT.format(what="voice"),
            "face": CONSENT_TEXT.format(what="face"),
        },
        "enrolment": parts.enrolment.state(),
    }


def answer_of(who: Identity) -> dict[str, Any]:
    return {
        "status": who.status.value,
        "name": who.name,
        "role": who.role,
        "confidence": who.confidence,
        "authorises": who.authorises,
        "evidence": [
            {
                "kind": e.kind,
                "status": e.status.value,
                "name": e.name,
                "confidence": e.confidence,
                "score": e.score,
            }
            for e in who.evidence
        ],
    }


def try_voice(parts: IdentityParts) -> Identity:
    """One phrase, compared and forgotten."""
    if parts.enrolment.state() is not None:
        raise IdentityRefused("Finish or cancel the enrolment first.")
    blocked = parts.tap.problem()
    if blocked:
        raise IdentityRefused(blocked)
    pcm = parts.tap.record()
    if not pcm:
        raise IdentityRefused("No sound arrived from the microphone.")
    camera = parts.engine.camera
    try:
        return parts.engine.identify(pcm, frame=camera.frame() if camera.available() else None)
    finally:
        parts.engine.release()


async def _do(work: Callable[[], Any]) -> Any:
    try:
        return await run_in_threadpool(work)
    except IdentityRefused as refused:
        raise HTTPException(409, str(refused)) from refused
    except StoreLocked as locked:
        raise HTTPException(LOCKED, str(locked)) from locked


def register_identity_api(
    app: FastAPI, runtime: Runtime, parts: IdentityParts | None = None
) -> None:
    @cache
    def made() -> IdentityParts:
        """Built at the first request, so the page costs nothing until it is opened."""
        found = parts or identity_for(runtime.settings)
        found.tap.why_not = microphone_problem(
            lambda: runtime.voice_live.snapshot()  # noqa: PLW0108 - looked up when asked
        )
        return found

    read, write = [Depends(local_host(runtime))], [Depends(local_only(runtime))]

    def camera_state() -> dict[str, Any]:
        state = {"on": False, "wanted": False, "problem": "", **runtime.voice_live.camera()}
        return {**state, "on": bool(state["on"]) or made().engine.camera.on}

    async def current(message: str = "") -> JSONResponse:
        body = await run_in_threadpool(
            lambda: overview(
                made(), runtime.settings.identity.guard_private, runtime.settings.identity.face
            )
        )
        return JSONResponse({**body, "message": message}, headers=NO_STORE)

    @app.get("/api/identity", dependencies=read)
    async def identity() -> JSONResponse:
        return await current()

    @app.get("/api/identity/camera", dependencies=read)
    async def camera() -> JSONResponse:
        """The top bar's camera chip: whether the camera is open right now."""
        return JSONResponse(await run_in_threadpool(camera_state), headers=NO_STORE)

    @app.get("/api/identity/camera/picture", dependencies=read)
    async def picture(watched: bool = False) -> Response:
        """For the office page on this computer only: no other site may embed it."""
        jpeg = await run_in_threadpool(runtime.voice_live.picture, watched)
        headers = {**NO_STORE, "Cross-Origin-Resource-Policy": "same-origin"}
        if not jpeg:
            return Response(status_code=204, headers=headers)
        return Response(jpeg, media_type="image/jpeg", headers=headers)

    @app.post("/api/identity/camera", dependencies=write)
    async def set_camera(http: HttpRequest) -> JSONResponse:
        on = (await json_body(http)).get("on")
        if not isinstance(on, bool):
            raise HTTPException(400, "send on: true or false")
        if not await run_in_threadpool(runtime.voice_live.set_camera, on):
            raise HTTPException(409, "The voice is not running, so the camera cannot be changed.")
        return JSONResponse(await run_in_threadpool(camera_state), headers=NO_STORE)

    _register_enrolment(app, made, write, current)

    @app.post("/api/identity/test", dependencies=write)
    async def test() -> JSONResponse:
        who = await _do(lambda: try_voice(made()))
        return JSONResponse(answer_of(who), headers=NO_STORE)

    @app.post("/api/identity/people/{profile_id}/{verb}", dependencies=write)
    async def edit(profile_id: str, verb: str, http: HttpRequest) -> JSONResponse:
        sent = await json_body(http)
        verbs: dict[str, Callable[[], None]] = {
            "rename": lambda: made().engine.rename(profile_id, text(sent, "name")),
            "note": lambda: made().engine.set_note(profile_id, text(sent, "note")),
            "withdraw": lambda: made().engine.withdraw(profile_id, text(sent, "kind")),
        }
        if verb not in verbs:
            raise HTTPException(404)
        await _do(verbs[verb])
        return await current("Saved.")

    @app.delete("/api/identity/people/{profile_id}", dependencies=write)
    async def delete(profile_id: str) -> JSONResponse:
        await _do(lambda: made().engine.delete(profile_id))
        return await current("Deleted. The templates are gone.")

    @app.delete("/api/identity", dependencies=write)
    async def delete_all(http: HttpRequest) -> JSONResponse:
        if text(await json_body(http), "confirm") != CONFIRM_ALL:
            raise HTTPException(400, f'send confirm: "{CONFIRM_ALL}"')
        made().enrolment.cancel()
        await _do(made().engine.delete_all)
        return await current("Everyone was deleted. The templates are gone.")


def _register_enrolment(
    app: FastAPI,
    made: Callable[[], IdentityParts],
    write: list[Any],
    current: Callable[[str], Awaitable[JSONResponse]],
) -> None:
    @app.post("/api/identity/enrol", dependencies=write)
    async def begin(http: HttpRequest) -> JSONResponse:
        sent = await json_body(http)
        consent = sent.get("consent")
        if not isinstance(consent, dict):
            raise HTTPException(400, "consent is required")
        await _do(lambda: made().enrolment.begin(text(sent, "name"), text(sent, "role"), consent))
        return await current("Ready. Read each phrase aloud.")

    @app.post("/api/identity/enrol/{step}", dependencies=write)
    async def step(step: str) -> JSONResponse:
        steps: dict[str, tuple[Callable[[], None], str]] = {
            "phrase": (made().enrolment.phrase, "Good. That phrase was kept as numbers only."),
            "face": (made().enrolment.look, "Good."),
            "finish": (made().enrolment.finish, "Enrolled."),
            "cancel": (made().enrolment.cancel, "Cancelled. Nothing was kept."),
        }
        if step not in steps:
            raise HTTPException(404)
        work, said = steps[step]
        await _do(work)
        return await current(said)
