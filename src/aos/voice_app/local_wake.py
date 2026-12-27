"""The local wake gate: detector, ring buffer, and the sentence that follows the name.

No audio leaves the computer before a wake. The gate keeps the last few seconds in memory; when
the detector hears a name they become the start of the conversation's audio (a `Capture`), so a
name and a request said in one breath both arrive. The voice's own output never reaches the
detector, and a short refractory period stops one call waking twice. Counters and log lines
carry names and times only, never anything that was said.
"""

from __future__ import annotations

import asyncio
import logging
import math
import time
from array import array
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from aos.common.timeutil import utc_now
from aos.ports.audio import OUT_RATE, AudioPort
from aos.voice_app.detector import Detector, DetectorUnavailable
from aos.voice_app.keywords import Name
from aos.voice_app.persona import greeting_turn
from aos.voice_app.transcribe import TranscribeError
from aos.voice_app.wake import (
    BLOCK_SAMPLES,
    CHIEF,
    FLOOR_RATIO,
    SAMPLE_RATE,
    Wake,
    rms,
    seconds_of,
)

if TYPE_CHECKING:
    from aos.voice_app.conversation import Conversation
    from aos.voice_app.engine import Engine
    from aos.voice_app.live import Session

log = logging.getLogger(__name__)

RING_S = 3.0
"""Audio kept while waiting: enough for a resume phrase said before the name."""
BEFORE_NAME_S = 1.8
"""How much of it opens a conversation: from just before the name."""
CAPTURE_MAX_S = 20.0
REFRACTORY_S = 2.0
CHIME_S = 0.25
"""Sound this soon after the wake (the chime, the name's own end) is not yet a request."""
COMMAND_VOICED_S = 0.25
"""This much speech after the name means he went on: send it rather than greet."""
NAME_ONLY_S = 1.2
"""After this long with no such speech, it was the name alone."""
PAUSE_S = 0.3
UTTERANCE_END_S = 0.8
UTTERANCE_MAX_S = 6.0
NO_AUDIO_S = 2.0
FLOOR_FOLLOW = 0.02


def _notes(pitches: tuple[int, ...], loudness: int) -> bytes:
    out = array("h")
    for pitch in pitches:
        count = int(OUT_RATE * 0.06)
        for i in range(count):
            fade = math.sin(math.pi * i / count)
            out.append(int(loudness * fade * math.sin(2 * math.pi * pitch * i / OUT_RATE)))
    return out.tobytes()


def chime() -> bytes:
    """Two short soft notes, 24 kHz: the sound that says the name was heard."""
    return _notes((880, 1320), 4000)


def closing_chime() -> bytes:
    """Two softer falling notes: the follow-up time is over."""
    return _notes((660, 440), 2000)


class Ring:
    """The last `seconds` of audio, oldest dropped first."""

    def __init__(self, seconds: float = RING_S) -> None:
        self.seconds = seconds
        self._chunks: deque[bytes] = deque()
        self._held = 0.0

    def add(self, chunk: bytes) -> None:
        self._chunks.append(chunk)
        self._held += seconds_of(chunk)
        while len(self._chunks) > 1 and self._held - seconds_of(self._chunks[0]) >= self.seconds:
            self._held -= seconds_of(self._chunks.popleft())

    def last(self, seconds: float) -> bytes:
        audio = b"".join(self._chunks)
        return audio[-int(seconds * SAMPLE_RATE) * 2 :] if seconds else b""

    def clear(self) -> None:
        self._chunks.clear()
        self._held = 0.0


@dataclass
class Capture:
    """What was said from just before the name, until the conversation can take it."""

    audio: bytearray = field(default_factory=bytearray)
    bar: float = 500.0
    """Loudness that counts as speech in this room."""
    after_s: float = 0.0
    voiced_s: float = 0.0
    silent_s: float = 0.0
    command: bool = False
    """He went on after the name."""
    sent: bool = False
    woke_at: float = field(default_factory=time.monotonic)

    def keep(self, chunk: bytes) -> None:
        """Buffered for a resend, up to the bound."""
        if seconds_of(self.audio) < CAPTURE_MAX_S:
            self.audio.extend(chunk)

    def add(self, chunk: bytes) -> None:
        """A chunk that arrived after the wake: kept, and judged."""
        self.keep(chunk)
        length = seconds_of(chunk)
        self.after_s += length
        if rms(chunk) >= self.bar:
            self.silent_s = 0.0
            if self.after_s > CHIME_S:
                self.voiced_s += length
        else:
            self.silent_s += length
        self.command = self.command or self.voiced_s >= COMMAND_VOICED_S

    @property
    def name_only(self) -> bool:
        return not self.command and self.after_s >= NAME_ONLY_S and self.silent_s >= PAUSE_S


class Counters:
    """Numbers for the log: detections per name, wake to connected, reconnects."""

    def __init__(self) -> None:
        self.detections: dict[str, int] = {}
        self.reconnects = 0
        self.mic_reconnects = 0

    def detected(self, name: str) -> None:
        self.detections[name] = self.detections.get(name, 0) + 1
        log.info("voice counters: wake %s, %d so far", name, self.detections[name])

    def connected(self, capture: Capture) -> None:
        took = (time.monotonic() - capture.woke_at) * 1000
        log.info("voice counters: wake to connected %.0f ms", took)

    def reconnected(self) -> None:
        self.reconnects += 1
        log.info("voice counters: %d live reconnects", self.reconnects)


