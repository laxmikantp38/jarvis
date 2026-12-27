"""The circuit breaker, the fallback note and free pricing, with a fake clock."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from aos.app.ai.health import ModelHealthTracker
from aos.app.ai.ladder import ModelLadder
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder
from aos.domain.ai.registry import ModelEntry
from aos.domain.ai.usage import Attempt, Outcome, cost_of
from aos.ports.model import Completion, ModelTimeout, ModelUnavailable
from tests.unit.sample_models import add_sample_models
from tests.unit.test_model_ladder import Keys, Repo

KIMI = "moonshotai/kimi-k3.1-pro"
STEADY = "sample/steady-70b"


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now

    def minutes(self, count: float) -> None:
        self.now += count * 60


class Ledger:
    def __init__(self) -> None:
        self.rows: list[Attempt] = []

    def record(self, attempt: Attempt) -> None:
        self.rows.append(attempt)


class Adapter:
    def __init__(self, model: str, calls: list[str], broken: dict[str, str]) -> None:
        self.model, self.calls, self.broken = model, calls, broken

    def converse(
        self,
        messages: object,
        system: str = "",
        tools: object = None,
        timeout_s: float | None = None,
    ) -> Completion:
        self.calls.append(self.model)
        match self.broken.get(self.model):
            case "timeout":
                raise ModelTimeout("slow")
            case "fail":
                raise ModelUnavailable("503")
        return Completion(text=self.model, provider=self.model)


class Rig:
    def __init__(self, models: tuple[str, ...] = (KIMI, STEADY)) -> None:
        repo = Repo()
        self.registry = AiRegistry(
            repo, Keys({"nvidia_api_key": "k"}), lambda p, k: None, ("engineer",)
        )  # type: ignore[arg-type,return-value]
        self.registry.seed()
        add_sample_models(self.registry)
        self.registry.set_ladder("engineer", [f"nvidia:{m}" for m in models])
        self.clock = Clock()
        self.health = ModelHealthTracker(clock=self.clock)
        self.calls: list[str] = []
        self.broken: dict[str, str] = {}
        self.ledger = Ledger()
        recorder = UsageRecorder(
            self.ledger,  # type: ignore[arg-type]
            lambda: "job",
            lambda: datetime.now(UTC),
        )
        self.ladder = ModelLadder(
            "engineer",
            self.registry,
            lambda provider, model, key: Adapter(model.model_id, self.calls, self.broken),
            lambda m, s, t: Completion(text="global", provider="global"),
            recorder,
            health=self.health,
        )

    def outcomes(self) -> list[tuple[str, Outcome]]:
        return [(r.model_id, r.outcome) for r in self.ledger.rows]


def test_healthy_first_rung_answers_with_no_note() -> None:
    rig = Rig()
    done = rig.ladder([], "")
    assert done.text == KIMI
    assert done.fell_back_from == ""
    assert done.answered_by == "Kimi K3.1 Pro"


def test_three_failures_cool_the_model_and_the_next_call_skips_it() -> None:
    rig = Rig()
    rig.broken[KIMI] = "timeout"
    for _ in range(3):
        assert rig.ladder([], "").text == STEADY
    rig.calls.clear()
    done = rig.ladder([], "")
    assert done.text == STEADY
    assert rig.calls == [STEADY]
    assert rig.outcomes()[-2] == (KIMI, Outcome.SKIPPED)
    assert rig.ledger.rows[-2].error == "cooling down"


def test_failures_outside_the_window_do_not_trip_it() -> None:
    rig = Rig()
    rig.broken[KIMI] = "fail"
    for _ in range(2):
        rig.ladder([], "")
    rig.clock.minutes(16)
    rig.ladder([], "")
    rig.calls.clear()
    rig.ladder([], "")
    assert rig.calls[0] == KIMI


def test_model_is_tried_again_after_the_cooldown_and_an_answer_clears_it() -> None:
    rig = Rig()
    rig.broken[KIMI] = "fail"
    for _ in range(3):
        rig.ladder([], "")
    rig.clock.minutes(11)
    rig.broken.clear()
    rig.calls.clear()
    assert rig.ladder([], "").text == KIMI
    assert not rig.health.cooling(f"nvidia:{KIMI}")
    rig.broken[KIMI] = "fail"
    rig.ladder([], "")
    rig.calls.clear()
    rig.ladder([], "")
    assert rig.calls[0] == KIMI  # one failure after a clear is not a trip


def test_a_failed_probe_after_the_cooldown_cools_it_again_at_once() -> None:
    rig = Rig()
    rig.broken[KIMI] = "fail"
    for _ in range(3):
        rig.ladder([], "")
    rig.clock.minutes(11)
    rig.ladder([], "")
    rig.calls.clear()
    rig.ladder([], "")
    assert rig.calls == [STEADY]


def test_when_every_rung_is_cooling_the_least_recently_failed_is_tried() -> None:
    rig = Rig()
    rig.broken.update({KIMI: "fail", STEADY: "fail"})
    for _ in range(3):
        with pytest.raises(ModelUnavailable):
            rig.ladder([], "")
        rig.clock.minutes(1)
    rig.calls.clear()
    with pytest.raises(ModelUnavailable):
        rig.ladder([], "")
    assert len(rig.calls) == 1
    assert rig.calls[0] == KIMI  # failed earlier than the other
    rig.broken.clear()
    rig.calls.clear()
    assert rig.ladder([], "").text == STEADY  # kimi just failed again, so steady is older


def test_no_key_never_counts_as_a_failure() -> None:
    rig = Rig()
    rig.registry._keys.stored.clear()  # type: ignore[attr-defined]
    for _ in range(4):
        with pytest.raises(ModelUnavailable):
            rig.ladder([], "")
    assert not rig.health.cooling(f"nvidia:{KIMI}")


def test_fallback_answer_carries_the_note() -> None:
    rig = Rig()
    rig.broken[KIMI] = "timeout"
    done = rig.ladder([], "")
    assert done.answered_by == "Steady 70B"
    assert done.fell_back_from == "Kimi K3.1 Pro timed out"


def test_seeding_from_the_ledger_remembers_recent_failures() -> None:
    clock = Clock()
    tracker = ModelHealthTracker(clock=clock)
    base = datetime.fromtimestamp(clock.now, UTC)
    rows = [
        Attempt(at=base, member="e", job_id="", provider_id="nvidia", model_id=KIMI, outcome=o)
        for o in (Outcome.FAILED, Outcome.TIMEOUT, Outcome.FAILED)
    ]
    tracker.seed(rows)
    assert tracker.cooling(f"nvidia:{KIMI}")


def test_free_model_is_priced_at_zero_and_unpriced_is_not() -> None:
    free = ModelEntry("nvidia", "m", "M", (), price_in=0.0, price_out=0.0)
    unpriced = ModelEntry("nvidia", "m", "M", ())
    assert cost_of(free, 1000, 1000) == (0.0, True)
    assert (free.pricing, unpriced.pricing) == ("free", "unpriced")
    assert cost_of(unpriced, 1000, 1000) == (0.0, False)


def test_outcome_words_the_fallback_note_once() -> None:
    from aos.app.agent.loop import Outcome as Done

    note = Done(
        reply="ok", answered_by="Steady 70B", fell_back_from="Kimi K3.1 Pro timed out"
    ).fallback_note
    assert note == "(answered by Steady 70B; Kimi K3.1 Pro timed out)"
    assert Done(reply="ok").fallback_note == ""
