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
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid4

from aos.domain.execution.action import Action, Result
from aos.domain.execution.approval import ApprovalError, Channel, Outcome, Request
from aos.domain.execution.containment import contain
from aos.domain.execution.permission import Level
from aos.domain.execution.registry import Registry, ToolDisabled, UnregisteredTool
from aos.ports.execution import ActionLog, ApprovalRepository, Tool, ToolResult

log = logging.getLogger(__name__)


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

        if not spec.idempotent and attempt.fingerprint in self.actions.completed_fingerprints():
            return self._refused(
                attempt,
                spec.level,
                "this exact work has already been done, and this tool cannot safely repeat it",
            )

        approval = self._resolve(spec.level, approval_id, started)
        if isinstance(approval, Pending):
            return approval

        attempt = replace(attempt, approval=approval)
        if spec.level.needs_approval and approval is not None:
            try:
                self.approvals.save(approval.spend(started))
            except ApprovalError as stale:
                return self._refused(attempt, spec.level, str(stale))

        return self._invoke(attempt)

    def request(
        self, tool_name: str, inputs: dict[str, str], target: str, consequences: str = ""
    ) -> Request:
        """Ask, without running. The caller passes the id back to `run` later."""
        spec = self.registry.usable(tool_name)
        pending = Request(
            id=uuid4().hex[:8],
            tool=tool_name,
            level=spec.level,
            action=spec.capability,
            target=target,
            consequences=consequences or spec.side_effects,
            requested_at=self.now(),
            fingerprint=_fingerprint(tool_name, inputs),
        )
        self.approvals.save(pending)
        log.info("approval requested: %s for %s (L%s)", pending.id, tool_name, spec.level.value)
        return pending

    def decide(self, request_id: str, *, granted: bool, via: Channel) -> Request:
        request = self.approvals.get(request_id)
        if request is None:
            msg = f"{request_id} is not a request I am waiting on"
            raise ApprovalError(msg)
        now = self.now()
        decided = request.grant(now, via) if granted else request.refuse(now, via)
        self.approvals.save(decided)
        return decided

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
            level=self.registry.get(attempt.tool).level,
            inputs=attempt.inputs,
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
        return action

    def _refused(self, attempt: _Attempt, level: Level, reason: str) -> Action:
        action = Action(
            id=uuid4().hex[:8],
            tool=attempt.tool,
            level=level,
            inputs=attempt.inputs,
            started_at=attempt.started,
            finished_at=self.now(),
            result=Result.REFUSED,
            fingerprint=attempt.fingerprint,
            error=reason,
            stage="admission",
        )
        self.actions.append(action)
        log.warning("refused %s: %s", attempt.tool, reason)
        return action


def _result_of(outcome: ToolResult) -> Result:
    if outcome.is_partial:
        return Result.PARTIAL
    return Result.SUCCEEDED if outcome.ok else Result.FAILED


def _fingerprint(tool_name: str, inputs: dict[str, str]) -> str:
    """Identifies one concrete action, so a restart cannot repeat it (NFR-11)."""
    material = tool_name + "\0" + "\0".join(f"{k}={inputs[k]}" for k in sorted(inputs))
    return hashlib.sha256(material.encode()).hexdigest()[:16]
