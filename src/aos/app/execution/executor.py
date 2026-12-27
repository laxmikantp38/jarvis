"""The single path through which the agent does anything.

Nothing calls a tool directly. Everything comes through here, which is what
makes the guarantees checkable in one place rather than hoped for in many:
the tool is registered and enabled, the permission is resolved before the call
rather than after, the work has not already been done, and whatever happens
is recorded - including, especially, failure.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Protocol
from uuid import uuid4

from aos.app.execution.approval_context import running_under
from aos.app.execution.tool_event import tool_ran
from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import ApprovalError, Channel, Outcome, Request
from aos.domain.execution.containment import contain
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import Registry, ToolDisabled, UnregisteredTool
from aos.ports.execution import ActionLog, ApprovalRepository, Tool, ToolResult

log = logging.getLogger(__name__)

DIFFERENT_INPUTS = "the approved request was for different inputs; ask again"
REFUSED_CHANGED = "approval.refused_changed"

Gate = Callable[[Mapping[str, str]], str | None]
"""inputs -> why this may not even be asked for yet (a post that failed QA), or None."""


class Snapshotter(Protocol):
    """What exactly a call would do beyond its inputs, e.g. the post a publish would send.

    Its digest is folded into the approval's fingerprint, so a yes covers that exact thing.
    """

    def take(self, inputs: Mapping[str, str]) -> Mapping[str, str]: ...

    def describe(self, snap: Mapping[str, str]) -> str:
        """Readable, appended to the approval's consequences, so the card shows it."""
        ...

    def diff(self, approved: str, snap: Mapping[str, str]) -> str | None:
        """Why `snap` is not what the consequences text `approved` was approved for."""
        ...


@dataclass(frozen=True, slots=True)
class Pending:
    """Work that is waiting on a person. Not an error, and not a failure."""

    request: Request

    def describe(self) -> str:
        return self.request.prompt()


@dataclass(frozen=True, slots=True)
class _Attempt:
    """One trip through the executor, carried as a unit.

    Threading these five through every helper individually pushed the
    signatures past the parameter limit, and a limit that gets worked around
    with positional sprawl is not doing its job.
    """

    tool: str
    inputs: dict[str, str]
    started: datetime
    fingerprint: str
    approval: Request | None = None


