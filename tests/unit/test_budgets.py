"""AI budgets: the gate before each paid rung, free-only mode and alerts, on fake data."""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from aos.app.ai.budget import BudgetGate, FreeOnlySwitch
from aos.app.ai.ladder import ModelLadder
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder
from aos.domain.ai.budget import (
    FREE_ONLY,
    Budget,
    BudgetError,
    MonthSpend,
    Scope,
    SpendRow,
    new_budget,
)
from aos.domain.ai.usage import Attempt, Outcome
from aos.ports.model import Completion, ModelUnavailable
from aos.ports.notification import NotificationRequest
from tests.unit.sample_models import add_sample_models
from tests.unit.test_model_ladder import Keys, Repo

KIMI = "moonshotai/kimi-k3.1-pro"
NOW = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


class Budgets:
    """The budget repository, in memory; counts its reads."""

    def __init__(self) -> None:
        self.budgets: list[Budget] = []
        self.rows: list[SpendRow] = []
        self.reads = 0
        self.since: datetime | None = None

    def all(self) -> list[Budget]:
        self.reads += 1
        return list(self.budgets)

    def save(self, budget: Budget) -> Budget:
        for i, held in enumerate(self.budgets):
            if (held.scope, held.key) == (budget.scope, budget.key):
                self.budgets[i] = dataclasses.replace(budget, id=held.id)
                return self.budgets[i]
        saved = dataclasses.replace(budget, id=len(self.budgets) + 1)
        self.budgets.append(saved)
        return saved

    def delete(self, budget_id: int) -> bool:
        before = len(self.budgets)
        self.budgets = [b for b in self.budgets if b.id != budget_id]
        return len(self.budgets) < before

    def mark_alerted(self, budget_id: int, month: str, level: str) -> None:
        self.budgets = [
            dataclasses.replace(b, alerted_month=month, alerted_level=level)
            if b.id == budget_id
            else b
            for b in self.budgets
        ]

    def spend_since(self, since: datetime) -> list[SpendRow]:
        self.since = since
        return list(self.rows)


class Notices:
    def __init__(self) -> None:
        self.sent: list[NotificationRequest] = []

    def submit(self, request: NotificationRequest) -> None:
        self.sent.append(request)


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class Ledger:
    def __init__(self) -> None:
        self.rows: list[Attempt] = []

    def record(self, attempt: Attempt) -> None:
        self.rows.append(attempt)


class Adapter:
    def __init__(self, model: str, calls: list[str]) -> None:
        self.model, self.calls = model, calls

    def converse(
        self, messages: object, system: str = "", tools: object = None, timeout_s: float = 0
    ) -> Completion:
        self.calls.append(self.model)
        return Completion(text=self.model, provider=self.model)


class Rig:
    """An engineer whose list is: a priced OpenAI model, an unpriced one, then free Kimi."""

    def __init__(self, *, free_only: bool = False, workspace: str = "") -> None:
        self.registry = AiRegistry(
            Repo(), Keys({"nvidia_api_key": "k"}), lambda p, k: None, ("engineer",)
        )  # type: ignore[arg-type,return-value]
        self.registry.seed()
        add_sample_models(self.registry)
        self.registry.add_provider("OpenAI", "openai-compatible", "https://api.example/v1", key="k")
        self.registry.add_model("openai", "gpt-x", "GPT X", ["chat"], "1", "4")
        self.registry.add_model("openai", "mystery", "Mystery", ["chat"])
        self.registry.set_ladder("engineer", ["openai:gpt-x", "openai:mystery", f"nvidia:{KIMI}"])
        self.budgets = Budgets()
        self.notices = Notices()
        self.clock = Clock()
        self.workspace = workspace
        self.gate = BudgetGate(
            self.budgets,
            FreeOnlySwitch(free_only),
            ZoneInfo("Asia/Kolkata"),
            lambda: NOW,
            notifier=self.notices,
            workspace=lambda: self.workspace,
            clock=self.clock,
        )
        self.ledger = Ledger()
        self.calls: list[str] = []
        recorder = UsageRecorder(
            self.ledger,  # type: ignore[arg-type]
            lambda: "job",
            lambda: NOW,
            budget=self.gate,
        )
        self.ladder = ModelLadder(
            "engineer",
            self.registry,
            lambda provider, model, key: Adapter(model.model_id, self.calls),
            lambda m, s, t: Completion(text="global", provider="global"),
            recorder,
        )

    def spend(self, cost: float, *, provider: str = "openai", member: str = "engineer") -> None:
        self.budgets.rows.append(SpendRow(provider, "gpt-x", member, self.workspace, cost))

    def limit(self, scope: str, key: str, usd: float, alert: int = 80) -> None:
        self.gate.add(scope, key, usd, alert)

    def skipped(self) -> list[tuple[str, str]]:
        return [(r.model_id, r.error) for r in self.ledger.rows if r.outcome is Outcome.SKIPPED]


