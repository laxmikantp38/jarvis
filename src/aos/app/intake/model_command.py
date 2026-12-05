"""`/model`: show, set or clear a temporary model for an employee.

Parsing and wording only; the rules (what may be chosen, how long) are the registry's.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from zoneinfo import ZoneInfo

from aos.domain.ai.registry import DEFAULT_LIST, AiError, ModelEntry, Override
from aos.domain.team.members import Member

USAGE = (
    "/model - each employee's model\n"
    "/model <employee> <model> [for 2h|30m] - that model first for a while (default 4h, max 24h)\n"
    "/model <employee> auto - back to the saved list\n"
    "/model auto - clear every switch"
)
_FOR = re.compile(r"\s+for\s+(\d+)\s*(h|hr|hrs|hour|hours|m|min|mins|minute|minutes)$", re.I)
_ALIASES = {
    "chief": ("ceo",),
    "engineer": ("cto", "dev"),
}


class Switching(Protocol):
    """The part of the AI registry this command uses."""

    def models(self) -> list[ModelEntry]: ...

    def assignments(self) -> dict[str, list[str]]: ...

    def overrides(self, now: datetime | None = None) -> list[Override]: ...

    def set_override(
        self, member: str, model_query: str, minutes: int | None = None, now: datetime | None = None
    ) -> tuple[Override, ModelEntry]: ...

    def clear_override(self, member: str | None = None) -> int: ...


class ModelCommand:
    def __init__(
        self,
        registry: Switching,
        team: Callable[[], tuple[Member, ...]],
        zone: ZoneInfo,
        now: Callable[[], datetime],
    ) -> None:
        self._registry = registry
        self._team = team
        self._zone = zone
        self._now = now

    def run(self, rest: str) -> str:
        words = rest.strip()
        try:
            if not words:
                return self._show()
            if words.lower() == "auto":
                gone = self._registry.clear_override()
                return "Every model is back on its saved list." if gone else "Nothing was switched."
            who, _, what = words.partition(" ")
            member = self._employee(who)
            if what.strip().lower() == "auto":
                gone = self._registry.clear_override(member.key)
                name = member.name
                return f"{name} is back on the saved list." if gone else f"{name} was not switched."
            if not what.strip():
                return f"Which model for {member.name}? Try /model {who} <model> for 2h."
            return self._set(member, what.strip())
        except AiError as refusal:
            return f"{refusal}.\n{USAGE}" if not str(refusal).endswith(".") else str(refusal)

    def _set(self, member: Member, what: str) -> str:
        minutes = None
        if found := _FOR.search(what):
            number = int(found.group(1))
            minutes = number * 60 if found.group(2).lower().startswith("h") else number
            what = what[: found.start()].strip()
        held, model = self._registry.set_override(member.key, what, minutes, self._now())
        until = self._clock(held.expires_at)
        label = model.label or model.model_id
        return (
            f"{member.name} will use {label} first until {until}. "
            "Their saved list stays as fallback; a job already running finishes as it is."
        )

    def _show(self) -> str:
        held = {o.member: o for o in self._registry.overrides()}
        models = {m.ref: m for m in self._registry.models()}
        saved = self._registry.assignments()
        lines = []
        for member in self._team():
            refs = saved.get(member.key) or saved.get(DEFAULT_LIST) or []
            first = models.get(refs[0]) if refs else None
            line = f"{member.name} ({member.title}): {_name(first) if first else 'global model'}"
            if member.key in held:
                over = held[member.key]
                chosen = models.get(over.model_ref)
                line += f" - override: {_name(chosen) if chosen else over.model_ref}"
                line += f" until {self._clock(over.expires_at)}"
            lines.append(line)
        return (
            "Models:\n" + "\n".join(lines) + "\nChange one with /model <employee> <model> for 2h."
        )

    def _clock(self, moment: datetime) -> str:
        local = moment.astimezone(self._zone)
        today = self._now().astimezone(self._zone).date()
        return local.strftime("%H:%M" if local.date() == today else "%a %H:%M")

    def _employee(self, word: str) -> Member:
        wanted = word.strip().lower()
        team = self._team()
        for member in team:
            names = {member.key, *_ALIASES.get(member.key, ()), *member.name.lower().split()}
            if wanted in names or wanted == member.name.lower():
                return member
        titled = [m for m in team if wanted in re.findall(r"[a-z]+", m.title.lower())]
        if len(titled) == 1:
            return titled[0]
        choices = ", ".join(f"{m.key} ({m.name})" for m in team)
        if titled:
            raise AiError(f"{word!r} could be more than one person: {choices}")
        raise AiError(f"nobody is called {word!r}. The team: {choices}")


def _name(model: ModelEntry) -> str:
    return model.label or model.model_id
