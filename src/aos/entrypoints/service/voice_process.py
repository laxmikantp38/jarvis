"""The service's side of the talking process: starts it, keeps it alive, and speaks for it.

Offers exactly what `VoiceLive` offers, so the interface, the settings page and live calls do not
care where the voice runs. While the process is starting or gone, the mic icon says so.
"""

from __future__ import annotations

import base64
import contextlib
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any

import psutil  # type: ignore[import-untyped,unused-ignore]

from aos.adapters.system.settings import Settings
from aos.app.devices import wake_client
from aos.app.system.talking import Talking
from aos.app.team import facts
from aos.common import paths
from aos.entrypoints.service.identity_wiring import identity_for, speaks_elsewhere
from aos.entrypoints.service.voice_wiring import OFF_STATE, Publish
from aos.entrypoints.talk.pipe import Pipe, PipeError
from aos.platforms.process import NO_WINDOW

if TYPE_CHECKING:
    from aos.app.identity.engine import IdentityEngine

log = logging.getLogger(__name__)

VOICE, CALL = "talking to the voice", "a live call"
NOT_READY = "The voice is still starting. Try again in a moment."
SETUP_S, RECORD_S, STOP_S = 15.0, 25.0, 4.0
AGAIN_S = (2.0, 10.0, 30.0, 60.0)
"""Waits before it is started again; from the first one after it has run well for a while."""
RAN_WELL_S = 120.0
SILENT = frozenset({"off", "muted", "error"})


def command() -> list[str]:
    return [sys.executable, "-m", "aos.entrypoints.talk"]


def engaged(state: dict[str, Any]) -> bool:
    """Whether a talk is open, from what the voice shows."""
    if state.get("state") in SILENT:
        return False
    return state.get("phase") not in {"idle", "sleeping"} or bool(state.get("member"))


def _end_tree(pid: int) -> None:
    """The process and its own child (on Windows the interpreter is a child of its launcher)."""
    with contextlib.suppress(psutil.Error):
        process = psutil.Process(pid)
        for each in (*process.children(recursive=True), process):
            with contextlib.suppress(psutil.Error):
                each.kill()


