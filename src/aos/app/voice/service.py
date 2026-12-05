"""Spoken replies, voice commands and voice notes, behind one small service.

Audio goes through files under `data/<env>/media/voice/` and is pruned after
`keep_days`. Everything here raises MediaError with a plain message, so the
callers (the web API, Telegram, the alarm) can degrade to text instead of
breaking.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from aos.app.voice.profile import Profile, ProfileError, ProfileStore
from aos.app.voice.usage import UsageCounter
from aos.ports.media import (
    AudioTools,
    MediaError,
    Speech,
    SpeechEngines,
    Transcriber,
    VoiceInfo,
)

log = logging.getLogger(__name__)

MAX_SPEAK_CHARS = 1500
MAX_AUDIO_BYTES = 12 * 1024 * 1024
SAMPLES = {
    "hi-IN": "नमस्ते, यह मेरी आवाज़ का नमूना है।",
    "en-US": "Hello, this is a sample of my voice.",
}
SECONDS_A_DAY = 86_400


class VoiceService:
    def __init__(  # noqa: PLR0913, PLR0917 - the composition root passes each collaborator
        self,
        speech: Speech,
        transcriber: Transcriber,
        audio: AudioTools,
        profiles: ProfileStore,
        folder: Path,
        keep_days: int,
        clock: Callable[[], float] = time.time,
        engines: SpeechEngines | None = None,
        usage: UsageCounter | None = None,
    ) -> None:
        self._engines = engines
        self._usage = usage
        self._speech = speech
        self._transcriber = transcriber
        self._audio = audio
        self._profiles = profiles
        self._folder = folder
        self._keep_days = keep_days
        self._clock = clock

    # --- profile ----------------------------------------------------------------

    def profile(self) -> Profile:
        return self._profiles.get()

    def voices(self) -> list[VoiceInfo]:
        return self._speech.voices()

    def primary_voices(self) -> list[VoiceInfo]:
        """The primary engine's voices; raises MediaError when it cannot list them."""
        return self._engines.primary_voices() if self._engines else []

    def engine_status(self) -> dict[str, object]:
        """Which engines speak, whether the primary is paused, and characters spoken so far."""
        status = dict(self._engines.status()) if self._engines else {}
        status["usage"] = self._usage.snapshot() if self._usage else {}
        return status

    def update_profile(self, wanted: Profile) -> Profile:
        """Save a choice, after checking each named voice exists when the list is known."""
        try:
            offered = {v.name for v in self._speech.voices()}
        except MediaError:
            offered = set()  # offline: the name's shape is still checked on save
        if offered:
            for voice in (wanted.hindi, wanted.english):
                if voice not in offered:
                    msg = f"{voice!r} is not one of the voices on offer"
                    raise ProfileError(msg)
        self._check_primary_voices(wanted)
        return self._profiles.save(wanted)

    def _check_primary_voices(self, wanted: Profile) -> None:
        try:
            offered = {v.name for v in self.primary_voices()}
        except MediaError:
            return  # cannot list them right now; the id's shape was checked on save
        for voice in (wanted.eleven_hindi, wanted.eleven_english):
            if voice and offered and voice not in offered:
                msg = f"{voice!r} is not one of the ElevenLabs voices on offer"
                raise ProfileError(msg)

    # --- speaking ---------------------------------------------------------------

    def speak(self, text: str, voice: str = "") -> Path:
        """A WAV of this text, reused when the same words were spoken the same way."""
        words = text.strip()[:MAX_SPEAK_CHARS]
        if not words:
            msg = "nothing to say"
            raise MediaError(msg)
        pick = self._profiles.get()
        stamp = f"{words}|{voice}|{json.dumps(asdict(pick), sort_keys=True)}"
        target = self._folder / f"speak-{hashlib.sha256(stamp.encode()).hexdigest()[:20]}.wav"
        if target.is_file() and target.stat().st_size > 0:
            return target
        self._folder.mkdir(parents=True, exist_ok=True)
        self._prune()
        scratch = target.with_name(f"{target.stem}.{uuid4().hex[:6]}.tmp.wav")
        try:
            self._speech.speak(words, scratch, voice)
            scratch.replace(target)
        finally:
            scratch.unlink(missing_ok=True)
        return target

    def sample(self, language: str, voice: str = "") -> Path:
        """A short test sentence in the chosen (or saved) voice for that language."""
        return self.speak(SAMPLES.get(language, SAMPLES["en-US"]), voice)

    def voice_note(self, text: str, voice: str = "") -> Path:
        """The text as an OGG/Opus file Telegram plays as a voice message, in `voice` if given."""
        wav = self.speak(text, voice)
        note = wav.with_suffix(".ogg")
        if not note.is_file() or note.stat().st_size == 0:
            self._audio.to_voice_note(wav, note)
        return note

    # --- listening --------------------------------------------------------------

    def transcribe(self, data: bytes, suffix: str = ".webm", language: str = "") -> str:
        """Words from audio bytes the browser recorded; empty if nothing was made out."""
        if not data:
            msg = "the recording was empty"
            raise MediaError(msg)
        if len(data) > MAX_AUDIO_BYTES:
            msg = "the recording is too long; keep it under a minute or two"
            raise MediaError(msg)
        self._folder.mkdir(parents=True, exist_ok=True)
        source = self._folder / f"heard-{uuid4().hex[:12]}{_suffix(suffix)}"
        source.write_bytes(data)
        try:
            return self.transcribe_file(source, language)
        finally:
            source.unlink(missing_ok=True)

    def transcribe_file(self, source: Path, language: str = "") -> str:
        """Words from any audio file, such as a Telegram voice note."""
        wav = self._folder / f"heard-{uuid4().hex[:12]}.wav"
        self._folder.mkdir(parents=True, exist_ok=True)
        try:
            self._audio.to_speech_wav(source, wav)
            return self._transcriber.transcribe(wav, language)
        finally:
            wav.unlink(missing_ok=True)

    # --- housekeeping -------------------------------------------------------------

    def prune(self) -> int:
        """Delete audio older than `keep_days`; returns how many files went."""
        if not self._folder.is_dir():
            return 0
        return self._prune()

    def _prune(self) -> int:
        cutoff = self._clock() - self._keep_days * SECONDS_A_DAY
        removed = 0
        for path in self._folder.glob("*"):
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                log.warning("could not remove old audio %s", path.name, exc_info=True)
        return removed


def _suffix(raw: str) -> str:
    cleaned = raw if raw.startswith(".") else f".{raw}"
    return cleaned if cleaned[1:].isalnum() and len(cleaned) <= 6 else ".webm"  # noqa: PLR2004
