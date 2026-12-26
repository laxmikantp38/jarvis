"""Where one live voice conversation hears and speaks: the PC mic and speaker, or a phone call.

In: 16 kHz mono 16-bit chunks of the owner's voice, pushed by whoever owns the input (the PC
mic stream, or the call's incoming frames) into the engine's `feed()`. Out: the live model's
24 kHz mono 16-bit audio through `play()`. The rest is what the echo gate and the screen need:
whether the voice is playing, how long since it stopped, the output latency and the loudness.
"""

from __future__ import annotations

from typing import Protocol

IN_RATE = 16_000
OUT_RATE = 24_000


class AudioPort(Protocol):
    level: float
    """Loudness of the audio playing now, for the screen's speaking pulse."""
    latency_s: float
    """How long played audio takes to be heard: part of the echo tail."""

    def open(self) -> None:
        """Ready to play; the conversation opens it and closes it when it ends."""
        ...

    def close(self) -> None: ...

    def play(self, pcm: bytes) -> None:
        """Queue 24 kHz audio; returns at once."""
        ...

    def clear(self) -> None:
        """Stop the voice at once (he interrupted, or it was muted)."""
        ...

    @property
    def playing(self) -> bool: ...

    def since_end_s(self) -> float: ...

    def play_wav(self, data: bytes) -> None:
        """A whole WAV reply (the fallback voice); blocks until it has played."""
        ...
