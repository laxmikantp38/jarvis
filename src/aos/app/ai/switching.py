"""Temporary model overrides and the history of model lists.

Split from `registry.py`, which hands this the repository and the one way it writes a list.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from aos.app.ai.model_match import pick_model, refuse_unusable
from aos.domain.ai.registry import (
    DEFAULT_OVERRIDE_MINUTES,
    MAX_OVERRIDE_MINUTES,
    SHARED_LISTS,
    VISION_LIST,
    AiError,
    HistoryEntry,
    ModelEntry,
    Override,
)
from aos.ports.persistence.ai import AiRepository


class ModelSwitching:
    def __init__(
        self,
        repo: AiRepository,
        members: tuple[str, ...],
        now: Callable[[], datetime],
        write_list: Callable[[str, list[str], str], None],
    ) -> None:
        self._repo = repo
        self._members = members
        self._now = now
        self._write_list = write_list

    def set_override(
        self, member: str, model_query: str, minutes: int | None, now: datetime | None
    ) -> tuple[Override, ModelEntry]:
        if member not in self._members:
            raise AiError(f"there is nobody called {member!r} on the team")
        minutes = DEFAULT_OVERRIDE_MINUTES if minutes is None else minutes
        if minutes < 1 or minutes > MAX_OVERRIDE_MINUTES:
            hours = MAX_OVERRIDE_MINUTES // 60
            raise AiError(f"a model can be switched for 1 minute to {hours} hours")
        model = pick_model(model_query, self._repo.models())
        refuse_unusable(model, {p.id: p for p in self._repo.providers()})
        started = now or self._now()
        held = Override(member, model.ref, started + timedelta(minutes=minutes), started)
        self._repo.set_override(held)
        return held, model

    def clear(self, member: str | None) -> int:
        gone = [o for o in self.live(None) if member is None or o.member == member]
        for override in gone:
            self._repo.delete_override(override.member)
        return len(gone)

    def live(self, now: datetime | None) -> list[Override]:
        """The overrides still running; an expired one is deleted as it is found."""
        moment = now or self._now()
        running = []
        for override in self._repo.overrides():
            if override.expires_at <= moment:
                self._repo.delete_override(override.member)
            else:
                running.append(override)
        return running

    def active(self, member: str) -> Override | None:
        return next((o for o in self.live(None) if o.member == member), None)

    def swap(self, ref: str, replacement: str) -> list[str]:
        models = {m.ref: m for m in self._repo.models()}
        model = models.get(replacement)
        if model is None or replacement == ref:
            raise AiError("pick a different registered model")
        refuse_unusable(model, {p.id: p for p in self._repo.providers()})
        changed = []
        for member, refs in self._repo.assignments().items():
            if ref not in refs:
                continue
            fits = member != VISION_LIST or model.sees
            new = [replacement if r == ref and fits else r for r in refs if r != ref or fits]
            new = list(dict.fromkeys(new))
            if new:  # never leave a list empty
                self._write_list(member, new, "control center")
                changed.append(member)
        return changed

    def history(self, member: str) -> list[HistoryEntry]:
        if member not in self._members and member not in SHARED_LISTS:
            raise AiError(f"there is nobody called {member!r} on the team")
        return self._repo.history(member)

    def restore(self, history_id: int) -> tuple[list[str], list[str]]:
        entry = self._repo.history_entry(history_id)
        if entry is None:
            raise AiError(f"there is no saved version {history_id}")
        known = {m.ref for m in self._repo.models()}
        kept = [r for r in entry.refs if r in known]
        skipped = [r for r in entry.refs if r not in known]
        if not kept:
            raise AiError("none of the models in that version exist any more")
        self._write_list(entry.member, kept, "restore")
        return kept, skipped
