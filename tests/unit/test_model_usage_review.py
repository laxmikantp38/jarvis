"""Hard deadline, adapter timeouts, job attribution, day boundary, prune and health merge."""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import anthropic
import httpx
import pytest

from aos.adapters.model import nvidia
from aos.adapters.model.claude import ClaudeProvider
from aos.adapters.system.settings import Settings
from aos.app.ai.ladder import ModelLadder
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder, UsageService
from aos.app.team import team as team_module
from aos.domain.ai.registry import ProbeResult
from aos.domain.ai.usage import Attempt, ModelHealth, Outcome, UsageLine
from aos.domain.team.members import roster
from aos.entrypoints.service import host as host_module
from aos.entrypoints.service.ai_wiring import talk_for_members
from aos.ports.model import Completion, ModelTimeout, ModelUnavailable
from tests.unit.test_model_ladder import Keys, Repo
from tests.unit.test_model_usage import BACKUP, NOW, PRIMARY, Ledger
from tests.unit.test_model_usage_pages import client, world

# --- Claude adapter -------------------------------------------------------------


def test_claude_timeout_becomes_model_timeout_naming_the_limit() -> None:
    class Messages:
        def stream(self, **request: object) -> object:
            raise anthropic.APITimeoutError(request=httpx.Request("POST", "http://x"))

    class Client:
        beta = SimpleNamespace(messages=Messages())

        def with_options(self, **options: object) -> Client:
            self.options = options
            return self

    fake = Client()
    provider = ClaudeProvider(api_key="k", web_search=False)
    provider._client = fake  # type: ignore[assignment]
    with pytest.raises(ModelTimeout, match="within 42 seconds"):
        provider.converse([{"role": "user", "content": "hi"}], timeout_s=42)
    assert fake.options["max_retries"] == 2


# --- OpenAI-compatible adapter ---------------------------------------------------


def test_a_url_error_wrapping_a_timeout_is_a_model_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(request: object, timeout: float) -> object:
        raise urllib.error.URLError(TimeoutError("timed out"))

    monkeypatch.setattr(urllib.request, "urlopen", slow)
    with pytest.raises(ModelTimeout):
        nvidia.OpenAICompatibleProvider(api_key="k").converse([], timeout_s=5)