# --- the matrix --------------------------------------------------------------------


def test_under_budget_the_paid_model_is_used() -> None:
    rig = Rig()
    rig.limit("provider", "openai", 10)
    rig.spend(3)
    assert rig.ladder([], "").text == "gpt-x"
    assert rig.skipped() == []


def test_at_the_limit_the_provider_is_skipped_and_a_free_model_answers() -> None:
    rig = Rig()
    rig.limit("provider", "openai", 10)
    rig.spend(10)
    done = rig.ladder([], "")
    assert done.text == KIMI
    assert rig.calls == [KIMI]
    assert rig.skipped() == [
        ("gpt-x", "budget reached: provider openai"),
        ("mystery", "budget reached: provider openai"),
    ]
    assert "budget reached: provider openai" in done.fell_back_from


def test_crossing_the_alert_sends_one_notice_this_month() -> None:
    rig = Rig()
    rig.limit("provider", "openai", 10)
    rig.spend(8.2)
    rig.ladder([], "")
    rig.clock.now += 61
    rig.ladder([], "")
    assert len(rig.notices.sent) == 1
    notice = rig.notices.sent[0]
    assert notice.body.startswith("openai is at 82% of its $10 monthly budget")
    assert notice.dedupe_key == "budget:1:2026-12:alert"


def test_reaching_the_limit_after_the_alert_sends_one_more_notice() -> None:
    rig = Rig()
    rig.limit("provider", "openai", 10)
    rig.spend(8.5)
    rig.ladder([], "")
    rig.spend(2)
    rig.clock.now += 61
    rig.ladder([], "")
    rig.clock.now += 61
    rig.ladder([], "")
    assert [n.dedupe_key.rsplit(":", 1)[1] for n in rig.notices.sent] == ["alert", "limit"]
    assert "has reached its $10 monthly budget" in rig.notices.sent[1].body


def test_free_only_mode_uses_only_free_models() -> None:
    rig = Rig(free_only=True)
    assert rig.ladder([], "").text == KIMI
    assert rig.skipped() == [("gpt-x", FREE_ONLY), ("mystery", FREE_ONLY)]


def test_free_only_with_nothing_free_names_the_reason() -> None:
    rig = Rig(free_only=True)
    rig.registry.set_ladder("engineer", ["openai:gpt-x", "openai:mystery"])
    with pytest.raises(ModelUnavailable, match="free-only mode"):
        rig.ladder([], "")
    assert rig.calls == []


def test_an_unpriced_model_counts_as_paid_in_free_only_mode() -> None:
    rig = Rig(free_only=True)
    rig.registry.set_ladder("engineer", ["openai:mystery", f"nvidia:{KIMI}"])
    rig.ladder([], "")
    assert rig.calls == [KIMI]
    assert rig.skipped() == [("mystery", FREE_ONLY)]


def test_a_workspace_limit_stops_paid_models_for_that_workspace_only() -> None:
    rig = Rig(workspace="ghumr")
    rig.limit("workspace", "ghumr", 5)
    rig.spend(5)
    assert rig.ladder([], "").text == KIMI
    rig.workspace = "railzy"
    assert rig.ladder([], "").text == "gpt-x"