class LocalGate:
    """Listens for the names on this computer. `problem` says why it cannot, when it cannot."""

    def __init__(  # noqa: PLR0913 - the gate's parts and its few settings
        self,
        names: list[Name],
        build: Callable[[], Detector],
        speaker: AudioPort,
        *,
        tail_s: float = 0.25,
        threshold: float = 500.0,
        debug: bool = False,
    ) -> None:
        self.names = {n.name: n for n in names}
        self._build = build
        self._speaker = speaker
        self._tail_s = tail_s
        self._threshold = threshold
        self._debug = debug
        self.counters = Counters()
        self.refractory_s = REFRACTORY_S
        self.detector: Detector | None = None
        self.problem = ""
        self.last_wake: tuple[datetime, str] | None = None
        self._ring = Ring()
        self._floor = 100.0
        self._woke = -math.inf
        self.rebuild()

    def rebuild(self) -> None:
        """Load (or reload, after a sensitivity change) the detector; never the cloud instead."""
        try:
            self.detector, self.problem = self._build(), ""
        except DetectorUnavailable as failure:
            self.detector, self.problem = None, str(failure)
            log.warning("wake word off: %s", failure)

    def feed(self, chunk: bytes) -> Name | None:
        """The name just called, or None."""
        detector = self.detector
        if detector is None:
            return None
        speaker = self._speaker
        if speaker.playing or speaker.since_end_s() < speaker.latency_s + self._tail_s:
            self.reset()  # our own voice, or its echo, never wakes it
            return None
        self._ring.add(chunk)
        level = rms(chunk)
        self._floor = min(level, self._floor + max(0.0, level - self._floor) * FLOOR_FOLLOW)
        heard = detector.feed(chunk)
        name = self.names.get(heard) if heard else None
        if name is None:
            return None
        now = time.monotonic()
        if now - self._woke < self.refractory_s:
            return None
        self._woke = now
        self.last_wake = (utc_now(), name.name)
        self.counters.detected(name.name)
        if self._debug:  # sherpa-onnx gives no probability: what fired, and at what level
            log.info("wake detection: %s level %.0f floor %.0f", name.name, level, self._floor)
        return name

    @property
    def bar(self) -> float:
        return max(self._threshold, self._floor * FLOOR_RATIO)

    def capture(self) -> Capture:
        return Capture(audio=bytearray(self._ring.last(BEFORE_NAME_S)), bar=self.bar)

    def recent(self) -> bytes:
        return self._ring.last(RING_S)

    def reset(self) -> None:
        if self.detector is not None:
            self.detector.reset()
        self._ring.clear()


class Utterances:
    """Do not disturb: the whole utterance in which a primary name was heard, else nothing."""

    def __init__(self, gate: LocalGate | None) -> None:
        self.gate = gate
        self._audio: bytearray | None = None
        self._silent_s = self._after_s = 0.0

    def feed(self, chunk: bytes) -> bytes | None:
        gate = self.gate
        if gate is None:
            return None
        if self._audio is None:
            name = gate.feed(chunk)
            if name is not None and name.primary:
                self._audio = bytearray(gate.recent())
                self._silent_s = self._after_s = 0.0
            return None
        self._audio.extend(chunk)
        length = seconds_of(chunk)
        self._after_s += length
        self._silent_s = 0.0 if rms(chunk) >= gate.bar else self._silent_s + length
        if self._silent_s < UTTERANCE_END_S and self._after_s < UTTERANCE_MAX_S:
            return None
        done, self._audio = bytes(self._audio), None
        gate.reset()
        return done


# --------------------------------------------------------------------------- the conversation


def switches(conversation: Conversation, wake: Wake) -> bool:
    """In a locally woken first turn the name is already handled: only "<name> team <member>"
    (said to the Chief of Staff) still moves the talk."""
    return conversation.member == CHIEF and (wake.member or CHIEF) != CHIEF


async def request_in(conversation: Conversation) -> str:
    """For the team path when the live line never came up: his words, transcribed now that
    he has woken it; "" when there were none or they cannot be had."""
    capture = conversation.capture
    if capture is None or not capture.command:
        return ""
    try:
        transcriber = conversation.parts.transcriber
        return await asyncio.to_thread(transcriber.transcribe, bytes(capture.audio))
    except TranscribeError as failure:
        log.warning("the request could not be transcribed: %s", failure)
        return ""


async def replay(conversation: Conversation, session: Session) -> bool:
    """Send what he said while the session was connecting, or greet him for the name alone.

    True when the conversation should end (muted or stopping meanwhile).
    """
    capture = conversation.capture
    if capture is None or capture.sent:
        return False
    if await _listen_on(conversation.engine, capture):
        return True
    if capture.command:
        step = BLOCK_SAMPLES * 2
        audio = bytes(capture.audio)
        for start in range(0, len(audio), step):
            await conversation.send_sound(session, audio[start : start + step])
        conversation.last_activity = time.monotonic()
    else:
        conversation.named = False  # the name's audio is not sent, so nothing to skip
        if not conversation.pending_text:
            await conversation.send_text(greeting_turn())
    capture.sent = True
    return False


async def _listen_on(engine: Engine, capture: Capture) -> bool:
    """Take what queued up meanwhile, until it is clear whether he went on after the name.

    True when muted or stopping.
    """
    started = time.monotonic()
    while True:
        queue = engine.queue
        waiting = queue is not None and not queue.empty()
        if not waiting and (capture.command or capture.name_only):
            break
        if not waiting and time.monotonic() - started > NO_AUDIO_S:
            break
        try:
            item = await asyncio.wait_for(engine.next_item(), 0.1)
        except TimeoutError:
            continue
        if isinstance(item, str):
            return True
        if isinstance(item, bytes):
            capture.add(item)
    return False
