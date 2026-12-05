"""GET /api/ai/provider-health: each provider's last hour, cooling models and key trouble."""

from __future__ import annotations

from datetime import datetime, timedelta

from aos.app.ai.model_match import pick_model
from aos.app.ai.provider_health import key_trouble, provider_health
from aos.domain.ai.registry import Capability, Kind, ModelEntry, Provider
from aos.domain.ai.usage import Attempt, Outcome
from tests.unit.test_model_usage import NOW, PRIMARY, Ledger
from tests.unit.test_model_usage_pages import client, world

NVIDIA = Provider("nvidia", "NVIDIA", Kind.OPENAI_COMPATIBLE, "nvidia_api_key")
OPENAI = Provider("openai", "OpenAI", Kind.OPENAI_COMPATIBLE, "openai_api_key")
VOICE = Provider("eleven", "ElevenLabs", Kind.ELEVENLABS, "eleven_key")
KIMI = ModelEntry("nvidia", "kimi", "Kimi", (Capability.CHAT,))
GPT = ModelEntry("openai", "gpt", "GPT", (Capability.CHAT,))


def attempt(ago_min: float, provider: str, model: str, outcome: Outcome, **more: object) -> Attempt:
    at = NOW - timedelta(minutes=ago_min)
    return Attempt(at, str(more.pop("member", "qa")), "j", provider, model, outcome, **more)  # type: ignore[arg-type]


def rows(attempts: list[Attempt], keyed: bool = True) -> dict[str, dict[str, object]]:
    found = provider_health([NVIDIA, OPENAI, VOICE], [KIMI, GPT], lambda _p: keyed, attempts, NOW)
    return {r["id"]: r for r in found}


def test_counts_ok_and_failed_calls_in_the_last_hour_with_latency() -> None:
    got = rows(
        [
            attempt(5, "nvidia", "kimi", Outcome.OK, latency_ms=1000),
            attempt(4, "nvidia", "kimi", Outcome.OK, latency_ms=3000),
            attempt(3, "nvidia", "kimi", Outcome.TIMEOUT),
            attempt(90, "nvidia", "kimi", Outcome.OK, latency_ms=9000),  # older than an hour
            attempt(2, "nvidia", "kimi", Outcome.SKIPPED),
        ]
    )
    nvidia = got["nvidia"]
    assert (nvidia["ok"], nvidia["failed"], nvidia["avg_latency_ms"]) == (2, 1, 2000)
    assert nvidia["usable"] == [{"ref": "nvidia:kimi", "label": "Kimi"}]
    assert "eleven" not in got  # a voice provider has no chat to report


def test_three_failures_cool_a_model_until_the_cooldown_ends() -> None:
    got = rows([attempt(m, "nvidia", "kimi", Outcome.FAILED, error="502") for m in (6, 4, 2)])
    [cooling] = got["nvidia"]["cooling"]  # type: ignore[misc]
    until = datetime.fromisoformat(cooling["until"])
    assert until == NOW - timedelta(minutes=2) + timedelta(minutes=10)


def test_evaluation_rows_never_count_or_cool() -> None:
    got = rows(
        [attempt(m, "nvidia", "kimi", Outcome.FAILED, member="eval:bench") for m in (6, 4, 2)]
    )
    assert got["nvidia"]["cooling"] == []
    assert got["nvidia"]["failed"] == 0


def test_insufficient_quota_reads_as_no_credits_and_clears_after_an_answer() -> None:
    quota = attempt(3, "openai", "gpt", Outcome.FAILED, error="429 insufficient_quota")
    assert rows([quota])["openai"]["problem"] == "no credits"
    assert rows([quota, attempt(1, "openai", "gpt", Outcome.OK)])["openai"]["problem"] == ""


def test_a_missing_key_shows_and_no_model_is_usable() -> None:
    got = rows([], keyed=False)
    assert got["openai"]["problem"] == "no key"
    assert got["openai"]["usable"] == []


def test_key_trouble_words() -> None:
    assert key_trouble("401 Unauthorized") == "key rejected"
    assert key_trouble("You exceeded your current quota") == "no credits"
    assert key_trouble("502 bad gateway") == ""


class Timed(Ledger):
    def attempts_since(self, since: datetime) -> list[Attempt]:
        return [a for a in self.rows if a.at >= since]


def test_endpoint_reports_each_chat_provider() -> None:
    runtime = world({"nvidia_api_key": "k"})
    ledger = Timed()
    runtime.usage._repo = ledger  # the fake ledger behind the real service
    ledger.record(Attempt(datetime.now(NOW.tzinfo), "qa", "j", "nvidia", PRIMARY, Outcome.OK))
    body = client(runtime).get("/api/ai/provider-health").json()
    nvidia = next(p for p in body["providers"] if p["id"] == "nvidia")
    assert nvidia["ok"] == 1
    assert nvidia["problem"] == ""


def test_a_model_can_be_picked_by_its_full_ref() -> None:
    twin = ModelEntry("groq", "kimi", "Kimi on Groq", (Capability.CHAT,))
    assert pick_model("groq:kimi", [KIMI, twin]) is twin
