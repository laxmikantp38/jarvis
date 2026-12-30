"""The one gate all team work passes, so that talking to the owner always comes first.

While the gate is shut a thread that reaches `rest()` waits right there and carries on from the
same line when it opens: nothing is put back in a queue, repeated or cancelled. `rest()` is only
called between steps (a tool call, a model answer, one platform of a publish), so a step that has
begun is always finished. Heavy work runs in processes of its own (`helper`), which the system
itself suspends and lets go on.

Work the owner asked for during this very talk is part of the talk and is let through; its heavy
processes still wait. Standard library and psutil only; there is one gate per process, `HOLD`.
"""

from __future__ import annotations

import contextlib
import logging
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.common.timeutil import utc_now

log = logging.getLogger(__name__)

LOOK_S = 0.25
"""How often waiting work checks whether it was cancelled meanwhile."""
WORK_NICE = 15
"""The Mac's and Linux's lowest useful priority for heavy work (0 is normal)."""


@dataclass(eq=False)
class _Worker:
    """One thread's piece of team work, for saying who has not paused yet."""

    who: str
    asked: datetime | None
    """When the owner asked for it in a talk; None for the team's own work."""
    resting: bool = False


@dataclass(eq=False)
class _Helper:
    what: str
    process: psutil.Process
    held: bool = False


@dataclass
class Hold:
    now: Callable[[], datetime] = utc_now
    _change: threading.Condition = field(default_factory=threading.Condition)
    _since: datetime | None = None
    _shut_s: float = 0.0
    """How long the gate was shut in all before now, for clocks that must not count it."""
    _shut_at: float = 0.0
    _workers: list[_Worker] = field(default_factory=list)
    _helpers: list[_Helper] = field(default_factory=list)
    _mine: threading.local = field(default_factory=threading.local)

    # ------------------------------------------------------------------ the gate

    @property
    def shut(self) -> bool:
        return self._since is not None

    @property
    def since(self) -> datetime | None:
        return self._since

    def close(self, since: datetime | None = None) -> None:
        """Hold the team. Work asked for from `since` on is the talk's own and goes on."""
        with self._change:
            if self._since is None:
                self._since, self._shut_at = since or self.now(), time.monotonic()
            for helper in self._helpers:
                self._suspend(helper)

    def open(self) -> None:
        with self._change:
            if self._since is None:
                return
            self._since = None
            self._shut_s += time.monotonic() - self._shut_at
            for helper in self._helpers:
                self._let_go(helper)
            self._change.notify_all()

    def lets(self, asked: datetime | None) -> bool:
        """Whether work asked for then may go on now (None: not asked for in a talk)."""
        since = self._since
        return since is None or (asked is not None and asked >= since)

    def rest(self, stop: Callable[[], bool] = lambda: False) -> None:
        """Between two steps: wait here while the owner is talking. `stop` ends the wait.

        Only a thread that said it does team work (`working`) ever waits."""
        worker: _Worker | None = getattr(self._mine, "worker", None)
        if worker is None or self.lets(worker.asked):
            return
        with self._change:
            worker.resting = True
            try:
                while not self.lets(worker.asked) and not stop():
                    self._change.wait(LOOK_S)
            finally:
                worker.resting = False

    @contextlib.contextmanager
    def working(self, who: str, asked: datetime | None = None) -> Iterator[None]:
        """This thread does a piece of team work until the block ends."""
        worker, before = _Worker(who, asked), getattr(self._mine, "worker", None)
        with self._change:
            self._workers.append(worker)
        self._mine.worker = worker
        try:
            yield
        finally:
            self._mine.worker = before
            with self._change:
                self._workers.remove(worker)

    @contextlib.contextmanager
    def turn(self) -> Iterator[None]:
        """Wait for the heavy work before this one; meanwhile this thread counts as resting."""
        worker: _Worker | None = getattr(self._mine, "worker", None)
        if worker is not None:
            worker.resting = True
        with ONE_AT_A_TIME:
            if worker is not None:
                worker.resting = False
            yield

    # ------------------------------------------------------------------ heavy processes

    def adopt(self, pid: int, what: str) -> _Helper | None:
        """Low priority for this process, and suspended with the team from now on."""
        try:
            process = psutil.Process(pid)
        except psutil.Error:  # already finished
            return None
        lower(process)
        _half(process)
        helper = _Helper(what, process)
        with self._change:
            self._helpers.append(helper)
            if self.shut:
                self._suspend(helper)
        return helper

    def drop(self, helper: _Helper | None) -> None:
        with self._change:
            if helper in self._helpers:
                self._helpers.remove(helper)
                self._let_go(helper)

    def _suspend(self, helper: _Helper) -> None:
        """The process and whatever it started (a renderer's own ffmpeg)."""
        if not helper.held:
            helper.held = _each(helper.process, "suspend")

    def _let_go(self, helper: _Helper) -> None:
        if helper.held:
            _each(helper.process, "resume")
            helper.held = False

    def helpers(self) -> list[tuple[str, psutil.Process]]:
        """The heavy processes that run or wait now, for the memory limit."""
        with self._change:
            return [(h.what, h.process) for h in self._helpers]

    def end(self) -> None:
        """Everything is going down: end the heavy processes and whatever they started."""
        for what, process in self.helpers():
            log.info("ending %s", what)
            with contextlib.suppress(psutil.Error):
                for each in (*process.children(recursive=True), process):
                    each.kill()

    def shut_seconds(self) -> float:
        with self._change:
            running = time.monotonic() - self._shut_at if self._since is not None else 0.0
            return self._shut_s + running

    # ------------------------------------------------------------------ what is going on

    def busy(self) -> list[str]:
        """Work that has not paused: members still inside a step, and processes that go on."""
        with self._change:
            threads = [w.who for w in self._workers if not w.resting and not self.lets(w.asked)]
            helpers = [h.what for h in self._helpers if not h.held and h.process.is_running()]
            return threads + helpers

    def held(self) -> list[str]:
        """What is waiting now."""
        with self._change:
            resting = [w.who for w in self._workers if w.resting]
            return resting + [h.what for h in self._helpers if h.held]


