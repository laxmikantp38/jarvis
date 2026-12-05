"""The scheduler's loop, on its own thread so it can be watched and, when dead, restarted.

It runs one piece of work every interval. A piece of work that raises is logged and the loop
carries on; a piece that never returns leaves the thread alive but silent, which the watchdog
sees as a stale `last_tick`. A thread that is still alive is never replaced: two loops running
the same tick is worse than one slow one.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime

log = logging.getLogger(__name__)


class TickLoop:
    def __init__(
        self, interval: float, now: Callable[[], datetime], stop: threading.Event | None = None
    ) -> None:
        self._interval = interval
        self._now = now
        self._stop = stop or threading.Event()
        self._work: Callable[[], None] | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.started_at: datetime | None = None
        self.last_tick: datetime | None = None
        """When a piece of work last finished without raising."""
        self.last_error = ""

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def started(self) -> bool:
        return self._work is not None

    def start(self, work: Callable[[], None]) -> None:
        with self._lock:
            self._work = work
            self.started_at = self._now()
            self._spawn()

    def restart_if_dead(self) -> bool:
        """Start a new thread when the old one is gone. False when it is alive or never started."""
        with self._lock:
            if self._work is None or self.alive or self._stop.is_set():
                return False
            self._spawn()
            return True

    def stop(self) -> None:
        self._stop.set()

    def join(self, timeout: float) -> None:
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    def _spawn(self) -> None:
        self._thread = threading.Thread(target=self._run, name="tick-loop", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        work = self._work
        if work is None:  # pragma: no cover - guarded by start
            return
        while True:
            try:
                work()
                self.last_tick = self._now()
                self.last_error = ""
            except Exception as failure:  # one bad tick must not end the loop
                log.exception("the tick failed; trying again next time")
                self.last_error = f"{type(failure).__name__}: {failure}"
            if self._stop.wait(self._interval):
                return
