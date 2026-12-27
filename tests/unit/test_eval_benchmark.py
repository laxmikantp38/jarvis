"""Forcing one model for a run, benching several, and comparing saved runs side by side.

No network: the registry is in memory, adapters are fakes, and the usage ledger is a list.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.agent.loop import Outcome
from aos.app.ai.health import ModelHealthTracker
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder
from aos.app.eval.cases import Case, EvalError
from aos.app.eval.forced import ForcedLadder, forced, resolve
from aos.app.eval.report import RunInfo, build_run, compare_many, format_compare_many, save_run
from aos.app.eval.runner import EvalRunner
from aos.domain.ai.usage import Attempt
from aos.domain.ai.usage import Outcome as Try
from aos.domain.execution.action import Result
from aos.entrypoints.api import eval_api
from aos.entrypoints.cli import evaluate
from aos.ports.model import Completion, ModelUnavailable
from tests.unit.sample_models import add_sample_models
from tests.unit.test_eval_baseline import action
from tests.unit.test_model_ladder import Keys, Repo

PAID = "nvidia:paid-model"
FREE = "nvidia:free-model"
UNPRICED = "nvidia:nvidia/nemotron-3.5-lightning-30b-a3b"
OWN = "nvidia:moonshotai/kimi-k3.1-pro"
MEMBERS = ("chief", "engineer")


class Ledger:
    def __init__(self) -> None:
        self.rows: list[Attempt] = []

    def record(self, attempt: Attempt) -> None:
        self.rows.append(attempt)

    def attempts_since(self, since: datetime) -> list[Attempt]:
        return [a for a in self.rows if a.at >= since]


class Adapter:
    def __init__(self, model: str, broken: set[str]) -> None:
        self.model, self.broken = model, broken

    def converse(
        self, messages: object, system: str = "", tools: object = None, timeout_s: float = 0
    ) -> Completion:
        if self.model in self.broken:
            raise ModelUnavailable("503")
        return Completion(
            f"answer from {self.model}", self.model, input_tokens=1000, output_tokens=500
        )


class TalkingAgent:
    """Calls its talk once, the way the real loop does, and replies with what came back."""

    def __init__(self, own: Any, tools: tuple[Any, ...] = ()) -> None:
        self.talk = own
        self.tools = tools

    def handle(self, _request: str) -> Outcome:
        done = self.talk([{"role": "user", "content": "hi"}], "", [])
        return Outcome(
            reply=done.text,
            actions=self.tools,
            steps=1,
            input_tokens=done.input_tokens,
            output_tokens=done.output_tokens,
        )


def registry(stored: dict[str, str] | None = None) -> AiRegistry:
    keys = Keys({"nvidia_api_key": "k"} if stored is None else stored)
    ai = AiRegistry(Repo(), keys, lambda p, k: None, MEMBERS)  # type: ignore[arg-type,return-value]
    ai.seed()
    add_sample_models(ai)
    ai.add_model("nvidia", "paid-model", "", ["chat"], "2", "10")
    ai.add_model("nvidia", "free-model", "", ["chat"], "0", "0")
    ai.add_model("nvidia", "image-only", "", ["image"])
    ai.set_ladder("chief", [OWN])
    return ai


class Setup:
    """A registry, a ledger, the forced ladders and a runner, as the CLI wires them."""

    def __init__(self, broken: set[str] | None = None, stored: dict[str, str] | None = None):
        self.ai = registry(stored)
        self.ledger = Ledger()
        self.recorder = UsageRecorder(self.ledger, lambda: "", lambda: datetime.now(UTC))  # type: ignore[arg-type]
        self.broken = broken or set()
        self.health = ModelHealthTracker()

    def build(self, provider: Any, model: Any, key: str) -> Adapter:
        return Adapter(model.model_id, self.broken)

    def own_talk(self, member: str) -> Any:
        """The member's own list: answers as the member's model, never the forced one."""

        def talk(messages: Any, system: str, tools: Any) -> Completion:
            return Completion(f"answer from own list of {member}", "own", input_tokens=10)

        return talk

    def model_talk(self, member: str, ref: str) -> Any:
        return ForcedLadder("eval:" + member, self.ai, self.build, self.recorder, ref=ref)

    def runtime(self) -> Any:
        team = SimpleNamespace(
            eval_agent=lambda member: TalkingAgent(self.own_talk(member)),
            route_eval=lambda agent, prompt: prompt,
            wiring=SimpleNamespace(eval_model_talk=self.model_talk, eval_verifier=None),
            shutdown=lambda: None,
        )
        return SimpleNamespace(team=team, usage=self.ledger, ai=self.ai)

    def runner(self, ref: str, *, allow_fallback: bool = False) -> EvalRunner:
        runtime = self.runtime()
        return EvalRunner(
            runtime.team.eval_agent,
            self.ledger.attempts_since,
            lambda: datetime.now(UTC) - timedelta(seconds=1),
            force=evaluate.make_force(runtime, ref, allow_fallback=allow_fallback),
        )


def case(**fields: Any) -> Case:
    base: dict[str, Any] = {"id": "c1", "category": "simple_chat", "member": "chief"}
    return Case(**{"prompt": "hello", **base, **fields})


# --- forcing one model -------------------------------------------------------------------


def test_a_forced_model_answers_every_case_and_its_cost_comes_from_its_price() -> None:
    setup = Setup()
    results = setup.runner(PAID).run([case(id="a"), case(id="b", member="engineer")])
    assert [r.answer for r in results] == ["answer from paid-model"] * 2
    assert all(r.models_used == [PAID] and not r.fallback for r in results)
    assert results[0].cost_usd == pytest.approx((1000 * 2 + 500 * 10) / 1_000_000)
    assert {a.member for a in setup.ledger.rows} == {"eval:chief", "eval:engineer"}


def test_a_failing_forced_model_is_an_error_not_hidden_by_the_members_list() -> None:
    setup = Setup(broken={"paid-model"})
    result = setup.runner(PAID).run_case(case())
    assert result.status == "error" and "503" in result.error
    assert result.failed_attempts == [f"{PAID} failed"] and result.models_used == []


def test_allow_fallback_lets_the_members_own_list_answer_after_the_forced_model() -> None:
    setup = Setup(broken={"paid-model"})
    result = setup.runner(PAID, allow_fallback=True).run_case(case())
    assert result.status == "ok" and result.answer == "answer from own list of chief"
    assert result.fallback


def test_forced_wrapper_without_then_raises_and_with_then_falls_through() -> None:
    def broken(*_: Any) -> Completion:
        raise ModelUnavailable("down")

    def spare(*_: Any) -> Completion:
        return Completion("spare", "spare")

    with pytest.raises(ModelUnavailable):
        forced(broken)([], "", [])
    assert forced(broken, spare)([], "", []).text == "spare"


@pytest.mark.parametrize(
    ("ref", "why"),
    [
        ("nope", "unknown model 'nope'. Valid refs:"),
        ("nvidia:image-only", "no chat capability"),
    ],
)
def test_unknown_or_unusable_models_are_refused_naming_why(ref: str, why: str) -> None:
    with pytest.raises(EvalError, match=why.replace("(", r"\(").replace(".", r"\.")):
        resolve(registry(), ref)


def test_a_disabled_model_or_a_missing_key_is_refused() -> None:
    ai = registry()
    ai.set_model_enabled(PAID, enabled=False)
    with pytest.raises(EvalError, match="disabled"):
        resolve(ai, PAID)
    with pytest.raises(EvalError, match="no key"):
        resolve(registry(stored={}), FREE)


def test_tool_reliability_needs_every_expected_tool_to_succeed() -> None:
    setup = Setup()
    runtime = setup.runtime()
    tools = (action("repo.status"), replace(action("repo.log"), result=Result.FAILED, error="x"))
    runtime.team.eval_agent = lambda member: TalkingAgent(setup.own_talk(member), tools)
    runner = EvalRunner(runtime.team.eval_agent, setup.ledger.attempts_since, datetime.now)
    assert runner.run_case(case(expected_tools=("repo.status",))).tools_ok is True
    assert runner.run_case(case(expected_tools=("repo.status", "repo.log"))).tools_ok is False
    assert runner.run_case(case()).tools_ok is None


# --- the CLI: unknown model, bench, compare-many --------------------------------------------


def cli_args(**fields: Any) -> argparse.Namespace:
    base: dict[str, Any] = {
        "label": "run",
        "only": [],
        "category": [],
        "judge": "",
        "verify": False,
        "model": "",
        "models": [],
        "allow_fallback": False,
        "compare": [],
    }
    return argparse.Namespace(**{**base, **fields})


@pytest.fixture
def wired(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Setup:
    setup = Setup()
    cases = [
        case(id="hello", category="simple_chat"),
        case(id="think", category="reasoning", member="engineer"),
    ]
    settings = SimpleNamespace(environment="test", agent_name="Assistant")
    monkeypatch.setattr(evaluate, "_choose", lambda args: (settings, cases, cases))
    monkeypatch.setattr(evaluate, "build", lambda settings, eval_mode: setup.runtime())
    monkeypatch.setattr(evaluate, "count_rows", lambda database: {"team_job": 0})
    monkeypatch.setattr(evaluate, "eval_dir", lambda environment: tmp_path)
    monkeypatch.setattr(evaluate, "load_settings", lambda: settings)
    return setup


def test_an_unknown_model_is_refused_before_any_case_runs(
    wired: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert evaluate.dispatch(cli_args(model="nope")) == 2
    assert "unknown model 'nope'" in capsys.readouterr().err
    assert wired.ledger.rows == []


def test_bench_saves_one_run_per_model_and_prints_the_comparison(
    wired: Setup, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = evaluate.dispatch(cli_args(compare=["bench"], models=[f"{PAID},{FREE}"]))
    assert code == 0
    saved = sorted(tmp_path.glob("*.json"))
    assert len(saved) == 2
    out = capsys.readouterr().out
    assert "Compare 2 runs" in out and "reasoning" in out and "free" in out
    day = f"{datetime.now(UTC):%Y%m%d}"
    assert (
        evaluate.dispatch(
            cli_args(compare=["compare-many", f"bench-{day}-{PAID}", f"bench-{day}-{FREE}"])
        )
        == 0
    )


def test_bench_refuses_when_any_model_is_unknown(
    wired: Setup, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert evaluate.dispatch(cli_args(compare=["bench"], models=[f"{PAID},nope"])) == 2
    assert "nope" in capsys.readouterr().err and not list(tmp_path.glob("*.json"))


def test_models_without_bench_is_a_clear_usage_error(
    wired: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert evaluate.dispatch(cli_args(models=[f"{PAID},{FREE}"])) == 2
    assert "--models is for `eval bench`" in capsys.readouterr().err
    assert wired.ledger.rows == []


def test_compare_many_names_a_missing_label(
    wired: Setup, capsys: pytest.CaptureFixture[str]
) -> None:
    assert evaluate.dispatch(cli_args(compare=["compare-many", "x", "y"])) == 2
    assert "'x'" in capsys.readouterr().err


def test_a_bench_leaves_live_overrides_lists_and_health_alone(wired: Setup) -> None:
    wired.ai.set_override("chief", "laguna", 30)
    before = (wired.ai.overrides(), wired.ai.assignments())
    assert evaluate.dispatch(cli_args(compare=["bench"], models=[PAID])) == 0
    assert (wired.ai.overrides(), wired.ai.assignments()) == before
    assert not wired.health.cooling(PAID)


def test_eval_ledger_rows_never_seed_live_health() -> None:
    tracker = ModelHealthTracker(failures=1)
    now = datetime.now(UTC)
    row = Attempt(now, "eval:chief", "", "nvidia", "paid-model", Try.FAILED)
    tracker.seed([row, row])
    assert not tracker.cooling(PAID)
    tracker.seed([Attempt(now, "chief", "", "nvidia", "paid-model", Try.FAILED)])
    assert tracker.cooling(PAID)


# --- the comparison numbers ----------------------------------------------------------------


def saved_run(directory: Path, label: str, cases: list[dict[str, Any]]) -> None:
    now = datetime(2026, 12, 5, tzinfo=UTC)
    info = RunInfo(label, now, "test", "", {"unchanged": True}, model=label)
    run = build_run(info, [], [], 0)
    run["cases"] = cases
    save_run(directory, run, now)


def row(**fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "c",
        "category": "simple_chat",
        "passed": True,
        "status": "ok",
        "latency_s": 2.0,
        "input_tokens": 100,
        "output_tokens": 50,
        "cost_usd": 0.0,
        "tools_ok": None,
    }
    return {**base, **fields}


def test_compare_many_shows_free_priced_unpriced_and_tool_reliability(tmp_path: Path) -> None:
    runs = [
        {"label": "a", "model": "a", "cases": [row(), row(category="tools", tools_ok=True)]},
        {"label": "b", "model": "b", "cases": [row(cost_usd=0.0123, passed=False, status="error")]},
        {"label": "c", "model": "c", "cases": [row(cost_usd=None, tools_ok=False)]},
    ]
    data = compare_many(runs)
    a, b, c = data["overall"]
    assert a["cost"] == "free" and a["tool_rate"] == 1.0 and a["pass_rate"] == 1.0
    assert b["cost"] == "$0.0123" and b["errors"] == 1 and b["tool_rate"] is None
    assert c["cost"] == "unpriced" and c["tool_ok"] == 0
    tools_row = data["by_category"]["tools"]
    assert tools_row[0]["tool_ok"] == 1 and tools_row[1:] == [None, None]
    text = format_compare_many(runs)
    assert "unpriced" in text and "$0.0123" in text and "1/1" in text


# --- the API -------------------------------------------------------------------------------


def test_the_api_lists_runs_and_compares_them_with_404_for_an_unknown_label(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved_run(tmp_path, "x", [row()])
    saved_run(tmp_path, "y", [row(cost_usd=None)])
    monkeypatch.setattr(eval_api, "runs_dir", lambda runtime: tmp_path)
    app = FastAPI()
    eval_api.register_eval_api(app, SimpleNamespace())  # type: ignore[arg-type]
    client = TestClient(app)

    listed = client.get("/api/eval/runs").json()["runs"]
    assert {r["label"] for r in listed} == {"x", "y"}
    compared = client.get("/api/eval/compare", params={"labels": "x,y"}).json()
    assert [r["label"] for r in compared["runs"]] == ["x", "y"]
    assert [s["cost"] for s in compared["overall"]] == ["free", "unpriced"]
    missing = client.get("/api/eval/compare", params={"labels": "x,nope"})
    assert missing.status_code == 404 and "'nope'" in missing.json()["message"]
