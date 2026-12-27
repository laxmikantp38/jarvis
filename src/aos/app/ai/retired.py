"""Models a provider has stopped serving (404 or 410 on a chat call).

A retired model is skipped for a day, then tried once more; an answer clears it.
This never counts against the provider's health. A 404 alone can also mean a
wrong address or a provider that is down, so the model is marked only when the
provider answered another model recently or its model list can still be read.
Kept in a small state file, so a restart does not forget.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from aos.app.ai.seeds import LAGUNA, VISION_MODEL
from aos.domain.ai.registry import ModelEntry, Provider

log = logging.getLogger(__name__)

SKIP_S = 24 * 60 * 60.0
RECENT_S = 60 * 60.0
"""How long an answer from a provider counts as proof that it is working."""
PREFERRED = (VISION_MODEL, LAGUNA)


class RetiredModels:
    def __init__(self, path: Path | None = None, clock: Callable[[], float] = time.time) -> None:
        self._path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._answered: dict[tuple[str, str], tuple[float, str]] = {}
        """(provider id, address) -> when it last answered, and with which model."""
        self._marked: dict[str, dict[str, Any]] = self._read()
        self.on_new: Callable[[Provider, ModelEntry], None] | None = None
        """Told once per model, the first time it is marked."""

    def retired(self, provider: Provider, ref: str) -> bool:
        """Marked, and not answered since. A changed provider address drops the mark."""
        entry = self._marked.get(ref)
        return entry is not None and entry.get("base_url") == provider.base_url

    def skipping(self, provider: Provider, ref: str) -> bool:
        return self.retired(provider, ref) and self._clock() < self._marked[ref].get("until", 0)

    def answered(self, provider: Provider, ref: str) -> None:
        with self._lock:
            self._answered[provider.id, provider.base_url] = (self._clock(), ref)
            if self._marked.pop(ref, None) is not None:
                self._save()

    def report(
        self,
        provider: Provider,
        model: ModelEntry,
        listing: Callable[[], object],
    ) -> bool:
        """A 404 or 410 came back for `model`. True when it is now marked as retired."""
        at, by = self._answered.get((provider.id, provider.base_url), (0.0, ""))
        recent = by not in {"", model.ref} and self._clock() - at < RECENT_S
        if not recent and listing() is None:
            return False
        with self._lock:
            new = not self.retired(provider, model.ref)
            self._marked[model.ref] = {
                "until": self._clock() + SKIP_S,
                "base_url": provider.base_url,
            }
            self._save()
        if new:
            log.warning("%s was retired by %s", model.model_id, provider.name)
            if self.on_new:
                try:
                    self.on_new(provider, model)
                except Exception:  # a notice must never break a reply
                    log.warning("could not send the retired model notice", exc_info=True)
        return True

    def _read(self) -> dict[str, dict[str, Any]]:
        if self._path is None or not self._path.exists():
            return {}
        try:
            body = json.loads(self._path.read_text(encoding="utf-8"))
            return {str(k): dict(v) for k, v in body.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            log.warning("could not read %s; no model is marked retired", self._path)
            return {}

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(self._marked), encoding="utf-8")
        except OSError:
            log.warning("could not save %s", self._path, exc_info=True)


def suggest_replacement(
    ref: str, models: list[ModelEntry], usable: Callable[[ModelEntry], bool]
) -> ModelEntry | None:
    """The model to offer instead: a preferred one, else one whose chat test passed."""
    provider_id = ref.partition(":")[0]
    others = [m for m in models if m.ref != ref and m.chats and usable(m)]
    others.sort(key=lambda m: m.provider_id != provider_id)
    for wanted in PREFERRED:
        found = next((m for m in others if m.model_id == wanted), None)
        if found:
            return found
    return next((m for m in others if (m.verified or {}).get("chat")), None)
