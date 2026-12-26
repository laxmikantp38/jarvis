"""Telegram calls on a Mac: directly on Apple Silicon, through a small Linux system on Intel.

The call library (py-tgcalls) has no build for Intel Macs, but it has one for Linux. When it is
not installed here and the Linux system made by `scripts/mac/setup.sh` is, `library` returns
stand-ins with the same names the caller already uses, so ringing, repeating, retrying and the
live conversation are the same code on every system. Each stand-in passes its call to
`calls_guest.py`, which runs inside Linux for the length of one phone call.

The two sides talk over the program's own input and output: a 5-byte header (length, kind), then
JSON or raw audio. The Telegram login travels that way too and is never written inside Linux.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import enum
import importlib
import importlib.util
import itertools
import json
import logging
import shutil
import struct
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any

log = logging.getLogger(__name__)

NAME = "calls"
"""The Linux system's name in Lima."""
HEADER = struct.Struct(">IB")
JSON, AUDIO = 0, 1
READY_S = 60.0
BOOT_S = 240.0
CLOSE_S = 10.0
BOOT = (
    "import sys; f = sys.stdin.buffer; n = int(f.readline());"
    " exec(compile(f.read(n), 'calls_guest', 'exec'))"
)
"""The guest's program arrives as the first thing it reads, so nothing is installed there."""


class CallLineError(ConnectionError):
    """The Linux side could not be started, or ended during the call."""


def lima() -> str | None:
    found = shutil.which("limactl") or str(Path.home() / ".local" / "bin" / "limactl")
    return found if Path(found).is_file() else None


def library() -> Callable[[str], Any]:
    """`importlib.import_module` when calls work here directly, otherwise the Linux stand-ins."""
    if importlib.util.find_spec("pytgcalls") is not None or lima() is None:
        return importlib.import_module
    if not (Path.home() / ".lima" / NAME).is_dir():
        return importlib.import_module
    return through_linux([lima() or "limactl"])


# --------------------------------------------------------------------------- the line


async def _run(command: list[str], timeout: float) -> str:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(process.communicate(), timeout)
    except TimeoutError as slow:
        process.kill()
        msg = f"{Path(command[0]).name} {command[1]} took over {timeout:.0f} s"
        raise CallLineError(msg) from slow
    return out.decode(errors="replace").strip()


async def ensure_running(limactl: str) -> None:
    """The Linux system stops when the Mac restarts; start it when a call needs it."""
    status = [limactl, "list", NAME, "--format", "{{.Status}}"]
    if await _run(status, CLOSE_S) == "Running":
        return
    log.info("starting the Linux system for calls")
    await _run([limactl, "start", "--tty=false", NAME], BOOT_S)
    if await _run(status, CLOSE_S) != "Running":
        msg = "the Linux system for calls did not start"
        raise CallLineError(msg)


def guest_command(limactl: str) -> list[str]:
    start = 'exec "$HOME/calls/bin/python" -u -c "$0"'
    return [limactl, "shell", "--workdir", "/tmp", NAME, "bash", "-c", start, BOOT]  # noqa: S108


class Line:
    """One running guest: requests with answers, audio both ways, and news about the call."""

    def __init__(self, command: list[str]) -> None:
        self._command = command
        self._ids = itertools.count(1)
        self._waiting: dict[int, asyncio.Future[Any]] = {}
        self._process: asyncio.subprocess.Process | None = None
        self._reader: asyncio.Task[None] | None = None
        self.on_audio: Callable[[bytes], Any] | None = None
        self.on_left: Callable[[], Any] | None = None
        self.gone = False

    async def open(self) -> None:
        program = Path(__file__).with_name("calls_guest.py").read_bytes()
        self._process = await asyncio.create_subprocess_exec(
            *self._command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
        )
        ready: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._waiting[0] = ready
        self._reader = asyncio.create_task(self._read())
        self._pipe().write(f"{len(program)}\n".encode() + program)
        try:
            await asyncio.wait_for(ready, READY_S)
        except TimeoutError as slow:
            msg = "the Linux side did not answer"
            raise CallLineError(msg) from slow

    def _pipe(self) -> asyncio.StreamWriter:
        if self._process is None or self._process.stdin is None or self.gone:
            msg = "the Linux side is not connected"
            raise CallLineError(msg)
        return self._process.stdin

    async def _read(self) -> None:
        assert self._process is not None and self._process.stdout is not None  # noqa: S101
        source = self._process.stdout
        try:
            while True:
                size, kind = HEADER.unpack(await source.readexactly(HEADER.size))
                data = await source.readexactly(size)
                if kind == AUDIO:
                    if self.on_audio is not None:
                        await self.on_audio(data)
                    continue
                await self._news(json.loads(data))
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            await self._ended()

    async def _news(self, message: dict[str, Any]) -> None:
        if message.get("event") == "left":
            await self._left()
            return
        waiting = self._waiting.pop(int(message.get("id", -1)), None)
        if waiting is None or waiting.done():
            return
        if "error" in message:
            # The library's own error name: the caller tells "declined" from "failed" by it.
            kind = type(str(message["error"]), (Exception,), {})
            waiting.set_exception(kind(str(message.get("text", ""))))
        else:
            waiting.set_result(message.get("result"))

    async def _left(self) -> None:
        if self.on_left is not None:
            await self.on_left()

    async def _ended(self) -> None:
        self.gone = True
        for waiting in self._waiting.values():
            if not waiting.done():
                waiting.set_exception(CallLineError("the Linux side ended"))
        self._waiting.clear()
        await self._left()

    def _send(self, kind: int, data: bytes) -> None:
        self._pipe().write(HEADER.pack(len(data), kind) + data)

    async def ask(self, do: str, **inputs: Any) -> Any:
        number = next(self._ids)
        answer: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._send(JSON, json.dumps({"id": number, "do": do, **inputs}).encode())
        self._waiting[number] = answer
        try:
            return await answer
        except asyncio.CancelledError:  # the ring time is over: stop ringing there too
            self._waiting.pop(number, None)
            with contextlib.suppress(CallLineError):
                self._send(JSON, json.dumps({"id": 0, "do": "cancel", "which": number}).encode())
            raise

    async def audio(self, frame: bytes) -> None:
        self._send(AUDIO, frame)
        await self._pipe().drain()

    async def close(self) -> None:
        """The guest signs out and ends when its input closes."""
        process = self._process
        if process is None:
            return
        if process.stdin is not None:
            process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), CLOSE_S)
        except TimeoutError:
            process.kill()
            await process.wait()
        if self._reader is not None:
            await self._reader


