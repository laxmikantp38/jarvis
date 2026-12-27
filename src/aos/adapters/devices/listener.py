"""The main computer's own small server for his other computers.

A separate program surface from the interface: its own port, the Tailscale address only, five
POST routes and nothing else. A caller outside Tailscale's addresses is refused before a byte of
its message is read, and every refusal looks the same from outside.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import threading
from collections.abc import Awaitable, Callable

import uvicorn
from starlette.requests import ClientDisconnect, Request
from starlette.responses import Response
from starlette.types import Receive, Scope, Send

from aos.adapters.devices.network import PATH, Network
from aos.app.devices.envelope import MAX_BYTES, PURPOSES, Refused

log = logging.getLogger(__name__)

BODY_S = 10.0
START_S = 10.0
CONNECTIONS = 64

Handle = Callable[[str, bytes, str, Callable[[], Awaitable[bool]]], Awaitable[bytes]]


def agent_app(
    handle: Handle, network: Network, refused: Callable[[str, str], None]
) -> Callable[[Scope, Receive, Send], Awaitable[None]]:
    async def answer(request: Request) -> bytes:
        address = request.client.host if request.client else ""
        if not network.allowed(address):
            raise Refused("not a Tailscale address")
        purpose = request.url.path.removeprefix(PATH)
        if request.method != "POST" or request.url.path != PATH + purpose:
            raise Refused("no such route")
        if purpose not in PURPOSES:
            raise Refused("no such route")
        raw = await asyncio.wait_for(_body(request), BODY_S)
        return await handle(purpose, raw, address, request.is_disconnected)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return
        request = Request(scope, receive)
        try:
            response = Response(await answer(request), media_type="application/json")
        except ClientDisconnect:
            return
        except (Refused, TimeoutError) as why:
            refused(request.client.host if request.client else "", str(why) or "too slow")
            response = _no()
        except Exception:
            log.exception("a message from another computer could not be handled")
            response = _no()
        await response(scope, receive, send)

    return app


def _no() -> Response:
    return Response(b"refused", status_code=403, headers={"Connection": "close"})


async def _body(request: Request) -> bytes:
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > MAX_BYTES:
            raise Refused("too large")
    return bytes(raw)


class Listener:
    def __init__(
        self, handle: Handle, network: Network, refused: Callable[[str, str], None]
    ) -> None:
        self._network = network
        self._config = uvicorn.Config(
            agent_app(handle, network, refused),
            lifespan="off",
            ws="none",
            log_config=None,
            access_log=False,
            proxy_headers=False,  # the caller's address is the connection's, never a header's
            server_header=False,
            date_header=False,
            limit_concurrency=CONNECTIONS,
            timeout_keep_alive=2,
            timeout_graceful_shutdown=1,
        )
        self._server = uvicorn.Server(self._config)
        self._thread: threading.Thread | None = None
        self.address = ""
        self.port = 0

    def start(self, port: int) -> None:
        """Listening when this returns; `OSError` with the reason when it cannot."""
        sock = self._network.bind(port)
        self.address, self.port = sock.getsockname()[:2]
        self._thread = threading.Thread(
            target=self._run, args=(sock,), name="devices-listener", daemon=True
        )
        self._thread.start()
        for _ in range(int(START_S / 0.05)):
            if self._server.started:
                log.info("other computers may connect on %s:%s", self.address, self.port)
                return
            if not self._thread.is_alive():
                break
            threading.Event().wait(0.05)
        self.stop()
        raise OSError("The listener for other computers did not start.")

    def _run(self, sock: object) -> None:
        with contextlib.suppress(SystemExit, OSError):
            self._server.run(sockets=[sock])  # type: ignore[list-item]

    @property
    def alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def stop(self) -> None:
        self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5)
