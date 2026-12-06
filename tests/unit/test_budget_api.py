"""GET/POST/DELETE /api/ai/budgets, the free-only switch, and the month in /api/ai/usage."""

from __future__ import annotations

from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.app.ai.budget import BudgetGate, FreeOnlySwitch
from aos.app.ai.usage import UsageService
from aos.domain.ai.budget import SpendRow
from aos.entrypoints.api.ai_api import register_ai_api
from aos.entrypoints.api.budget_api import register_budget_api
from tests.unit.test_budgets import NOW, Budgets
from tests.unit.test_model_usage_pages import OWN, world


def rig() -> tuple[TestClient, Budgets]:
    runtime = world({"nvidia_api_key": "k"})
    budgets = Budgets()
    budgets.rows.append(SpendRow("nvidia", "m", "qa", "ghumr", 4.0))
    budgets.rows.append(SpendRow("nvidia", "m", "eval:qa", "", 1.0))
    gate = BudgetGate(budgets, FreeOnlySwitch(False), ZoneInfo("UTC"), lambda: NOW)
    runtime.usage = UsageService(
        runtime.usage._repo, runtime.ai, ZoneInfo("UTC"), lambda: NOW, gate
    )
    runtime.projects = SimpleNamespace(all=list)
    app = FastAPI()
    register_ai_api(app, runtime)  # type: ignore[arg-type]
    register_budget_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765"), budgets


def test_add_list_and_remove_a_budget_with_its_spend() -> None:
    web, budgets = rig()
    saved = web.post(
        "/api/ai/budgets",
        json={"scope": "provider", "key": "nvidia", "limit_usd": "10"},
        headers=OWN,
    )
    assert saved.json()["ok"] is True
    body = web.get("/api/ai/budgets").json()
    [line] = body["budgets"]
    assert (line["name"], line["spent_usd"], line["eval_usd"], line["pct"]) == (
        "nvidia",
        5.0,
        1.0,
        50.0,
    )
    assert line["state"] == "ok"
    assert body["spend"]["by_workspace"] == [{"key": "ghumr", "spent_usd": 4.0, "eval_usd": 0.0}]
    assert {c["key"] for c in body["choices"]["provider"]} >= {"nvidia"}
    gone = web.delete(f"/api/ai/budgets/{line['id']}", headers=OWN)
    assert gone.json()["ok"] is True
    assert budgets.budgets == []
    assert web.delete("/api/ai/budgets/99", headers=OWN).status_code == 404


def test_a_bad_budget_is_refused_and_a_change_needs_this_interface() -> None:
    web, _ = rig()
    bad = web.post("/api/ai/budgets", json={"scope": "provider", "limit_usd": "10"}, headers=OWN)
    assert bad.status_code == 400
    assert "needs a provider" in bad.json()["message"]
    foreign = web.post("/api/ai/budgets", json={"scope": "global", "limit_usd": "1"})
    assert foreign.status_code == 403


def test_free_only_switch_and_month_in_usage() -> None:
    web, _ = rig()
    on = web.post("/api/ai/budgets/free-only", json={"on": True}, headers=OWN)
    assert on.json()["free_only"] is True
    assert web.get("/api/ai/budgets").json()["free_only"] is True
    assert web.post("/api/ai/budgets/free-only", json={"on": "yes"}, headers=OWN).status_code == 400
    month = web.get("/api/ai/usage").json()["month"]
    assert (month["spent_usd"], month["eval_usd"]) == (5.0, 1.0)
