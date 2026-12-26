"""A live conversation inside a Telegram call: the call's audio bridged to the voice engine.

Checked in the installed py-tgcalls 3.0.1 / ntgcalls 3.0.7 before this was written: a private
call takes raw audio both ways, so no record-to-file fallback is needed.
- Out: `play(peer, MediaStream(ExternalMedia.AUDIO, AudioParameters(48000, 1)))` makes our side
  an external source, fed with `send_frame(peer, Device.MICROPHONE, pcm)`, 10 ms of 16-bit PCM
  per frame, paced here in real time (silence when the voice is not speaking).
- In: `record(peer, RecordStream(True, AudioParameters(48000, 1)))` turns his side into raw
  frames, delivered as `StreamFrames` updates (direction INCOMING) to a handler added with
  `add_handler`. A `ChatUpdate` with a LEFT_CALL status means he hung up.

His 48 kHz audio goes to the engine at 16 kHz in 64 ms chunks; the voice's 24 kHz audio goes to
the call at 48 kHz. Pure Python resampling (numpy is not installed): a group average going
down, linear interpolation going up. Nothing is written to disk; the audio lives in memory only
for the length of the call.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import logging
import threading
import time
import wave
from array import array
from collections.abc import Callable
from typing import Any

from aos.ports.audio import IN_RATE, OUT_RATE
from aos.ports.caller import LiveTalk, StartTalk
from aos.voice_app.wake import rms

log = logging.getLogger(__name__)

CALL_RATE = 48_000
FRAME_S = 0.01
FRAME_BYTES = CALL_RATE // 100 * 2
"""10 ms of 48 kHz mono 16-bit audio: the frame size ntgcalls takes."""
CHUNK_BYTES = 1024 * 2
"""His voice goes to the engine in 64 ms chunks, the desktop mic's size."""
CALL_LATENCY_S = 0.3
"""Network and phone delay: part of the echo tail after the voice stops."""
MAX_LAG_S = 0.2
"""Further behind than this (a stall), the pacer starts afresh instead of bursting frames."""
WAV_SLACK_S = 5.0


