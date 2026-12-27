"""A small local proxy that is the browser's only way out, so every request is checked.

Route handlers do not see redirected requests, popups' first bytes are easy to miss and a name
can resolve differently a second later (DNS rebinding). Here every connection, whatever caused
it, arrives as a host name; it is resolved once, every address is checked, and the connection
is made to the checked address. It listens on 127.0.0.1 and can only reach public addresses.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import urlsplit

from aos.app.execution.browser_guard import AddressGuard, Refused, Unresolved

log = logging.getLogger(__name__)

_HEAD_LIMIT = 65_536
_HEAD_SECONDS = 30.0
_CONNECT_SECONDS = 15.0
_CHUNK = 65_536
_KEPT = 50
_LOOKUPS = 32
_CROWDED = 20
"""The browser opens at most 32 connections through one proxy and holds on to quiet ones, so after
a few videos the next page waited for a free one until it timed out."""
_QUIET_S = 4.0
_SWEEP_S = 1.0
_FORBIDDEN = b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"


class GuardProxy:
    def __init__(self, guard: AddressGuard) -> None:
        self._guard = guard
        self._loop: asyncio.AbstractEventLoop | None = None
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self.port = 0
        self.refused: deque[str] = deque(maxlen=_KEPT)
        """Why recent connections were refused, for the tool's answer."""
        self._tunnels: dict[asyncio.StreamWriter, float] = {}
        """Each open connection's browser side, and when anything last passed through it."""

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._serve, name="browser-proxy", daemon=True)
        self._thread.start()
        if not self._ready.wait(10) or not self.port:
            msg = "the browser's address filter did not start"
            raise RuntimeError(msg)

    def stop(self) -> None:
        loop, thread = self._loop, self._thread
        self._thread = self._loop = None
        if loop is not None and thread is not None:
            loop.call_soon_threadsafe(loop.stop)
            thread.join(5)

    def _serve(self) -> None:
        loop = asyncio.new_event_loop()
        loop.set_exception_handler(_quiet_resets)
        try:
            # Slow or missing names must not queue every other connection behind them.
            loop.set_default_executor(ThreadPoolExecutor(_LOOKUPS, "browser-dns"))
            server = loop.run_until_complete(
                asyncio.start_server(self._client, "127.0.0.1", 0, limit=_HEAD_LIMIT)
            )
            self.port = server.sockets[0].getsockname()[1]
            self._loop = loop
            sweeper = loop.create_task(self._sweep())
            self._ready.set()
            loop.run_forever()
            server.close()
            sweeper.cancel()
            for task in asyncio.all_tasks(loop):
                task.cancel()
            loop.run_until_complete(asyncio.sleep(0.05))
        finally:
            self._ready.set()
            loop.close()

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        remote: asyncio.StreamWriter | None = None
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), _HEAD_SECONDS)
            host, port, forward = _target(head)
            upstream, remote = await self._connect(host, port)
            if forward is None:
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:
                remote.write(forward)
            self._tunnels[writer] = time.monotonic()

            def used() -> None:
                self._tunnels[writer] = time.monotonic()

            await asyncio.gather(_pipe(reader, remote, used), _pipe(upstream, writer, used))
        except Refused as why:
            if not isinstance(why, Unresolved):
                self.refused.append(str(why))
                log.warning("browser request refused: %s", why)
            writer.write(_FORBIDDEN)
        except (OSError, ValueError, TimeoutError, asyncio.IncompleteReadError,
                asyncio.LimitOverrunError, RuntimeError):  # fmt: skip  # also: Python exiting
            with contextlib.suppress(OSError):
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
        except asyncio.CancelledError:
            pass
        finally:
            self._tunnels.pop(writer, None)
            for side in (writer, remote):
                if side is not None:
                    with contextlib.suppress(OSError, RuntimeError):
                        side.close()

    async def _sweep(self) -> None:
        """When crowded, close the connections quiet the longest; the browser opens new ones."""
        while True:
            await asyncio.sleep(_SWEEP_S)
            for writer in _to_close(self._tunnels, time.monotonic()):
                self._tunnels.pop(writer, None)
                with contextlib.suppress(OSError, RuntimeError):
                    writer.close()  # its reader ends too, and that closes the far side

    async def _connect(
        self, host: str, port: int
    ) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        loop = asyncio.get_running_loop()
        addresses = await loop.run_in_executor(None, self._guard.check_host, host, port)
        failure: OSError | None = None
        for address in addresses:  # the checked address itself, never the name again
            try:
                return await asyncio.wait_for(
                    asyncio.open_connection(address, port), _CONNECT_SECONDS
                )
            except OSError as error:
                failure = error
        raise failure or OSError("no address to connect to")


def _to_close[T](tunnels: dict[T, float], now: float) -> list[T]:
    """The quiet ones over the crowded mark, longest quiet first; a busy one is never closed."""
    quiet = sorted((at, n) for n, at in enumerate(tunnels.values()) if now - at >= _QUIET_S)
    keys = list(tunnels)
    return [keys[n] for _at, n in quiet[: max(0, len(tunnels) - _CROWDED)]]


def _quiet_resets(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
    """The browser drops connections all the time; on Windows that is not worth a traceback."""
    if not isinstance(context.get("exception"), ConnectionError):
        loop.default_exception_handler(context)


def _target(head: bytes) -> tuple[str, int, bytes | None]:
    """(host, port, what to send on) of a proxy request; None means it is a tunnel."""
    lines = head.decode("latin-1").split("\r\n")
    method, address, version = lines[0].split(" ", 2)
    if method == "CONNECT":
        parts = urlsplit(f"//{address}")
        return parts.hostname or "", parts.port or 443, None
    parts = urlsplit(address)
    if parts.scheme != "http":
        raise Refused("only http and https addresses")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    kept = [
        line
        for line in lines[1:]
        if line and not line.lower().startswith(("proxy-", "connection:", "keep-alive:"))
    ]
    # One request per connection, so a second one cannot ride on this checked destination.
    sent = "\r\n".join([f"{method} {path} {version}", *kept, "Connection: close", "", ""])
    return parts.hostname or "", parts.port or 80, sent.encode("latin-1")


async def _pipe(
    source: asyncio.StreamReader, sink: asyncio.StreamWriter, used: Callable[[], None]
) -> None:
    try:
        while data := await source.read(_CHUNK):
            used()
            sink.write(data)
            await sink.drain()
    except (OSError, RuntimeError):
        pass
    finally:
        with contextlib.suppress(OSError, RuntimeError):
            sink.close()