# --------------------------------------------------------------------------- the stand-ins


class Direction(enum.IntFlag):
    OUTGOING = 1
    INCOMING = 2


class Device(enum.IntFlag):
    MICROPHONE = 1


class ExternalMedia(enum.IntFlag):
    AUDIO = 1


class Status(enum.IntFlag):
    LEFT_CALL = 1


@dataclass
class ChatUpdate:
    chat_id: int
    status: Status


ChatUpdate.Status = Status  # type: ignore[attr-defined]


@dataclass
class StreamFrames:
    chat_id: int
    direction: Direction
    frames: list[Any]


@dataclass
class AudioParameters:
    bitrate: int = 48_000
    channels: int = 1


@dataclass
class MediaStream:
    source: str | ExternalMedia
    audio_parameters: AudioParameters = field(default_factory=AudioParameters)

    def as_json(self) -> dict[str, Any]:
        if isinstance(self.source, ExternalMedia):
            return {"live": True, "rate": self.audio_parameters.bitrate}
        path = Path(self.source)
        content = base64.b64encode(path.read_bytes()).decode()
        return {"live": False, "file": content, "suffix": path.suffix}


@dataclass
class RecordStream:
    audio: bool = True
    audio_parameters: AudioParameters = field(default_factory=AudioParameters)


def through_linux(limactl: list[str], *, guest: list[str] | None = None) -> Callable[[str], Any]:
    """Stand-ins for `pyrogram` and `pytgcalls`. `guest` is another way to run it, for tests."""

    class Client:
        def __init__(self, name: str, **login: Any) -> None:
            self._login = {"name": name, **login}
            self.line = Line(guest or guest_command(limactl[0]))

        async def start(self) -> None:
            if guest is None:
                await ensure_running(limactl[0])
            try:
                await self.line.open()
                await self.line.ask("sign_in", login=self._login)
            except BaseException:
                await self.line.close()
                raise

        async def get_users(self, who: str) -> Any:
            return SimpleNamespace(id=int(await self.line.ask("find", who=who)))

        async def stop(self) -> None:
            await self.line.close()

    class PyTgCalls:
        def __init__(self, client: Client) -> None:
            self._line = client.line
            self._handlers: list[Callable[[Any, Any], Any]] = []
            self._peer = 0

        async def start(self) -> None:
            self._line.on_audio, self._line.on_left = self._heard, self._over
            await self._line.ask("start")

        async def play(self, peer: int, stream: MediaStream) -> None:
            self._peer = peer
            await self._line.ask("play", peer=peer, stream=stream.as_json())

        async def record(self, peer: int, stream: RecordStream) -> None:
            await self._line.ask("record", peer=peer, rate=stream.audio_parameters.bitrate)

        async def send_frame(self, peer: int, device: Device, data: bytes) -> None:
            del peer, device
            await self._line.audio(data)

        async def leave_call(self, peer: int) -> None:
            await self._line.ask("leave", peer=peer)

        def add_handler(self, handler: Callable[[Any, Any], Any]) -> None:
            self._handlers.append(handler)

        def remove_handler(self, handler: Callable[[Any, Any], Any]) -> None:
            self._handlers.remove(handler)

        async def _tell(self, update: Any) -> None:
            for handler in list(self._handlers):
                await handler(None, update)

        async def _heard(self, data: bytes) -> None:
            frames = [SimpleNamespace(frame=data)]
            await self._tell(StreamFrames(self._peer, Direction.INCOMING, frames))

        async def _over(self) -> None:
            await self._tell(ChatUpdate(self._peer, Status.LEFT_CALL))

    modules = {
        "pyrogram": SimpleNamespace(Client=Client),
        "pytgcalls": SimpleNamespace(PyTgCalls=PyTgCalls),
        "pytgcalls.types": SimpleNamespace(
            ChatUpdate=ChatUpdate,
            Device=Device,
            Direction=Direction,
            ExternalMedia=ExternalMedia,
            MediaStream=MediaStream,
            RecordStream=RecordStream,
            StreamFrames=StreamFrames,
        ),
        "pytgcalls.types.raw": SimpleNamespace(AudioParameters=AudioParameters),
    }
    return modules.__getitem__
