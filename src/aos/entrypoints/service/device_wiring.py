"""His other computers: what they may do here, and commands from here to them."""

from __future__ import annotations

import socket
from dataclasses import dataclass, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.app.computer.control import ComputerControl, Outcome
from aos.app.computer.result import (
    FAILED,
    NEEDS_APPROVAL,
    REFUSED,
    evidence_of,
    status_of,
)
from aos.app.devices import targets
from aos.app.devices.book import HERE, About, Peer
from aos.app.devices.keys import fingerprint
from aos.app.devices.orders import under_orders
from aos.app.devices.remote import NOT_MAIN, TOOL, DeviceRun, Remote, device_spec
from aos.app.devices.wake_client import publish
from aos.app.devices.work import Answer, Work
from aos.app.system.role import Role
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.execution.registry import ToolDisabled, UnregisteredTool
from aos.entrypoints.service.browser_wiring import SWITCHED_OFF
from aos.entrypoints.service.device_center import DeviceCenter, Setup
from aos.platforms import os_name

if TYPE_CHECKING:
    from aos.adapters.system.settings import Settings
    from aos.entrypoints.service.wiring import Runtime

RECENT = 20
LOOK_BACK = 200


@dataclass(frozen=True)
class LocalRunner:
    """An order from the main computer, under this computer's own rules: its switches, its
    executor and its folders. Only the hold for being on standby is lifted, for this one call."""

    control: ComputerControl
    paused: Any

    def __call__(self, work: Work, main: Peer) -> Answer:
        if self.paused():
            return Answer(REFUSED, SWITCHED_OFF, "switched_off")
        given = work.approval
        try:
            level = self.control.executor.registry.usable(work.tool).level_for(work.inputs)
        except (UnregisteredTool, ToolDisabled) as refusal:
            return Answer(REFUSED, str(refusal), "disabled")
        if level.needs_approval and given is None:
            return Answer(NEEDS_APPROVAL, "that computer asks for your approval", "approval")
        with under_orders():
            done = self.control.act(
                work.tool, work.inputs, f"from {main.name}", given.via if given else None
            )
        stage = done.stage or (REFUSED if done.status == REFUSED else "")
        return Answer(done.status, done.evidence, stage)


@dataclass(frozen=True)
class Devices:
    """What the interface, the chat path and the service use."""

    center: DeviceCenter
    remote: Remote
    runtime: Runtime

    # --- naming a computer --------------------------------------------------------------------

    def named(self, text: str) -> targets.Named | None:
        """A computer named in the words; None when there is none, or nothing is paired."""
        peers = self.center.book.peers()
        if not self.center.enabled or not peers:
            return None
        return targets.split(text, self.center.book.called(), peers)

    def here(self) -> str:
        """This computer's name for an answer, or "" while it is the only one."""
        paired = self.center.enabled and self.center.book.peers()
        return self.center.book.name if paired else ""

    def act(self, who: str, tool: str, inputs: dict[str, str]) -> tuple[str, Outcome]:
        """Do it on the computer with this id; its name comes first in the answer."""
        peer = self.center.book.get(who)
        if peer is None:
            return "", Outcome(REFUSED, tool, "that computer is not paired", stage="unknown")
        return peer.name, self.remote.act(peer, tool, inputs)

    def act_on(self, name: str, tool: str, inputs: dict[str, str]) -> tuple[str, Outcome] | None:
        """As the voice says it: a name. None when it is this computer."""
        peers = self.center.book.peers()
        if not self.center.enabled or not peers:
            why = "no other computer is paired; do not do it on this one instead"
            return "", Outcome(FAILED, tool, why, stage="which")
        who, question = targets.find(name, self.center.book.called(), peers)
        if question:
            return "", Outcome(FAILED, tool, question, stage="which")
        return None if who == HERE else self.act(who, tool, inputs)

    # --- the page -----------------------------------------------------------------------------

    def view(self) -> dict[str, Any]:
        center, agent = self.center, self.center.agent
        about, own = center.about_here(), center.own_id()
        main = agent.hub if agent is not None else None
        role = self.runtime.role.role
        online = center.hub.online() if center.hub is not None else set()
        return {
            "enabled": center.enabled,
            "role": role.value,
            "problem": center.book.problem or center.problem or (agent.problem if agent else ""),
            "here": {
                "name": center.book.name,
                "aliases": list(center.book.aliases),
                "host": about.host,
                "os": about.os,
                "capabilities": list(about.capabilities),
                "fingerprint": fingerprint(own) if own else "",
            },
            "listener": center.listener_state(),
            "main": main.name if main is not None else "",
            "pairing": center.pairing_state(),
            "devices": [
                _device(p, p.id in online or (main is not None and p.id == main.id),
                        known=role is Role.ACTIVE)
                for p in center.book.peers()
            ],
            "recent": self._sent() if role is Role.ACTIVE else self._received(),
        }  # fmt: skip

    def _sent(self) -> list[dict[str, Any]]:
        rows = []
        for action in self.runtime.executor.actions.recent(LOOK_BACK):
            if action.tool != TOOL:
                continue
            peer = self.center.book.get(action.inputs.get("device", ""))
            rows.append(
                {
                    "at": action.finished_at.isoformat(),
                    "computer": peer.name if peer else "a removed computer",
                    "tool": action.inputs.get("tool", ""),
                    "status": status_of(action),
                    "evidence": evidence_of(action),
                }
            )
        return rows[:RECENT]

    def _received(self) -> list[dict[str, Any]]:
        rows = []
        for row in self.center.ledger_rows():
            peer = self.center.book.get(row["hub"])
            rows.append(
                {
                    "at": _iso(row["at"]),
                    "computer": f"from {peer.name}" if peer else "from a removed computer",
                    "tool": row["tool"],
                    "status": row.get("status", "running"),
                    "evidence": row.get("evidence", ""),
                }
            )
        return rows


