"""The AI registry: providers, models, keys and each employee's model list.

Keys never pass through the database or a return value: this service only
asks the key store to set, forget or report whether one exists.
"""

from __future__ import annotations

import dataclasses
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from aos.app.ai.parse import context_tokens as _context_tokens
from aos.app.ai.parse import price as _price
from aos.app.ai.parse import timeout as _timeout
from aos.app.ai.retired import RetiredModels
from aos.app.ai.rules import capability_of, clean_url, kind_of, secret_name_for
from aos.app.ai.seeds import VOICE_PROVIDER, seed_lists, seed_models, seed_providers
from aos.app.ai.switching import ModelSwitching
from aos.domain.ai.registry import (
    DEFAULT_LIST,
    HISTORY_KEEP,
    MAX_LADDER,
    SHARED_LISTS,
    VISION_LIST,
    AiError,
    Capability,
    HistoryEntry,
    Kind,
    ModelEntry,
    Override,
    ProbeResult,
    Provider,
    Rung,
)
from aos.ports.persistence.ai import AiRepository

LISTING_TTL = 600.0
FAILED_LISTING_TTL = 60.0
_SLUG = re.compile(r"[^a-z0-9]+")

RETIRED_MODELS = (
    "openai:gpt-image-1",
    "openai:gpt-4o-mini-tts",
    "openai:gpt-4o-mini-transcribe",
    "fal:fal-ai/kling-video/v2.6/pro/image-to-video",
    "fal:fal-ai/nano-banana/edit",
)
"""Seeded media models of the removed fal and OpenAI media providers (2026-11-29)."""
RETIRED_PROVIDER = "fal"
RETIRED_UNUSED_PROVIDER = "openai"
SEEDED_OPENAI = ("OpenAI", "https://api.openai.com/v1", "openai_api_key")
RETIRED_SEEDED = (RETIRED_PROVIDER, RETIRED_UNUSED_PROVIDER)
"""Seeded for media only; removed with its models unless the owner has put a key or models on it."""


class Keys(Protocol):
    def get(self, name: str) -> str: ...

    def set(self, name: str, value: str) -> None: ...

    def delete(self, name: str) -> None: ...

    def env_var(self, name: str) -> str:
        """The environment variable supplying this key, or empty when none is set."""
        ...


Prober = Callable[[Provider, str], ProbeResult]


