"""Registry rules, the page's forms, adapter choice and the request body."""

from __future__ import annotations

import io
import json
import urllib.request
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from aos.adapters.model import nvidia
from aos.adapters.model.claude import ClaudeProvider
from aos.adapters.model.nvidia import OpenAICompatibleProvider
from aos.adapters.system.settings import Settings
from aos.app.ai.registry import AiRegistry
from aos.app.team.team import Team, Wiring
from aos.domain.ai.registry import AiError, Kind, ModelEntry, Provider
from aos.domain.team.members import roster
from aos.entrypoints.api.ai_api import register_ai_api
from aos.entrypoints.service.ai_wiring import adapter_builder
from aos.ports.model import Completion, ModelUnavailable
from tests.unit.sample_models import add_sample_models
from tests.unit.test_model_ladder import Keys, Repo

NVIDIA_KEY = "nvapi-SECRET-VALUE-1234567890"
LIGHTNING = "nvidia:nvidia/nemotron-3.5-lightning-30b-a3b"
KIMI = "nvidia:moonshotai/kimi-k3.1-pro"
STEADY = "nvidia:sample/steady-70b"
LAGUNA = "nvidia:poolside/laguna-xs-2.1"
MEMBERS = tuple(m.key for m in roster("Assistant"))


def registry(stored: dict[str, str] | None = None, env: tuple[str, ...] = ()) -> AiRegistry:
    ai = AiRegistry(Repo(), Keys(stored or {}, env), lambda p, k: None, MEMBERS)  # type: ignore[arg-type,return-value]
    ai.seed()
    add_sample_models(ai)
    return ai


# --- ladder validation -------------------------------------------------------


def test_set_ladder_refuses_bad_lists() -> None:
    ai = registry()
    ai.add_model("anthropic", "gpt-x", "", ["chat"])
    ai.add_model("anthropic", "dall", "", ["image"])
    with pytest.raises(AiError, match="at most"):
        ai.set_ladder("qa", [LIGHTNING, KIMI, STEADY, LAGUNA, "anthropic:gpt-x"])
    with pytest.raises(AiError, match="once"):
        ai.set_ladder("qa", [LIGHTNING, LIGHTNING])
    with pytest.raises(AiError, match="not a chat"):
        ai.set_ladder("qa", ["anthropic:dall"])


def test_set_ladder_refuses_disabled_model_and_provider() -> None:
    ai = registry()
    ai.set_model_enabled(LAGUNA, enabled=False)
    with pytest.raises(AiError, match="disabled"):
        ai.set_ladder("qa", [LAGUNA])
    ai.update_provider("anthropic", "Anthropic", "", enabled=False)
    with pytest.raises(AiError, match="provider"):
        ai.set_ladder("qa", ["anthropic:claude-opus-5-5"])


def test_a_model_already_on_the_list_survives_being_disabled() -> None:
    ai = registry()
    ai.set_model_enabled(KIMI, enabled=False)
    ai.set_ladder("qa", [LIGHTNING, KIMI])  # the form re-posts what was already there
    assert ai.assignments()["qa"] == [LIGHTNING, KIMI]
    assert [r.model.model_id for r in ai.ladder("qa")] == ["nvidia/nemotron-3.5-lightning-30b-a3b"]


# --- secret names ------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["telegram_token", "meta_token_x_key", "youtube_client_key", "path", "nvidia_api_key"]
)
def test_unsafe_or_taken_key_names_are_refused(name: str) -> None:
    with pytest.raises(AiError):
        registry().add_provider("Other", "openai-compatible", "https://x.example/v1", name)


def test_new_provider_defaults_and_fixed_key_name() -> None:
    ai = registry()
    added = ai.add_provider("Open Router", "openai-compatible", "https://x.example/v1")
    assert added.secret_name == "open_router_api_key"
    ai.update_provider(added.id, "Open Router 2", "https://y.example/v1", enabled=True)
    assert next(p for p in ai.providers() if p.id == added.id).secret_name == "open_router_api_key"
    with pytest.raises(AiError, match="already exists"):
        ai.update_provider(added.id, "nvidia", "https://y.example/v1", enabled=True)


def test_prices_must_be_finite() -> None:
    for bad in ("nan", "inf", "-1"):
        with pytest.raises(AiError):
            registry().add_model("nvidia", "m", "", ["chat"], bad)


