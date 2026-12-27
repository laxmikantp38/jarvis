"""The voice in its own process: the pipe, a crash, and what the two sides ask each other."""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.adapters.system.settings import Settings
from aos.app.system.talking import Talking
from aos.common.workhold import Hold
from aos.entrypoints.service import voice_process
from aos.entrypoints.service.voice_process import VoiceProcess, engaged
from aos.entrypoints.talk.pipe import Pipe, PipeError

FAKE = '''
import os, sys, threading
from aos.entrypoints.talk.pipe import Pipe
from aos.entrypoints.talk.__main__ import _own_streams
reader, writer = _own_streams()
print("a library prints this")  # must not get into the pipe
state = {"state": "listening", "phase": "idle", "member": "", "mic_ok": True, "enabled": True}
ended = threading.Event()
def talk(member):
    if member == "crash":
        os._exit(7)
    pipe.tell("state", {**state, "phase": "listening", "member": "Mona"})
    return ""
def end(bye):
    if bye:
        pipe.tell("bye")
    pipe.tell("state", state)
handlers = {"snapshot": lambda: {**state, "power": pipe.call("look")[0], "argv": sys.argv[1:]},
            "talk": talk, "set_camera": lambda on: end(on) or True,
            "facts_of": lambda: pipe.call("facts", "", True),
            "speaker": lambda: {"line": "unknown speaker", "withheld": True},
            "stop_recording": lambda: None, "profiles_changed": lambda: pipe.tell("log", 20, "voice", "told")}
pipe = Pipe(reader, writer, handlers, "fake")
threading.Thread(target=lambda: (pipe.run(), ended.set()), daemon=True).start()
pipe.tell("ready", os.getpid())
ended.wait()
os._exit(0)
'''


def until(true: Callable[[], object], limit: float = 15.0) -> None:
    began = time.monotonic()
    while not true():
        assert time.monotonic() - began < limit, "it took too long"
        time.sleep(0.02)


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    script = tmp_path / "fake_voice.py"
    script.write_text(FAKE, encoding="utf-8")
    parts = SimpleNamespace(
        tap=SimpleNamespace(elsewhere=None), engine=SimpleNamespace(changed=None, last_seen={})
    )
    monkeypatch.setattr(voice_process, "identity_for", lambda _settings: parts)
    monkeypatch.setattr(voice_process, "speaks_elsewhere", lambda _speaker: None)
    monkeypatch.setattr(voice_process, "AGAIN_S", (0.1,))
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join(sys.path))
    hold, shown = Hold(), []
    talking = Talking(hold, resume_after_s=0.5)
    voice = VoiceProcess(talking, argv=lambda: [sys.executable, str(script)])
    voice.start(Settings(), shown.append, lambda: "on")
    until(lambda: voice._ready)
    yield SimpleNamespace(voice=voice, shown=shown, hold=hold, talking=talking, parts=parts)
    talking.stop()
    voice.stop()


def test_a_talk_pauses_the_team_and_its_end_starts_the_quiet_time(rig: SimpleNamespace) -> None:
    assert rig.voice.snapshot()["power"] == "on", "the state asks the service for the switch"
    assert rig.voice.talk() == ""
    until(lambda: rig.hold.shut, limit=2)
    assert rig.shown[-1]["member"] == "Mona"
    rig.voice.set_camera(False)  # the fake ends its talk, without a goodbye
    until(lambda: rig.shown[-1]["member"] == "")
    assert rig.hold.shut
    until(lambda: not rig.hold.shut, limit=3)


def test_a_spoken_goodbye_lets_the_team_go_on_at_once(rig: SimpleNamespace) -> None:
    rig.talking._resume_after = 60
    rig.voice.talk()
    until(lambda: rig.hold.shut)
    rig.voice.set_camera(True)
    until(lambda: not rig.hold.shut, limit=2)


def test_a_crash_is_shown_the_team_goes_on_and_the_voice_starts_again(rig: SimpleNamespace) -> None:
    rig.voice.talk()
    until(lambda: rig.hold.shut)
    first = rig.voice._process.pid
    assert rig.voice.talk("crash") == "The voice is not running."
    until(lambda: any(s["state"] == "error" for s in rig.shown))
    until(lambda: rig.voice._ready and rig.voice._process.pid != first)
    until(lambda: not rig.hold.shut, limit=3)


def test_muted_survives_a_restart(rig: SimpleNamespace) -> None:
    rig.voice.set_muted(True)
    first = rig.voice._process.pid
    rig.voice.talk("crash")
    until(lambda: rig.voice._ready and rig.voice._process.pid != first)
    assert rig.voice.snapshot()["argv"] == ["--muted"], "the microphone never opens in between"


def test_a_live_call_is_a_talk_too(rig: SimpleNamespace) -> None:
    rig.voice.hold_for_call()
    assert rig.hold.shut
    rig.voice.release_after_call()
    until(lambda: not rig.hold.shut, limit=3)


def test_who_speaks_comes_from_the_voice_and_is_guarded_without_an_answer(
    rig: SimpleNamespace,
) -> None:
    assert rig.voice._speaker() == ("unknown speaker", True)
    rig.voice.stop()
    rig.voice._settings.identity.guard_private = True
    rig.voice._pipe = None
    assert rig.voice._speaker() == ("", True), "no answer: private things stay private"


def test_it_ends_when_the_service_ends(rig: SimpleNamespace) -> None:
    process = rig.voice._process
    rig.voice.stop()
    assert process.wait(5) == 0


@pytest.mark.parametrize(
    ("state", "phase", "member", "open_"),
    [("listening", "idle", "", False), ("wake", "activated", "", True),
     ("listening", "follow_up", "Mona", True), ("speaking", "responding", "Mona", True),
     ("dnd", "sleeping", "", False), ("muted", "idle", "", False), ("error", "idle", "", False)],
)  # fmt: skip
def test_which_states_are_a_talk(state: str, phase: str, member: str, open_: bool) -> None:
    assert engaged({"state": state, "phase": phase, "member": member}) is open_


# --- the pipe ----------------------------------------------------------------------------------


def _pair(handlers: dict[str, Any]) -> tuple[Pipe, Pipe]:
    a_in, b_out = os.pipe()
    b_in, a_out = os.pipe()
    a = Pipe(os.fdopen(a_in, "rb"), os.fdopen(a_out, "wb"), {}, "a")
    b = Pipe(os.fdopen(b_in, "rb"), os.fdopen(b_out, "wb"), handlers, "b")
    for each in (a, b):
        threading.Thread(target=each.run, daemon=True).start()
    return a, b


def test_answers_errors_and_a_slow_answer() -> None:
    def broken() -> None:
        msg = "no camera"
        raise ValueError(msg)

    asker, other = _pair({"add": lambda x, y: x + y, "broken": broken, "slow": lambda: time.sleep(1)})
    waiting = threading.Thread(target=lambda: asker.call("slow"), daemon=True)
    waiting.start()
    assert asker.call("add", 2, 3) == 5, "a slow answer holds up nothing else"
    with pytest.raises(PipeError, match="no camera"):
        asker.call("broken")
    with pytest.raises(PipeError, match="no answer"):
        asker.call("slow", timeout=0.1)
    waiting.join()
    other.close()
    with pytest.raises(PipeError):
        asker.call("add", 1, 1, timeout=2)
