"""The main computer asking another one to do a quick command.

It goes through this computer's own `Executor` as one tool, `device.run`, so it is recorded and,
when it needs a yes, asked for like everything else. The approval's fingerprint is over the
computer, the tool and the inputs together, so a yes for one computer is worth nothing on another.
The same fixed list as at home applies, and nothing at L3 is ever sent.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from aos.app.computer.control import ALLOWED, ASK, NOT_ALLOWED, ComputerControl, Outcome
from aos.app.computer.result import (
    DONE,
    FAILED,
    NEEDS_APPROVAL,
    REFUSED,
    UNVERIFIED,
    evidence_of,
    status_of,
)
from aos.app.devices.book import DeviceBook, Peer
from aos.app.devices.work import Answer, Approval, Work, fingerprint, new_work
from aos.app.execution.approval_context import running_approval
from aos.app.execution.executor import Executor, Pending
from aos.domain.execution.action import Action
from aos.domain.execution.approval import Request
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import Registry, ToolSpec, UnregisteredTool
from aos.ports.execution import ToolResult

log = logging.getLogger(__name__)

TOOL = "device.run"
NOT_MAIN = "only the main computer can reach your other computers"
NO_APPROVAL = "it needs your approval for exactly this, on exactly that computer"
OTHER_ASKED = "that computer asks for your approval first"
SHOWN_INPUTS = 240

Send = Callable[[str, Work], Answer]


def inner_of(inputs: Mapping[str, str]) -> tuple[str, dict[str, str]]:
    """The command inside a `device.run` call; `ValueError` when it is not one."""
    found = json.loads(inputs.get("inputs", ""))
    if not isinstance(found, dict) or any(not isinstance(v, str) for v in found.values()):
        raise ValueError("the inputs are not short pieces of text")
    return inputs.get("tool", ""), found


def level_of(registry: Registry, inputs: Mapping[str, str]) -> Level:
    """The level of the command inside; anything unreadable or off the list is L3."""
    try:
        tool, inner = inner_of(inputs)
        if tool not in ALLOWED:
            return Level.HIGH_RISK
        return registry.usable(tool).level_for(inner)
    except (ValueError, UnregisteredTool, PermissionError):
        return Level.HIGH_RISK


def device_spec(registry: Registry) -> ToolSpec:
    def asks(inputs: Mapping[str, str]) -> bool:
        return inputs.get("ask") == "yes" or level_of(registry, inputs).needs_approval

    def masked(inputs: Mapping[str, str]) -> dict[str, str]:
        try:
            tool, inner = inner_of(inputs)
        except ValueError:
            return {"device": inputs.get("device", "")}
        shown = json.dumps(registry.shown(tool, inner), ensure_ascii=False, sort_keys=True)
        return {**inputs, "inputs": shown}

    return ToolSpec(
        TOOL,
        "do a quick command on another of his computers",
        "whatever that command does, on that computer",
        Level.SAFE,
        inputs=("device", "tool", "inputs"),
        optional=("ask",),
        idempotent=True,  # "open notepad" twice is two orders; each work id still runs once
        raises=asks,
        masks=masked,
    )


@dataclass(frozen=True)
class DeviceRun:
    """The tool. Every rule is checked here again, whoever called the executor."""

    registry: Registry
    book: DeviceBook
    send: Send
    refusal: Callable[[], str | None]
    now: Callable[[], float] = time.time
    name: str = TOOL

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        why = self.refusal()
        level = level_of(self.registry, inputs)
        if why or level >= Level.HIGH_RISK:
            return ToolResult(ok=False, error=why or NOT_ALLOWED, stage="held" if why else "list")
        device = inputs.get("device", "")
        peer = self.book.get(device)
        if peer is None:
            return ToolResult(ok=False, error="that computer is not paired", stage="unknown")
        tool, inner = inner_of(inputs)
        given = None
        if level.needs_approval or inputs.get("ask") == "yes":
            request = running_approval()
            if request is None or request.tool != TOOL or request.decided_by is None:
                return ToolResult(ok=False, error=NO_APPROVAL, stage="approval")
            given = Approval(request.id, request.decided_by, fingerprint(device, tool, inner))
        return _result(self.send(device, new_work(tool, inner, self.now(), given)))


def _result(answer: Answer) -> ToolResult:
    if answer.status == DONE:
        return ToolResult(ok=True, outputs={"status": DONE}, landed=(answer.evidence,))
    if answer.status == UNVERIFIED:
        return ToolResult(ok=True, outputs={"status": UNVERIFIED, "note": answer.evidence})
    stage = NEEDS_APPROVAL if answer.status == NEEDS_APPROVAL else answer.stage or answer.status
    return ToolResult(ok=False, error=answer.evidence, stage=stage)


@dataclass
class Remote:
    """A quick command for another computer, from voice, chat or Telegram."""

    executor: Executor
    control: ComputerControl
    book: DeviceBook
    online: Callable[[str], bool]
    refusal: Callable[[], str | None]
    seen_at: Callable[[float], str]
    clock: Callable[[], float] = time.monotonic
    _waiting: dict[str, tuple[dict[str, str], str]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def act(self, peer: Peer, tool: str, inputs: Mapping[str, str]) -> Outcome:
        began = self.clock()
        given = dict(inputs)

        def outcome(status: str, evidence: str, stage: str = "", approval: str = "") -> Outcome:
            took = int((self.clock() - began) * 1000)
            return Outcome(status, tool, evidence, took, stage, approval)

        call = self._call(peer, tool, given)
        why, stage = self._problem(peer, tool, given, call)
        if why:
            kept = call if stage not in ("not_allowed", "inputs") else {"device": peer.id}
            self.executor.refuse(TOOL, kept, why)
            return outcome(FAILED if stage == "offline" else REFUSED, why, stage)
        if level_of(self.executor.registry, call).needs_approval:
            return self._ask(peer, call, outcome)
        action = self.executor.run(TOOL, call, _target(peer, call))
        if isinstance(action, Pending):  # its level was raised between the two looks
            return outcome(REFUSED, ASK, "approval", action.request.id)
        if action.stage == NEEDS_APPROVAL:  # nothing ran: ask, then send it again with his yes
            return self._ask(peer, {**call, "ask": "yes"}, outcome)
        status = FAILED if status_of(action) == REFUSED else status_of(action)
        if action.stage in (REFUSED, "checked", "stopped", "switched_off", "held", "busy"):
            status = REFUSED
        return outcome(status, evidence_of(action), action.stage)

    def _call(self, peer: Peer, tool: str, inputs: dict[str, str]) -> dict[str, str]:
        packed = json.dumps(inputs, ensure_ascii=False, sort_keys=True)
        return {"device": peer.id, "tool": tool, "inputs": packed}

    def _problem(
        self, peer: Peer, tool: str, inputs: dict[str, str], call: dict[str, str]
    ) -> tuple[str, str]:
        if why := self.refusal():
            return why, "held"
        if tool not in ALLOWED:
            return NOT_ALLOWED, "not_allowed"
        if why := self.control.bad_inputs(tool, inputs):
            return why, "inputs"
        if level_of(self.executor.registry, call) >= Level.HIGH_RISK:
            return NOT_ALLOWED, "not_allowed"
        if not self.online(peer.id):
            return self.offline(peer), "offline"
        return "", ""

    def offline(self, peer: Peer) -> str:
        fresh = self.book.get(peer.id) or peer
        seen = f"last seen {self.seen_at(fresh.last_seen)}" if fresh.last_seen else "never seen"
        return f"Your {fresh.name} is offline ({seen})"

    # --- his yes, given on this computer or from his phone --------------------------------------

    def _ask(self, peer: Peer, call: dict[str, str], outcome: Callable[..., Outcome]) -> Outcome:
        target = _target(peer, call)
        asked = self.executor.ask(TOOL, call, target)
        if not isinstance(asked, Pending):
            return outcome(REFUSED, asked.error, "approval")
        with self._lock:
            self._waiting[asked.request.id] = (call, target)
        try:
            self.control.ask_owner(asked.request)
        except Exception:  # it still shows on the Approvals page
            log.warning("could not send the approval", exc_info=True)
        return outcome(NEEDS_APPROVAL, ASK, "", asked.request.id)

    def decided(self, request: Request, *, granted: bool) -> None:
        with self._lock:
            waiting = self._waiting.pop(request.id, None)
        if waiting is None or not granted:
            return
        threading.Thread(target=self.run_approved, args=(request.id, *waiting), daemon=True).start()

    def run_approved(self, approval_id: str, call: dict[str, str], target: str) -> None:
        try:
            action: Any = self.executor.run(TOOL, call, target, approval_id=approval_id)
            if isinstance(action, Action):
                self.control.tell(f"{target}: {status_of(action)}, {evidence_of(action)}")
        except Exception:
            log.warning("the approved command %s did not run", approval_id, exc_info=True)

    def stop(self) -> None:
        with self._lock:
            self._waiting.clear()


def _target(peer: Peer, call: Mapping[str, str]) -> str:
    """The computer first, then everything he is saying yes to."""
    return f"{peer.name}: {call['tool']} {call['inputs']}"[: SHOWN_INPUTS + 100]
