"""The usage ledger: one row per attempt, cost from registry prices, timeouts, health."""

from __future__ import annotations

import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from aos.adapters.model import nvidia
from aos.app.ai.ladder import ModelLadder
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder, UsageService
from aos.domain.ai.registry import AiError, ProbeResult
from aos.domain.ai.usage import Attempt, ModelHealth, Outcome, Totals, UsageLine
from aos.ports.model import Completion, ModelTimeout, ModelUnavailable
from tests.unit.sample_models import add_sample_models
from tests.unit.test_model_ladder import Keys, Repo

PRIMARY = "moonshotai/kimi-k3.1-pro"
BACKUP = "poolside/laguna-xs-2.1"
NOW = datetime(2026, 11, 28, 9, 0, tzinfo=UTC)


class Ledger:
    def __init__(self) -> None:
        self.rows: list[Attempt] = []

    def record(self, attempt: Attempt) -> None:
        self.rows.append(attempt)

    def totals(self, since: datetime) -> Totals:
        return Totals(
            len(self.rows),
            sum(r.input_tokens + r.output_tokens for r in self.rows),
            sum(r.cost_usd for r in self.rows),
        )

    def today_by_member(self, since: datetime) -> list[UsageLine]:
        return []

    def today_by_model(self, since: datetime) -> list[UsageLine]:
        return []

    def recent(self, limit: int) -> list[Attempt]:
        return self.rows[-limit:]

    def health(self, now: datetime) -> dict[str, ModelHealth]:
        return {}

    def prune(self, before: datetime) -> int:
        return 0


@dataclass
class Scripted:
    """Adapter whose answer per model is a Completion or an exception."""

    script: dict[str, Completion | Exception]
    seen: dict[str, float | None]

    def build(self, provider: object, model: object, key: str) -> object:
        outer, name = self, model.model_id  # type: ignore[attr-defined]

        class One:
            def converse(
                self,
                messages: object,
                system: str = "",
                tools: object = None,
                timeout_s: float | None = None,
            ) -> Completion:
                outer.seen[name] = timeout_s
                result = outer.script[name]
                if isinstance(result, Exception):
                    raise result
                return result

        return One()


def make(
    stored: dict[str, str],
    script: dict[str, Completion | Exception],
    members: tuple[str, ...] = ("engineer",),
) -> tuple[ModelLadder, AiRegistry, Ledger, Scripted]:
    ledger = Ledger()
    registry = AiRegistry(Repo(), Keys(stored), lambda p, k: ProbeResult(True, "ok"), members)  # type: ignore[arg-type]
    registry.seed()
    add_sample_models(registry)
    registry.set_ladder("engineer", [f"nvidia:{PRIMARY}", f"nvidia:{BACKUP}"])
    scripted = Scripted(script, {})
    recorder = UsageRecorder(ledger, lambda: "job42", lambda: NOW)
    ladder = ModelLadder(
        "engineer",
        registry,
        scripted.build,  # type: ignore[arg-type]
        lambda m, s, t: Completion(text="g", provider="nvidia:global-model", input_tokens=5),
        recorder,
    )
    return ladder, registry, ledger, scripted


def price(registry: AiRegistry, model_id: str, cheap: float, dear: float) -> None:
    entry = next(m for m in registry.models() if m.model_id == model_id)
    registry._repo.save_model(replace(entry, price_in=cheap, price_out=dear))


def test_success_records_one_row_with_cost() -> None:
    done = Completion(text="a", provider="x", input_tokens=1200, output_tokens=300)
    ladder, registry, ledger, _ = make({"nvidia_api_key": "k"}, {PRIMARY: done})
    price(registry, PRIMARY, 0.5, 1.5)
    ladder([], "")
    (row,) = ledger.rows
    assert (row.member, row.job_id, row.provider_id, row.model_id) == (
        "engineer",
        "job42",
        "nvidia",
        PRIMARY,
    )
    assert row.outcome is Outcome.OK
    assert (row.input_tokens, row.output_tokens) == (1200, 300)
    assert row.cost_usd == pytest.approx(0.00105)
    assert row.priced
    assert row.fallback_from == ""