@dataclass(frozen=True)
class Executor:
    registry: Registry
    tools: dict[str, Tool]
    approvals: ApprovalRepository
    actions: ActionLog
    now: Callable[[], datetime]
    announce: Callable[[str, dict[str, str]], None] | None = None
    """Told `approval.requested`, `approval.approved`, `approval.rejected` or
    `approval.refused_changed`, with details."""
    snapshots: dict[str, Snapshotter] = field(default_factory=dict)
    """tool -> what an approval of it must also pin, beyond the inputs (a post's exact content)."""
    gates: dict[str, Gate] = field(default_factory=dict)
    """tool -> what must hold before he is even asked; a refusal goes back to the asker."""
    holds: dict[str, Callable[[], str | None]] = field(default_factory=dict)
    """tool -> why it may not run on this computer now (standby); the approval is not spent."""
    decisions: list[Callable[[Request, bool], None]] = field(default_factory=list)
    """Told each approval answered: (request, granted)."""

    def run(
        self,
        tool_name: str,
        inputs: dict[str, str],
        target: str,
        consequences: str = "",
        approval_id: str | None = None,
    ) -> Action | Pending:
        """Either the work is done and recorded, or a person is asked.

        Returning the pending request rather than raising keeps "needs you" in
        the ordinary flow. It is the expected outcome for most of the registry,
        not an exceptional one.
        """
        started = self.now()

        try:
            spec = self.registry.usable(tool_name)
        except (UnregisteredTool, ToolDisabled) as refusal:
            bare = _Attempt(tool_name, inputs, started, _fingerprint(tool_name, inputs))
            return self._refused(bare, Level.HIGH_RISK, str(refusal))

        attempt = _Attempt(tool_name, inputs, started, _fingerprint(tool_name, inputs))
        level = spec.level_for(inputs)
        hold = self.holds.get(tool_name)
        if hold is not None and (held := hold()):
            return self._refused(attempt, level, held)

        # What he picked on the card (IG only) is what would run, so that is what "already done"
        # is judged on: a post live on Instagram can still go to Facebook, never twice to either.
        asked = _fingerprint(tool_name, self._picked(inputs, approval_id))
        if not spec.idempotent and asked in self.actions.completed_fingerprints():
            return self._refused(
                attempt,
                level,
                "this exact work has already been done, and this tool cannot safely repeat it",
            )

        approval = self._resolve(level, approval_id, started)
        if isinstance(approval, Pending):
            return approval

        attempt = replace(attempt, approval=approval)
        if approval is not None and (changed := self._changed(attempt, approval)):
            reason, what = changed
            self._announce(REFUSED_CHANGED, approval, {"changed": what, "reason": reason})
            return self._refused(attempt, level, reason)
        if level.needs_approval and approval is not None:
            try:
                self.approvals.save(approval.spend(started))
            except ApprovalError as stale:
                return self._refused(attempt, level, str(stale))
        if approval is not None and approval.chosen:  # what he picked wins: IG only is IG only
            chosen = {**attempt.inputs, **dict(approval.chosen)}
            asked = _fingerprint(attempt.tool, chosen)
            attempt = replace(attempt, inputs=chosen, fingerprint=asked)

        return self._invoke(attempt)

    def _picked(self, inputs: dict[str, str], approval_id: str | None) -> dict[str, str]:
        """The inputs with whatever the approval's holder chose on the card laid over them."""
        given = self.approvals.get(approval_id) if approval_id else None
        return {**inputs, **dict(given.chosen)} if given is not None and given.chosen else inputs

    def refuse(self, tool_name: str, inputs: dict[str, str], reason: str) -> Action:
        """Record a call a caller would not make at all (switched off, not on its list)."""
        bare = _Attempt(tool_name, inputs, self.now(), _fingerprint(tool_name, inputs))
        try:
            level = self.registry.get(tool_name).level_for(inputs)
        except UnregisteredTool:
            level = Level.HIGH_RISK
        return self._refused(bare, level, reason)

    def ask(self, tool_name: str, inputs: dict[str, str], target: str) -> Action | Pending:
        """Ask him, unless the tool's gate says it is not ready; then the asker is told why."""
        try:
            return Pending(self.request(tool_name, inputs, target=target))
        except ApprovalError as refusal:
            bare = _Attempt(tool_name, inputs, self.now(), _fingerprint(tool_name, inputs))
            level = self.registry.get(tool_name).level_for(inputs)
            return self._refused(bare, level, str(refusal))

    def request(
        self, tool_name: str, inputs: dict[str, str], target: str, consequences: str = ""
    ) -> Request:
        """Ask, without running. The caller passes the id back to `run` later."""
        spec = self.registry.usable(tool_name)
        gate = self.gates.get(tool_name)
        held = gate(inputs) if gate is not None else None
        if held:
            raise ApprovalError(held)
        fingerprint, shown = self._pinned(tool_name, inputs)
        pending = Request(
            id=uuid4().hex[:8],
            tool=tool_name,
            level=spec.level_for(inputs),
            action=spec.capability,
            target=target,
            consequences=(consequences or spec.side_effects) + shown,
            requested_at=self.now(),
            fingerprint=fingerprint,
        )
        self.approvals.save(pending)
        log.info("approval requested: %s for %s (L%s)", pending.id, tool_name, pending.level.value)
        self._announce("approval.requested", pending)
        return pending

    def decide(
        self,
        request_id: str,
        *,
        granted: bool,
        via: Channel,
        chosen: tuple[tuple[str, str], ...] = (),
    ) -> Request:
        request = self.approvals.get(request_id)
        if request is None:
            msg = f"No approval {request_id} is waiting."
            raise ApprovalError(msg)
        now = self.now()
        decided = request.grant(now, via, chosen) if granted else request.refuse(now, via)
        self.approvals.save(decided)
        self._announce("approval.approved" if granted else "approval.rejected", decided)
        for told in self.decisions:
            try:
                told(decided, granted)
            except Exception:  # a follow-on must never undo the decision
                log.warning("could not follow up %s", decided.id, exc_info=True)
        return decided

    def covers(self, request: Request, inputs: dict[str, str]) -> bool:
        """Whether these inputs are exactly what the request was given for, post and all."""
        return self._pinned(request.tool, inputs)[0] == request.fingerprint

    def _pinned(self, tool_name: str, inputs: dict[str, str]) -> tuple[str, str]:
        """The fingerprint an approval is given for, and the readable snapshot to show with it.

        A snapshot that cannot be taken leaves the plain fingerprint and says so on the card;
        the run-time check then refuses it, so such an approval can never run.
        """
        snapper = self.snapshots.get(tool_name)
        if snapper is None:
            return _fingerprint(tool_name, inputs), ""
        try:
            snap = snapper.take(inputs)
        except Exception as failure:
            log.warning("could not snapshot %s", tool_name, exc_info=True)
            return _fingerprint(tool_name, inputs), f"\nDetails could not be read: {failure}"
        return _fingerprint(tool_name, inputs, _digest(snap)), snapper.describe(snap)

    def _changed(self, attempt: _Attempt, approval: Request) -> tuple[str, str] | None:
        """(reason, what changed) when the call is not the one approved; None when it is.

        An approval stored with no fingerprint predates this check and keeps the old behaviour.
        """
        if not approval.fingerprint:
            return None
        snapper = self.snapshots.get(attempt.tool)
        if snapper is None:
            if approval.fingerprint == attempt.fingerprint:
                return None
            return DIFFERENT_INPUTS, "inputs"
        try:
            snap = snapper.take(attempt.inputs)
        except Exception as failure:  # never run what cannot be shown to be the approved thing
            log.warning("could not snapshot %s", attempt.tool, exc_info=True)
            return f"it could not be checked against the approval: {failure}; ask again", (
                "unreadable"
            )
        expected = _fingerprint(attempt.tool, attempt.inputs, _digest(snap))
        if approval.fingerprint == expected:
            return None
        why = snapper.diff(approval.consequences, snap)
        if why is None:  # the same post, asked for with other inputs
            return DIFFERENT_INPUTS, "inputs"
        return f"{why}; a new approval is needed", why

    def _announce(self, kind: str, request: Request, extra: dict[str, str] | None = None) -> None:
        if self.announce is None:
            return
        try:
            self.announce(
                kind,
                {
                    "approval_id": request.id,
                    "tool": request.tool,
                    "level": str(request.level.value),
                    "target": request.target,
                    "consequences": request.consequences,
                    **(extra or {}),
                },
            )
        except Exception:  # telling the log must never undo the decision
            log.warning("could not announce %s", kind, exc_info=True)

    def _ran(self, action: Action) -> None:
        """`tool.ran` for the activity log, once the action is recorded."""
        if self.announce is None:
            return
        try:
            self.announce("tool.ran", tool_ran(action))
        except Exception:  # the log line is lost, never the action
            log.warning("could not announce %s", action.tool, exc_info=True)

    def _resolve(
        self, level: Level, approval_id: str | None, now: datetime
    ) -> Request | Pending | None:
        if not level.needs_approval:
            return None
        if approval_id is None:
            msg = "approval is required and none was supplied"
            raise ApprovalError(msg)

        request = self.approvals.get(approval_id)
        if request is None:
            msg = f"{approval_id} is not a request I am waiting on"
            raise ApprovalError(msg)
        if request.status(now) is Outcome.PENDING:
            return Pending(request)
        if request.status(now) is not Outcome.GRANTED:
            msg = f"{approval_id} is {request.status(now).value}"
            raise ApprovalError(msg)
        return request

    def _invoke(self, attempt: _Attempt) -> Action:
        tool = self.tools.get(attempt.tool)
        if tool is None:
            return self._refused(
                attempt,
                self.registry.get(attempt.tool).level,
                "registered, but nothing is wired up to perform it",
            )

        try:
            with running_under(attempt.approval):
                outcome = tool.invoke(attempt.inputs)
        except Exception as failure:
            # A badly behaved tool must not take the system down with it, and
            # the record has to say what happened rather than nothing at all.
            log.exception("%s raised", attempt.tool)
            outcome = ToolResult(
                ok=False, error=f"{type(failure).__name__}: {failure}", stage="invoke"
            )

        return self._record(attempt, self._contained(attempt.tool, outcome))

    def _contained(self, tool_name: str, outcome: ToolResult) -> ToolResult:
        """Note anything in the output that is trying to give orders (AD-13).

        Recorded on the action rather than blocked. The permission model is
        what actually stops a hostile README from doing damage; this makes the
        attempt visible instead of silent.
        """
        if not outcome.ok or not self.registry.get(tool_name).reads_untrusted_content:
            return outcome

        # One entry per passage, not per output key, so the count in the
        # summary is the count in the log.
        attempts = [
            f"{tool_name}:{key}: {passage}"
            for key, value in outcome.outputs.items()
            for passage in contain(f"{tool_name}:{key}", value).suspicions
        ]
        if not attempts:
            return outcome

        log.warning("%s returned instruction-shaped content: %s", tool_name, attempts)
        return replace(outcome, contained=tuple(attempts))

    def _record(self, attempt: _Attempt, outcome: ToolResult) -> Action:
        approval = attempt.approval
        action = Action(
            id=uuid4().hex[:8],
            tool=attempt.tool,
            level=self.registry.get(attempt.tool).level_for(attempt.inputs),
            inputs=self.registry.shown(attempt.tool, attempt.inputs),
            started_at=attempt.started,
            finished_at=self.now(),
            result=_result_of(outcome),
            fingerprint=attempt.fingerprint,
            approved_by=approval.decided_by if approval else None,
            approval_id=approval.id if approval else None,
            outputs=outcome.outputs,
            landed=outcome.landed,
            not_landed=outcome.not_landed,
            error=outcome.error,
            stage=outcome.stage,
            contained=outcome.contained,
        )
        self.actions.append(action)
        self._ran(action)
        return action

    def _refused(self, attempt: _Attempt, level: Level, reason: str) -> Action:
        action = Action(
            id=uuid4().hex[:8],
            tool=attempt.tool,
            level=level,
            inputs=self.registry.shown(attempt.tool, attempt.inputs),
            started_at=attempt.started,
            finished_at=self.now(),
            result=Result.REFUSED,
            fingerprint=attempt.fingerprint,
            error=reason,
            stage="admission",
        )
        self.actions.append(action)
        self._ran(action)
        log.warning("refused %s: %s", attempt.tool, reason)
        return action


def _result_of(outcome: ToolResult) -> Result:
    if outcome.is_partial:
        return Result.PARTIAL
    return Result.SUCCEEDED if outcome.ok else Result.FAILED


def _fingerprint(tool_name: str, inputs: Mapping[str, str], pinned: str = "") -> str:
    """Identifies one concrete action, so a restart cannot repeat it (NFR-11).

    Key order never matters. `pinned` is a snapshot digest, for an approval that covers more
    than the inputs; without one the value is exactly what it always was.
    """
    material = tool_name + "\0" + "\0".join(f"{k}={inputs[k]}" for k in sorted(inputs))
    if pinned:
        material += "\0\0snapshot=" + pinned
    return hashlib.sha256(material.encode()).hexdigest()[:16]


def _digest(snap: Mapping[str, str]) -> str:
    material = "\0".join(f"{k}={snap[k]}" for k in sorted(snap))
    return hashlib.sha256(material.encode()).hexdigest()
