"""Adding providers and testing a connection, from the AI Control Center."""

from __future__ import annotations

import io
import urllib.error

import pytest

from aos.adapters.model import probe as probe_module
from aos.app.ai.registry import AiError, AiRegistry
from aos.domain.ai.registry import Capability, Kind, ModelEntry, ProbeResult, Provider
from tests.unit.memory_ai_extras import OverrideHistoryMemory

KEY = "sk-test-0123456789abcdef"


class Repo(OverrideHistoryMemory):
    def __init__(self) -> None:
        super().__init__()
        self.saved: dict[str, Provider] = {}

    def providers(self) -> list[Provider]:
        return list(self.saved.values())

    def save_provider(self, provider: Provider) -> None:
        self.saved[provider.id] = provider

    def delete_provider(self, provider_id: str) -> None:
        self.saved.pop(provider_id, None)

    def models(self) -> list[ModelEntry]:
        return []

    def save_model(self, model: ModelEntry) -> None: ...

    def delete_model(self, ref: str) -> None: ...

    def assignments(self) -> dict[str, list[str]]:
        return {}

    def set_assignments(self, member: str, refs: list[str]) -> None: ...


class Keys:
    def __init__(self) -> None:
        self.stored: dict[str, str] = {}

    def get(self, name: str) -> str:
        return self.stored.get(name, "")

    def set(self, name: str, value: str) -> None:
        self.stored[name] = value

    def delete(self, name: str) -> None:
        self.stored.pop(name, None)

    def env_var(self, name: str) -> str:
        return ""


def make(prober: object = None) -> tuple[AiRegistry, Repo, Keys]:
    repo, keys = Repo(), Keys()
    registry = AiRegistry(
        repo,  # type: ignore[arg-type]
        keys,
        prober or (lambda p, k: ProbeResult(ok=True, message="ok")),  # type: ignore[arg-type]
        ("chief",),
    )
    return registry, repo, keys


def test_adding_a_provider_saves_it_and_its_key() -> None:
    registry, repo, keys = make()
    added = registry.add_provider(
        "OpenRouter", "openai-compatible", "https://openrouter.ai/api/v1", key=KEY
    )
    assert repo.saved[added.id].base_url == "https://openrouter.ai/api/v1"
    assert keys.stored[added.secret_name] == KEY
    assert registry.has_key(added)


def test_a_bad_url_saves_nothing() -> None:
    registry, repo, keys = make()
    with pytest.raises(AiError):
        registry.add_provider("OpenRouter", "openai-compatible", "openrouter.ai", key=KEY)
    assert not repo.saved
    assert not keys.stored


def test_a_duplicate_name_saves_nothing() -> None:
    registry, repo, _ = make()
    registry.add_provider("Groq", "openai-compatible", "https://api.groq.com/openai/v1")
    with pytest.raises(AiError):
        registry.add_provider("groq", "openai-compatible", "https://api.groq.com/openai/v1")
    assert len(repo.saved) == 1


def test_connection_test_uses_the_stored_key() -> None:
    seen: list[str] = []

    def prober(provider: Provider, key: str) -> ProbeResult:
        seen.append(key)
        return ProbeResult(ok=True, message="connected, 2 models listed", models=("a", "b"))

    registry, _, _ = make(prober)
    added = registry.add_provider(
        "Groq", "openai-compatible", "https://api.groq.com/openai/v1", key=KEY
    )
    result = registry.test(added.id)
    assert seen == [KEY]
    assert result.models == ("a", "b")


