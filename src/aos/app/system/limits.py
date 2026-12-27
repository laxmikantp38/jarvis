"""Memory limits: a process that grows past its share is started again, and the owner is told.

Looked at with the watchdog's own checks. The voice is started again alone, never in the middle of
a talk; it is also started again when it no longer answers. Heavy work (a reel being drawn) is
ended, so its job says why it failed. The service itself starts again only while no job runs and
nobody talks, and at most once in six hours.
"""

from __future__ import annotations

import contextlib
import logging
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.common.workhold import HOLD, Hold

log = logging.getLogger(__name__)

MB = 1024 * 1024
SERVICE_MB, VOICE_MB, HEAVY_MB = 1200, 700, 2500
MISSES = 3
"""Looks in a row without an answer before the voice counts as stuck."""
AGAIN_AFTER_S = 6 * 3600.0

type Found = tuple[str, str, str]
"""(issue key, title, body), what the watchdog tells the owner."""


def memory_mb(process: psutil.Process) -> float:
    """The process and whatever it started; 0 when it is gone."""
    total = 0
    with contextlib.suppress(psutil.Error):
        for each in (process, *process.children(recursive=True)):
            with contextlib.suppress(psutil.Error):
                total += each.memory_info().rss
    return total / MB


@dataclass
class Limits:
    voice_pid: Callable[[], int | None] = lambda: None
    voice_answers: Callable[[], bool] = lambda: True
    restart_voice: Callable[[], object] = lambda: None
    restart_all: Callable[[], object] = lambda: None
    quiet: Callable[[], bool] = lambda: False
    """No job runs and nobody talks."""
    hold: Hold = field(default_factory=lambda: HOLD)
    size: Callable[[psutil.Process], float] = memory_mb
    clock: Callable[[], float] = time.monotonic
    _misses: int = 0
    _restarted: float | None = field(default=None)

    def __call__(self) -> list[Found]:
        return [found for check in (self._voice, self._heavy, self._service) for found in check()]

    def _voice(self) -> list[Found]:
        pid = self.voice_pid()
        if pid is None or self.hold.shut:  # not running, or in a talk
            self._misses = 0
            return []
        self._misses = 0 if self.voice_answers() else self._misses + 1
        size = 0.0
        with contextlib.suppress(psutil.Error):
            size = self.size(psutil.Process(pid))
        if self._misses >= MISSES:
            why = "did not answer"
        elif size > VOICE_MB:
            why = f"used {size:.0f} MB of memory"
        else:
            return []
        self._misses = 0
        log.warning("the voice %s; starting it again", why)
        self.restart_voice()
        return [("voice-limit", "Voice started again", f"The voice {why}. I started it again.")]

    def _heavy(self) -> list[Found]:
        found: list[Found] = []
        for what, process in self.hold.helpers():
            size = self.size(process)
            if size <= HEAVY_MB:
                continue
            log.warning("%s used %.0f MB; ending it", what, size)
            with contextlib.suppress(psutil.Error):
                for each in (*process.children(recursive=True), process):
                    each.kill()
            body = f"I stopped {what}: it used {size:.0f} MB of memory. That job reports a failure."
            found.append(("heavy-limit", "Heavy work stopped", body))
        return found

    def _service(self) -> list[Found]:
        size = 0.0
        with contextlib.suppress(psutil.Error):
            size = psutil.Process(os.getpid()).memory_info().rss / MB
        if size <= SERVICE_MB or not self.quiet():
            return []
        now = self.clock()
        if self._restarted is not None and now - self._restarted < AGAIN_AFTER_S:
            return []
        self._restarted = now
        log.warning("the service used %.0f MB; starting everything again", size)
        self.restart_all()
        body = f"I used {size:.0f} MB of memory, so I am restarting. Back in about half a minute."
        return [("service-limit", "Restarting", body)]
