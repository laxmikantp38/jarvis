"""This computer among his others: the main one listens, a standby one connects, never both.

`follow` is called every second by the service and starts or stops the right side when the role,
the pairings or the Tailscale address change. With `[devices] enabled = false`, or with nothing
paired, there is no key, no listener, no thread and no connection.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aos.adapters.devices.listener import Listener
from aos.adapters.devices.network import HttpClient, Network
from aos.app.computer.result import FAILED
from aos.app.devices.agent import Agent, Client, Runner
from aos.app.devices.book import FILE as BOOK_FILE
from aos.app.devices.book import About, BookError, DeviceBook, Peer
from aos.app.devices.hub import Hub
from aos.app.devices.joining import Joining, read_address
from aos.app.devices.keys import Identity, KeyUnavailable, Secrets, create, fingerprint, load
from aos.app.devices.ledger import FILE as LEDGER_FILE
from aos.app.devices.ledger import Ledger
from aos.app.devices.pairing import Pairing
from aos.app.devices.wake import Verdict
from aos.app.devices.work import Answer, Work
from aos.app.system.role import Role, RoleKeeper

log = logging.getLogger(__name__)

LOOK_EVERY_S = 15.0
TOLD_EVERY_S = 60.0
KEY_LOST = (
    "This computer's key is not in its credential store, so its pairings no longer work. Remove "
    "every computer below, then pair them again."
)
OFF = "Turn it on first: [devices] enabled = true in config.toml, then restart."
MAIN_ONLY = "Codes are made on the main computer; this one is on standby. Enter its code here."
STANDBY_ONLY = (
    "This is the main computer. Press Add a computer here, and enter the code on the other one."
)
CHECKING = "still checking which computer is the main one"
NO_CONNECTION = "the main computer cannot be reached, so this one stays silent"


@dataclass(frozen=True)
class Setup:
    """What the rest of the service hands in."""

    enabled: bool
    port: int
    state: Path
    key_name: str
    host: str
    role: RoleKeeper
    secrets: Secrets
    about: Callable[[int], About]
    runner: Runner
    paused: Callable[[], bool]
    tell: Callable[[str, dict[str, object]], None]
    today: Callable[[], str]
    network: Network = field(default_factory=Network)


class DeviceCenter:
    def __init__(self, setup: Setup) -> None:
        self._setup = setup
        self.enabled = setup.enabled
        self.book = DeviceBook(setup.state / BOOK_FILE, setup.host)
        self.hub: Hub | None = None
        self.agent: Agent | None = None
        self.problem = ""
        self._listener: Listener | None = None
        self._identity: Identity | None = None
        self._ledger: Ledger | None = None
        self._pairing = Pairing()
        self._looked = float("-inf")
        self._told: dict[str, float] = {}
        self._stopped = False
        self._lock = threading.RLock()
        self._told_lock = threading.Lock()
        """Its own: the listener's thread must never wait for the one that stops it."""

    # --- following the role -------------------------------------------------------------------

    def follow(self) -> None:
        if not self.enabled or self.book.problem or self._stopped:
            return
        with self._lock:
            role = self._setup.role.role
            paired = bool(self.book.peers())
            if role is not Role.ACTIVE or not (paired or self._pairing.state()):
                self._stop_hub()
            if role is not Role.STANDBY or not paired:
                self._stop_agent()
            due = time.monotonic() - self._looked >= LOOK_EVERY_S
            if role is Role.ACTIVE and (paired or self._pairing.state()):
                self._keep_hub(due)
            elif role is Role.STANDBY and paired and self.agent is None and due:
                self._start_agent()
            elif not paired:
                self.problem = ""

    def _keep_hub(self, due: bool) -> None:
        listener = self._listener
        if not due:
            return
        self._looked = time.monotonic()
        if listener is not None:
            if listener.alive and listener.address == self._setup.network.own_address():
                return
            self._stop_hub()
        try:
            self._start_hub()
        except (OSError, KeyUnavailable, BookError) as why:
            self.problem = str(why)

    def _start_hub(self) -> None:
        hub = Hub(
            identity=self._key(),
            book=self.book,
            pairing=self._pairing,
            about=self._about,
            may_send=lambda: not self._setup.paused(),
            tell=self._setup.tell,
            today=self._setup.today,
        )
        listener = Listener(hub.handle, self._setup.network, self._refused)
        listener.start(self._setup.port)
        self.hub, self._listener, self.problem = hub, listener, ""

    def _stop_hub(self) -> None:
        hub, listener = self.hub, self._listener
        self.hub = self._listener = None
        if hub is not None:
            hub.close()
        if listener is not None:
            listener.stop()

    def _start_agent(self) -> None:
        self._looked = time.monotonic()
        try:
            identity = self._key()
        except (KeyUnavailable, BookError) as why:
            self.problem = str(why)
            return
        self.problem = ""
        self._ledger = self._ledger or Ledger(self._setup.state / LEDGER_FILE, time.time)
        self.agent = Agent(
            identity=identity,
            book=self.book,
            client=self._client,
            runner=self._setup.runner,
            ledger=self._ledger,
            about=self._about,
            tell=self._setup.tell,
        )
        self.agent.start()

    def _stop_agent(self) -> None:
        agent, self.agent = self.agent, None
        if agent is not None:
            agent.stop()

    def stop(self) -> None:
        self._stopped = True
        with self._lock:
            self._stop_agent()
            self._stop_hub()

    def emergency(self) -> None:
        """Work for other computers that has not started is taken back."""
        if self.hub is not None:
            self.hub.stop()

    # --- pairing and names --------------------------------------------------------------------

    def open_pairing(self) -> dict[str, Any]:
        """A new code and where the other computer finds this one. The code is given only here."""
        self._ready()
        if self._setup.role.role is not Role.ACTIVE:
            raise BookError(MAIN_ONLY)
        with self._lock:
            try:
                identity = self._key(make=True)
                if self.hub is None:
                    self._start_hub()
            except (OSError, KeyUnavailable) as why:
                raise BookError(str(why)) from None
            assert self._listener is not None  # noqa: S101 - just started
            address, port = self._listener.address, self._listener.port
            shown = f"[{address}]:{port}" if ":" in address else f"{address}:{port}"
            code = self._pairing.open()
        return {"code": code, "address": shown, "fingerprint": fingerprint(identity.id)}

    def cancel_pairing(self) -> None:
        self._pairing.cancel()

    def join(self, address: str, code: str) -> Peer:
        self._ready()
        if self._setup.role.role is Role.ACTIVE:
            raise BookError(STANDBY_ONLY)
        where, port = read_address(address, self._setup.port, self._setup.network.allowed)
        try:
            identity = self._key(make=True)
        except KeyUnavailable as why:
            raise BookError(str(why)) from None
        joining = Joining(identity, self.book, self._client(), self._about(), self._setup.today)
        peer = joining.join(where, port, code)
        with self._lock:
            self._stop_agent()  # it starts again at once and finds the new one
            self._looked = float("-inf")
        self._setup.tell("system.device_paired", {"computer": peer.name, "id": peer.id})
        return peer

    def remove(self, ident: str) -> Peer:
        """Its key stops working here at once, in the middle of a connection too."""
        try:
            gone = self.book.remove(ident)
        finally:
            if self.hub is not None:
                self.hub.forget(ident)
            agent = self.agent
            main = agent.hub if agent is not None else None
            if main is not None and main.id == ident:
                with self._lock:
                    self._stop_agent()
        self._setup.tell("system.device_removed", {"computer": gone.name, "id": gone.id})
        return gone

    def _ready(self) -> None:
        if not self.enabled:
            raise BookError(OFF)
        if self.book.problem:
            raise BookError(self.book.problem)

    # --- work and the wake word ---------------------------------------------------------------

    def send(self, ident: str, work: Work) -> Answer:
        hub = self.hub
        if hub is None:
            return Answer(FAILED, "the connection to your other computers is not open", "offline")
        return hub.send(ident, work)

    def online(self, ident: str) -> bool:
        hub = self.hub
        return hub is not None and ident in hub.online()

    @property
    def shared(self) -> bool:
        return self.enabled and bool(self.book.peers())

    def wake(self, body: Mapping[str, Any]) -> Verdict:
        """Whether this computer's voice may answer the name it just heard."""
        event = body.get("event")
        if not self.shared:
            return Verdict(True)
        role, hub, agent = self._setup.role.role, self.hub, self.agent
        if role is Role.CHECKING:
            return Verdict(event != "heard", CHECKING)
        if role is Role.STANDBY:
            return agent.wake(body) if agent is not None else Verdict(False, NO_CONNECTION)
        if hub is None:  # nobody can ask it, so nobody else answers
            return Verdict(True)
        if event == "done":
            hub.desk.done(hub.identity.id)
            return Verdict(True)
        if event == "opened":
            return hub.desk.opened(hub.identity.id)
        return hub.desk.ask(hub.identity.id, float(body["loudness"]), float(body["age_ms"]))

    # --- what the page shows ------------------------------------------------------------------

    def pairing_state(self) -> dict[str, int] | None:
        return self._pairing.state()

    def listener_state(self) -> dict[str, Any]:
        listener = self._listener
        if listener is None:
            return {"on": False, "address": "", "port": self._setup.port}
        return {"on": listener.alive, "address": listener.address, "port": listener.port}

    def own_id(self) -> str:
        return self._identity.id if self._identity else self.book.me

    def about_here(self) -> About:
        return self._about()

    def ledger_rows(self) -> list[dict[str, Any]]:
        return self._ledger.recent() if self._ledger else []

    # --- inside -------------------------------------------------------------------------------

    def _about(self) -> About:
        return self._setup.about(self._setup.port)

    def _client(self) -> Client:
        return HttpClient(self._setup.network)

    def _key(self, *, make: bool = False) -> Identity:
        """The key, made only when he pairs and nothing is paired yet: a lost key is said."""
        with self._lock:
            if self._identity is not None:
                return self._identity
            found = load(self._setup.secrets, self._setup.key_name)
            paired = bool(self.book.peers())
            if paired and (found is None or found.id != self.book.me):
                raise KeyUnavailable(KEY_LOST)
            if found is None:
                if not make:
                    raise KeyUnavailable("This computer has no key yet.")
                found = create(self._setup.secrets, self._setup.key_name)
            if self.book.me != found.id:
                self.book.set_me(found.id)
            self._identity = found
            return found

    def _refused(self, address: str, reason: str) -> None:
        """For the activity log, once a minute for each reason: a flood must not fill it."""
        now = time.monotonic()
        with self._told_lock:
            if now - self._told.get(reason, -TOLD_EVERY_S) < TOLD_EVERY_S:
                return
            if len(self._told) > 100:  # noqa: PLR2004
                self._told.clear()
            self._told[reason] = now
        log.warning("refused a message from %s: %s", address, reason)
        self._setup.tell("system.device_refused", {"address": address, "reason": reason})