class AiRegistry:
    def __init__(  # noqa: PLR0913, PLR0917 - the wiring root passes each collaborator
        self,
        repo: AiRepository,
        keys: Keys,
        prober: Prober,
        members: tuple[str, ...],
        on_key_change: Callable[[], object] = lambda: None,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._repo = repo
        self._keys = keys
        self._prober = prober
        self._members = members
        self._on_key_change = on_key_change
        self.retired = RetiredModels()
        """Models a provider stopped serving; the wiring gives it a state file."""
        self._clock = clock
        self._now = now
        self._switching = ModelSwitching(repo, members, now, self._write_list)
        self._listed: dict[str, tuple[str, ...]] = {}
        self._probed: dict[str, tuple[float, tuple[str, ...] | None]] = {}
        """provider id -> (cache expiry on the clock, ids found or None)"""

    # --- reading -----------------------------------------------------------

    def providers(self) -> list[Provider]:
        return self._repo.providers()

    def models(self) -> list[ModelEntry]:
        return self._repo.models()

    def assignments(self) -> dict[str, list[str]]:
        return self._repo.assignments()

    def has_key(self, provider: Provider) -> bool:
        return bool(self._keys.get(provider.secret_name))

    def env_source(self, provider: Provider) -> str:
        return self._keys.env_var(provider.secret_name)

    def key_of(self, provider: Provider) -> str:
        return self._keys.get(provider.secret_name)

    def listed(self) -> dict[str, tuple[str, ...]]:
        """Model ids found by the last connection test, per provider."""
        return dict(self._listed)

    def listing(self, provider: Provider) -> tuple[str, ...] | None:
        """The provider's model ids, from a probe cached for ten minutes.

        None means unknown: no key, no listing endpoint, or the probe failed.
        """
        now = self._clock()
        hit = self._probed.get(provider.id)
        if hit and now < hit[0]:
            return hit[1]
        found: tuple[str, ...] | None = None
        key = self._keys.get(provider.secret_name)
        if key and provider.enabled and provider.kind.talks:
            try:
                result = self._prober(provider, key)
            except Exception:  # a probe must never break a page
                result = None
            if result and result.ok and result.models:
                found = result.models
                self._listed[provider.id] = found
        self._probed[provider.id] = (now + (LISTING_TTL if found else FAILED_LISTING_TTL), found)
        return found

    def ladder(self, member: str, prefer: str = "") -> list[Rung]:
        """The member's usable chat models in order. Read fresh on every call.

        An employee with no list of their own gets the owner's `default` list. A `prefer` list
        (a shared list such as `task:quick`) goes before it, after any override, with no repeats.
        """
        rungs = self._rungs(member)
        if not rungs and member not in SHARED_LISTS:
            rungs = self._rungs(DEFAULT_LIST)
        first = self._rungs(prefer) if prefer else []
        rungs = first + [r for r in rungs if r not in first]
        return self._with_override(member, rungs)

    def _with_override(self, member: str, rungs: list[Rung]) -> list[Rung]:
        """An active override's model first, then the list; an expired one is dropped here."""
        if member in SHARED_LISTS:
            return rungs
        held = self._switching.active(member)
        if held is None:
            return rungs
        found = next(iter(self._rungs_of([held.model_ref])), None)
        if found is None:  # switched off or removed since; the saved list answers
            return rungs
        return [found, *[r for r in rungs if r.model.ref != held.model_ref]]

    def _rungs(self, member: str) -> list[Rung]:
        return self._rungs_of(self._repo.assignments().get(member, []))

    def _rungs_of(self, refs: list[str]) -> list[Rung]:
        providers = {p.id: p for p in self._repo.providers()}
        models = {m.ref: m for m in self._repo.models()}
        rungs = []
        for ref in refs:
            model = models.get(ref)
            provider = providers.get(model.provider_id) if model else None
            if model and provider and model.enabled and provider.enabled and provider.kind.talks:
                rungs.append(Rung(provider, model))
        return rungs

    def has_list(self, member: str) -> bool:
        return bool(self._repo.assignments().get(member))

    # --- providers and keys --------------------------------------------------

    def add_provider(
        self, name: str, kind: str, base_url: str = "", secret_name: str = "", key: str = ""
    ) -> Provider:
        name = name.strip()
        if not name:
            raise AiError("give the provider a name")
        slug = _SLUG.sub("-", name.lower()).strip("-")[:32]
        if not slug:
            raise AiError("the name needs letters or digits")
        kind_ = kind_of(kind)
        existing = self._repo.providers()
        if any(p.id == slug or p.name.lower() == name.lower() for p in existing):
            raise AiError(f"a provider called {name!r} already exists")
        provider = Provider(
            id=slug,
            name=name,
            kind=kind_,
            secret_name=secret_name_for(secret_name, slug, {p.secret_name for p in existing}),
            base_url=clean_url(base_url) if kind_ is Kind.OPENAI_COMPATIBLE else "",
        )
        self._repo.save_provider(provider)
        if key.strip():
            self.set_key(provider.id, key)
        return provider

    def update_provider(
        self, provider_id: str, name: str, base_url: str, *, enabled: bool
    ) -> Provider:
        old = self._provider(provider_id)
        if not name.strip():
            raise AiError("give the provider a name")
        if any(
            p.id != old.id and p.name.lower() == name.strip().lower()
            for p in self._repo.providers()
        ):
            raise AiError(f"a provider called {name.strip()!r} already exists")
        provider = Provider(
            id=old.id,
            name=name.strip(),
            kind=old.kind,
            secret_name=old.secret_name,
            base_url=clean_url(base_url) if old.kind is Kind.OPENAI_COMPATIBLE else "",
            enabled=enabled,
        )
        self._repo.save_provider(provider)
        self._probed.pop(provider.id, None)
        return provider

    def remove_provider(self, provider_id: str) -> None:
        """The key stays in the keychain; only the registry entries go."""
        self._provider(provider_id)
        self._repo.delete_provider(provider_id)

    def set_key(self, provider_id: str, value: str) -> None:
        provider = self._provider(provider_id)
        self._refuse_env(provider)
        value = value.strip()
        if not value:
            raise AiError("paste a key first")
        self._keys.set(provider.secret_name, value)
        self._probed.pop(provider.id, None)
        self._on_key_change()

    def forget_key(self, provider_id: str) -> None:
        provider = self._provider(provider_id)
        self._refuse_env(provider)
        self._keys.delete(provider.secret_name)
        self._probed.pop(provider.id, None)
        self._on_key_change()

    def test(self, provider_id: str) -> ProbeResult:
        provider = self._provider(provider_id)
        self._probed.pop(provider.id, None)
        result = self._prober(provider, self._keys.get(provider.secret_name))
        if result.ok and result.models:
            self._listed[provider.id] = result.models
        return result

    # --- models ------------------------------------------------------------

    def add_model(  # noqa: PLR0913, PLR0917 - one form's worth of fields
        self,
        provider_id: str,
        model_id: str,
        label: str,
        capabilities: list[str],
        price_in: str = "",
        price_out: str = "",
        timeout_s: str = "",
        context_tokens: str = "",
    ) -> ModelEntry:
        provider = self._provider(provider_id)
        model_id = model_id.strip()
        if not model_id:
            raise AiError("give the model id")
        tags = tuple(dict.fromkeys(capability_of(c) for c in capabilities))
        if not tags:
            raise AiError("tick at least one capability")
        if Capability.CHAT in tags and not provider.kind.talks:
            raise AiError(f"{provider.name} has no chat models")
        entry = ModelEntry(
            provider_id=provider.id,
            model_id=model_id,
            label=label.strip() or model_id,
            capabilities=tags,
            price_in=_price(price_in),
            price_out=_price(price_out),
            timeout_s=_timeout(timeout_s),
            context_tokens=_context_tokens(context_tokens),
        )
        if any(m.ref == entry.ref for m in self._repo.models()):
            raise AiError(f"{model_id} is already listed under {provider.name}")
        self._repo.save_model(entry)
        return entry

    def set_model_enabled(self, ref: str, *, enabled: bool) -> None:
        self._repo.save_model(dataclasses.replace(self._model(ref), enabled=enabled))

    def set_model_timeout(self, ref: str, timeout_s: str) -> None:
        self._repo.save_model(dataclasses.replace(self._model(ref), timeout_s=_timeout(timeout_s)))

    def set_model_context(self, ref: str, context_tokens: str) -> None:
        self._repo.save_model(
            dataclasses.replace(self._model(ref), context_tokens=_context_tokens(context_tokens))
        )

    def remove_model(self, ref: str) -> None:
        self._model(ref)
        self._repo.delete_model(ref)

    # --- employees -----------------------------------------------------------

    def set_model_verified(self, ref: str, result: dict[str, object]) -> None:
        self._repo.save_model(dataclasses.replace(self._model(ref), verified=result))

    def find_model(self, ref: str) -> ModelEntry:
        return self._model(ref)

    def set_ladder(self, member: str, refs: list[str]) -> None:
        if member not in self._members and member not in SHARED_LISTS:
            raise AiError(f"there is nobody called {member!r} on the team")
        refs = [r for r in refs if r]
        if len(refs) > MAX_LADDER:
            raise AiError(f"at most {MAX_LADDER} models per employee")
        if len(set(refs)) != len(refs):
            raise AiError("each model can appear once in a list")
        providers = {p.id: p for p in self._repo.providers()}
        kept = set(self._repo.assignments().get(member, []))
        for ref in refs:
            model = self._model(ref)
            if not model.chats:
                raise AiError(f"{model.model_id} is not a chat model")
            if member == VISION_LIST and not model.sees:
                raise AiError(f"{model.model_id} cannot see images")
            if ref in kept:
                continue  # already on the list; saving the form must not drop it
            provider = providers.get(model.provider_id)
            if not model.enabled:
                raise AiError(f"{model.model_id} is disabled")
            if provider is None or not provider.enabled:
                raise AiError(f"the provider of {model.model_id} is disabled")
        self._write_list(member, refs, "control center")

    def swap_model(self, ref: str, replacement: str) -> list[str]:
        """Put `replacement` where `ref` is on every list; the lists that changed."""
        return self._switching.swap(ref, replacement)

    # --- temporary overrides and history (see switching.py) -------------------------

    def set_override(
        self,
        member: str,
        model_query: str,
        minutes: int | None = None,
        now: datetime | None = None,
    ) -> tuple[Override, ModelEntry]:
        """Put the model matching `model_query` first for this employee for a while."""
        return self._switching.set_override(member, model_query, minutes, now)

    def clear_override(self, member: str | None = None) -> int:
        """Remove one employee's override, or every override; how many were removed."""
        return self._switching.clear(member)

    def overrides(self, now: datetime | None = None) -> list[Override]:
        """The overrides still running. Expired ones are deleted as they are found."""
        return self._switching.live(now)

    def history(self, member: str) -> list[HistoryEntry]:
        return self._switching.history(member)

    def restore(self, history_id: int) -> tuple[list[str], list[str]]:
        """Make an earlier version the current list; (refs restored, refs skipped as gone)."""
        return self._switching.restore(history_id)

    def _write_list(self, member: str, refs: list[str], source: str) -> None:
        """Save a list, writing the one it replaces to history first."""
        before = self._repo.assignments().get(member, [])
        if before:
            self._repo.add_history(member, before, self._now(), source)
            self._repo.prune_history(member, HISTORY_KEEP)
        self._repo.set_assignments(member, refs)

    # --- first start ---------------------------------------------------------

    def seed(self) -> bool:
        """Fill empty tables once. Never runs again after a provider exists."""
        if self._repo.providers():
            return False
        for provider in seed_providers():
            self._repo.save_provider(provider)
        for model in seed_models():
            self._repo.save_model(model)
        for member, refs in seed_lists().items():
            self._repo.set_assignments(member, refs)
            self._repo.add_history(member, refs, self._now(), "seed")
        return True

    def ensure_voice_provider(self) -> bool:
        """Make sure ElevenLabs is listed, so its key can be set and forgotten with the others."""
        if any(p.id == VOICE_PROVIDER.id for p in self._repo.providers()):
            return False
        self._repo.save_provider(VOICE_PROVIDER)
        return True

    def retire_media_providers(self) -> int:
        """Drop the seeded media rows nothing uses now: the exact models, and their providers.

        Only the seeded `RETIRED_MODELS` go. The fal provider goes when no other model of its
        own is left on it; the OpenAI provider goes only when it is still the seeded row
        (name and address unchanged), holds no key and no models. Anything the owner added or
        changed stays. Returns how many models it removed.
        """
        listed = {m.ref for m in self._repo.models()}
        gone = [ref for ref in RETIRED_MODELS if ref in listed]
        for ref in gone:
            self._repo.delete_model(ref)
        left = [m for m in self._repo.models() if m.provider_id in RETIRED_SEEDED]
        if not any(m.provider_id == RETIRED_PROVIDER for m in left):
            # The old row has a kind this version cannot read, so it is deleted blind.
            self._repo.delete_provider(RETIRED_PROVIDER)
        legacy = next((p for p in self._repo.providers() if p.id == RETIRED_UNUSED_PROVIDER), None)
        if (
            legacy is not None
            and (legacy.name, legacy.base_url, legacy.secret_name) == SEEDED_OPENAI
            and not self.has_key(legacy)
            and not self.env_source(legacy)
            and not any(m.provider_id == legacy.id for m in left)
        ):
            self._repo.delete_provider(legacy.id)
        return len(gone)

    # --- helpers -------------------------------------------------------------

    def _refuse_env(self, provider: Provider) -> None:
        if var := self.env_source(provider):
            msg = f"this key comes from the environment variable {var}; change it there"
            raise AiError(msg)

    def _provider(self, provider_id: str) -> Provider:
        found = next((p for p in self._repo.providers() if p.id == provider_id), None)
        if found is None:
            raise AiError(f"unknown provider {provider_id!r}")
        return found

    def _model(self, ref: str) -> ModelEntry:
        found = next((m for m in self._repo.models() if m.ref == ref), None)
        if found is None:
            raise AiError(f"unknown model {ref!r}")
        return found
