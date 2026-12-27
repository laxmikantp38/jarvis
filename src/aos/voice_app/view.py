"""The engine's view inside the service: it keeps the current state and publishes each change.

No window: every state change (and, while speaking, the voice level about ten times a second)
goes to one `publish` callback, which the service sends to the interface as `voice.state`.
The level ticker is a thread that sleeps on an event until the voice speaks, so it costs
nothing while idle.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from aos.voice_app.look import State, loudness, phase_of, status_text

log = logging.getLogger(__name__)

LEVEL_EVERY_S = 0.1
"""About ten level updates a second while speaking."""

Publish = Callable[[dict[str, Any]], None]


class StateView:
    def __init__(self, publish: Publish, name: str, power: Callable[[], str] = lambda: "") -> None:
        self._publish = publish
        self._read_power = power
        self._name = name
        self._lock = threading.Lock()
        self._state = State.LISTENING
        self._member = ""
        self._hint = ""
        self._detail = ""
        self._notices: dict[str, str] = {}
        self._power = ""
        self._muted = False
        self._mic_ok = False
        self._level = 0.0
        self._speaking = threading.Event()
        self._ended = threading.Event()
        self._level_of: Callable[[], float] = lambda: 0.0
        self.words: Callable[[str, str], None] = lambda _who, _text: None
        """Hears each finished turn, on this computer only: a goodbye ends the discussion."""
        self._ticker: threading.Thread | None = None

    # ------------------------------------------------------------------ the engine's View

    def show(self, state: State, member: str = "") -> None:
        with self._lock:
            if state is not State.ERROR:
                self._detail = ""
            self._state, self._member, self._hint = state, member, ""
            if state is State.MUTED:
                self._muted = True
            elif state is not State.ERROR:
                self._muted = False
        if state is State.SPEAKING:
            self._speaking.set()
        else:
            self._speaking.clear()
            self._level = 0.0
        self._send()

    def hint(self, phase: str) -> None:
        """The talk's finer step (follow_up, executing, ...), until the next state."""
        with self._lock:
            changed, self._hint = self._hint != phase, phase
        if changed:
            self._send()

    def transcript(self, who: str, text: str) -> None:
        """Not published: what was said stays in the activity log, never on the event stream."""
        self.words(who, text)

    def power(self, state: str) -> None:
        with self._lock:
            changed, self._power = self._power != state, state
        if changed:
            self._send()

    # ------------------------------------------------------------------ the service's side

    def fail(self, detail: str) -> None:
        """An error with the reason shown by the mic icon ("no microphone found")."""
        with self._lock:
            self._detail = detail
        self.show(State.ERROR)

    def muted_for(self, detail: str) -> None:
        """Muted for a reason shown by the mic icon ("On a call")."""
        self.show(State.MUTED)
        with self._lock:
            self._detail = detail
        self._send()

    def notice(self, about: str, text: str) -> None:
        """A standing problem ("wake word off: ..."), shown while idle until cleared."""
        with self._lock:
            changed = self._notices.get(about, "") != text
            self._notices[about] = text
        if changed:
            self._send()

    def mic(self, ok: bool) -> None:
        with self._lock:
            changed, self._mic_ok = self._mic_ok != ok, ok
        if changed:
            self._send()

    def follow_level(self, level_of: Callable[[], float]) -> None:
        """Read the playback level while speaking; the ticker starts on first use."""
        self._level_of = level_of
        if self._ticker is None:
            self._ticker = threading.Thread(target=self._tick, name="voice-level", daemon=True)
            self._ticker.start()

    def close(self) -> None:
        self._ended.set()
        self._speaking.set()  # wakes the ticker so it can end

    @property
    def state(self) -> State:
        return self._state

    def snapshot(self) -> dict[str, Any]:
        """What the API and the event carry. A switched-off service shows as off while idle."""
        with self._lock:
            state, member, detail = self._state, self._member, self._detail
            hint = self._hint
            muted, mic_ok, level = self._muted, self._mic_ok, self._level
            power = self._power
            notice = next((text for _k, text in sorted(self._notices.items()) if text), "")
        try:  # read only when it can change what shows: not ten times a second while speaking
            if state in (State.LISTENING, State.MUTED):
                power = self._read_power() or power
        except Exception:  # the switch could not be read: what the engine last saw
            log.debug("could not read the power switch", exc_info=True)
        if state is State.LISTENING and not member and power == "off":
            state = State.OFF
        return {
            "state": state.value,
            "phase": phase_of(state, member, hint),
            "muted": muted,
            "member": member,
            "mic_ok": mic_ok,
            "enabled": True,
            "power": power,
            "level": round(level, 2),
            "text": notice
            if notice and state in (State.LISTENING, State.DND) and not member
            else status_text(state, self._name, member, detail),
        }

    def _send(self) -> None:
        with contextlib.suppress(Exception):  # a failed push must never stop the voice
            self._publish(self.snapshot())

    def _tick(self) -> None:
        while not self._ended.is_set():
            self._speaking.wait()
            if self._ended.is_set():
                return
            while self._speaking.is_set() and not self._ended.is_set():
                self._level = loudness(self._level_of())
                self._send()
                time.sleep(LEVEL_EVERY_S)