class Resampler:
    """16-bit mono from one rate to another, continuous across chunks.

    Going down by a whole factor (48 kHz to 16 kHz) each output sample is the average of its
    group, which also filters the highest tones out; any other ratio interpolates linearly.
    """

    def __init__(self, source: int, target: int) -> None:
        self.source, self.target = source, target
        self.factor = source // target if source % target == 0 else 0
        self.step = source / target
        self.reset()

    def reset(self) -> None:
        self._carry = array("h")
        self._pos = 0.0
        self._last = 0

    def __call__(self, pcm: bytes) -> bytes:
        samples = array("h")
        samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
        if self.factor == 1:
            return samples.tobytes()
        if self.factor:
            return self._average(samples)
        return self._interpolate(samples)

    def _average(self, samples: array[int]) -> bytes:
        data = self._carry + samples
        whole = len(data) - len(data) % self.factor
        size = self.factor
        out = array("h", (sum(data[i : i + size]) // size for i in range(0, whole, size)))
        self._carry = data[whole:]
        return out.tobytes()

    def _interpolate(self, samples: array[int]) -> bytes:
        """Output sample positions run on from chunk to chunk; index -1 is the last one before."""
        count = len(samples)
        if not count:
            return b""
        out = array("h")
        pos, before = self._pos, self._last
        while pos < count - 1:
            at = int(pos // 1) if pos >= 0 else -1
            left = samples[at] if at >= 0 else before
            right = samples[at + 1]
            out.append(int(left + (right - left) * (pos - at)))
            pos += self.step
        self._pos, self._last = pos - count, samples[-1]
        return out.tobytes()


def mono_pcm(data: bytes) -> tuple[bytes, int]:
    """A WAV file's samples as 16-bit mono, and its rate."""
    with wave.open(io.BytesIO(data), "rb") as wav:
        rate, channels, width = wav.getframerate(), wav.getnchannels(), wav.getsampwidth()
        frames = wav.readframes(wav.getnframes())
    if width != 2:  # noqa: PLR2004 - 16-bit is all the service produces
        raise ValueError("the spoken reply was not 16-bit audio")
    if channels == 1:
        return frames, rate
    samples = array("h")
    samples.frombytes(frames)
    mixed = array(
        "h", (sum(samples[i : i + channels]) // channels for i in range(0, len(samples), channels))
    )
    return mixed.tobytes(), rate


class CallAudio:
    """The call's `AudioPort`: the voice out as 10 ms call frames, his voice in for the engine."""

    def __init__(self) -> None:
        self.level = 0.0
        self.latency_s = CALL_LATENCY_S
        self._out = bytearray()
        self._lock = threading.Lock()
        self._drained = threading.Event()
        self._drained.set()
        self._up = Resampler(OUT_RATE, CALL_RATE)
        self._down = Resampler(CALL_RATE, IN_RATE)
        self._in = bytearray()
        self._listener: Callable[[bytes], None] = lambda _chunk: None
        self._ended_at = 0.0
        self._was_playing = False

    # ------------------------------------------------------------------ out: the voice

    def open(self) -> None:
        return  # the call is already up when the conversation starts

    def close(self) -> None:
        self.clear()

    def play(self, pcm: bytes) -> None:
        self._queue(self._up(pcm))

    def play_wav(self, data: bytes) -> None:
        pcm, rate = mono_pcm(data)
        call_pcm = Resampler(rate, CALL_RATE)(pcm)
        self._queue(call_pcm)
        self._drained.wait(len(call_pcm) / 2 / CALL_RATE + WAV_SLACK_S)

    def _queue(self, call_pcm: bytes) -> None:
        if not call_pcm:
            return
        with self._lock:
            self._out.extend(call_pcm)
            self._drained.clear()

    def clear(self) -> None:
        with self._lock:
            had = bool(self._out)
            self._out.clear()
        self._up.reset()
        self._drained.set()
        if had:
            self._ended_at = time.monotonic()
        self.level = 0.0

    @property
    def playing(self) -> bool:
        with self._lock:
            return bool(self._out) or self._was_playing

    def since_end_s(self) -> float:
        return time.monotonic() - self._ended_at if self._ended_at else 1e9

    def next_frame(self) -> bytes:
        """The next 10 ms for the call: the voice, or silence."""
        with self._lock:
            frame = bytes(self._out[:FRAME_BYTES])
            del self._out[:FRAME_BYTES]
            empty = not self._out
        if frame:
            self.level = rms(frame)
            self._was_playing = True
        elif self._was_playing:
            self.level = 0.0
            self._was_playing = False
            self._ended_at = time.monotonic()
        if empty:
            self._drained.set()
        return frame + b"\x00" * (FRAME_BYTES - len(frame))

    # ------------------------------------------------------------------ in: his voice

    def listen(self, on_chunk: Callable[[bytes], None]) -> None:
        self._listener = on_chunk

    def heard(self, call_pcm: bytes) -> None:
        self._in.extend(self._down(call_pcm))
        while len(self._in) >= CHUNK_BYTES:
            chunk = bytes(self._in[:CHUNK_BYTES])
            del self._in[:CHUNK_BYTES]
            self._listener(chunk)


def live_stream(types: Any, raw: Any) -> Any:
    """Our side of the call: raw 48 kHz mono audio we send ourselves, no file and no camera."""
    return types.MediaStream(types.ExternalMedia.AUDIO, raw.AudioParameters(CALL_RATE, 1))


class Bridge:
    """One answered call joined to one conversation, until either side ends it."""

    def __init__(self, calls: Any, types: Any, raw: Any, peer: int) -> None:
        self.calls, self.types, self.raw, self.peer = calls, types, raw, peer
        self.audio = CallAudio()
        self.talk: LiveTalk | None = None
        self.gone = False

    def end(self) -> None:
        """He hung up or the line dropped: the conversation stops."""
        if self.gone:
            return
        self.gone = True
        if self.talk is not None:
            self.talk.hang_up()

    async def on_update(self, _client: Any, update: Any) -> None:
        """Only his call's updates count: anyone else's (an inbound call) is ignored."""
        if getattr(update, "chat_id", None) != self.peer:
            return
        types = self.types
        if isinstance(update, types.StreamFrames):
            if update.direction & types.Direction.INCOMING:
                for frame in update.frames:
                    self.audio.heard(frame.frame)
        elif isinstance(update, types.ChatUpdate) and (
            update.status & types.ChatUpdate.Status.LEFT_CALL
        ):
            self.end()

    async def run(self, start: StartTalk) -> str:
        """His audio in, the voice out, the conversation in between; returns how it ended."""
        self.calls.add_handler(self.on_update)
        pacer: asyncio.Task[None] | None = None
        try:
            talk = start(self.audio)
            self.talk = talk
            self.audio.listen(talk.hear)
            if self.gone:  # he hung up before the conversation existed
                talk.hang_up()
            pacer = asyncio.create_task(self.pace())
            stream = self.types.RecordStream(True, self.raw.AudioParameters(CALL_RATE, 1))
            await self.calls.record(self.peer, stream)
            return await talk.converse()
        finally:
            if pacer is not None:
                pacer.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await pacer
            self.calls.remove_handler(self.on_update)
            if not self.gone:
                await _quietly(self.calls.leave_call(self.peer))

    async def pace(self) -> None:
        """A frame every 10 ms; a send that fails means the call is gone."""
        loop = asyncio.get_running_loop()
        device = self.types.Device.MICROPHONE
        due = loop.time()
        while not self.gone:
            try:
                await self.calls.send_frame(self.peer, device, self.audio.next_frame())
            except Exception as failure:  # NotInCallError once he has hung up
                log.info("the call stopped taking audio: %s", type(failure).__name__)
                self.end()
                return
            due += FRAME_S
            late = loop.time() - due
            if late > MAX_LAG_S:
                due = loop.time()
            elif late < 0:
                await asyncio.sleep(-late)


async def _quietly(step: Any) -> None:
    try:
        await step
    except Exception as failure:  # hanging up a call that already ended is not news
        log.debug("ignored while ending a live call: %s", type(failure).__name__)