def test_a_fast_503_with_no_time_to_retry_is_not_a_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def busy(request: object, timeout: float) -> object:
        raise urllib.error.HTTPError("u", 503, "busy", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", busy)
    with pytest.raises(ModelUnavailable) as caught:
        nvidia.OpenAICompatibleProvider(api_key="k").converse([], timeout_s=2)
    assert type(caught.value) is ModelUnavailable
    assert "503" in str(caught.value)


# --- the ladder's own deadline ----------------------------------------------------


def test_a_slow_adapter_is_cut_off_and_the_next_rung_answers() -> None:
    registry = AiRegistry(
        Repo(),  # type: ignore[arg-type]
        Keys({"nvidia_api_key": "k"}),
        lambda p, k: ProbeResult(True, ""),
        ("engineer",),
    )
    registry.seed()
    registry.set_ladder("engineer", [f"nvidia:{PRIMARY}", f"nvidia:{BACKUP}"])
    first = next(m for m in registry.models() if m.model_id == PRIMARY)
    registry._repo.save_model(replace(first, timeout_s=1))
    ledger = Ledger()

    class Adapter:
        def __init__(self, name: str) -> None:
            self.name = name

        def converse(self, *a: object, **k: object) -> Completion:
            if self.name == PRIMARY:
                time.sleep(4)  # trickles on past its limit
            return Completion(text=self.name, provider="x")

    ladder = ModelLadder(
        "engineer",
        registry,
        lambda provider, model, key: Adapter(model.model_id),  # type: ignore[arg-type,return-value]
        lambda m, s, t: Completion("g", "g"),
        UsageRecorder(ledger, lambda: "", lambda: NOW),
    )
    started = time.monotonic()
    assert ladder([], "").text == BACKUP
    assert time.monotonic() - started < 3
    assert [r.outcome for r in ledger.rows] == [Outcome.TIMEOUT, Outcome.OK]
    assert "within 1 seconds" in ledger.rows[0].error
    assert ledger.rows[1].fallback_from == f"nvidia:{PRIMARY}"


def test_the_global_row_is_priced_from_the_registry() -> None:
    registry = AiRegistry(Repo(), Keys({}), lambda p, k: ProbeResult(True, ""), ("engineer",))  # type: ignore[arg-type]
    registry.seed()
    registry.set_ladder("engineer", [])
    ultra = next(m for m in registry.models() if m.model_id.startswith("nvidia/nemotron"))
    registry._repo.save_model(replace(ultra, price_in=1.0, price_out=2.0))
    ledger = Ledger()
    ladder = ModelLadder(
        "engineer",
        registry,
        lambda *a: None,  # type: ignore[arg-type,return-value]
        lambda m, s, t: Completion("g", f"nvidia:{ultra.model_id}", 1_000_000, 500_000),
        UsageRecorder(ledger, lambda: "", lambda: NOW),
    )
    ladder([], "")
    assert ledger.rows[0].provider_id == "global"
    assert ledger.rows[0].priced
    assert ledger.rows[0].cost_usd == pytest.approx(2.0)


# --- job attribution through the real wiring ---------------------------------------


def test_talk_for_members_records_the_current_job() -> None:
    registry = AiRegistry(Repo(), Keys({}), lambda p, k: ProbeResult(True, ""), ("qa",))  # type: ignore[arg-type]
    ledger = Ledger()
    recorder = UsageRecorder(ledger, team_module.current_job, lambda: NOW)
    talk = talk_for_members(
        Settings(environment="dev"), registry, lambda m, s, t: Completion("g", "g"), recorder
    )("qa")
    token = team_module._current_job.set("j9")
    try:
        talk([], "")
    finally:
        team_module._current_job.reset(token)
    assert ledger.rows[0].job_id == "j9"
    assert ledger.rows[0].member == "qa"


# --- the day boundary, prune ---------------------------------------------------------


def test_since_is_local_midnight() -> None:
    zone = ZoneInfo("Asia/Kolkata")
    now = datetime(2026, 11, 28, 20, 0, tzinfo=UTC)  # 01:30 on the 29th in India
    registry = AiRegistry(Repo(), Keys({}), lambda p, k: ProbeResult(True, ""), ())  # type: ignore[arg-type]
    since = UsageService(Ledger(), registry, zone, lambda: now).since()
    assert since == datetime(2026, 11, 29, tzinfo=zone)
    assert since.astimezone(UTC) == datetime(2026, 11, 28, 18, 30, tzinfo=UTC)


def test_prune_passes_now_minus_the_retention() -> None:
    seen: list[datetime] = []

    class Pruning(Ledger):
        def prune(self, before: datetime) -> int:
            seen.append(before)
            return 3

    registry = AiRegistry(Repo(), Keys({}), lambda p, k: ProbeResult(True, ""), ())  # type: ignore[arg-type]
    service = UsageService(Pruning(), registry, ZoneInfo("UTC"), lambda: NOW)
    assert service.prune(90) == 3
    assert seen == [NOW - timedelta(days=90)]


def test_host_prunes_once_a_day_and_retries_after_a_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    day = [datetime(2026, 11, 28, 9, tzinfo=UTC)]
    monkeypatch.setattr(host_module, "utc_now", lambda: day[0])
    calls: list[int] = []
    fail = [True]

    def prune(keep: int) -> int:
        calls.append(keep)
        if fail[0]:
            raise RuntimeError("locked")
        return 0

    runtime = SimpleNamespace(usage=SimpleNamespace(prune=prune))
    service = host_module.ServiceHost.__new__(host_module.ServiceHost)
    service._usage_pruned = ""
    service._prune_usage_if_due(runtime)  # type: ignore[arg-type]
    fail[0] = False
    service._prune_usage_if_due(runtime)  # type: ignore[arg-type]
    service._prune_usage_if_due(runtime)  # type: ignore[arg-type]
    assert calls == [90, 90]  # failed once, retried, then quiet for the day
    day[0] += timedelta(days=1)
    service._prune_usage_if_due(runtime)  # type: ignore[arg-type]
    assert len(calls) == 3


# --- health merge and the page ----------------------------------------------------------


class Busy(Ledger):
    def health(self, now: datetime) -> dict[str, ModelHealth]:
        return {
            f"nvidia:{PRIMARY}": ModelHealth(
                f"nvidia:{PRIMARY}", "timeout", NOW, NOW - timedelta(hours=2), 4
            )
        }

    def today_by_member(self, since: datetime) -> list[UsageLine]:
        return [UsageLine("qa", 3, 1200, 300, 0.5)]

    def recent(self, limit: int) -> list[Attempt]:
        return [Attempt(NOW, "qa", "j1", "nvidia", PRIMARY, Outcome.OK)]


def busy_world() -> SimpleNamespace:
    runtime = world({"nvidia_api_key": "k"})
    runtime.usage = UsageService(Busy(), runtime.ai, ZoneInfo("UTC"), lambda: NOW)
    return runtime


def test_health_merges_repo_data_into_the_matching_model() -> None:
    rows = {r["model"]: r for r in busy_world().usage.health()}
    assert rows[PRIMARY]["last_outcome"] == "timeout"
    assert rows[PRIMARY]["failures_last_hour"] == 4
    assert rows[PRIMARY]["last_ok_at"].endswith("Z")
    assert rows[BACKUP]["failures_last_hour"] == 0
    body = client(busy_world()).get("/api/models").json()
    got = next(r for r in body["models"] if r["model"] == PRIMARY)
    assert (got["last_outcome"], got["failures_last_hour"]) == ("timeout", 4)


def test_usage_endpoint_names_employees_and_totals() -> None:
    qa = next(m for m in roster("Assistant") if m.key == "qa")
    body = client(busy_world()).get("/api/ai/usage").json()
    line = body["by_member"][0]
    assert line["name"] == qa.name
    assert (line["calls"], line["input_tokens"], line["output_tokens"]) == (3, 1200, 300)
    assert line["cost_usd"] == 0.5
    assert body["recent"][0]["member_name"] == qa.name


def test_api_models_reports_a_ledger_failure_as_503() -> None:
    class Broken(Ledger):
        def health(self, now: datetime) -> dict[str, ModelHealth]:
            raise RuntimeError("db gone")

    runtime = world({})
    runtime.usage = UsageService(Broken(), runtime.ai, ZoneInfo("UTC"), lambda: NOW)
    response = client(runtime).get("/api/models")
    assert response.status_code == 503
    assert "error" in response.json()


def test_a_broken_ledger_leaves_the_registry_open() -> None:
    class Broken(Ledger):
        def totals(self, since: datetime) -> object:
            raise RuntimeError("db gone")

    runtime = world({})
    runtime.usage = UsageService(Broken(), runtime.ai, ZoneInfo("UTC"), lambda: NOW)
    web = client(runtime)
    assert web.get("/api/ai/usage").status_code == 503
    assert web.get("/api/ai").status_code == 200
