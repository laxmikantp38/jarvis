"""Whether he is speaking over the voice: about 150 ms of speech, not one loud sound.

Judged on the echo-cancelled mic, frame by frame, from its level, the canceller's speech
probability and whether it has a voice's pitch (a cough, a click or a door does not).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from aos.voice_app.echo import Heard

WINDOW = 22
"""Frames looked at (10 ms each)."""
LOUD_NEEDED = 12
PITCHED_NEEDED = 7
SPEECH_NEEDED = 0.2
"""The mean speech probability over the window."""


class Interrupter:
    def __init__(self, level: float) -> None:
        self.level = level
        self._frames: deque[tuple[bool, bool, float]] = deque(maxlen=WINDOW)

    def reset(self) -> None:
        self._frames.clear()

    def feed(self, frames: Iterable[Heard]) -> bool:
        """True once the newest frames hold him speaking."""
        for heard in frames:
            loud = heard.level >= self.level and not heard.settling
            self._frames.append((loud, loud and heard.pitched, heard.speech))
            if self._speaking():
                self.reset()
                return True
        return False

    def _speaking(self) -> bool:
        if sum(loud for loud, _, _ in self._frames) < LOUD_NEEDED:
            return False
        if sum(pitched for _, pitched, _ in self._frames) < PITCHED_NEEDED:
            return False
        return sum(speech for _, _, speech in self._frames) / len(self._frames) >= SPEECH_NEEDED
