"""The Usage section and today's usage figures."""

from __future__ import annotations

from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageService
from aos.domain.ai.registry import ProbeResult
from aos.domain.ai.usage import Attempt, Outcome
from aos.domain.team.members import roster
from aos.entrypoints.api.ai_api import register_ai_api
from aos.entrypoints.api.floor import register_floor
from aos.entrypoints.api.floor_state import _usage
from tests.unit.test_model_ladder import Keys, Repo
from tests.unit.test_model_usage import NOW, PRIMARY, Ledger

OWN = {"Origin": "http://127.0.0.1:8765"}


def world(stored: dict[str, str]) -> SimpleNamespace:
    ai = AiRegistry(
        Repo(),  # type: ignore[arg-type]
        Keys(stored),
        lambda p, k: ProbeResult(True, "ok", (PRIMARY,)),  # type: ignore[arg-type,return-value]
        tuple(m.key for m in roster("Assistant")),
    )
    ai.seed()
    ledger = Ledger()
    ledger.record(
        Attempt(
            NOW,
            "qa",
            "j1",
            "nvidia",
            PRIMARY,
            Outcome.OK,
            input_tokens=1200,
            output_tokens=300,
            cost_usd=0.00105,
            priced=True,
        )
    )
    return SimpleNamespace(
        ai=ai,
        usage=UsageService(ledger, ai, ZoneInfo("UTC"), lambda: NOW),
        zone=ZoneInfo("UTC"),
        settings=SimpleNamespace(
            server=SimpleNamespace(port=8765),
            agent_name="Assistant",
            model=SimpleNamespace(model="m"),
        ),
    )


def client(runtime: SimpleNamespace) -> TestClient:
    app = FastAPI()
    register_ai_api(app, runtime)  # type: ignore[arg-type]
    register_floor(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_usage_endpoint_shows_figures_health_and_timeout() -> None:
    body = client(world({"nvidia_api_key": "k"})).get("/api/ai/usage").json()
    assert body["totals"] == {"calls": 1, "tokens": 1500, "cost_usd": 0.00105}
    [attempt] = body["recent"]
    assert (attempt["input_tokens"], attempt["output_tokens"]) == (1200, 300)
    assert attempt["priced"] is True
    row = next(r for r in body["health"] if r["model"] == PRIMARY)
    assert row["listed"] is True
    assert "timeout_s" in row


def test_timeout_saves_and_rejects_out_of_range() -> None:
    runtime = world({})
    web = client(runtime)
    ref = f"nvidia:{PRIMARY}"
    web.post("/api/ai/models/timeout", json={"ref": ref, "timeout_s": "120"}, headers=OWN)
    assert next(m for m in runtime.ai.models() if m.ref == ref).timeout_s == 120
    bad = web.post("/api/ai/models/timeout", json={"ref": ref, "timeout_s": "5"}, headers=OWN)
    assert bad.status_code == 400
    assert next(m for m in runtime.ai.models() if m.ref == ref).timeout_s == 120


def test_state_usage_for_today() -> None:
    assert _usage(world({})) == {"calls": 1, "tokens": 1500, "cost_usd": 0.00105}