def _iso(at: float) -> str:
    return datetime.fromtimestamp(at, tz=utc_now().tzinfo).isoformat()


def _device(peer: Peer, online: bool, *, known: bool) -> dict[str, Any]:
    """`online` is null where it cannot be known: only the main computer hears from them all."""
    return {
        "id": peer.id,
        "name": peer.name,
        "aliases": list(peer.aliases),
        "host": peer.host,
        "os": peer.os,
        "capabilities": list(peer.capabilities),
        "online": True if online else (False if known else None),
        "last_seen": _iso(peer.last_seen) if peer.last_seen else None,
        "paired_at": peer.paired_at,
        "fingerprint": fingerprint(peer.id),
    }


def _seen_at(settings: Settings, at: float) -> str:
    then = datetime.fromtimestamp(at, tz=settings.zone)
    today = utc_now().astimezone(settings.zone).date()
    return then.strftime("%H:%M") if then.date() == today else then.strftime("%d %b %H:%M")


def with_devices(runtime: Runtime) -> Runtime:
    """After the quick commands are wired: they are what travels, and what runs an order here."""
    settings, executor, control = runtime.settings, runtime.executor, runtime.computer
    assert control is not None  # noqa: S101 - `with_computer` calls this
    state = runtime.system.state

    def about(port: int) -> About:
        ready = tuple(str(r["label"]) for r in control.capabilities() if r["available"])
        return About(socket.gethostname() or "computer", os_name(), ready, port)

    center = DeviceCenter(
        Setup(
            enabled=settings.devices.enabled,
            port=settings.devices.port,
            state=paths.state_dir(settings.environment),
            key_name=f"device_key_{settings.environment}",
            host=socket.gethostname() or "computer",
            role=runtime.role,
            secrets=KeyringSecretStore(),
            about=about,
            runner=LocalRunner(control, lambda: state.paused),
            paused=lambda: state.paused,
            tell=lambda kind, facts: _tell(runtime, kind, facts),
            today=lambda: utc_now().isoformat(),
        )
    )

    def refusal() -> str | None:
        if state.paused:
            return SWITCHED_OFF
        return None if runtime.role.active else NOT_MAIN

    remote = Remote(
        executor=executor,
        control=control,
        book=center.book,
        online=center.online,
        refusal=refusal,
        seen_at=lambda at: _seen_at(settings, at),
    )
    publish(center)
    devices = Devices(center, remote, runtime)
    if not center.enabled:
        return replace(runtime, devices=devices)
    executor.registry.register(device_spec(executor.registry))
    executor.tools[TOOL] = DeviceRun(executor.registry, center.book, center.send, refusal)
    executor.decisions.append(lambda request, granted: remote.decided(request, granted=granted))
    runtime.system.on_emergency.extend([remote.stop, center.emergency])
    commands = runtime.intake.computer
    if commands is None:
        return replace(runtime, devices=devices)
    intake = replace(runtime.intake, computer=replace(commands, others=devices))
    return replace(runtime, devices=devices, intake=intake)


def _tell(runtime: Runtime, kind: str, facts: dict[str, object]) -> None:
    runtime.bus.emit(kind, data=facts)
