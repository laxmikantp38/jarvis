"""Two of his computers in one test: real keys, real messages, fake credential stores."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aos.app.devices.agent import TurnedAway, Unreachable
from aos.app.devices.book import About, DeviceBook, Peer
from aos.app.devices.envelope import Refused
from aos.app.devices.hub import Hub
from aos.app.devices.keys import Identity, create
from aos.app.devices.mailbox import Mailbox
from aos.app.devices.pairing import Pairing

TAILNET = "100.101.102.103"


class Keyring:
    """The credential store, in memory."""

    def __init__(self) -> None:
        self.kept: dict[str, str] = {}

    def get(self, name: str) -> str | None:
        return self.kept.get(name)

    def set(self, name: str, value: str) -> None:
        self.kept[name] = value


class Clock:
    def __init__(self, at: float | None = None) -> None:
        self.at = time.time() if at is None else at

    def __call__(self) -> float:
        return self.at

    def pass_(self, seconds: float) -> None:
        self.at += seconds


def identity() -> Identity:
    return create(Keyring(), "device_key_test")


def about(host: str = "second", system: str = "windows") -> About:
    return About(host, system, ("Open apps",), 8431)


def peer_of(who: Identity, name: str, system: str = "windows", **extra: Any) -> Peer:
    values = {"host": name, "os": system, "address": TAILNET, "port": 8431, **extra}
    return Peer(id=who.id, public=who.public, name=name, **values)


@dataclass
class World:
    """The main computer (a `Hub`) with one paired computer called "second"."""

    folder: Path
    clock: Clock = field(default_factory=Clock)
    hub_key: Identity = field(default_factory=identity)
    agent_key: Identity = field(default_factory=identity)
    told: list[tuple[str, dict[str, object]]] = field(default_factory=list)
    hold_s: float = 0.0
    paired: bool = True

    def __post_init__(self) -> None:
        self.book = DeviceBook(self.folder / "hub.json", "first")
        if self.paired:
            self.book.add(peer_of(self.agent_key, "second"))
        self.pairing = Pairing()
        self.hub = Hub(
            identity=self.hub_key,
            book=self.book,
            pairing=self.pairing,
            about=lambda: about("first"),
            tell=lambda kind, facts: self.told.append((kind, facts)),
            now=self.clock,
            hold_s=self.hold_s,
            box=lambda: Mailbox(start_s=0.4, run_s=1.0),
        )
        self.clock.pass_(0.01)

    def handle(self, purpose: str, raw: bytes, address: str = TAILNET) -> bytes:
        return asyncio.run(self.hub.handle(purpose, raw, address))


class Wire:
    """A `Client` straight into a hub: what the network does, without one."""

    def __init__(self, world: World) -> None:
        self.world = world
        self.up = True
        self.sent: list[str] = []
        self.lose: set[str] = set()
        """Purposes whose answer is lost on the way back."""

    def post(self, peer: Peer, purpose: str, raw: bytes, timeout: float) -> bytes:
        del timeout
        self.sent.append(purpose)
        if not self.up or peer.id not in ("", self.world.hub_key.id):
            raise Unreachable("down")
        try:
            answer = self.world.handle(purpose, raw)
        except Refused:
            raise TurnedAway("403") from None
        if purpose in self.lose:
            raise Unreachable("lost")
        return answer

    def abort(self) -> None:
        self.up = False