class VoiceProcess:
    def __init__(self, talking: Talking, argv: Callable[[], list[str]] = command) -> None:
        self._talking = talking
        self._argv = argv
        self._lock = threading.RLock()
        self._settings: Settings | None = None
        self._publish: Publish = lambda _state: None
        self._power: Callable[[], str] = lambda: ""
        self._pipe: Pipe | None = None
        self._process: subprocess.Popen[bytes] | None = None
        self._ready = False
        self._state: dict[str, Any] = dict(OFF_STATE)
        self._muted = self._on_call = self._bye = self._stopping = False
        self._failures = 0
        self._started_at = 0.0
        self._again: threading.Timer | None = None

    # ------------------------------------------------------------------ lifecycle

    def start(self, settings: Settings, publish: Publish, power: Callable[[], str]) -> bool:
        if not settings.voice_app.enabled:
            return False
        self._settings, self._publish, self._power = settings, publish, power
        self._muted = settings.voice_app.start_muted
        parts = identity_for(settings)
        parts.tap.elsewhere = (self._record, lambda: self._tell("stop_recording"))
        parts.engine.changed = lambda: self._tell("profiles_changed")
        speaks_elsewhere(self._speaker)
        self._launch()
        return True

    def stop(self) -> None:
        with self._lock:
            self._stopping = True
            pipe, process, again = self._pipe, self._process, self._again
        if again is not None:
            again.cancel()
        if pipe is not None:
            pipe.close()  # its input ends: it closes the mic and camera, then leaves
        if process is not None:
            try:
                process.wait(STOP_S)
            except subprocess.TimeoutExpired:
                log.warning("the voice did not stop by itself; ending it")
                process.kill()

    def _launch(self) -> None:
        with self._lock:
            if self._stopping:
                return
            argv = [*self._argv(), *(["--muted"] if self._muted or self._on_call else [])]
            assert self._settings is not None  # noqa: S101 - set by start
            env = dict(os.environ, AOS_ENVIRONMENT=self._settings.environment)
            self._ready, self._started_at = False, time.monotonic()
            try:
                process = subprocess.Popen(  # noqa: S603 - our own module, list args, no shell
                    argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    cwd=paths.project_root(), env=env, creationflags=NO_WINDOW,
                )  # fmt: skip
            except OSError:
                log.exception("the voice could not be started")
                self._retry()
                return
            assert process.stdin is not None  # noqa: S101 - asked for just above
            assert process.stdout is not None  # noqa: S101
            pipe = Pipe(process.stdout, process.stdin, self._handlers(), "voice-asks")
            self._process, self._pipe = process, pipe
        starting = {"enabled": True, "muted": self._muted, "text": "Voice is starting"}
        self._show({**OFF_STATE, **starting})
        threading.Thread(
            target=self._read, args=(pipe, process), name="voice-pipe", daemon=True
        ).start()

    def _read(self, pipe: Pipe, process: subprocess.Popen[bytes]) -> None:
        pipe.run()
        code = process.wait()
        with self._lock:
            if self._stopping or self._pipe is not pipe:
                return
            self._ready, self._pipe = False, None
        log.error("the voice stopped by itself (exit %s); starting it again", code)
        self._talking.closed(VOICE)
        self._show({
            **OFF_STATE, "enabled": True, "state": "error", "text": "Voice stopped, starting again",
        })  # fmt: skip
        self._retry()

    def _retry(self) -> None:
        with self._lock:
            if time.monotonic() - self._started_at > RAN_WELL_S:
                self._failures = 0
            wait = AGAIN_S[min(self._failures, len(AGAIN_S) - 1)]
            self._failures += 1
            self._again = threading.Timer(wait, self._launch)
            self._again.daemon = True
            self._again.start()

    @property
    def pid(self) -> int | None:
        return self._process.pid if self._process is not None and self._ready else None

    def answers(self) -> bool:
        try:
            self._call("snapshot")
        except PipeError:
            return False
        return True

    def end_stuck(self) -> None:
        """End the process; it is started again like after any other stop."""
        if self._process is not None:
            _end_tree(self._process.pid)

    # ------------------------------------------------------------------ what it tells and asks us

    def _handlers(self) -> dict[str, Callable[..., Any]]:
        return {
            "ready": self._on_ready,
            "state": self._on_state,
            "bye": self._on_bye,
            "log": lambda level, name, text: logging.getLogger(name).log(level, "%s", text),
            "seen": self._on_seen,
            "look": self._look,
            "wake": self._wake,
            "facts": facts.block_for,
        }

    def _on_ready(self, pid: int) -> None:
        self._ready = True
        log.info("the voice runs in its own process (%s)", pid)

    def _on_state(self, state: dict[str, Any]) -> None:
        if engaged(state):
            self._talking.opened(VOICE)
        else:
            stood_by = state.get("phase") == "sleeping"
            self._talking.closed(VOICE, said_bye=self._bye or stood_by)
            self._bye = False
        self._show(state)

    def _on_bye(self) -> None:
        self._bye = True

    def _on_seen(self, seen: dict[str, str]) -> None:
        engine: IdentityEngine = identity_for(self._known()).engine
        engine.last_seen.update({k: datetime.fromisoformat(v) for k, v in seen.items()})

    def _look(self) -> tuple[str, bool]:
        desk = wake_client.published()
        return self._read_power(), desk is not None and desk.shared

    @staticmethod
    def _wake(body: dict[str, Any]) -> tuple[bool, str]:
        desk = wake_client.published()
        if desk is None:
            return True, ""
        verdict = desk.wake(body)
        return verdict.answer, verdict.why

    # ------------------------------------------------------------------ what the service asks it

    def snapshot(self) -> dict[str, Any]:
        if self._ready:
            try:
                return dict(self._call("snapshot"))
            except PipeError:
                log.debug("the voice did not say its state", exc_info=True)
        return dict(self._state)

    def set_muted(self, muted: bool) -> dict[str, Any]:
        self._muted = muted
        try:
            return dict(self._call("set_muted", muted, timeout=SETUP_S))
        except PipeError:
            return {**self._state, "muted": muted}

    def setup(self, rescan: bool = False) -> dict[str, Any]:
        return dict(self._ask("setup", rescan, otherwise={"enabled": False}, timeout=SETUP_S))

    def choose(self, device: str | None, sensitivity: tuple[str, float] | None) -> bool:
        return bool(self._ask("choose", device, sensitivity, otherwise=False, timeout=SETUP_S))

    def forget_samples(self, name: str) -> bool:
        return bool(self._ask("forget_samples", name, otherwise=False, timeout=SETUP_S))

    def choose_talk(self, picks: dict[str, Any]) -> bool:
        return bool(self._ask("choose_talk", picks, otherwise=False))

    def camera(self) -> dict[str, Any]:
        return dict(self._ask("camera", otherwise={}))

    def picture(self, watched: bool = False) -> bytes:
        return base64.b64decode(self._ask("picture", watched, otherwise=""))

    def set_camera(self, on: bool) -> bool:
        return bool(self._ask("set_camera", on, otherwise=False, timeout=SETUP_S))

    def say_something(self) -> bool:
        return bool(self._ask("say_something", otherwise=False))

    def talk(self, member: str = "") -> str:
        """Empty when a talk opens; otherwise why it does not."""
        if not self._known().voice_app.enabled:
            return "The voice is turned off in settings."
        if not self._ready:
            return NOT_READY
        return str(self._ask("talk", member, otherwise="The voice is not running."))

    def mic_level(self) -> dict[str, Any]:
        return dict(self._ask("mic_level", otherwise={"listening": False, "level": 0.0}))

    def hold_for_call(self) -> None:
        self._on_call = True
        self._talking.opened(CALL)
        self._ask("hold_for_call", otherwise=None)

    def release_after_call(self) -> None:
        self._on_call = False
        self._talking.closed(CALL)
        self._ask("release_after_call", otherwise=None)

    # ------------------------------------------------------------------ inside

    def _record(self) -> bytes:
        """One enrolment phrase from its microphone; empty when none came."""
        return base64.b64decode(self._ask("record", otherwise="", timeout=RECORD_S))

    def _speaker(self) -> tuple[str, bool]:
        """Who the open talk's check heard, and whether private things are kept from them."""
        guarded = self._known().identity.guard_private
        found = self._ask("speaker", otherwise={"line": "", "withheld": guarded})
        return str(found["line"]), bool(found["withheld"])

    def _known(self) -> Settings:
        assert self._settings is not None  # noqa: S101 - only asked once it was started
        return self._settings

    def _read_power(self) -> str:
        try:
            return self._power()
        except Exception:
            return ""

    def _call(self, do: str, *args: Any, timeout: float = 5.0) -> Any:
        pipe = self._pipe
        if pipe is None:
            raise PipeError(NOT_READY)
        return pipe.call(do, *args, timeout=timeout)

    def _ask(self, do: str, *args: Any, otherwise: Any, timeout: float = 5.0) -> Any:
        try:
            return self._call(do, *args, timeout=timeout)
        except PipeError as failure:
            log.info("the voice could not %s: %s", do, failure)
            return otherwise

    def _tell(self, do: str) -> None:
        pipe = self._pipe
        if pipe is not None:
            pipe.tell(do)

    def _show(self, state: dict[str, Any]) -> None:
        self._state = dict(state)
        try:
            self._publish(state)
        except Exception:
            log.debug("could not publish the voice state", exc_info=True)
