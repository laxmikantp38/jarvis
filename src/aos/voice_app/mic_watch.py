"""Keeps the mic alive: notices a dead or vanished stream and opens it again.

No chunks for a few seconds, or a stream PortAudio stopped, closes it and retries with a
capped backoff. A chosen device that is not there falls back to the system default, and is
taken back when it returns. While muted nothing is open and nothing is retried.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Protocol

from aos.voice_app.audio import AudioUnavailable

log = logging.getLogger(__name__)

STALL_S = 3.0
FIRST_RETRY_S = 1.0
MAX_RETRY_S = 30.0
LOOK_EVERY_S = 15.0
"""On the fallback device: how often to look for the chosen one again."""
TICK_S = 1.0
SILENT_S = 20.0
SILENT = (
    "The microphone is on but no sound is coming in: check its mute switch, plug or the "
    "chosen microphone"
)

CLOSED, OK, FALLBACK, LOST = "closed", "ok", "fallback", "lost"


class Input(Protocol):
    last_chunk: float
    sounded_at: float

    @property
    def is_open(self) -> bool: ...
    @property
    def active(self) -> bool: ...
    def open(self, device: str = "") -> None: ...
    def close(self) -> None: ...
    def devices(self) -> list[str]: ...
    def refresh(self) -> None: ...


@dataclass(frozen=True, slots=True)
class MicStatus:
    state: str = CLOSED
    device: str = ""
    """What is open: a device name, or "" for the system default."""
    problem: str = ""


class MicSupervisor:
    def __init__(
        self,
        mic: Input,
        chosen: Callable[[], str] = lambda: "",
        changed: Callable[[MicStatus], None] = lambda _status: None,
        idle: Callable[[], bool] = lambda: True,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.mic = mic
        self._chosen = chosen
        self._changed = changed
        self._idle = idle
        """Whether nothing is being played, so the devices may be rescanned."""
        self._clock = clock
        self._lock = threading.RLock()
        self._wanted = False
        self._retry_s = FIRST_RETRY_S
        self._next_try = 0.0
        self._looked = 0.0
        self._opened = 0.0
        self._since = 0.0
        """Since when this device has been listened to (for noticing that it is silent)."""
        self._dead: tuple[str, float] = ("", 0.0)
        """A chosen device that opened and then gave nothing, and until when to leave it."""
        self.status = MicStatus()
        self._missed = ""
        self.reconnects = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_open(self) -> bool:
        return self.mic.is_open

    # ------------------------------------------------------------------ controls

    def open(self) -> None:
        """Listen. Raises when nothing opens now; the retries go on all the same."""
        with self._lock:
            self._wanted = True
            self._watch()
            if not self.mic.is_open and not self._try():
                raise AudioUnavailable(self.status.problem)

    def close(self) -> None:
        """Muted: the stream is closed and stays closed."""
        with self._lock:
            self._wanted = False
            self.mic.close()
            self._set(MicStatus())
            self._stop.set()
            self._thread = None

    def reopen(self) -> None:
        """The chosen device changed."""
        with self._lock:
            if not self._wanted:
                return
            self.mic.close()
            self._dead = ("", 0.0)
            self._rescan()
            self._try()

    def devices(self, rescan: bool = False) -> list[str]:
        with self._lock:
            if rescan and self._idle():
                was_open = self.mic.is_open
                self.mic.close()
                self.mic.refresh()
                if was_open:
                    self._try()
            return self.mic.devices()

    # ------------------------------------------------------------------ watching

    def tick(self) -> None:
        with self._lock:
            if not self._wanted:
                return
            now = self._clock()
            if self.mic.is_open:
                if not self.mic.active or now - self.mic.last_chunk > STALL_S:
                    self._lost(now)
                    return
                if self.mic.last_chunk > self._opened:  # audio flows: start the backoff over
                    self._retry_s = FIRST_RETRY_S
                self._listen_for_sound(now)
                if self.status.state == FALLBACK and now - self._looked >= LOOK_EVERY_S:
                    self._look_again(now)
            elif now >= self._next_try:
                self._rescan()
                if self._try():
                    self.reconnects += 1
                    log.info("voice counters: %d mic reconnects", self.reconnects)

    def _listen_for_sound(self, now: float) -> None:
        """Only reported: a silent mic is never reopened or swapped for another by itself."""
        silent = now - max(self.mic.sounded_at, self._since) >= SILENT_S
        if silent == (self.status.problem == SILENT):
            return
        usual = self._missed if self.status.state == FALLBACK else ""
        self._set(replace(self.status, problem=SILENT if silent else usual))

    def _lost(self, now: float) -> None:
        self.mic.close()
        if self.status.state == OK and self.status.device:
            self._dead = (self.status.device, now + LOOK_EVERY_S)
        self._back_off(now)
        self._set(MicStatus(LOST, "", "The microphone stopped; reconnecting"))

    def _look_again(self, now: float) -> None:
        self._looked = now
        if not self._idle():
            return
        self._dead = ("", 0.0)
        self.mic.close()
        self.mic.refresh()
        self._try()
        self._listen_for_sound(now)

    def _rescan(self) -> None:
        if self._idle():
            self.mic.refresh()

    def _try(self) -> bool:
        """The chosen device, else the system default."""
        wanted = self._chosen()
        problem = ""
        dead, until = self._dead
        order = ("",) if wanted == dead and self._clock() < until else (wanted, "")
        for device in dict.fromkeys(order):
            try:
                self.mic.open(device)
            except AudioUnavailable as failure:
                problem = str(failure)
                continue
            self._looked = self._opened = self._clock()
            if self.status.state not in (OK, FALLBACK) or self.status.device != device:
                self._since = self._opened  # a look for the chosen mic restarts nothing
            if device == wanted:
                self._set(MicStatus(OK, device))
            else:
                self._missed = f"{wanted} is not connected; using the default microphone"
                self._set(MicStatus(FALLBACK, device, self._missed))
            return True
        self._back_off(self._clock())
        self._set(MicStatus(LOST, "", problem))
        return False

    def _back_off(self, now: float) -> None:
        self._next_try = now + self._retry_s
        self._retry_s = min(self._retry_s * 2, MAX_RETRY_S)

    def _set(self, status: MicStatus) -> None:
        if status != self.status:
            self.status = status
            self._changed(status)

    def _watch(self) -> None:
        if self._thread is not None:
            return
        self._stop = stop = threading.Event()

        def run() -> None:
            while not stop.wait(TICK_S):
                try:
                    self.tick()
                except Exception:  # the watcher must outlive one bad look
                    log.warning("the mic check failed", exc_info=True)

        self._thread = threading.Thread(target=run, name="voice-mic", daemon=True)
        self._thread.start()
