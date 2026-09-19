"""A noise the machine makes, because a silent notification is not a wake-up.

Uses whatever the platform already has rather than shipping an audio stack for
one beep. On Windows that is winsound, which is in the standard library; on
anything else it falls back to the terminal bell.

It runs on its own thread and can always be stopped. An alarm that has to run
to completion is one he will kill the process to escape, and then nothing
wakes him tomorrow either.
"""

from __future__ import annotations

import logging
import sys
import threading
import time

if sys.platform == "win32":  # pragma: no cover - platform specific
    import winsound
else:  # pragma: no cover - platform specific
    winsound = None  # type: ignore[assignment]

log = logging.getLogger(__name__)

# Loud enough to carry, low enough not to be a smoke detector.
FREQUENCY_HZ = 880
BEEP_MS = 400
GAP_SECONDS = 0.35

# Stops on its own. Nothing here runs forever.
MAX_SECONDS = 120


class SystemAlarm:
    """Audible on this machine. Nothing leaves it."""

    def __init__(self, max_seconds: int = MAX_SECONDS) -> None:
        self._max_seconds = max_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_sounding(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_sounding:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._sound, name="alarm", daemon=True)
        self._thread.start()
        log.info("alarm sounding for up to %ss", self._max_seconds)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        log.info("alarm stopped")

    def _sound(self) -> None:
        deadline = time.monotonic() + self._max_seconds
        while not self._stop.is_set() and time.monotonic() < deadline:
            _beep()
            self._stop.wait(GAP_SECONDS)


def _beep() -> None:
    """Best effort. A machine that cannot beep must not take the system down."""
    if winsound is not None:
        try:
            winsound.Beep(FREQUENCY_HZ, BEEP_MS)
        except RuntimeError as failure:  # pragma: no cover - no audio device
            log.debug("winsound failed: %s", failure)
        else:
            return

    # The terminal bell. Quiet, and silent under some configurations, which is
    # why it is the fallback rather than the mechanism.
    sys.stdout.write("\a")
    sys.stdout.flush()
    time.sleep(BEEP_MS / 1000)


class SilentAlarm:
    """For dev, and for anyone who does not want their machine shrieking."""

    def __init__(self) -> None:
        self.started = 0

    @property
    def is_sounding(self) -> bool:
        return False

    def start(self) -> None:
        self.started += 1
        log.info("alarm would sound here (silent in this environment)")

    def stop(self) -> None:
        return
