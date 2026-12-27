"""Which addresses his computers may use for each other: Tailscale's, and nothing else.

Tailscale encrypts the traffic between them (WireGuard). Its IPv4 range is also used by some
mobile networks, so an address counts as this computer's own only on Tailscale's interface, and a
call leaves from that address or not at all.
"""

from __future__ import annotations

import http.client
import ipaddress
import selectors
import socket
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

import psutil  # type: ignore[import-untyped]

from aos.app.devices.agent import TurnedAway, Unreachable
from aos.app.devices.book import Peer
from aos.app.devices.envelope import MAX_BYTES

V4 = ipaddress.ip_network("100.64.0.0/10")
V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
CONNECT_S = 4.0
LOOK_S = 0.5
PATH = "/v1/"
NO_ADDRESS = "Tailscale is not connected on this computer, so other computers cannot reach it."

Interfaces = Callable[[], Mapping[str, Sequence[Any]]]


def _ip(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        found = ipaddress.ip_address(text.partition("%")[0])
    except ValueError:
        return None
    mapped = getattr(found, "ipv4_mapped", None)
    return mapped or found


@dataclass(frozen=True)
class Network:
    interfaces: Interfaces = field(default=psutil.net_if_addrs)
    loopback_for_tests: bool = False
    """Two processes on one computer, in tests. No setting, variable or argument reaches it."""

    def allowed(self, address: str) -> bool:
        """Whether a computer at this address may be talked to at all."""
        found = _ip(address)
        if found is None:
            return False
        if self.loopback_for_tests:
            return found.is_loopback
        return found in V4 or found in V6

    def own_address(self) -> str:
        """This computer's Tailscale address, or "" when it has none."""
        if self.loopback_for_tests:
            return "127.0.0.1"
        for name, rows in self.interfaces().items():
            found = [ip for row in rows if (ip := _ip(str(row.address))) is not None]
            four = [str(ip) for ip in found if ip in V4]
            six = [str(ip) for ip in found if ip in V6]
            # macOS names it "utun4": there the private IPv6 range is what tells it apart.
            if "tailscale" in name.lower() or (four and six):
                for address in (*four, *six):
                    return address
        return ""

    def bind(self, port: int) -> socket.socket:
        """A socket on this computer's Tailscale address only; `OSError` with the reason."""
        address = self.own_address()
        if not address or not self.allowed(address):
            raise OSError(NO_ADDRESS)
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            if sys.platform == "win32":  # no other program may share or take over the port
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((address, port))
        except OSError:
            sock.close()
            msg = f"Port {port} on the Tailscale address is not free."
            raise OSError(msg) from None
        return sock


class HttpClient:
    """One call at a time to another computer. No proxy, no redirect, a limited answer."""

    def __init__(self, network: Network) -> None:
        self._network = network
        self._aborted = False

    def post(self, peer: Peer, purpose: str, raw: bytes, timeout: float) -> bytes:
        own = self._network.own_address()
        if not own:
            raise Unreachable(NO_ADDRESS)
        if not self._network.allowed(peer.address) or self._aborted:
            raise Unreachable("not a Tailscale address")
        connection = http.client.HTTPConnection(
            peer.address, peer.port, timeout=min(CONNECT_S, timeout), source_address=(own, 0)
        )
        try:
            connection.connect()
            connection.sock.settimeout(timeout)
            headers = {"Content-Type": "application/json", "Connection": "close"}
            connection.request("POST", PATH + purpose, raw, headers)
            self._wait(connection.sock, timeout)
            answer = connection.getresponse()
            body = answer.read(MAX_BYTES + 1)
        except (OSError, http.client.HTTPException, AttributeError) as failure:
            raise Unreachable(type(failure).__name__) from None
        finally:
            connection.close()
        if answer.status != HTTPStatus.OK:
            raise TurnedAway(str(answer.status))
        return body

    def _wait(self, sock: socket.socket, timeout: float) -> None:
        """Until the answer begins, looking up twice a second: closing a socket from another
        thread does not wake a read on every system."""
        until = time.monotonic() + timeout
        with selectors.DefaultSelector() as ready:
            ready.register(sock, selectors.EVENT_READ)
            while not ready.select(LOOK_S):
                if self._aborted or time.monotonic() > until:
                    raise TimeoutError

    def abort(self) -> None:
        self._aborted = True
