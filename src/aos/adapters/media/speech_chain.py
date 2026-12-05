"""One Speech made of two: ElevenLabs first, NVIDIA Magpie when it cannot.

The pronunciation list is applied before either engine sees the text. Any failure of the
primary - a refused key, a quota, a timeout, the network - falls back to Magpie in the same
call, so a spoken reply or a voice alarm is never lost to the paid voice. A refused key or an
exhausted quota also pauses the primary for 30 minutes. Which engine spoke is logged and the
characters are counted per engine.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from aos.domain.voice import pronounce
from aos.ports.media import MediaError, Speech, SpeechUnavailable, VoiceInfo

log = logging.getLogger(__name__)

PAUSE_SECONDS = 30 * 60.0
MAGPIE_PREFIX = "Magpie-Multilingual."


class Primary(Speech, Protocol):
    @property
    def ready(self) -> bool: ...


class FallbackSpeech:
    """Implements Speech and SpeechEngines."""

    def __init__(
        self,
        primary: Primary,
        fallback: Speech,
        names: Callable[[], pronounce.Table],
        count: Callable[[str, int], None],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._names = names
        self._count = count
        self._clock = clock
        self._paused_until = 0.0
        self.last_engine = ""

    @property
    def name(self) -> str:
        return "elevenlabs+magpie"

    def paused(self) -> bool:
        """True while the primary is being skipped after a refused key or an exhausted quota."""
        return self._clock() < self._paused_until

    def speak(self, text: str, out: Path, voice: str = "") -> Path:
        said = pronounce.apply(text, self._names())
        magpie_asked = voice.startswith(MAGPIE_PREFIX)
        # A Magpie voice name is a request for the fallback engine itself (the panel's test).
        if not magpie_asked and self._primary.ready and not self.paused():
            try:
                self._primary.speak(said, out, voice)
            except MediaError as failure:
                self._note_failure(failure)
            else:
                return self._spoken("elevenlabs", said, out)
        self._fallback.speak(said, out, voice if magpie_asked else "")
        return self._spoken("nvidia", said, out)

    def voices(self) -> list[VoiceInfo]:
        """The fallback's voices, which are the ones the Magpie selects choose between."""
        return self._fallback.voices()

    # --- SpeechEngines ----------------------------------------------------------

    def primary_voices(self) -> list[VoiceInfo]:
        return self._primary.voices() if self._primary.ready else []

    def status(self) -> dict[str, object]:
        return {
            "primary": "ElevenLabs",
            "fallback": "NVIDIA Magpie",
            "primary_ready": self._primary.ready,
            "primary_paused": self.paused(),
            "last_engine": self.last_engine,
        }

    # --- internals ---------------------------------------------------------------

    def _note_failure(self, failure: MediaError) -> None:
        lasting = isinstance(failure, SpeechUnavailable) and failure.lasting
        if lasting:
            self._paused_until = self._clock() + PAUSE_SECONDS
        log.warning(
            "elevenlabs could not speak, using NVIDIA Magpie%s: %s",
            " (and skipping it for 30 minutes)" if lasting else "",
            failure,
        )

    def _spoken(self, engine: str, text: str, out: Path) -> Path:
        self.last_engine = engine
        self._count(engine, len(text))
        log.info("spoke %d characters with %s", len(text), engine)
        return out