def test_fallback_records_the_failure_then_the_answer() -> None:
    ok = Completion(text="b", provider="x", input_tokens=10, output_tokens=2)
    ladder, _, ledger, _ = make(
        {"nvidia_api_key": "k"}, {PRIMARY: ModelUnavailable("503 boom"), BACKUP: ok}
    )
    assert ladder([], "").text == "b"
    failed, answered = ledger.rows
    assert failed.outcome is Outcome.FAILED
    assert "503 boom" in failed.error
    assert failed.cost_usd == 0
    assert answered.outcome is Outcome.OK
    assert answered.model_id == BACKUP
    assert answered.fallback_from == f"nvidia:{PRIMARY}"


def test_timeout_is_passed_down_recorded_and_moves_on() -> None:
    ok = Completion(text="b", provider="x")
    ladder, registry, ledger, scripted = make(
        {"nvidia_api_key": "k"}, {PRIMARY: ModelTimeout("too slow"), BACKUP: ok}
    )
    registry.set_model_timeout(f"nvidia:{PRIMARY}", "60")
    assert ladder([], "").text == "b"
    assert [r.outcome for r in ledger.rows] == [Outcome.TIMEOUT, Outcome.OK]
    assert scripted.seen[PRIMARY] == 60
    assert scripted.seen[BACKUP] == 300  # the default


def test_missing_key_records_no_key_for_each_rung() -> None:
    ladder, _, ledger, _ = make({}, {})
    with pytest.raises(ModelUnavailable, match="no model key is stored yet"):
        ladder([], "")
    assert [r.outcome for r in ledger.rows] == [Outcome.NO_KEY, Outcome.NO_KEY]
    assert ledger.rows[1].fallback_from == f"nvidia:{PRIMARY}"


def test_no_price_means_zero_cost_and_unpriced() -> None:
    done = Completion(text="a", provider="x", input_tokens=1000, output_tokens=1000)
    ladder, registry, ledger, _ = make({"nvidia_api_key": "k"}, {PRIMARY: done})
    entry = next(m for m in registry.models() if m.model_id == PRIMARY)
    registry._repo.save_model(replace(entry, price_in=None, price_out=None))
    ladder([], "")
    assert ledger.rows[0].cost_usd == 0
    assert not ledger.rows[0].priced


def test_seeded_nvidia_models_are_free_and_priced_at_zero() -> None:
    done = Completion(text="a", provider="x", input_tokens=1000, output_tokens=1000)
    ladder, _, ledger, _ = make({"nvidia_api_key": "k"}, {PRIMARY: done})
    ladder([], "")
    assert ledger.rows[0].cost_usd == 0
    assert ledger.rows[0].priced


def test_global_path_records_a_global_row() -> None:
    ladder, registry, ledger, _ = make({}, {})
    registry.set_ladder("engineer", [])
    assert ladder([], "").text == "g"
    (row,) = ledger.rows
    assert row.provider_id == "global"
    assert row.model_id == "nvidia:global-model"
    assert row.outcome is Outcome.OK
    assert row.input_tokens == 5


def test_a_failed_global_call_is_recorded_and_still_raised() -> None:
    ledger = Ledger()
    registry = AiRegistry(Repo(), Keys({}), lambda p, k: ProbeResult(True, ""), ("engineer",))  # type: ignore[arg-type]

    def broken(m: object, s: str, t: object) -> Completion:
        raise ModelUnavailable("no model key is stored yet")

    ladder = ModelLadder(
        "engineer",
        registry,
        lambda *a: None,  # type: ignore[arg-type,return-value]
        broken,  # type: ignore[arg-type]
        UsageRecorder(ledger, lambda: "", lambda: NOW),
    )
    with pytest.raises(ModelUnavailable):
        ladder([], "")
    assert ledger.rows[0].outcome is Outcome.FAILED
    assert ledger.rows[0].provider_id == "global"


def test_the_key_never_reaches_the_error_text() -> None:
    ladder, _, ledger, _ = make(
        {"nvidia_api_key": "sk-secret-123"},
        {PRIMARY: ModelUnavailable("bad key sk-secret-123 sent"), BACKUP: Completion("b", "x")},
    )
    ladder([], "")
    assert "sk-secret-123" not in ledger.rows[0].error


