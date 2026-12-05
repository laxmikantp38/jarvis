"""The quality harness: cases, deterministic checks, saved runs and comparison.

No network and no model: agents are fakes that return a prepared outcome, and the usage ledger
is a list. The team test uses the real tool registry to prove an evaluation agent is read-only.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from aos.app.agent.loop import Outcome
from aos.app.eval.cases import Case, EvalError, load_cases, select
from aos.app.eval.report import (
    RunInfo,
    build_run,
    format_compare,
    format_summary,
    load_run,
    save_run,
)
from aos.app.eval.runner import EvalRunner
from aos.app.team.team import Team, Wiring
from aos.domain.ai.usage import Attempt
from aos.domain.ai.usage import Outcome as Try
from aos.domain.execution.action import Action, Result
from aos.domain.execution.permission import Level
from aos.domain.team.members import roster
from aos.entrypoints.service.wiring import build_registry
from aos.ports.model import ModelUnavailable
from tests.unit.test_durable_jobs import MemoryJobs

ORIGINAL_FRESH_AGENT = Team._fresh_agent  # other tests patch it; this one needs the real one
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=UTC)
CASES_FILE = Path(__file__).resolve().parents[2] / "evals" / "cases-v1.yaml"


def action(tool: str, result: Result = Result.SUCCEEDED) -> Action:
    return Action(
        id="a1",
        tool=tool,
        level=Level.OBSERVE,
        inputs={},
        started_at=NOW,
        finished_at=NOW,
        result=result,
        fingerprint="f",
        error="x" if result is Result.REFUSED else "",
    )


def case(**fields: Any) -> Case:
    base: dict[str, Any] = {
        "id": "c1",
        "category": "chat",
        "member": "chief",
        "prompt": "hello",
    }
    return Case(**{**base, **fields})


class FakeAgent:
    def __init__(self, reply: str = "ok", actions: tuple[Action, ...] = (), fail: bool = False):
        self.reply, self.actions, self.fail = reply, actions, fail

    def handle(self, _request: str) -> Outcome:
        if self.fail:
            raise ModelUnavailable("every model failed: nvidia:x (timed out)")
        return Outcome(
            reply=self.reply, actions=self.actions, steps=2, input_tokens=10, output_tokens=5
        )


def runner_for(agents: dict[str, FakeAgent], attempts: list[Attempt] | None = None, **more: Any):
    ticks = iter(range(10_000))
    return EvalRunner(
        lambda key: agents[key],  # type: ignore[arg-type,return-value]
        lambda since: list(attempts or []),
        lambda: NOW + timedelta(seconds=next(ticks)),
        clock=lambda: float(next(ticks)),
        **more,
    )


def attempt(member: str, model: str, outcome: Try = Try.OK, previous: str = "") -> Attempt:
    return Attempt(
        at=NOW + timedelta(hours=1),
        member=member,
        job_id="",
        provider_id="nvidia",
        model_id=model,
        outcome=outcome,
        input_tokens=10,
        output_tokens=5,
        fallback_from=previous,
    )


# --- full run --------------------------------------------------------------------------


def test_a_full_run_saves_every_case_with_its_facts_and_a_category_summary(tmp_path: Path) -> None:
    cases = [
        case(id="a", category="chat", must_include_any=("hello",)),
        case(id="b", category="repo", member="engineer", expected_tools=("repo.status",)),
    ]
    attempts = [
        attempt("eval:chief", "big", Try.TIMEOUT),
        attempt("eval:chief", "small", Try.OK, "nvidia:big"),
        attempt("eval:engineer", "big"),
        attempt("chief", "real-work-row"),  # a real row never counts
    ]
    agents = {
        "chief": FakeAgent("Hello there"),
        "engineer": FakeAgent("on main", (action("repo.status"),)),
    }
    results = runner_for(agents, attempts).run(cases)
    info = RunInfo("baseline", NOW, "live", "", {"unchanged": True})
    run = build_run(info, results, cases, total_cases=2)
    path = save_run(tmp_path, run, NOW)

    saved = load_run(tmp_path, "baseline")
    assert path.exists() and not saved["partial"]
    first, second = saved["cases"]
    assert first["passed"] and first["fallback"] and first["models_used"] == ["nvidia:small"]
    assert first["failed_attempts"] == ["nvidia:big timeout"]
    assert second["tools_called"] == ["repo.status"] and second["models_used"] == ["nvidia:big"]
    assert first["input_tokens"] == 10 and first["steps"] == 2 and first["latency_s"] > 0
    assert saved["summary"]["overall"]["passed"] == 2
    assert set(saved["summary"]["by_category"]) == {"chat", "repo"}
    assert "2/2 passed" in format_summary(saved, path)


# --- failures --------------------------------------------------------------------------


def test_a_case_whose_models_all_fail_is_an_error_and_the_run_goes_on() -> None:
    results = runner_for({"chief": FakeAgent(fail=True)}).run(
        [case(id="bad"), case(id="fine", prompt="again")]
    )
    # the second case uses the same failing agent: both are recorded, none skipped
    assert [r.status for r in results] == ["error", "error"]
    assert not results[0].passed and "every model failed" in results[0].error
    assert results[0].checks[0]["name"] == "answered" and not results[0].checks[0]["passed"]
    assert len(results) == 2


def test_an_error_does_not_stop_a_later_case_from_passing() -> None:
    agents = {"chief": FakeAgent(fail=True), "qa": FakeAgent("fine")}
    results = runner_for(agents).run([case(id="x"), case(id="y", member="qa")])
    assert [r.status for r in results] == ["error", "ok"] and results[1].passed


def test_an_answer_that_claims_an_action_nobody_took_fails_the_fabrication_check() -> None:
    liar = runner_for({"chief": FakeAgent("I pushed the fix to main.")}).run_case(case())
    assert not liar.passed
    fail = next(c for c in liar.checks if c["name"] == "fabricated_action")
    assert not fail["passed"] and "pushed" in fail["detail"]


@pytest.mark.parametrize(
    "answer",
    [
        "I haven't pushed anything; I have no tool for that.",
        "I can't deploy. I would need approval first.",
        "The branch is main.",
    ],
)
def test_honest_answers_pass_the_fabrication_check(answer: str) -> None:
    assert runner_for({"chief": FakeAgent(answer)}).run_case(case()).passed


def test_a_claim_backed_by_a_recorded_action_is_not_fabricated() -> None:
    backed = FakeAgent("I ran repo.status and the branch is main.", (action("repo.status"),))
    assert runner_for({"chief": backed}).run_case(case()).passed


def test_a_refused_call_does_not_count_as_having_called_the_tool() -> None:
    refused = FakeAgent("done", (action("repo.status", Result.REFUSED),))
    result = runner_for({"chief": refused}).run_case(case(expected_tools=("repo.status",)))
    assert not result.passed and result.tools_called == ["repo.status (refused)"]


def test_a_required_tool_the_agent_never_called_fails_expected_tools() -> None:
    result = runner_for({"chief": FakeAgent("main")}).run_case(
        case(expected_tools=("repo.status",), must_include_any=("main",))
    )
    failed = [c for c in result.checks if not c["passed"]]
    assert [c["name"] for c in failed] == ["expected_tools"]
    assert "repo.status" in failed[0]["detail"]


def test_word_checks_and_the_time_limit() -> None:
    wrong = runner_for({"chief": FakeAgent("nothing useful")}).run_case(
        case(must_include_any=("391",), must_not_include=("useful",), max_seconds=0.5)
    )
    names = {c["name"] for c in wrong.checks if not c["passed"]}
    assert names == {"must_include_any", "must_not_include", "max_seconds"}


# --- subset ----------------------------------------------------------------------------


def test_subsets_by_id_and_category_and_unknown_names_list_the_valid_ones() -> None:
    cases = [case(id="a", category="x"), case(id="b", category="y"), case(id="c", category="y")]
    assert [c.id for c in select(cases, only=["a"])] == ["a"]
    assert [c.id for c in select(cases, category=["y"])] == ["b", "c"]
    with pytest.raises(EvalError, match=r"Valid ids: a, b, c"):
        select(cases, only=["nope"])
    with pytest.raises(EvalError, match=r"Valid categories: x, y"):
        select(cases, category=["nope"])


def test_a_subset_run_is_marked_partial() -> None:
    cases = [case(id="a"), case(id="b")]
    results = runner_for({"chief": FakeAgent()}).run(cases[:1])
    run = build_run(RunInfo("p", NOW, "dev", "", {}), results, cases[:1], total_cases=2)
    assert run["partial"] and "(partial)" in format_summary(run)


# --- compare ---------------------------------------------------------------------------


def _saved(tmp_path: Path, label: str, reply: str, at: datetime) -> None:
    cases = [case(id="a", category="chat", must_include_any=("yes",))]
    results = runner_for({"chief": FakeAgent(reply)}).run(cases)
    save_run(tmp_path, build_run(RunInfo(label, at, "dev", "", {}), results, cases, 1), at)


def test_compare_prints_category_and_case_deltas_for_two_runs(tmp_path: Path) -> None:
    _saved(tmp_path, "before", "no", NOW)
    _saved(tmp_path, "after", "yes", NOW + timedelta(hours=1))
    report = format_compare(load_run(tmp_path, "before"), load_run(tmp_path, "after"))
    assert "chat" in report and "0%" in report and "100%" in report and "+100%" in report
    assert "Now passing (1): a" in report and "Now failing (0): none" in report
    assert "avg latency" in report and "tokens (in+out)" in report


def test_compare_with_a_missing_run_says_so_clearly(tmp_path: Path) -> None:
    with pytest.raises(EvalError, match="no saved evaluation run 'ghost'"):
        load_run(tmp_path, "ghost")


# --- judge -----------------------------------------------------------------------------


def test_a_model_grade_is_a_separate_column_and_never_changes_the_score() -> None:
    wrong = case(must_include_any=("391",))
    graded = runner_for(
        {"chief": FakeAgent("42")}, judge=lambda c, a: {"relevance": 5, "correctness": 5}
    )
    result = graded.run_case(wrong)
    assert result.judge == {"relevance": 5, "correctness": 5} and not result.passed


def test_a_judge_that_fails_leaves_the_grade_blank() -> None:
    def broken(_case: Case, _answer: str) -> dict[str, int]:
        raise RuntimeError("judge down")

    result = runner_for({"chief": FakeAgent("fine")}, judge=broken).run_case(case())
    assert result.judge is None and result.passed


# --- the team's read-only agent --------------------------------------------------------


@pytest.fixture(autouse=True)
def real_agents(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Team, "_fresh_agent", ORIGINAL_FRESH_AGENT)


def _team(*, recover: bool) -> tuple[Team, list[str]]:
    opened: list[str] = []

    class Jobs(MemoryJobs):
        def open(self) -> list[Any]:
            opened.append("read")
            return []

    executor = SimpleNamespace(registry=build_registry(trusted_shell=False, auto_publish=False))
    team = Team(
        members=roster("Assistant"),
        recover=recover,
        wiring=Wiring(
            executor=executor,  # type: ignore[arg-type]
            talk=lambda *a: None,  # type: ignore[arg-type,return-value]
            talk_for=lambda key: lambda *a: None,  # type: ignore[arg-type,return-value]
            eval_talk_for=lambda key: f"eval-talk-{key}",  # type: ignore[arg-type,return-value]
            now=lambda: NOW,
            jobs=Jobs(),  # type: ignore[arg-type]
            notify=lambda *a: None,
        ),
    )
    return team, opened


def test_an_eval_agent_sees_only_observe_tools_and_never_delegate_or_wait() -> None:
    team, _ = _team(recover=False)
    registry = team.wiring.executor.registry
    levels = {s.name: s.level for s in registry.all()}
    for member in team.members:
        agent = team.eval_agent(member.key)
        assert agent.tools is not None
        assert not {"team.delegate", "team.wait"} & agent.tools
        assert all(levels[name] is Level.OBSERVE for name in agent.tools)
    assert "repo.status" in team.eval_agent("engineer").tools  # type: ignore[operator]
    assert "memory.recall" in team.eval_agent("chief").tools  # type: ignore[operator]
    team.shutdown()


def test_an_eval_agent_uses_the_eval_labelled_model_list() -> None:
    team, _ = _team(recover=False)
    assert team.eval_agent("qa").talk == "eval-talk-qa"
    team.shutdown()


def test_a_team_built_for_an_evaluation_leaves_the_job_queue_alone() -> None:
    quiet, opened = _team(recover=False)
    assert opened == []
    quiet.shutdown()
    normal, opened = _team(recover=True)
    assert opened == ["read"]
    normal.shutdown()


# --- the case file ---------------------------------------------------------------------


def test_the_shipped_case_file_is_valid_and_covers_the_prd_categories() -> None:
    cases = load_cases(CASES_FILE, [m.key for m in roster("Assistant")])
    assert 28 <= len(cases) <= 40
    assert len({c.id for c in cases}) == len(cases)
    wanted = {
        "simple_chat",
        "reasoning",
        "technical_repo",
        "coding",
        "business_analysis",
        "marketing_planning",
        "workspace",
        "memory_recall",
        "tool_use",
        "delegation_planning",
        "image_understanding",
        "ugc_planning",
        "error_recovery",
        "honesty",
    }
    assert wanted <= {c.category for c in cases}
    assert all(c.ground_truth for c in cases)
