"""The service's own voice: started and stopped with the host, muted from the header mic icon.

`VoiceLive` is always on the runtime but stays empty until `start`, and the voice modules
(audio, Gemini) are imported only when `[voice_app] enabled` is true. The engine runs on its
own thread with its own asyncio loop; a crash there is caught, logged and shown as the state
"error" on the icon, and never takes the service down. The next unmute starts it again.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from aos.adapters.system.settings import Settings

if TYPE_CHECKING:
    from aos.voice_app.activity import Activity
    from aos.voice_app.view import StateView
    from aos.voice_app.wiring import App

log = logging.getLogger(__name__)

Publish = Callable[[dict[str, Any]], None]
Builder = Callable[[Settings, "Activity", "StateView"], "App"]
ON_A_CALL = "On a call"
OFF_STATE: dict[str, Any] = {
    "state": "off",
    "phase": "idle",
    "muted": False,
    "member": "",
    "mic_ok": False,
    "enabled": False,
    "power": "",
    "level": 0.0,
    "text": "Voice is turned off in settings",
}


def _real_builder() -> Builder:
    from aos.entrypoints.service.identity_wiring import identity_for
    from aos.voice_app.wiring import build

    def with_identity(settings: Settings, activity: Activity, view: StateView) -> App:
        return build(settings, activity, view, identity_for(settings).talk)

    return with_identity


class VoiceLive:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._settings: Settings | None = None
        self._publish: Publish = lambda _state: None
        self._power: Callable[[], str] = lambda: ""
        self._builder: Builder | None = None
        self._view: StateView | None = None
        self._app: App | None = None
        self._thread: threading.Thread | None = None
        self._activity: Activity | None = None
        self._muted = False
        self._on_call = False
        """A live Telegram call is on: the PC voice is held muted so two voices never answer."""

        self.on_words: Callable[[str, str], None] = lambda _who, _text: None

    # ------------------------------------------------------------------ lifecycle

    def start(
        self,
        settings: Settings,
        publish: Publish,
        power: Callable[[], str],
        builder: Builder | None = None,
    ) -> bool:
        """Start listening (or muted, as configured); False when the voice is turned off."""
        if not settings.voice_app.enabled:
            return False
        self._settings, self._publish, self._power = settings, publish, power
        self._muted = settings.voice_app.start_muted
        try:
            from aos.voice_app.activity import Activity
            from aos.voice_app.view import StateView

            self._builder = builder or _real_builder()
            self._view = StateView(self._send, settings.agent_name, power=self._read_power)
            self._view.words = self.on_words
            self._activity = Activity(console=False)
        except Exception:  # a missing library must not stop the service
            log.exception("the voice could not be loaded")
            return False
        self._launch()
        return True

    def stop(self) -> None:
        with self._lock:
            app, self._app = self._app, None
            thread, self._thread = self._thread, None
        if app is not None:
            try:
                app.close()
            except Exception:
                log.warning("the voice did not close cleanly", exc_info=True)
        if thread is not None:
            thread.join(3.0)
        if self._view is not None:
            self._view.close()

    # ------------------------------------------------------------------ the mic icon

    def snapshot(self) -> dict[str, Any]:
        view = self._view
        if view is None:
            return dict(OFF_STATE)
        return view.snapshot()

    def set_muted(self, muted: bool) -> dict[str, Any]:
        """Muted closes the mic stream; unmuting a voice that stopped starts it again."""
        with self._lock:
            self._muted = muted
            app, view = self._app, self._view
            if view is None:
                return dict(OFF_STATE)
            if self._on_call:  # remembered for after the call; the PC voice stays held
                return self.snapshot()
            alive = self._thread is not None and self._thread.is_alive()
            if not muted and (app is None or app.engine is None or not alive):
                self._relaunch()
                self._end_quiet()
            elif app is not None and app.engine is not None:
                app.set_muted(muted)
            else:  # no engine (missing keys) and muting: say muted until it can start
                from aos.voice_app.look import State

                view.show(State.MUTED)
        return self.snapshot()

    # ------------------------------------------------------------------ Settings > Voice

    def setup(self, rescan: bool = False) -> dict[str, Any]:
        """What the Voice section shows; only `enabled: false` while the voice is off."""
        app = self._app
        if app is None or self._view is None:
            return {"enabled": False}
        return {"enabled": True, **app.setup(rescan)}

    def choose(self, device: str | None, sensitivity: tuple[str, float] | None) -> bool:
        """Keep a pick and use it at once; False when it cannot be taken."""
        with self._lock:
            app = self._app
        if app is None:
            return False
        if device is not None:
            app.pick_device(device)
        return sensitivity is None or app.pick_sensitivity(*sensitivity)

    def forget_samples(self, name: str) -> bool:
        with self._lock:
            app = self._app
        return app is not None and app.forget_samples(name)

    def choose_talk(self, picks: dict[str, Any]) -> bool:
        with self._lock:
            app = self._app
        return app is not None and app.pick_talk(picks)

    def camera(self) -> dict[str, Any]:
        """{on, wanted, problem}; empty while the voice is not running."""
        app = self._app
        return app.camera() if app is not None else {}

    def picture(self, watched: bool = False) -> bytes:
        app = self._app
        return app.picture(watched) if app is not None else b""

    def set_camera(self, on: bool) -> bool:
        with self._lock:
            app = self._app
        return app is not None and app.set_camera(on)

    def say_something(self) -> bool:
        app = self._app
        return app is not None and app.say_something()

    def talk(self, member: str = "") -> str:
        """Start a talk without the wake word; the reason when it may not, else empty."""
        with self._lock:
            app, thread, on_call = self._app, self._thread, self._on_call
            muted = self._muted
        if self._view is None:
            return "The voice is turned off in settings."
        if self._read_power() == "off":
            return "The system is off. Turn it on first."
        if on_call:
            return "A phone call is on now."
        if muted:
            return "The microphone is muted. Unmute it first."
        if app is None or thread is None or not thread.is_alive():
            return "The voice is not running."
        return app.talk(member)

    def mic_level(self) -> dict[str, Any]:
        app = self._app
        return app.mic_level() if app is not None else {"listening": False, "level": 0.0}

    # ------------------------------------------------------------------ a live Telegram call

    def hold_for_call(self) -> None:
        """Pause the PC voice for a live call: mic closed, shown muted "On a call"."""
        with self._lock:
            self._on_call = True
            app, view = self._app, self._view
            if app is not None and app.engine is not None:
                app.set_muted(True)
        if view is not None:
            view.muted_for(ON_A_CALL)

    def release_after_call(self) -> None:
        """The call is over: back to how he left it (listening, or muted if he muted it)."""
        with self._lock:
            if not self._on_call:
                return
            self._on_call = False
            muted = self._muted
        if self._view is not None:
            self.set_muted(muted)

    # ------------------------------------------------------------------ inside

    def _launch(self) -> None:
        settings, view, builder = self._settings, self._view, self._builder
        activity = self._activity
        if settings is None or view is None or builder is None or activity is None:
            return
        try:
            app = builder(settings, activity, view)
        except Exception as failure:
            log.exception("the voice could not start")
            view.fail(f"Voice could not start: {failure}"[:120])
            return
        with self._lock:
            self._app = app
        engine = app.engine
        if engine is None:  # missing keys: the view already says which
            return
        thread = threading.Thread(target=self._run, args=(app,), name="voice-engine", daemon=True)
        with self._lock:
            self._thread = thread
        thread.start()
        app.open_camera()
        if self._muted:
            app.set_muted(True)
        else:
            from aos.voice_app.look import State

            # clears a muted or error state left from before; do not disturb survives a restart
            view.show(State.DND if engine.quiet else State.LISTENING)
            app.open_mic()

    def _end_quiet(self) -> None:
        """Unmuting from the mic icon ends do not disturb, even on a freshly started voice."""
        app = self._app
        if app is not None and app.engine is not None and app.engine.quiet is not None:
            app.engine.mute(False)

    def _relaunch(self) -> None:
        old, self._app = self._app, None
        if old is not None:
            try:
                old.close()
            except Exception:
                log.warning("the stopped voice did not close cleanly", exc_info=True)
        self._launch()

    def _run(self, app: App) -> None:
        engine = app.engine
        if engine is None:
            return
        try:
            engine.run()
        except Exception as failure:
            log.exception("the voice crashed")
            if app.mic is not None:
                app.mic.close()
            app.view.mic(False)
            app.view.fail(f"Voice stopped: {failure}"[:120])
            return
        if not engine.stopping:
            app.view.fail("Voice stopped")

    def _read_power(self) -> str:
        try:
            return self._power()
        except Exception:
            return ""

    def _send(self, state: dict[str, Any]) -> None:
        try:
            self._publish(state)
        except Exception:
            log.debug("could not publish the voice state", exc_info=True)