def test_keys_from_the_environment_cannot_be_changed_here() -> None:
    ai = registry({"nvidia_api_key": "k"}, env=("nvidia_api_key",))
    nvidia_provider = next(p for p in ai.providers() if p.id == "nvidia")
    assert ai.env_source(nvidia_provider) == "NVIDIA_API_KEY"
    with pytest.raises(AiError, match="NVIDIA_API_KEY"):
        ai.set_key("nvidia", "new")
    with pytest.raises(AiError, match="NVIDIA_API_KEY"):
        ai.forget_key("nvidia")


# --- the API -----------------------------------------------------------------


def page_client(ai: AiRegistry) -> TestClient:
    runtime = SimpleNamespace(
        ai=ai, settings=SimpleNamespace(server=SimpleNamespace(port=8765), agent_name="Assistant")
    )
    app = FastAPI()
    register_ai_api(app, runtime)  # type: ignore[arg-type]
    return TestClient(app, base_url="http://127.0.0.1:8765")


OWN = {"Origin": "http://127.0.0.1:8765"}


def test_employee_list_stores_the_order() -> None:
    ai = registry()
    response = page_client(ai).post(
        "/api/ai/employees/qa", json={"models": [KIMI, LIGHTNING]}, headers=OWN
    )
    assert response.status_code == 200
    assert ai.assignments()["qa"] == [KIMI, LIGHTNING]


def test_employee_list_refuses_a_fifth_model() -> None:
    ai = registry()
    five = [LIGHTNING, KIMI, STEADY, LAGUNA, "anthropic:gpt-x"]
    ai.add_model("anthropic", "gpt-x", "", ["chat"])
    response = page_client(ai).post("/api/ai/employees/qa", json={"models": five}, headers=OWN)
    assert response.status_code == 400
    assert "at most" in response.json()["message"]


def test_model_add_stores_every_capability() -> None:
    ai = registry()
    response = page_client(ai).post(
        "/api/ai/models",
        json={"provider": "nvidia", "model_id": "vl-1", "capabilities": ["chat", "vision"]},
        headers=OWN,
    )
    assert response.status_code == 200
    found = next(m for m in ai.models() if m.model_id == "vl-1")
    assert [c.value for c in found.capabilities] == ["chat", "vision"]


def test_model_add_error_is_returned_and_nothing_is_saved() -> None:
    ai = registry()
    response = page_client(ai).post(
        "/api/ai/models",
        json={"provider": "nvidia", "model_id": "x", "capabilities": []},
        headers=OWN,
    )
    assert response.status_code == 400
    assert response.json()["ok"] is False
    assert not any(m.model_id == "x" for m in ai.models())


def test_registry_never_returns_a_stored_key() -> None:
    ai = registry({"nvidia_api_key": NVIDIA_KEY})
    response = page_client(ai).get("/api/ai")
    assert NVIDIA_KEY not in response.text
    assert NVIDIA_KEY[:12] not in response.text
    nvidia_row = next(p for p in response.json()["providers"] if p["id"] == "nvidia")
    assert nvidia_row["key"] == "stored"


def test_key_endpoints_never_echo_the_key() -> None:
    ai = registry()
    web = page_client(ai)
    stored = web.post("/api/ai/providers/nvidia/key", json={"key": NVIDIA_KEY}, headers=OWN)
    assert stored.status_code == 200
    assert NVIDIA_KEY not in stored.text
    assert NVIDIA_KEY not in web.get("/api/ai").text


def test_env_key_is_shown_as_such_and_cannot_be_changed() -> None:
    ai = registry({"nvidia_api_key": "k"}, env=("nvidia_api_key",))
    web = page_client(ai)
    row = next(p for p in web.get("/api/ai").json()["providers"] if p["id"] == "nvidia")
    assert (row["key"], row["env_var"]) == ("env", "NVIDIA_API_KEY")
    for response in (
        web.post("/api/ai/providers/nvidia/key", json={"key": "new"}, headers=OWN),
        web.delete("/api/ai/providers/nvidia/key", headers=OWN),
    ):
        assert response.status_code == 400
        assert "NVIDIA_API_KEY" in response.json()["message"]


