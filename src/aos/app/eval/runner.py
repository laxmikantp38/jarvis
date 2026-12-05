"""Run each case through the real employee path and score what came back."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from aos.app.agent.loop import Agent
from aos.app.ai.ladder import run_within
from aos.app.eval.cases import Case
from aos.app.eval.checks import Check, run_checks, tools_succeeded
from aos.app.review.answer_check import Verifier, briefing_of, check, revision_prompt, substantial
from aos.common.logging_setup import redact
from aos.domain.ai.usage import Attempt, Outcome
from aos.domain.execution.action import Result
from aos.domain.team.complexity import level_of
from aos.ports.model import ModelTimeout

EVAL_PREFIX = "eval:"
HARD_CAP_SECONDS = 600.0
"""The longest one case may run, whatever its own limit says; it is then recorded as an error."""

AgentFor = Callable[[str], Agent]
AttemptsSince = Callable[[datetime], list[Attempt]]
Judge = Callable[[Case, str], dict[str, int] | None]
"""(case, answer) -> {'relevance': 1-5, 'correctness': 1-5}, or None when it cannot grade."""
Route = Callable[[Agent, str], str]
"""(agent, prompt) -> the prompt to send, after setting the agent's path for the prompt's level."""
Force = Callable[[Agent, str], None]
"""(agent, member) -> None, after putting one model first on the agent's talk for this case."""


