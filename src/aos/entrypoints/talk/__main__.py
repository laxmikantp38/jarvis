"""`python -m aos.entrypoints.talk`: started by the service only (`service.voice_process`).

Everything the voice used to share with the service in memory comes over the pipe: the power
switch, the team's facts, which computer answers, and the enrolment phrases. Log lines go back to
the service too, so there is still one log file with one writer. It ends when the service does.
"""

from __future__ import annotations

import base64
import contextlib
import logging
import os
import signal
import sys
import threading
from collections.abc import Mapping
from types import SimpleNamespace
from typing import Any

from aos.adapters.system.settings import Settings, load_settings
from aos.app.devices import wake_client
from aos.app.devices.wake import Verdict
from aos.app.identity.talk import speaker_line
from aos.app.system.talking import says_bye
from aos.app.team import facts
from aos.common.workhold import raise_own
from aos.entrypoints.service.identity_wiring import identity_for
from aos.entrypoints.service.voice_wiring import VoiceLive
from aos.entrypoints.talk.pipe import Pipe, PipeError
from aos.platforms import part

log = logging.getLogger("aos.talk")

LOOK_EVERY_S = 10.0
"""How often it asks the service what can change without the voice noticing."""
ASK_S = 2.0
VOICE_CALLS = (
    "snapshot", "set_muted", "setup", "choose", "forget_samples", "choose_talk", "camera",
    "set_camera", "say_something", "talk", "mic_level", "hold_for_call", "release_after_call",
)  # fmt: skip


class ToService(logging.Handler):
    """Log records, written by the service into its own file (which masks secrets)."""

    def __init__(self, pipe: Pipe) -> None:
        super().__init__()
        self._pipe = pipe

    def emit(self, record: logging.LogRecord) -> None:
        if record.name == "aos.entrypoints.talk.pipe":
            return  # about the pipe itself: it would only go round
        text = record.getMessage()
        if record.exc_info:
            text += "\n" + logging.Formatter().formatException(record.exc_info)
        self._pipe.tell("log", record.levelno, record.name, text)


class ServiceDesk:
    """Which of his computers answers: the service's desk, asked over the pipe."""

    def __init__(self) -> None:
        self.pipe: Pipe | None = None
        self.shared = False

    def wake(self, body: Mapping[str, Any]) -> Verdict:
        assert self.pipe is not None  # noqa: S101 - set before the voice starts
        answer, why = self.pipe.call("wake", dict(body), timeout=ASK_S)
        return Verdict(bool(answer), str(why))


class Talker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.live = VoiceLive()
        self.identity = identity_for(settings)
        self.desk = ServiceDesk()
        self.power = ""
        self.pipe: Pipe | None = None
        self._seen: dict[str, str] = {}

    def handlers(self) -> dict[str, Any]:
        own = {
            "record": lambda: base64.b64encode(self.identity.tap.record()).decode(),
            "picture": self.picture,
            "stop_recording": self.identity.tap.stop,
            "speaker": self.speaker,
            "profiles_changed": self.profiles_changed,
        }
        return own | {name: getattr(self.live, name) for name in VOICE_CALLS}

    def start(self, pipe: Pipe) -> None:
        self.pipe = self.desk.pipe = pipe
        wake_client.publish(self.desk)
        facts.publish(SimpleNamespace(live=self.live_facts))  # type: ignore[arg-type]
        self.look()
        self.live.on_words = self.heard
        self.live.start(self.settings, self.publish, self.read_power)

    def publish(self, state: dict[str, Any]) -> None:
        assert self.pipe is not None  # noqa: S101 - set by start
        self.pipe.tell("state", state)

    def heard(self, who: str, text: str) -> None:
        if who == "You" and says_bye(text) and self.pipe is not None:
            self.pipe.tell("bye")

    def live_facts(self) -> str:
        assert self.pipe is not None  # noqa: S101 - set by start
        speaker = self.speaker()
        return str(self.pipe.call("facts", speaker["line"], not speaker["withheld"], timeout=ASK_S))

    def picture(self, watched: bool) -> str:
        return base64.b64encode(self.live.picture(watched)).decode()

    def speaker(self) -> dict[str, Any]:
        talk = self.identity.talk
        return {
            "line": speaker_line(talk.speaker, self.settings.owner_name),
            "withheld": talk.withholds_private(),
        }

    def profiles_changed(self) -> None:
        """Somebody was enrolled or deleted: an answer from before no longer counts."""
        self.identity.engine.epoch += 1

    def read_power(self) -> str:
        self.look()
        return self.power

    def look(self) -> None:
        if self.pipe is None:
            return
        with contextlib.suppress(PipeError):
            self.power, self.desk.shared = self.pipe.call("look", timeout=ASK_S)
        seen = {k: v.isoformat() for k, v in dict(self.identity.engine.last_seen).items()}
        if seen != self._seen:
            self._seen = seen
            self.pipe.tell("seen", seen)


def _own_streams() -> tuple[Any, Any]:
    """The pipe's two ends; anything a library prints then goes to the error stream instead."""
    reader, writer = os.fdopen(os.dup(0), "rb"), os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    with open(os.devnull, "rb") as nothing:
        os.dup2(nothing.fileno(), 0)
    return reader, writer


def main() -> int:
    reader, writer = _own_streams()
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl-C is for the service, which then ends us
    raise_own()
    part("machine").prepare()
    settings = load_settings()
    if "--muted" in sys.argv:
        settings.voice_app.start_muted = True
    talker = Talker(settings)
    pipe = Pipe(reader, writer, talker.handlers(), "voice-answers")
    root = logging.getLogger()
    root.setLevel(settings.logging.level.upper())
    root.addHandler(ToService(pipe))
    ended = threading.Event()

    def read() -> None:
        pipe.run()
        ended.set()

    threading.Thread(target=read, name="voice-pipe", daemon=True).start()
    talker.start(pipe)
    pipe.tell("ready", os.getpid())
    while not ended.wait(LOOK_EVERY_S):
        talker.look()
    talker.live.stop()
    return 0


if __name__ == "__main__":
    code = main()
    sys.stderr.flush()
    os._exit(code)  # a library's own thread (audio, camera) must not keep a silent process alive
