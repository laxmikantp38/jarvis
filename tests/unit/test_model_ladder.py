"""Fallback, missing key and live edit for an employee's model list."""

from __future__ import annotations

import pytest

from aos.app.ai.ladder import ModelLadder
from aos.app.ai.registry import AiRegistry
from aos.domain.ai.registry import ModelEntry, Provider
from aos.ports.model import Completion, ModelUnavailable
from tests.unit.memory_ai_extras import OverrideHistoryMemory
from tests.unit.sample_models import add_sample_models


class Repo(OverrideHistoryMemory):
    def __init__(self) -> None:
        super().__init__()
        self._providers: dict[str, Provider] = {}
        self._models: dict[str, ModelEntry] = {}
        self._assigned: dict[str, list[str]] = {}

    def providers(self) -> list[Provider]:
        return list(self._providers.values())

    def save_provider(self, provider: Provider) -> None:
        self._providers[provider.id] = provider

    def delete_provider(self, provider_id: str) -> None:
        self._providers.pop(provider_id, None)

    def models(self) -> list[ModelEntry]:
        return list(self._models.values())

    def save_model(self, model: ModelEntry) -> None:
        self._models[model.ref] = model

    def delete_model(self, ref: str) -> None:
        self._models.pop(ref, None)

    def assignments(self) -> dict[str, list[str]]:
        return {k: list(v) for k, v in self._assigned.items()}

    def set_assignments(self, member: str, refs: list[str]) -> None:
        self._assigned[member] = list(refs)


class Keys:
    def __init__(self, stored: dict[str, str], env: tuple[str, ...] = ()) -> None:
        self.stored = stored
        self.env = env

    def env_var(self, name: str) -> str:
        return name.upper() if name in self.env else ""

    def get(self, name: str) -> str:
        return self.stored.get(name, "")

    def set(self, name: str, value: str) -> None:
        self.stored[name] = value

    def delete(self, name: str) -> None:
        self.stored.pop(name, None)


class Adapter:
    def __init__(self, model: str, broken: set[str]) -> None:
        self.model, self.broken = model, broken

    def converse(
        self,
        messages: object,
        system: str = "",
        tools: object = None,
        timeout_s: float | None = None,
    ) -> Completion:
        if self.model in self.broken:
            raise ModelUnavailable("503")
        return Completion(text=self.model, provider=self.model)


def make(stored: dict[str, str], broken: set[str]) -> tuple[ModelLadder, AiRegistry]:
    repo = Repo()
    registry = AiRegistry(repo, Keys(stored), lambda p, k: None, ("engineer",))  # type: ignore[arg-type,return-value]
    registry.seed()
    add_sample_models(registry)
    registry.set_ladder(
        "engineer",
        [
            "nvidia:moonshotai/kimi-k3.1-pro",
            "nvidia:poolside/laguna-xs-2.1",
            "nvidia:nvidia/nemotron-3.5-lightning-30b-a3b",
        ],
    )
    ladder = ModelLadder(
        "engineer",
        registry,
        lambda provider, model, key: Adapter(model.model_id, broken),
        lambda m, s, t: Completion(text="global", provider="global"),
    )
    return ladder, registry


def test_next_model_answers_when_the_first_is_down() -> None:
    ladder, _ = make({"nvidia_api_key": "k"}, {"moonshotai/kimi-k3.1-pro"})
    assert ladder([], "").text == "poolside/laguna-xs-2.1"


def test_all_failing_names_every_model_tried() -> None:
    ladder, _ = make(
        {"nvidia_api_key": "k"},
        {
            "moonshotai/kimi-k3.1-pro",
            "poolside/laguna-xs-2.1",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
        },
    )
    with pytest.raises(ModelUnavailable) as caught:
        ladder([], "")
    for name in ("kimi-k3.1-pro", "laguna-xs-2.1", "nemotron-3.5-lightning"):
        assert name in str(caught.value)


def test_missing_key_skips_every_rung() -> None:
    ladder, _ = make({}, set())
    with pytest.raises(ModelUnavailable, match="no model key is stored yet"):
        ladder([], "")


def test_edit_applies_to_the_next_call() -> None:
    ladder, registry = make({"nvidia_api_key": "k"}, set())
    assert ladder([], "").text == "moonshotai/kimi-k3.1-pro"
    registry.set_ladder("engineer", ["nvidia:sample/steady-70b"])
    assert ladder([], "").text == "sample/steady-70b"


def test_empty_list_uses_the_global_model() -> None:
    ladder, registry = make({}, set())
    registry.set_ladder("engineer", [])
    assert ladder([], "").text == "global"
