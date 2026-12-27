"""Several computers hear the same name: only one of them opens a talk.

Asked after the name was heard and before anything is shown or played. What he says meanwhile
waits in the engine's queue, so nothing of his first sentence is lost. A computer that is not the
one still listens for "emergency stop" in that same breath: this never depends on another
computer.
"""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from aos.voice_app import activity as mark
from aos.voice_app import emergency, stopwords
from aos.voice_app.look import loudness
from aos.voice_app.transcribe import TranscribeError
from aos.voice_app.wake import BLOCK_SAMPLES, rms

if TYPE_CHECKING:
    from aos.voice_app.engine import Engine
    from aos.voice_app.local_wake import Capture

BLOCK = BLOCK_SAMPLES * 2
BREATH_END_S = 0.8
BREATH_MAX_S = 4.0
"""Longer than this it was a request for the other computer, not "emergency stop"."""
NO_AUDIO_S = 1.0


def peak(audio: bytes) -> float:
    """The loudest moment, 0 to 1: the detector fires after the word, when it is quiet again."""
    levels = [rms(audio[at : at + BLOCK]) for at in range(0, len(audio), BLOCK)]
    return loudness(max(levels, default=0.0))


async def ours(engine: Engine, name: str, audio: bytes, began: float | None = None) -> bool:
    """Whether this computer answers. True at once when it is the only one."""
    turn = engine.parts.turn
    if not turn.shared:
        return True
    age_ms = (time.monotonic() - began) * 1000 if began is not None else 0.0
    verdict = await turn.ask(name, peak(audio), age_ms)
    if engine.muted or engine.stopping:  # meanwhile: the queued item ends the wait
        turn.done()
        return False
    if not verdict.answer:
        engine.parts.activity.note(mark.IDLE, f"Not answering: {verdict.why}")
    return verdict.answer


def emergency_in(engine: Engine, heard: str) -> bool:
    parts = engine.parts
    extra = tuple(parts.settings.wake_extra_aliases)
    return stopwords.kind(heard, parts.name, extra) == stopwords.EMERGENCY


async def overheard(engine: Engine, capture: Capture) -> None:
    """Another computer answers: the rest of this breath is heard out for an emergency stop.

    Only a short one is transcribed; the sound is not kept, sent or shown otherwise.
    """
    while capture.after_s < BREATH_MAX_S and capture.silent_s < BREATH_END_S:
        try:
            item = await asyncio.wait_for(engine.next_item(), NO_AUDIO_S)
        except TimeoutError:
            break
        if not isinstance(item, bytes):  # mute, stop or the button: for the gate to handle
            engine.put_back(item)
            return
        capture.add(item)
    transcriber = engine.parts.transcriber
    too_long = capture.after_s >= BREATH_MAX_S
    if too_long or not capture.voiced_s or getattr(transcriber, "missing", False):
        return
    try:
        heard = await asyncio.to_thread(transcriber.transcribe, bytes(capture.audio))
    except TranscribeError as failure:
        engine.parts.activity.note(mark.WARN, f"Emergency stop check failed: {failure}")
        return
    if emergency_in(engine, heard):
        await emergency.switch_off(engine.parts)