def test_disabled_assigned_model_stays_listed_for_the_employee() -> None:
    ai = registry()
    ai.set_model_enabled(KIMI, enabled=False)
    body = page_client(ai).get("/api/ai").json()
    assert KIMI in next(e for e in body["employees"] if e["key"] == "qa")["models"]
    assert next(m for m in body["models"] if m["ref"] == KIMI)["enabled"] is False


def test_all_rungs_disabled_marks_the_employee_unusable() -> None:
    ai = registry()
    ai.set_model_enabled(LIGHTNING, enabled=False)
    ai.set_model_enabled(KIMI, enabled=False)
    body = page_client(ai).get("/api/ai").json()
    assert next(e for e in body["employees"] if e["key"] == "qa")["usable"] is False


def test_provider_add_edit_and_remove() -> None:
    ai = registry()
    web = page_client(ai)
    added = web.post(
        "/api/ai/providers",
        json={
            "name": "Open Router",
            "kind": "openai-compatible",
            "base_url": "https://x.example/v1",
        },
        headers=OWN,
    )
    assert added.json()["id"] == "open-router"
    saved = web.post(
        "/api/ai/providers/open-router",
        json={"name": "OR", "base_url": "https://y.example/v1", "enabled": False},
        headers=OWN,
    )
    assert saved.status_code == 200
    row = next(p for p in ai.providers() if p.id == "open-router")
    assert (row.name, row.enabled) == ("OR", False)
    assert web.delete("/api/ai/providers/open-router", headers=OWN).status_code == 200
    assert not any(p.id == "open-router" for p in ai.providers())


def test_provider_add_error_saves_nothing() -> None:
    ai = registry()
    before = len(ai.providers())
    bad = page_client(ai).post("/api/ai/providers", json={"name": "X", "kind": "nope"}, headers=OWN)
    assert bad.status_code == 400
    assert len(ai.providers()) == before


def test_model_toggle_timeout_and_remove() -> None:
    ai = registry()
    web = page_client(ai)
    web.post("/api/ai/models/enabled", json={"ref": LAGUNA, "enabled": False}, headers=OWN)
    web.post("/api/ai/models/timeout", json={"ref": LAGUNA, "timeout_s": "120"}, headers=OWN)
    row = next(m for m in ai.models() if m.ref == LAGUNA)
    assert (row.enabled, row.timeout_s) == (False, 120)
    bad = web.post("/api/ai/models/timeout", json={"ref": LAGUNA, "timeout_s": "5"}, headers=OWN)
    assert bad.status_code == 400
    assert web.delete("/api/ai/models", params={"ref": LAGUNA}, headers=OWN).status_code == 200
    assert not any(m.ref == LAGUNA for m in ai.models())


def test_a_provider_test_that_hits_a_dead_network_reports_not_connected() -> None:
    def broken(provider: object, key: str) -> object:
        raise TimeoutError("timed out")

    ai = AiRegistry(Repo(), Keys({"nvidia_api_key": "k"}), broken, MEMBERS)  # type: ignore[arg-type]
    ai.seed()
    add_sample_models(ai)
    response = page_client(ai).post("/api/ai/providers/nvidia/test", headers=OWN)
    assert response.status_code == 200
    body = response.json()
    assert body["connected"] is False
    assert "TimeoutError" in body["message"]


def test_an_unreadable_registry_answers_503_json() -> None:
    from sqlalchemy.exc import OperationalError

    ai = registry()

    def boom() -> list:
        raise OperationalError("select", {}, Exception("locked"))

    ai.providers = boom  # type: ignore[method-assign]
    response = page_client(ai).get("/api/ai")
    assert response.status_code == 503
    assert "could not be read" in response.json()["message"]


def test_without_a_registry_the_api_says_503() -> None:
    runtime = SimpleNamespace(
        ai=None, settings=SimpleNamespace(server=SimpleNamespace(port=8765), agent_name="Assistant")
    )
    app = FastAPI()
    register_ai_api(app, runtime)  # type: ignore[arg-type]
    assert TestClient(app).get("/api/ai").status_code == 503


# --- per-member talk ---------------------------------------------------------