def test_a_broken_ledger_never_fails_the_turn() -> None:
    ladder, _, ledger, _ = make({"nvidia_api_key": "k"}, {PRIMARY: Completion("a", "x")})

    def boom(attempt: Attempt) -> None:
        raise RuntimeError("disk full")

    ledger.record = boom  # type: ignore[method-assign]
    assert ladder([], "").text == "a"


# --- registry: timeout field and the cached listing ---------------------------


def test_timeout_is_validated_and_defaults() -> None:
    _, registry, _, _ = make({}, {})
    ref = f"nvidia:{PRIMARY}"
    model = next(m for m in registry.models() if m.ref == ref)
    assert model.timeout == 300
    for bad in ("9", "1801", "abc", "1.5"):
        with pytest.raises(AiError):
            registry.set_model_timeout(ref, bad)
    registry.set_model_timeout(ref, "10")
    registry.set_model_timeout(ref, "1800")
    registry.set_model_timeout(ref, "")
    assert next(m for m in registry.models() if m.ref == ref).timeout_s is None


def test_toggling_a_model_keeps_its_timeout() -> None:
    _, registry, _, _ = make({}, {})
    ref = f"nvidia:{PRIMARY}"
    registry.set_model_timeout(ref, "90")
    registry.set_model_enabled(ref, enabled=False)
    assert next(m for m in registry.models() if m.ref == ref).timeout_s == 90


def test_listing_is_cached_for_ten_minutes() -> None:
    calls: list[str] = []
    clock = [0.0]

    def probe(provider: object, key: str) -> ProbeResult:
        calls.append(key)
        return ProbeResult(True, "ok", (PRIMARY,))

    registry = AiRegistry(Repo(), Keys({"nvidia_api_key": "k"}), probe, (), clock=lambda: clock[0])  # type: ignore[arg-type]
    registry.seed()
    add_sample_models(registry)
    nvidia_provider = next(p for p in registry.providers() if p.id == "nvidia")
    assert registry.listing(nvidia_provider) == (PRIMARY,)
    clock[0] = 599
    registry.listing(nvidia_provider)
    assert len(calls) == 1
    clock[0] = 601
    registry.listing(nvidia_provider)
    assert len(calls) == 2


def test_health_reports_listed_and_unknown() -> None:
    registry = AiRegistry(
        Repo(),
        Keys({"nvidia_api_key": "k"}),
        lambda p, k: ProbeResult(True, "ok", (PRIMARY,)),  # type: ignore[arg-type,return-value]
        (),
    )
    registry.seed()
    add_sample_models(registry)
    service = UsageService(Ledger(), registry, ZoneInfo("UTC"), lambda: NOW)
    rows = {r["model"]: r for r in service.health()}
    assert rows[PRIMARY]["listed"] is True
    assert rows[BACKUP]["listed"] is False
    assert rows["claude-opus-5-5"]["listed"] is None  # no Anthropic key, so unknown
    assert "gpt-image-1" not in rows  # chat models only
    assert rows[PRIMARY]["timeout_s"] == 300


# --- the adapter honours the rung's timeout -----------------------------------


def test_a_slow_call_becomes_a_model_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(request: object, timeout: float) -> object:
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", slow)
    adapter = nvidia.OpenAICompatibleProvider(api_key="k")
    with pytest.raises(ModelTimeout):
        adapter.converse([{"role": "user", "content": "hi"}], timeout_s=12)


def test_retries_never_run_past_the_rung_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[float] = []
    slept: list[float] = []

    def unavailable(request: object, timeout: float) -> object:
        attempts.append(timeout)
        raise urllib.error.HTTPError("u", 503, "busy", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", unavailable)
    monkeypatch.setattr(nvidia.time, "sleep", slept.append)
    adapter = nvidia.OpenAICompatibleProvider(api_key="k")
    with pytest.raises(ModelUnavailable):
        adapter.converse([{"role": "user", "content": "hi"}], timeout_s=2)
    # The first retry wait (3 s) would pass the 2 s limit, so it never sleeps.
    assert slept == []
    assert len(attempts) == 1
    assert attempts[0] <= 2
