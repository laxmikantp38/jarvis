"""Quit everything: the owner's way to switch the whole service off until he opens the app again.

A quit writes the quit flag first (the startup loop reads it and does not restart the service),
logs the request, and asks the service to stop a moment later, so the reply to the request still
goes out. The stop itself is the service's ordinary clean stop: the voice and its mic, Telegram,
the scheduler and the lock all go the way they go on Ctrl-C. If the process has still not ended
a minute later (a thread that never returns), it is ended hard, so the loop never waits forever.
"""

from __future__ import annotations

import contextlib
import logging
import os
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from aos.common.workhold import HOLD, Hold

log = logging.getLogger(__name__)

STOP_AFTER_S = 1.5
"""Long enough for the HTTP reply (and the app's own close) before the service goes."""
HARD_EXIT_AFTER_S = 60.0
SOURCES = frozenset({"app", "voice", "limits"})

Emit = Callable[..., Any]


class QuitSwitch:
    def __init__(
        self,
        flag: Path,
        emit: Emit,
        now: Callable[[], datetime],
        *,
        stop_after_s: float = STOP_AFTER_S,
        hard_exit: Callable[[int], object] = os._exit,
    ) -> None:
        self.flag = flag
        self._emit = emit
        self._now = now
        self._stop_after_s = stop_after_s
        self._hard_exit = hard_exit
        self._reopen: Callable[[int], object] | None = None
        self._stop: Callable[[], None] | None = None
        self._lock = threading.Lock()
        self._requested = False

    def bind(
        self, stop: Callable[[], None], reopen: Callable[[int], object] | None = None
    ) -> None:
        """The service's own clean stop, and what opens everything again after this process id
        has ended (the host sets both once it is running)."""
        self._stop, self._reopen = stop, reopen

    def clear(self) -> None:
        """A service that starts is wanted: a quit left behind no longer applies."""
        with contextlib.suppress(OSError):
            self.flag.unlink(missing_ok=True)

    @property
    def requested(self) -> bool:
        return self._requested

    def request(self, source: str) -> bool:
        """Write the flag, log it and stop shortly; False when a quit was already under way."""
        who = source if source in SOURCES else "app"
        with self._lock:
            if self._requested:
                return False
            self._requested = True
        self.flag.parent.mkdir(parents=True, exist_ok=True)
        self.flag.write_text(f"{self._now().isoformat()} {who}\n", encoding="utf-8")
        try:
            self._emit("system.quit_requested", data={"source": who})
        except Exception:  # a failing log must never keep the service running
            log.warning("could not log the quit", exc_info=True)
        log.info("quit requested from %s; stopping in %.1f s", who, self._stop_after_s)
        timer = threading.Timer(self._stop_after_s, self._go)
        timer.daemon = True
        timer.start()
        return True

    def restart(self, source: str) -> bool:
        """Quit, and have everything opened again. False when a quit was already under way.

        Raises OSError, with nothing stopped, when what opens it again could not be started."""
        if self._reopen is None:
            msg = "restarting is not available in this run"
            raise OSError(msg)
        if self._requested:
            return False
        self._reopen(os.getpid())
        return self.request(source)

    def leave(self, hold: Hold = HOLD) -> None:
        """After the clean stop of a quit: end a render still going, and this process with it.

        At once, so the job is not written down as failed: it stays open and resumes next time."""
        if not self._requested:
            return
        hold.end()
        logging.shutdown()
        self._hard_exit(0)

    def _go(self) -> None:
        if self._stop is None:
            log.warning("quit requested, but nothing is bound to stop")
            return
        self._stop()
        backstop = threading.Timer(HARD_EXIT_AFTER_S, self._hard_exit, args=(0,))
        backstop.daemon = True  # ends with the process; it only fires if the process hangs
        backstop.start()
