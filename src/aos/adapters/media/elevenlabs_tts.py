"""ElevenLabs text to speech: the primary voice, with NVIDIA Magpie behind it.

Restricted keys can list voices and speak but cannot read the subscription or models,
so nothing here depends on those. The MP3 that comes back is converted to a WAV like every
other engine's output. A refused key or an exhausted quota raises a `lasting`
SpeechUnavailable so the chain can stop asking for a while; anything else is a plain error.
"""

from __future__ import annotations

import json
import logging
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aos.adapters.media.audio import mp3_to_wav
from aos.adapters.media.nvidia_cosmos import https_exchange
from aos.adapters.media.nvidia_speech import HINDI, language_of
from aos.ports.media import MediaError, ProbeOutcome, SpeechUnavailable, VoiceInfo

log = logging.getLogger(__name__)

API = "https://api.elevenlabs.io/v1"
DEFAULT_MODEL = "eleven_multilingual_v2"
DEFAULT_VOICE = "EXAVITQu4vr4xnSDxMaL"
"""Sarah, who speaks Hindi as well through the multilingual model."""
TIMEOUT = 20.0
LIST_TIMEOUT = 15.0
VOICE_CACHE_SECONDS = 24 * 3600
HTTP_OK, HTTP_UNAUTHORISED, HTTP_PAYMENT, HTTP_FORBIDDEN, HTTP_RATE = 200, 401, 402, 403, 429

type Exchange = Callable[
    [str, dict[str, str], bytes | None, float], tuple[int, dict[str, str], bytes]
]


@dataclass(frozen=True, slots=True)
class ElevenPick:
    english: str
    hindi: str
    model: str
    rate: float = 1.0


class ElevenLabsSpeech:
    """Implements Speech for the primary engine."""

    def __init__(
        self,
        key: Callable[[], str],
        picks: Callable[[], ElevenPick],
        cache_file: Path | None = None,
        exchange: Exchange | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._key = key
        self._picks = picks
        self._cache_file = cache_file
        self._exchange = exchange or https_exchange
        self._clock = clock
        self._listed: tuple[float, list[VoiceInfo]] | None = None

    @property
    def name(self) -> str:
        return "elevenlabs"

    @property
    def ready(self) -> bool:
        return bool(self._key())

    # --- speaking ---------------------------------------------------------------

    def speak(self, text: str, out: Path, voice: str = "") -> Path:
        if not text.strip():
            msg = "nothing to say"
            raise MediaError(msg)
        pick = self._picks()
        chosen = voice or (pick.hindi if language_of(text) == HINDI else pick.english)
        body = json.dumps({"text": text, "model_id": pick.model}).encode()
        audio = self._call(
            f"{API}/text-to-speech/{chosen or DEFAULT_VOICE}?output_format=mp3_44100_128",
            body,
            TIMEOUT,
            accept="audio/mpeg",
        )
        if not audio:
            msg = "elevenlabs returned no audio"
            raise MediaError(msg)
        with tempfile.TemporaryDirectory(prefix=".eleven-", ignore_cleanup_errors=True) as work:
            mp3 = Path(work) / "speech.mp3"
            mp3.write_bytes(audio)
            mp3_to_wav(mp3, out, pick.rate)
        return out

    # --- voices -----------------------------------------------------------------

    def voices(self) -> list[VoiceInfo]:
        """Every voice the key can use, cached for a day (memory and disk)."""
        now = self._clock()
        if self._listed and now - self._listed[0] < VOICE_CACHE_SECONDS:
            return list(self._listed[1])
        stored = self._read_cache()
        if stored and now - stored[0] < VOICE_CACHE_SECONDS:
            self._listed = stored
            return list(stored[1])
        try:
            found = self._fetch_voices()
        except MediaError:
            if stored:
                return list(stored[1])
            raise
        self._listed = (now, found)
        self._write_cache(now, found)
        return list(found)

    def probe(self) -> ProbeOutcome:
        """`GET /v1/voices`: free, and the one call a restricted key is always allowed."""
        if not self._key():
            return ProbeOutcome(ok=False, why="no ElevenLabs key is stored")
        try:
            found = self._fetch_voices()
        except MediaError as failure:
            return ProbeOutcome(ok=False, why=str(failure)[:200])
        return ProbeOutcome(ok=True, why=f"{len(found)} voices listed")

    def _fetch_voices(self) -> list[VoiceInfo]:
        raw = self._call(f"{API}/voices", None, LIST_TIMEOUT, accept="application/json")
        try:
            listed = json.loads(raw).get("voices", [])
            return sorted(
                (
                    VoiceInfo(str(v["voice_id"]), "multi", str(v.get("name") or v["voice_id"]))
                    for v in listed
                    if isinstance(v, dict) and "voice_id" in v
                ),
                key=lambda v: v.label.lower(),
            )
        except (ValueError, AttributeError, TypeError):
            msg = "elevenlabs answered with something other than a voice list"
            raise MediaError(msg) from None

    # --- the wire ----------------------------------------------------------------

    def _call(self, url: str, body: bytes | None, timeout: float, accept: str) -> bytes:
        key = self._key()
        if not key:
            msg = "no ElevenLabs key is stored"
            raise SpeechUnavailable(msg, lasting=True)
        headers = {"xi-api-key": key, "Accept": accept, "Content-Type": "application/json"}
        try:
            status, _, raw = self._exchange(url, headers, body, timeout)
        except MediaError as failure:
            raise MediaError(str(failure).replace(key, "[hidden]")) from None
        if status == HTTP_OK:
            return raw
        detail = raw[:200].decode(errors="replace").replace(key, "[hidden]")
        message = f"elevenlabs refused ({status}): {detail}"
        lasting = status in (HTTP_UNAUTHORISED, HTTP_FORBIDDEN, HTTP_PAYMENT) or (
            status == HTTP_RATE and "quota" in detail.lower()
        )
        raise SpeechUnavailable(message, lasting=lasting)

    def _read_cache(self) -> tuple[float, list[VoiceInfo]] | None:
        if self._cache_file is None or not self._cache_file.is_file():
            return None
        try:
            body = json.loads(self._cache_file.read_text("utf-8"))
            return float(body["at"]), [VoiceInfo(v[0], "multi", v[1]) for v in body["voices"]]
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return None

    def _write_cache(self, at: float, found: list[VoiceInfo]) -> None:
        if self._cache_file is None:
            return
        try:
            self._cache_file.parent.mkdir(parents=True, exist_ok=True)
            payload = {"at": at, "voices": [[v.name, v.label] for v in found]}
            self._cache_file.write_text(json.dumps(payload), "utf-8")
        except OSError:
            log.warning("could not keep the ElevenLabs voice list on disk", exc_info=True)