def test_team_gives_each_member_its_own_talk() -> None:
    def shared(m: object, s: object, t: object) -> Completion:
        return Completion("shared", "shared")

    def own(m: object, s: object, t: object) -> Completion:
        return Completion("own", "own")

    wiring = Wiring(
        executor=SimpleNamespace(registry=SimpleNamespace(all=lambda: [])),  # type: ignore[arg-type]
        talk=shared,  # type: ignore[arg-type]
        now=lambda: None,  # type: ignore[arg-type,return-value]
        jobs=SimpleNamespace(open=lambda: []),  # type: ignore[arg-type]
        notify=lambda *a: None,
        talk_for=lambda member: own if member == "qa" else shared,  # type: ignore[arg-type,return-value]
    )
    team = Team(members=roster("Assistant"), wiring=wiring)
    qa = next(m for m in team.members if m.key == "qa")
    chief = next(m for m in team.members if m.key == "chief")
    assert team._fresh_agent(qa).talk is own
    assert team._fresh_agent(chief).talk is shared
    team.shutdown()


# --- adapter choice ----------------------------------------------------------


def test_adapter_builder_picks_the_adapter_by_kind() -> None:
    build = adapter_builder(Settings(environment="dev"))
    claude = build(
        Provider("anthropic", "Anthropic", Kind.ANTHROPIC, "anthropic_api_key"),
        ModelEntry("anthropic", "claude-opus-5-5", "", ()),
        "k",
    )
    assert isinstance(claude, ClaudeProvider)
    other = build(
        Provider("or", "OR", Kind.OPENAI_COMPATIBLE, "or_api_key", "https://or.example/v1"),
        ModelEntry("or", "m", "", ()),
        "k",
    )
    assert isinstance(other, OpenAICompatibleProvider)
    assert other.base_url == "https://or.example/v1"


# --- request body ------------------------------------------------------------


def capture(monkeypatch: pytest.MonkeyPatch) -> list[urllib.request.Request]:
    seen: list[urllib.request.Request] = []
    reply = json.dumps({"choices": [{"message": {"content": "hi"}}]}).encode()

    class Response(io.BytesIO):
        def __enter__(self) -> Response:
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def fake(request: urllib.request.Request, timeout: float = 0) -> Response:
        seen.append(request)
        return Response(reply)

    monkeypatch.setattr(nvidia.urllib.request, "urlopen", fake)
    return seen


def body_of(request: urllib.request.Request) -> dict[str, Any]:
    return json.loads(request.data)  # type: ignore[arg-type]


def test_nvidia_host_gets_its_extras(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = capture(monkeypatch)
    provider = OpenAICompatibleProvider("k", "m", effort="low", base_url=nvidia.NVIDIA_BASE)
    provider.converse([{"role": "user", "content": "x"}])
    assert seen[0].full_url == f"{nvidia.NVIDIA_BASE}/chat/completions"
    body = body_of(seen[0])
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["max_tokens"] == nvidia.MAX_TOKENS
    assert body["temperature"] == 1
    assert body["top_p"] == 0.95


def test_other_host_gets_a_plain_body(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = capture(monkeypatch)
    OpenAICompatibleProvider("k", "m", base_url="https://api.openai.com/v1").converse(
        [{"role": "user", "content": "x"}]
    )
    assert seen[0].full_url == "https://api.openai.com/v1/chat/completions"
    body = body_of(seen[0])
    for absent in ("chat_template_kwargs", "max_tokens", "temperature", "top_p"):
        assert absent not in body


def test_cloudflare_is_asked_for_a_whole_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its own default stops at 256 tokens, in the middle of a sentence."""
    seen = capture(monkeypatch)
    base = "https://api.cloudflare.com/client/v4/accounts/a/ai/v1"
    OpenAICompatibleProvider("k", "m", base_url=base).converse([{"role": "user", "content": "x"}])
    body = body_of(seen[0])
    assert body["max_tokens"] == nvidia.CLOUDFLARE_MAX_TOKENS
    assert "temperature" not in body


def test_a_dropped_connection_becomes_model_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(request: object, timeout: float = 0) -> object:
        raise ConnectionResetError("reset")

    monkeypatch.setattr(nvidia.urllib.request, "urlopen", broken)
    with pytest.raises(ModelUnavailable):
        OpenAICompatibleProvider("k", "m").converse([{"role": "user", "content": "x"}])
