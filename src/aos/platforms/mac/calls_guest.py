"""Runs inside the small Linux system for one phone call (see `calls.py`, which sends it there).

It stands alone: nothing of this project exists on that side, only Python, pyrogram (kurigram)
and py-tgcalls. It reads requests from its input, answers on its output, passes the call's
audio both ways, and signs out and ends when its input closes. The login stays in memory; a
message to play is kept in a private temporary folder until the end of the call.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import importlib
import json
import os
import queue
import struct
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any

HEADER = struct.Struct(">IB")
JSON, AUDIO = 0, 1
MOST_WAITING = 50
"""Half a second of the voice: after a stall the oldest is dropped, so the talk never lags."""


class Guest:
    def __init__(self, out: Any, folder: Path) -> None:
        self.out = out
        self.folder = folder
        self.types: Any = None
        self.raw: Any = None
        self.client: Any = None
        self.calls: Any = None
        self.peer = 0
        self.doing: dict[int, asyncio.Task[None]] = {}
        self.frames: asyncio.Queue[bytes] = asyncio.Queue(MOST_WAITING)
        self.sender: asyncio.Task[None] | None = None

    def send(self, kind: int, data: bytes) -> None:
        self.out.write(HEADER.pack(len(data), kind) + data)
        self.out.flush()

    def tell(self, **message: Any) -> None:
        self.send(JSON, json.dumps(message).encode())

    # ------------------------------------------------------------------ requests

    def take(self, kind: int, data: bytes) -> None:
        if kind == AUDIO:
            if self.frames.full():
                self.frames.get_nowait()
            self.frames.put_nowait(data)
            return
        request = json.loads(data)
        if request["do"] == "cancel":
            task = self.doing.get(int(request["which"]))
            if task is not None:
                task.cancel()
            return
        self.doing[int(request["id"])] = asyncio.create_task(self.answer(request))

    async def answer(self, request: dict[str, Any]) -> None:
        number = int(request["id"])
        try:
            result = await getattr(self, "do_" + request["do"])(request)
        except Exception as failure:
            self.tell(id=number, error=type(failure).__name__, text=str(failure)[:300])
        else:
            self.tell(id=number, result=result)
        finally:
            self.doing.pop(number, None)

    async def do_sign_in(self, request: dict[str, Any]) -> None:
        login = dict(request["login"])
        client = importlib.import_module("pyrogram").Client(login.pop("name"), **login)
        await client.start()
        self.client = client

    async def do_start(self, request: dict[str, Any]) -> None:
        del request
        self.types = importlib.import_module("pytgcalls.types")
        self.raw = importlib.import_module("pytgcalls.types.raw")
        self.calls = importlib.import_module("pytgcalls").PyTgCalls(self.client)
        self.calls.add_handler(self.on_update)
        await self.calls.start()

    async def do_find(self, request: dict[str, Any]) -> int:
        return int((await self.client.get_users(request["who"])).id)

    async def do_play(self, request: dict[str, Any]) -> None:
        self.peer = int(request["peer"])
        stream = request["stream"]
        if not stream["live"]:
            path = self.folder / f"message{stream['suffix']}"
            path.write_bytes(base64.b64decode(stream["file"]))
            await self.calls.play(self.peer, self.types.MediaStream(str(path)))
            return
        audio = self.raw.AudioParameters(int(stream["rate"]), 1)
        await self.calls.play(
            self.peer, self.types.MediaStream(self.types.ExternalMedia.AUDIO, audio)
        )
        while not self.frames.empty():
            self.frames.get_nowait()
        self.sender = asyncio.create_task(self.speak())

    async def do_record(self, request: dict[str, Any]) -> None:
        audio = self.raw.AudioParameters(int(request["rate"]), 1)
        await self.calls.record(int(request["peer"]), self.types.RecordStream(True, audio))

    async def do_leave(self, request: dict[str, Any]) -> None:
        await self.calls.leave_call(int(request["peer"]))

    # ------------------------------------------------------------------ the call

    async def speak(self) -> None:
        device = self.types.Device.MICROPHONE
        while True:
            frame = await self.frames.get()
            try:
                await self.calls.send_frame(self.peer, device, frame)
            except Exception:  # the library says so when he has hung up
                self.tell(event="left")
                return

    async def on_update(self, _client: Any, update: Any) -> None:
        if getattr(update, "chat_id", None) != self.peer:
            return
        if isinstance(update, self.types.StreamFrames):
            if update.direction & self.types.Direction.INCOMING:
                for frame in update.frames:
                    self.send(AUDIO, frame.frame)
        elif isinstance(update, self.types.ChatUpdate) and (
            update.status & self.types.ChatUpdate.Status.LEFT_CALL
        ):
            self.tell(event="left")

    async def close(self) -> None:
        tasks = [*self.doing.values(), *([self.sender] if self.sender else [])]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.calls is not None and self.peer:
            with contextlib.suppress(Exception):  # usually the call is already over
                await asyncio.wait_for(self.calls.leave_call(self.peer), 3)
        if self.client is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(self.client.stop(), 5)


def _read(source: Any, inbox: queue.Queue[tuple[int, bytes] | None], wake: Any) -> None:
    """On its own thread: requests and audio in, None when the other side is gone."""
    while True:
        head = source.read(HEADER.size)
        if len(head) < HEADER.size:
            break
        size, kind = HEADER.unpack(head)
        data = source.read(size)
        if len(data) < size:
            break
        inbox.put((kind, data))
        wake()
    inbox.put(None)
    wake()


async def serve(source: Any, out: Any) -> None:
    loop = asyncio.get_running_loop()
    inbox: queue.Queue[tuple[int, bytes] | None] = queue.Queue()
    news = asyncio.Event()

    def wake() -> None:
        with contextlib.suppress(RuntimeError):  # the loop has already ended
            loop.call_soon_threadsafe(news.set)

    with tempfile.TemporaryDirectory() as folder:
        guest = Guest(out, Path(folder))
        threading.Thread(target=_read, args=(source, inbox, wake), daemon=True).start()
        guest.tell(id=0, result="ready")
        try:
            while True:
                await news.wait()
                news.clear()
                while not inbox.empty():
                    item = inbox.get_nowait()
                    if item is None:
                        return
                    guest.take(*item)
        finally:
            await guest.close()


def main() -> None:
    # Only answers may use the output: whatever a library prints goes to the error stream.
    out = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    asyncio.run(serve(sys.stdin.buffer, out))
    os._exit(0)  # the reader thread and the library's own threads must not keep it open


if __name__ == "__main__":
    main()