def test_http_error_reports_the_status_and_hides_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> object:
        body = io.BytesIO(f'{{"error": "bad key {KEY}"}}'.encode())
        raise urllib.error.HTTPError("https://x/models", 401, "Unauthorized", {}, body)  # type: ignore[arg-type]

    monkeypatch.setattr(probe_module.urllib.request, "urlopen", refuse)
    provider = Provider(
        id="groq",
        name="Groq",
        kind=Kind.OPENAI_COMPATIBLE,
        secret_name="groq_api_key",  # noqa: S106 - a keychain entry name, not a secret
        base_url="https://api.groq.com/openai/v1",
    )
    result = probe_module.probe(provider, KEY)
    assert not result.ok
    assert "HTTP 401" in result.message
    assert KEY not in result.message


class Retiring(Repo):
    """A repo that remembers models, so a retirement can be checked end to end."""

    def __init__(self, models: list[ModelEntry]) -> None:
        super().__init__()
        self.held = {m.ref: m for m in models}

    def models(self) -> list[ModelEntry]:
        return list(self.held.values())

    def delete_model(self, ref: str) -> None:
        self.held.pop(ref, None)


def retiring(models: list[ModelEntry], keys: dict[str, str] | None = None):
    repo, store = Retiring(models), Keys()
    store.stored.update(keys or {})
    registry = AiRegistry(
        repo,  # type: ignore[arg-type]
        store,
        lambda p, k: ProbeResult(ok=True, message="ok"),
        ("chief",),
    )
    return registry, repo


SEEDED = [
    ModelEntry("openai", "gpt-image-1", "x", (Capability.IMAGE,)),
    ModelEntry("openai", "gpt-4o-mini-tts", "x", (Capability.TTS,)),
    ModelEntry("fal", "fal-ai/nano-banana/edit", "x", (Capability.IMAGE,)),
]
SEEDED_OPENAI = Provider(
    "openai", "OpenAI", Kind.OPENAI_COMPATIBLE, "openai_api_key", "https://api.openai.com/v1"
)
FAL = Provider("fal", "fal", Kind.OPENAI_COMPATIBLE, "fal_key")


def test_only_the_seeded_media_rows_are_retired() -> None:
    mine = ModelEntry("openai", "mine", "x", (Capability.CHAT,))
    registry, repo = retiring([*SEEDED, mine])
    repo.save_provider(FAL)
    repo.save_provider(SEEDED_OPENAI)
    assert registry.retire_media_providers() == 3
    assert list(repo.held) == ["openai:mine"]
    assert "fal" not in repo.saved  # nothing of the owner's was on it
    assert "openai" in repo.saved  # the owner's own model is on it


def test_fal_stays_when_the_owner_added_a_model_to_it() -> None:
    registry, repo = retiring([*SEEDED, ModelEntry("fal", "their-own", "x", (Capability.VIDEO,))])
    repo.save_provider(FAL)
    registry.retire_media_providers()
    assert "fal:their-own" in repo.held and "fal" in repo.saved


def test_an_unused_seeded_openai_provider_without_a_key_is_retired() -> None:
    registry, repo = retiring(SEEDED)
    repo.save_provider(SEEDED_OPENAI)
    registry.retire_media_providers()
    assert "openai" not in repo.saved


def test_openai_stays_when_it_has_a_key_or_was_changed() -> None:
    registry, repo = retiring(SEEDED, {"openai_api_key": KEY})
    repo.save_provider(SEEDED_OPENAI)
    registry.retire_media_providers()
    assert "openai" in repo.saved  # a stored key is the owner's decision
    registry, repo = retiring(SEEDED)
    repo.save_provider(
        Provider("openai", "My OpenAI", Kind.OPENAI_COMPATIBLE, "openai_api_key", "https://x/v1")
    )
    registry.retire_media_providers()
    assert "openai" in repo.saved  # renamed and repointed: no longer the seeded row


def test_elevenlabs_is_listed_once_so_its_key_can_be_managed() -> None:
    registry, repo = retiring([])
    assert registry.ensure_voice_provider() is True
    assert repo.saved["elevenlabs"].secret_name == "elevenlabs_api_key"
    assert registry.ensure_voice_provider() is False
    assert Kind.ELEVENLABS.talks is False