def _each(process: psutil.Process, do: str) -> bool:
    """Suspend or resume a process tree: the parent first, so it starts nothing new meanwhile."""
    try:
        getattr(process, do)()
        family = process.children(recursive=True)
    except psutil.NoSuchProcess:
        return True  # finished: nothing left to hold
    except psutil.Error:
        log.warning("could not %s process %s", do, process.pid, exc_info=True)
        return False
    for child in family:
        with contextlib.suppress(psutil.Error):
            getattr(child, do)()
    return True


def lower(process: psutil.Process) -> None:
    with contextlib.suppress(psutil.Error, OSError):
        process.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if sys.platform == "win32" else WORK_NICE)


def raise_own() -> None:
    """The talking process. Only Windows lets a program raise itself; elsewhere work is lowered."""
    if sys.platform == "win32":
        with contextlib.suppress(psutil.Error, OSError):
            psutil.Process().nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)


HOLD = Hold()
ONE_AT_A_TIME = threading.Lock()
"""Held by the one heavy process there may be; the next one waits for it."""
HEAVY_CORES = max(1, (psutil.cpu_count() or 2) // 2)
"""Heavy work never gets more than half of the computer, however many threads it starts."""


def _half(process: psutil.Process) -> None:
    """Keep it, and whatever it starts, on some of the cores. macOS has no such setting: there the
    low priority and the encoder's own thread limit do it."""
    if hasattr(process, "cpu_affinity"):
        with contextlib.suppress(psutil.Error, OSError, ValueError):
            process.cpu_affinity(process.cpu_affinity()[-HEAVY_CORES:])


def wait_for(process: subprocess.Popen[bytes], timeout: float, hold: Hold = HOLD) -> int:
    """The process's exit code; time it spent suspended does not count towards the timeout."""
    began, shut = time.monotonic(), hold.shut_seconds()
    while True:
        try:
            return process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            worked = time.monotonic() - began - (hold.shut_seconds() - shut)
            if worked > timeout:
                raise


def run_heavy(
    command: list[str], timeout: float, what: str, hold: Hold = HOLD
) -> subprocess.CompletedProcess[str]:
    """Like `subprocess.run` with its output captured, as a process the talk can suspend.

    One at a time: a second one waits for its turn, and the wait is not part of its timeout."""
    import tempfile  # noqa: PLC0415 - only for heavy work

    with hold.turn(), tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        # Files, not pipes: a suspended process never leaves a reader hanging on one.
        process = subprocess.Popen(  # noqa: S603 - list args, no shell; built by our own callers
            command, stdin=subprocess.DEVNULL, stdout=out, stderr=err
        )
        helper = hold.adopt(process.pid, what)
        try:
            code = wait_for(process, timeout, hold)
        except BaseException:
            process.kill()
            raise
        finally:
            hold.drop(helper)
        texts = []
        for stream in (out, err):
            stream.seek(0)
            texts.append(stream.read().decode("utf-8", "replace"))
        return subprocess.CompletedProcess(command, code, *texts)