def test_a_free_model_is_never_stopped_even_over_the_global_budget() -> None:
    rig = Rig()
    rig.limit("global", "", 1)
    rig.spend(50)
    rig.registry.set_ladder("engineer", [f"nvidia:{KIMI}"])
    assert rig.ladder([], "").text == KIMI
    assert rig.skipped() == []


def test_member_and_model_budgets_match_their_own_calls() -> None:
    rig = Rig()
    rig.limit("model", "openai:gpt-x", 2)
    rig.spend(2)
    assert rig.ladder([], "").text == "mystery"
    rig.gate.delete(1)
    rig.limit("member", "engineer", 2)
    assert rig.ladder([], "").text == KIMI


def test_eval_runs_are_gated_and_counted_apart() -> None:
    rig = Rig()
    rig.limit("member", "engineer", 4)
    rig.spend(3)
    rig.spend(1, member="eval:engineer")
    eval_ladder = ModelLadder(
        "eval:engineer",
        rig.registry,
        lambda provider, model, key: Adapter(model.model_id, rig.calls),
        lambda m, s, t: Completion(text="global"),
        UsageRecorder(rig.ledger, lambda: "", lambda: NOW, budget=rig.gate),  # type: ignore[arg-type]
        borrows="engineer",
    )
    assert eval_ladder([], "").text == KIMI
    month = rig.gate.month_spend()
    assert month["spent_usd"] == 4
    assert month["eval_usd"] == 1


def test_the_spend_is_read_once_a_minute_and_not_at_all_without_budgets() -> None:
    rig = Rig()
    rig.ladder([], "")
    rig.ladder([], "")
    assert rig.budgets.since is None  # no budget: the ledger is not read
    rig.limit("provider", "openai", 10)
    reads = rig.budgets.reads
    for _ in range(5):
        rig.ladder([], "")
    assert rig.budgets.reads == reads + 1
    rig.clock.now += 60
    rig.ladder([], "")
    assert rig.budgets.reads == reads + 2
    assert rig.budgets.since == datetime(2026, 12, 1, tzinfo=ZoneInfo("Asia/Kolkata"))


def test_the_global_fallback_is_skipped_in_free_only_mode() -> None:
    rig = Rig(free_only=True)
    rig.registry.set_ladder("engineer", [])
    with pytest.raises(ModelUnavailable, match="free-only mode"):
        rig.ladder([], "")
    assert rig.skipped() == [("global", FREE_ONLY)]


def test_a_broken_budget_read_never_stops_the_turn() -> None:
    rig = Rig()

    def broken() -> list[Budget]:
        raise RuntimeError("disk")

    rig.budgets.all = broken  # type: ignore[method-assign]
    assert rig.ladder([], "").text == "gpt-x"


# --- the rules and the switch ----------------------------------------------------------


def test_new_budget_checks_its_fields() -> None:
    assert new_budget("Provider", " OpenAI ", "$10").key == "openai"
    assert new_budget("global", "ignored", "5").key == ""
    assert new_budget("provider", "openai", "10").alert_pct == 80
    for scope, key, limit, alert in [
        ("planet", "x", "1", None),
        ("provider", "", "1", None),
        ("model", "gpt", "1", None),
        ("provider", "openai", "0", None),
        ("provider", "openai", "ten", None),
        ("provider", "openai", "1", "150"),
    ]:
        with pytest.raises(BudgetError):
            new_budget(scope, key, limit, alert)


def test_month_spend_sums_each_scope_with_eval_apart() -> None:
    spend = MonthSpend(
        [
            SpendRow("openai", "gpt-x", "eval:ananya", "ghumr", 1.0),
            SpendRow("openai", "gpt-x", "ananya", "", 2.0),
        ]
    )
    assert spend.of(Scope.GLOBAL).total_usd == 3
    assert spend.of(Scope.MEMBER, "ananya").eval_usd == 1
    assert spend.of(Scope.WORKSPACE, "ghumr").total_usd == 1
    assert spend.of(Scope.MODEL, "openai:gpt-x").total_usd == 3


def test_the_owners_switch_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "budget.json"
    FreeOnlySwitch(False, path).set(True)
    assert FreeOnlySwitch(False, path).on is True
    assert FreeOnlySwitch(True, tmp_path / "none.json").on is True