@dataclass(slots=True)
class CaseResult:
    id: str
    category: str
    member: str
    status: str
    """'ok' when an answer came back, 'error' when the model list was exhausted or timed out."""
    passed: bool
    level: int = 0
    """The request's complexity level, 1 simple to 4 multi-step."""
    answer: str = ""
    error: str = ""
    models_used: list[str] = field(default_factory=list)
    fallback: bool = False
    failed_attempts: list[str] = field(default_factory=list)
    latency_s: float = 0.0
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    trimmed_tokens: int = 0
    """Estimated prompt tokens left out to fit the budget."""
    tools_called: list[str] = field(default_factory=list)
    tools_ok: bool | None = None
    """For a case with expected tools: every one was called and succeeded. None otherwise."""
    cost_usd: float | None = None
    """Estimated from the models' prices via the ledger; None when a model used is unpriced."""
    checks: list[dict[str, Any]] = field(default_factory=list)
    judge: dict[str, int] | None = None
    verdict: dict[str, Any] | None = None
    """The answer check's verdict, when the run used `--verify` and the case was substantial."""
    revised: bool = False
    pre_revision_answer: str = ""
    """The first answer, kept when the check asked for a revision."""


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class EvalRunner:
    def __init__(  # noqa: PLR0913 - the collaborators, four of them optional keywords
        self,
        agent_for: AgentFor,
        attempts_since: AttemptsSince,
        now: Callable[[], datetime],
        *,
        clock: Callable[[], float] = time.monotonic,
        judge: Judge | None = None,
        hard_cap: float = HARD_CAP_SECONDS,
        verifier: Verifier | None = None,
        route: Route | None = None,
        force: Force | None = None,
    ) -> None:
        self._force = force
        self._verifier = verifier
        self._route = route
        self._agent_for = agent_for
        self._attempts_since = attempts_since
        self._now = now
        self._clock = clock
        self._judge = judge
        self._hard_cap = hard_cap

    def run(
        self, cases: list[Case], progress: Callable[[str], None] = lambda _line: None
    ) -> list[CaseResult]:
        results: list[CaseResult] = []
        for index, case in enumerate(cases, 1):
            progress(f"[{index}/{len(cases)}] {case.id} ({case.member}) ...")
            result = self.run_case(case)
            mark = "pass" if result.passed else ("ERROR" if result.status == "error" else "FAIL")
            progress(f"    {mark}  {result.latency_s:.1f}s")
            results.append(result)
        return results

    def run_case(self, case: Case) -> CaseResult:
        started_at = self._now()
        started = self._clock()
        result = CaseResult(case.id, case.category, case.member, "ok", False)
        result.level = int(level_of(case.prompt))
        try:
            agent = self._agent_for(case.member)
            prompt = self._route(agent, case.prompt) if self._route else case.prompt
            if self._force is not None:  # after routing, so the quick list never goes first
                self._force(agent, case.member)
            outcome = run_within(lambda: agent.handle(prompt), self._hard_cap)
            if self._verifier is not None:
                outcome = self._verified(case, agent, outcome, result)
        except ModelTimeout:
            result.status, result.error = "error", f"no answer within {self._hard_cap:g} seconds"
            outcome = None
        except Exception as failure:  # a failed case is recorded and the run goes on
            result.status, result.error = "error", redact(f"{type(failure).__name__}: {failure}")
            outcome = None
        result.latency_s = round(self._clock() - started, 2)
        self._attach_attempts(result, case, started_at)
        if outcome is None:
            result.checks = [asdict(Check("answered", False, result.error))]
            if case.expected_tools:
                result.tools_ok = False
            return result
        result.answer = redact(outcome.reply)
        result.steps = outcome.steps
        result.input_tokens = outcome.input_tokens
        result.output_tokens = outcome.output_tokens
        result.trimmed_tokens = outcome.trimmed_tokens
        result.tools_called = [
            a.tool if a.result is not Result.REFUSED else f"{a.tool} (refused)"
            for a in outcome.actions
        ]
        if case.expected_tools:
            result.tools_ok = tools_succeeded(case.expected_tools, outcome.actions)
        checks = run_checks(case, outcome.reply, outcome.actions, result.latency_s)
        result.checks = [asdict(c) for c in checks]
        result.passed = all(c.passed for c in checks)
        if self._judge is not None:
            result.judge = self._graded(case, outcome.reply)
        return result

    def _verified(self, case: Case, agent: Agent, outcome: Any, result: CaseResult) -> Any:
        """The same answer check a real job gets: one revision turn when the checker asks."""
        verifier = self._verifier
        if verifier is None or not substantial(outcome, verifier.rules):
            return outcome
        verdict = check(
            case.prompt,
            outcome.reply,
            outcome.actions,
            outcome.answered_by,
            verifier.talk,
            briefing=briefing_of(agent),
        )
        result.verdict = verdict.as_dict()
        if not verdict.revise:
            return outcome
        try:
            revised = run_within(lambda: agent.revise(revision_prompt(verdict)), self._hard_cap)
        except Exception:  # the first answer stands
            result.verdict["reason"] = "the revision failed"
            return outcome
        if revised is None:
            result.verdict["reason"] = "no step left to revise"
            return outcome
        result.revised = True
        result.pre_revision_answer = redact(outcome.reply)
        return revised

    def _graded(self, case: Case, answer: str) -> dict[str, int] | None:
        try:
            return self._judge(case, answer) if self._judge else None
        except Exception:  # a failed grade stays blank; the deterministic score stands
            return None

    def _attach_attempts(self, result: CaseResult, case: Case, started_at: datetime) -> None:
        """Which models answered, and what failed on the way, read back from the ledger."""
        try:
            rows = self._attempts_since(started_at)
        except Exception:  # the record is extra; a run without it is still a run
            return
        label = EVAL_PREFIX + case.member
        mine = [a for a in rows if a.member == label and _aware(a.at) >= _aware(started_at)]
        mine.sort(key=lambda a: _aware(a.at))
        for attempt in mine:
            ref = f"{attempt.provider_id}:{attempt.model_id}"
            if attempt.outcome is Outcome.OK:
                if ref not in result.models_used:
                    result.models_used.append(ref)
            else:
                result.failed_attempts.append(f"{ref} {attempt.outcome.value}")
        result.fallback = bool(result.failed_attempts) or any(a.fallback_from for a in mine)
        if result.status == "error":
            result.input_tokens = sum(a.input_tokens for a in mine)
            result.output_tokens = sum(a.output_tokens for a in mine)
        billed = [a for a in mine if a.input_tokens or a.output_tokens]
        if all(a.priced for a in billed) and (billed or not result.input_tokens):
            result.cost_usd = round(sum(a.cost_usd for a in billed), 6)
