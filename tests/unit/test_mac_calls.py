"""Calls through the small Linux system: the real caller and the real guest program, joined by a
real pipe, with a stand-in for the phone library on the far side."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from aos.adapters.channel import telegram_caller
from aos.adapters.channel.telegram_caller import TelegramCaller
from aos.platforms.mac import calls
from aos.ports.caller import CallOutcome, CallResult

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Mac's way of calling")

PHONE = """
import asyncio, enum, os, sys, types
from types import SimpleNamespace as NS

def note(line):
    with open(os.environ["PHONE_LOG"], "a") as log: log.write(line + "\\n")

class CallDeclined(Exception): pass

class Client:
    def __init__(self, name, **login): note("login " + login["session_string"]); print("noise")
    async def start(self): note("connect")
    async def stop(self): note("disconnect")
    async def get_users(self, who): return NS(id=777)

class Status(enum.IntFlag): LEFT_CALL = 22
class Direction(enum.IntFlag): OUTGOING = 1; INCOMING = 2
class ChatUpdate:
    Status = Status
    def __init__(self, chat_id, status): self.chat_id, self.status = chat_id, status
class StreamFrames:
    def __init__(self, chat_id, direction, frames):
        self.chat_id, self.direction, self.frames = chat_id, direction, frames

class PyTgCalls:
    def __init__(self, client): self.handlers = []; self.sent = 0
    def add_handler(self, f): self.handlers.append(f)
    async def start(self): pass
    async def play(self, peer, stream):
        how = os.environ["PHONE"]
        note("play " + (open(stream.what).read() if isinstance(stream.what, str) else "live"))
        if how == "declined": raise CallDeclined("no thanks")
        if how == "ringing":
            try: await asyncio.sleep(60)
            except asyncio.CancelledError: note("stopped ringing"); raise
    async def record(self, peer, stream):
        for f in self.handlers:
            await f(self, StreamFrames(peer, Direction.INCOMING, [NS(frame=b"\\1\\0" * 4800)]))
            await f(self, StreamFrames(5, Direction.INCOMING, [NS(frame=b"\\9\\0" * 4800)]))
    async def send_frame(self, peer, device, data):
        self.sent += 1
        if self.sent == 20:
            note(f"heard {len(data)}")
            for f in self.handlers: await f(self, ChatUpdate(peer, Status.LEFT_CALL))
    async def leave_call(self, peer): note("hang up")

def module(name, **names):
    sys.modules[name] = m = types.ModuleType(name); m.__dict__.update(names)

class Stream:
    def __init__(self, what, *rest): self.what = what
module("pyrogram", Client=Client)
module("pytgcalls", PyTgCalls=PyTgCalls)
module("pytgcalls.types", MediaStream=Stream, RecordStream=Stream, StreamFrames=StreamFrames,
       ChatUpdate=ChatUpdate, Direction=Direction, Device=NS(MICROPHONE=1),
       ExternalMedia=NS(AUDIO=1))
module("pytgcalls.types.raw", AudioParameters=lambda rate, channels: (rate, channels))
"""


@pytest.fixture
def phone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    log = tmp_path / "log"
    log.touch()
    monkeypatch.setenv("PHONE_LOG", str(log))
    monkeypatch.setattr(telegram_caller, "PAUSE_SECONDS", 0.0)

    def caller(how: str, guest: list[str] | None = None) -> tuple[TelegramCaller, Path]:
        monkeypatch.setenv("PHONE", how)
        command = guest or [sys.executable, "-u", "-c", PHONE + "\n" + calls.BOOT]
        library = calls.through_linux(["limactl"], guest=command)
        return TelegramCaller(1, "h", "SECRET", "@me", library=library, length=lambda _p: 0.0), log

    return caller


def test_an_answered_call_plays_the_message_twice(phone: Any, tmp_path: Path) -> None:
    caller, log = phone("answered")
    message = tmp_path / "note.ogg"
    message.write_text("wake-up")
    assert caller.call(message, ring_seconds=20) == CallResult(CallOutcome.ANSWERED)
    lines = log.read_text().split("\n")
    assert lines[:4] == ["login SECRET", "connect", "play wake-up", "play wake-up"]
    assert "hang up" in lines and "disconnect" in lines


def test_a_declined_call_keeps_its_meaning(phone: Any, tmp_path: Path) -> None:
    caller, log = phone("declined")
    message = tmp_path / "note.ogg"
    message.write_text("x")
    result = caller.call(message, ring_seconds=20)
    assert result.outcome is CallOutcome.DECLINED and "no thanks" in result.reason
    assert "disconnect" in log.read_text()


def test_nobody_answering_stops_the_ringing(phone: Any, tmp_path: Path) -> None:
    caller, log = phone("ringing")
    message = tmp_path / "note.ogg"
    message.write_text("x")
    assert caller.call(message, ring_seconds=1).outcome is CallOutcome.MISSED
    assert "stopped ringing" in log.read_text() and "hang up" in log.read_text()


def test_a_live_call_carries_both_voices_and_ends_when_he_hangs_up(phone: Any) -> None:
    import asyncio

    heard: list[bytes] = []

    class Talk:
        def __init__(self, audio: Any) -> None:
            self.over = asyncio.Event()
            audio.play(b"\x05\x00" * 24_000)

        def hear(self, chunk: bytes) -> None:
            heard.append(chunk)

        def hang_up(self) -> None:
            self.over.set()

        async def converse(self) -> str:
            await asyncio.wait_for(self.over.wait(), 15)
            return "he hung up"

    caller, log = phone("answered")
    result = caller.talk(Talk, ring_seconds=20)
    assert result == CallResult(CallOutcome.ANSWERED, "live: he hung up")
    assert heard and set(heard[0]) == {0, 1}  # his voice only, not another chat's
    assert "play live" in log.read_text() and "heard 960" in log.read_text()


def test_a_linux_side_that_cannot_start_is_a_failed_call(phone: Any, tmp_path: Path) -> None:
    caller, _ = phone("answered", guest=["/bin/sh", "-c", "exit 1"])
    message = tmp_path / "note.ogg"
    message.write_text("x")
    result = caller.call(message, ring_seconds=5)
    assert result.outcome is CallOutcome.FAILED and "Linux side" in result.reason


def test_calls_run_directly_where_the_library_is_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    monkeypatch.setattr(calls.importlib.util, "find_spec", lambda _name: object())
    assert calls.library() is importlib.import_module
