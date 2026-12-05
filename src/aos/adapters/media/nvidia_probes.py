"""Cheap live checks of each NVIDIA capability, for the capability report.

None of these generates anything. Speech asks the service for its own
configuration, vision asks whether the model is in the key's catalogue, and
video sends an empty request: a 404 means the key has no such endpoint, while a
validation error means it exists and the key may use it.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable

from aos.adapters.media import ffmpeg_tools
from aos.adapters.media.hosted import call
from aos.adapters.media.nvidia_cosmos import URL as COSMOS_URL
from aos.adapters.media.nvidia_cosmos import https_exchange as cosmos_exchange
from aos.adapters.media.nvidia_speech import SpeechBackend
from aos.adapters.media.nvidia_vision import MODEL as VISION_MODEL
from aos.ports.media import MediaError, ProbeOutcome

log = logging.getLogger(__name__)

MODELS_URL = "https://integrate.api.nvidia.com/v1/models"
NO_KEY = ProbeOutcome(ok=False, why="no NVIDIA key is stored")
TIMEOUT = 30.0
HTTP_OK, HTTP_BAD_REQUEST, HTTP_UNPROCESSABLE = 200, 400, 422
HTTP_UNAUTHORISED, HTTP_FORBIDDEN, HTTP_NOT_FOUND = 401, 403, 404

type Get = Callable[[str, dict[str, str], float], bytes]
type Exchange = Callable[
    [str, dict[str, str], bytes | None, float], tuple[int, dict[str, str], bytes]
]


class NvidiaProbes:
    def __init__(  # noqa: PLR0913, PLR0917 - each probe is one optional collaborator
        self,
        key: Callable[[], str],
        speech: SpeechBackend,
        get: Get | None = None,
        exchange: Exchange | None = None,
        whisper_down: Callable[[], bool] = lambda: False,
        eleven: Callable[[], ProbeOutcome] | None = None,
        paused: Callable[[], bool] = lambda: False,
    ) -> None:
        self._eleven = eleven
        self._paused = paused
        self._whisper_down = whisper_down
        self._key = key
        self._speech = speech
        self._get = get or (lambda url, headers, timeout: call(url, headers, None, timeout))
        self._exchange = exchange or cosmos_exchange

    def tts(self) -> ProbeOutcome:
        """Text to speech works if either engine answers; both are reported."""
        magpie = self._speech_check(("tts",))
        if self._eleven is None:
            return magpie
        primary = self._eleven()
        paused = "; paused for now after a refusal" if primary.ok and self._paused() else ""
        why = f"elevenlabs: {primary.why}{paused}; magpie: {magpie.why}"
        return ProbeOutcome(ok=primary.ok or magpie.ok, why=why[:300])

    def asr(self) -> ProbeOutcome:
        return self._speech_check(("parakeet", "whisper"))

    def vision(self) -> ProbeOutcome:
        key = self._key()
        if not key:
            return NO_KEY
        try:
            raw = self._get(MODELS_URL, {"Authorization": f"Bearer {key}"}, TIMEOUT)
            listed = {m.get("id") for m in json.loads(raw).get("data", []) if isinstance(m, dict)}
        except (MediaError, ValueError, AttributeError) as failure:
            return ProbeOutcome(ok=False, why=str(failure).replace(key, "[hidden]")[:200])
        if VISION_MODEL in listed:
            return ProbeOutcome(ok=True, why="the model is in this key's catalogue")
        return ProbeOutcome(ok=False, why="the model is not in this key's catalogue")

    def video(self) -> ProbeOutcome:
        key = self._key()
        if not key:
            return NO_KEY
        headers = {
            "Authorization": f"Bearer {key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        try:
            status, _, body = self._exchange(COSMOS_URL, headers, b"{}", TIMEOUT)
        except MediaError as failure:
            return ProbeOutcome(ok=False, why=str(failure).replace(key, "[hidden]")[:200])
        if status == HTTP_NOT_FOUND:
            return ProbeOutcome(ok=False, why="the Cosmos endpoint answers 404 for this key")
        if status in (HTTP_UNAUTHORISED, HTTP_FORBIDDEN):
            return ProbeOutcome(ok=False, why=f"the key is refused for Cosmos ({status})")
        if status in (HTTP_OK, HTTP_BAD_REQUEST, HTTP_UNPROCESSABLE):
            return ProbeOutcome(ok=True, why="the Cosmos endpoint answers for this key")
        text = body[:100].decode(errors="replace")
        return ProbeOutcome(ok=False, why=f"Cosmos answered {status}: {text}")

    def tools(self) -> ProbeOutcome:
        try:
            ffmpeg_tools.binary()
        except MediaError as failure:
            return ProbeOutcome(ok=False, why=str(failure))
        return ProbeOutcome(ok=True, why="ffmpeg is bundled, so templates render on this machine")

    def _speech_check(self, parts: tuple[str, ...]) -> ProbeOutcome:
        if not self._key():
            return NO_KEY
        notes: list[str] = []
        failed: list[str] = []
        for part in parts:
            try:
                notes.append(f"{part}: {self._speech.check(part)}")
            except MediaError as failure:
                failed.append(f"{part}: {failure}")
        if failed and len(failed) == len(parts):
            return ProbeOutcome(ok=False, why="; ".join(failed)[:300])
        if "whisper" in parts and self._whisper_down():
            failed.append("whisper: unavailable (NVIDIA side), skipped for now")
        return ProbeOutcome(ok=True, why="; ".join([*notes, *failed])[:300])
