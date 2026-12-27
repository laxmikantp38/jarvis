"""One thread owns the browser. Calls are queued to it with a time limit.

Playwright's sync API may only be used from the thread that started it, and it only answers
page events (routes, popups, downloads) while that thread is inside one of its calls. So the
same thread runs the queued work and, between jobs, keeps the window's events flowing. Nothing
is started or imported until the first job that needs a window.
"""

from __future__ import annotations

import atexit
import logging
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

log = logging.getLogger(__name__)

PUMP_MS = 50
PUMP_FAILURES = 20
IDLE_CHECK_S = 1.0
CLOSE_WAIT_S = 15.0
STOPPED = "stopped by the owner"

T = TypeVar("T")


class NoBrowser(RuntimeError):
    """No browser could be started on this computer."""


class NoWindow(RuntimeError):
    """The browser window is not open."""


class BrowserTimeout(RuntimeError):
    """The browser did not finish in time."""


class Window(Protocol):
    """A started browser. `browsing` is what the jobs work on."""

    browsing: Any

    def alive(self) -> bool: ...

    def pump(self, milliseconds: int) -> None: ...

    def media_playing(self) -> bool: ...

    def close(self) -> None: ...

    def kill(self) -> None:
        """End the browser's processes, from any thread, so a call stuck in it returns."""
        ...


@dataclass(frozen=True)
class _Job:
    run: Callable[[Any], Any] | None
    """None asks for the window to be closed."""
    opens: bool
    future: Future[Any]
    stops: int = 0
    """How many stops there had been when it was asked for; a later one cancels it."""


class BrowserSession:
    def __init__(
        self,
        launch: Callable[[], Window],
        idle_close_s: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._launch = launch
        self._idle_close_s = idle_close_s
        self._clock = clock
        self._jobs: queue.Queue[_Job | None] = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._window: Window | None = None
        self._used = 0.0
        self._checked = 0.0
        self._failures = 0
        self._busy = False
        self._stops = 0
        self._unfinished: set[Future[Any]] = set()

    @property
    def open(self) -> bool:
        return self._window is not None

    def cancel(self) -> bool:
        """Drop what is queued and end the window under a running call; False when idle.

        A browser still starting has no window to end yet: the call that wanted it sees the stop
        when the start is over, and closes it without doing anything in it."""
        with self._lock:
            self._stops += 1
            dropped = bool(self._unfinished)
        while True:
            try:
                job = self._jobs.get_nowait()
            except queue.Empty:
                break
            if job is None:  # a shutdown in progress keeps its place
                self._jobs.put(None)
                break
            if job.future.set_running_or_notify_cancel():
                job.future.set_exception(BrowserTimeout(STOPPED))
        window = self._window
        if self._busy and window is not None:
            with suppress(Exception):
                window.kill()
            return True
        return dropped

    def run(self, job: Callable[[Any], T], timeout: float, *, opens: bool = False) -> T:
        """Run `job(browsing)` on the browser's thread.

        `opens` starts a window when there is none (also one he closed by hand); without it a
        missing window raises `NoWindow`, so asking for the status never opens a browser.
        """
        result: T = self._submit(_Job(job, opens, Future(), self._stops), timeout)
        return result

    def close_window(self, timeout: float = CLOSE_WAIT_S) -> bool:
        """Close the window; False when there was none."""
        if self._thread is None:
            return False
        return bool(self._submit(_Job(None, False, Future(), self._stops), timeout))

    def shutdown(self) -> None:
        with self._lock:
            thread, self._thread = self._thread, None
        if thread is not None and thread.is_alive():
            self._jobs.put(None)
            thread.join(CLOSE_WAIT_S)
        atexit.unregister(self.shutdown)

    def _submit(self, job: _Job, timeout: float) -> Any:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._work, name="browser", daemon=True)
                self._thread.start()
                atexit.register(self.shutdown)
            self._unfinished.add(job.future)
        job.future.add_done_callback(self._finished)
        self._jobs.put(job)
        try:
            return job.future.result(timeout)
        except FutureTimeout:
            job.future.cancel()  # not yet started: it never will
            raise BrowserTimeout(f"the browser did not finish within {timeout:.0f} s") from None

    def _finished(self, future: Future[Any]) -> None:
        with self._lock:
            self._unfinished.discard(future)

    # --- the browser's thread --------------------------------------------------

    def _work(self) -> None:
        while True:
            try:
                job = self._jobs.get_nowait() if self._window else self._jobs.get()
            except queue.Empty:
                self._tend()
                continue
            if job is None:
                self._drop()
                return
            if job.future.set_running_or_notify_cancel():
                self._busy = True
                try:
                    self._perform(job)
                finally:
                    self._busy = False

    def _still_wanted(self, job: _Job) -> None:
        if job.stops != self._stops:
            raise BrowserTimeout(STOPPED)

    def _perform(self, job: _Job) -> None:
        try:
            if job.run is None:
                was = self._window is not None and self._window.alive()
                self._drop()
                job.future.set_result(was)
                return
            self._still_wanted(job)
            if self._window is not None:
                self._tend()  # notices a window closed by hand
            if self._window is not None and not self._window.alive():
                self._drop()
            if self._window is None:
                if not job.opens:
                    raise NoWindow("the browser is not open")
                self._window = self._launch()
                if job.stops != self._stops:  # stopped while it was starting
                    self._drop()
                self._still_wanted(job)
            job.future.set_result(job.run(self._window.browsing))
        except BaseException as failure:  # it belongs to the caller, the thread stays
            job.future.set_exception(failure)
        finally:
            self._used = self._clock()

    def _tend(self) -> None:
        """Let page events through; close a window left idle with nothing playing."""
        window = self._window
        if window is None:
            return
        try:
            window.pump(PUMP_MS)
            if not window.alive():
                self._drop()
                return
            now = self._clock()
            if now - self._checked < IDLE_CHECK_S or now - self._used < self._idle_close_s:
                return
            self._checked = now
            if window.media_playing():
                self._used = now
            else:
                log.info("closing the idle browser")
                self._drop()
        except Exception:  # a tab closing under the pump is nothing; a dead browser is
            self._failures += 1
            if not window.alive() or self._failures >= PUMP_FAILURES:
                log.info("the browser window is gone", exc_info=True)
                self._drop()
        else:
            self._failures = 0

    def _drop(self) -> None:
        window, self._window = self._window, None
        if window is not None:
            try:
                window.close()
            except Exception:
                log.debug("closing the browser failed", exc_info=True)
