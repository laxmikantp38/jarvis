"""Voice and the capability report over HTTP.

Everything that speaks or listens is POST, guarded to this interface's own origin,
and returns plain errors; none of it carries the NVIDIA key, which stays on the
server. A GET never starts a paid or slow call except the one cached daily voice list
and the cached capability probes.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from aos.app.voice.profile import Profile, ProfileError
from aos.app.voice.service import MAX_AUDIO_BYTES, MAX_SPEAK_CHARS
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.ports.media import MediaError

if TYPE_CHECKING:
    from aos.app.ai.capabilities import Capabilities
    from aos.app.voice.service import VoiceService
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)
NO_STORE = {"Cache-Control": "no-store"}
FORM_OVERHEAD = 64 * 1024


def _voice(runtime: Runtime) -> VoiceService:
    media = getattr(runtime, "media", None)
    if media is None:
        raise HTTPException(503, "Voice is not running.")
    service: VoiceService = media.voice
    return service


def _capabilities(runtime: Runtime) -> Capabilities:
    media = getattr(runtime, "media", None)
    if media is None:
        raise HTTPException(503, "The capability report is not running.")
    report: Capabilities = media.capabilities
    return report


def _member_voices(runtime: Runtime) -> dict[str, str]:
    """Each team member's own voice id from `[voice.members]`; empty when none are set."""
    voice = getattr(getattr(runtime, "settings", None), "voice", None)
    found = getattr(voice, "members", None)
    return {k: v for k, v in found.items() if v} if isinstance(found, dict) else {}


def _failure(failure: MediaError) -> JSONResponse:
    return JSONResponse({"ok": False, "message": str(failure)}, status_code=502, headers=NO_STORE)


def _profile_json(profile: Profile) -> dict[str, Any]:
    return {
        "hindi": profile.hindi,
        "english": profile.english,
        "rate": profile.rate,
        "spoken_replies": profile.spoken_replies,
        "eleven_english": profile.eleven_english,
        "eleven_hindi": profile.eleven_hindi,
        "pronounce": profile.pronounce,
    }


def voice_of(service: VoiceService) -> dict[str, Any]:
    """The saved profile and the real voices the server offers (a day's cache)."""
    body: dict[str, Any] = {
        "profile": _profile_json(service.profile()),
        "voices": [],
        "error": "",
        "eleven_voices": [],
        "eleven_error": "",
        "engine": service.engine_status(),
    }
    try:
        body["eleven_voices"] = [
            {"name": v.name, "label": v.label} for v in service.primary_voices()
        ]
    except MediaError as failure:
        body["eleven_error"] = str(failure)
    try:
        body["voices"] = [
            {"name": v.name, "language": v.language, "label": v.label} for v in service.voices()
        ]
    except MediaError as failure:
        body["error"] = str(failure)
    return body


def _wanted_profile(service: VoiceService, body: dict[str, Any]) -> Profile:
    saved = service.profile()
    try:
        rate = float(body.get("rate", saved.rate))
    except (TypeError, ValueError):
        raise ProfileError("the speaking rate must be a number") from None
    return Profile(
        hindi=text(body, "hindi") or saved.hindi,
        english=text(body, "english") or saved.english,
        rate=rate,
        spoken_replies=bool(body.get("spoken_replies", saved.spoken_replies)),
        eleven_english=str(body.get("eleven_english", saved.eleven_english) or ""),
        eleven_hindi=str(body.get("eleven_hindi", saved.eleven_hindi) or ""),
        pronounce=body.get("pronounce", saved.pronounce),
    )


async def _read_upload(http: HttpRequest) -> tuple[bytes, str, str]:
    """The recording, its file suffix and the language hint, after every size check."""
    declared = http.headers.get("content-length", "")
    if not declared.isdigit():
        raise HTTPException(411, "send the recording with a Content-Length")
    if int(declared) > MAX_AUDIO_BYTES + FORM_OVERHEAD:
        raise HTTPException(413, "the recording is too long")
    try:
        form = await http.form()
    except Exception as bad:  # a malformed multipart body is the client's mistake
        raise HTTPException(400, "expected a multipart recording") from bad
    try:
        upload = form.get("audio")
        if upload is None or isinstance(upload, str):
            raise HTTPException(400, "send the recording as the 'audio' part")
        if (upload.size or 0) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "the recording is too long")
        data = await upload.read()
        name = getattr(upload, "filename", "") or ""
        suffix = name[name.rfind(".") :] if "." in name else ".webm"
        language = str(form.get("language") or "")
    finally:
        await form.close()
    return data, suffix, language


def register_media_api(app: FastAPI, runtime: Runtime) -> None:
    guard = [Depends(local_only(runtime))]

    @app.get("/api/voice")
    async def voice() -> JSONResponse:
        body = await run_in_threadpool(voice_of, _voice(runtime))
        return JSONResponse(body, headers=NO_STORE)

    @app.get("/api/voice/profile")
    async def profile() -> JSONResponse:
        """The saved choice alone: no network, so the command bar can read it on every load."""
        body = {
            "profile": _profile_json(_voice(runtime).profile()),
            "members": _member_voices(runtime),
        }
        return JSONResponse(body, headers=NO_STORE)

    @app.post("/api/voice/profile", dependencies=guard)
    async def save_profile(http: HttpRequest) -> JSONResponse:
        service = _voice(runtime)
        try:
            saved = await run_in_threadpool(
                service.update_profile, _wanted_profile(service, await json_body(http))
            )
        except ProfileError as refusal:
            return JSONResponse({"ok": False, "message": str(refusal)}, status_code=400)
        return JSONResponse({"ok": True, "profile": _profile_json(saved)}, headers=NO_STORE)

    @app.post("/api/voice/speak", dependencies=guard)
    async def speak(http: HttpRequest) -> Response:
        body = await json_body(http)
        service = _voice(runtime)
        words, sample = text(body, "text").strip(), text(body, "sample").strip()
        if not words and not sample:
            raise HTTPException(400, "say what to speak")
        if len(words) > MAX_SPEAK_CHARS:
            raise HTTPException(413, f"keep it under {MAX_SPEAK_CHARS} characters")
        try:
            if words:
                path = await run_in_threadpool(service.speak, words, text(body, "voice"))
            else:
                path = await run_in_threadpool(service.sample, sample, text(body, "voice"))
        except MediaError as failure:
            return _failure(failure)
        return Response(path.read_bytes(), media_type="audio/wav", headers=NO_STORE)

    @app.post("/api/voice/transcribe", dependencies=guard)
    async def transcribe(http: HttpRequest) -> JSONResponse:
        service = _voice(runtime)
        data, suffix, language = await _read_upload(http)
        try:
            heard = await run_in_threadpool(service.transcribe, data, suffix, language)
        except MediaError as failure:
            return _failure(failure)
        return JSONResponse({"ok": True, "text": heard}, headers=NO_STORE)

    @app.get("/api/ai/capabilities")
    async def capabilities() -> JSONResponse:
        rows = await run_in_threadpool(_capabilities(runtime).report)
        return JSONResponse({"capabilities": [r.as_json() for r in rows]}, headers=NO_STORE)

    @app.post("/api/ai/capabilities/check", dependencies=guard)
    async def check_again() -> JSONResponse:
        rows = await run_in_threadpool(_capabilities(runtime).check_again)
        return JSONResponse(
            {"ok": True, "capabilities": [r.as_json() for r in rows]}, headers=NO_STORE
        )
