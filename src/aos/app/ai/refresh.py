"""Proposing new model lists for a database seeded with models that are now dead.

Used by `scripts/refresh_model_lists.py`; nothing here runs by itself. Only a list
that holds a dead model changes. A list still exactly as it was first seeded gets
today's seed; an edited one keeps the owner's models, with the working seeded
models put where the first dead one was.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from aos.app.ai.seeds import seed_lists, seed_models
from aos.domain.ai.registry import HISTORY_KEEP, MAX_LADDER, VISION_LIST, ModelEntry
from aos.ports.persistence.ai import AiRepository

_ULTRA = "nvidia:nvidia/nemotron-3-ultra-550b-a55b"
_MISTRAL = "nvidia:mistralai/mistral-large-4-1t-a52b"
_KIMI = "nvidia:moonshotai/kimi-k3.1-pro"
_LAGUNA = "nvidia:poolside/laguna-xs-2.1"
DEAD = (_ULTRA, _MISTRAL)
"""Seeded models the provider answered 404 or 410 for on 2026-12-27."""
_OLD_SEEDS = {
    "chief": [_ULTRA, _MISTRAL],
    "assistant": [_ULTRA, _MISTRAL],
    "engineer": [_KIMI, _LAGUNA, _ULTRA],
    "qa": [_ULTRA, _KIMI],
    "manager": [_MISTRAL, _ULTRA],
    "producer": [_MISTRAL, _ULTRA],
    "growth": [_ULTRA, _KIMI],
    "task:verify": [_ULTRA, _MISTRAL],
    "task:quick": [_ULTRA],
}


@dataclass(frozen=True, slots=True)
class Proposal:
    models: tuple[ModelEntry, ...]
    """Seeded models that are not registered yet."""
    lists: dict[str, tuple[list[str], list[str]]]
    """list key -> (now, proposed)"""


def propose(repo: AiRepository, also_dead: Iterable[str] = ()) -> Proposal:
    dead = {*DEAD, *also_dead}
    known = {m.ref: m for m in repo.models()}
    providers = {p.id for p in repo.providers()}
    seeds = {m.ref: m for m in seed_models()}
    fresh = seed_lists()
    lists: dict[str, tuple[list[str], list[str]]] = {}
    needed: dict[str, ModelEntry] = {}
    for member, refs in repo.assignments().items():
        if not dead.intersection(refs):
            continue
        working = [
            r
            for r in fresh.get(member, fresh["chief"])
            if r not in dead
            and (r in known or seeds[r].provider_id in providers)
            and (member != VISION_LIST or seeds[r].sees)
        ]
        if refs == _OLD_SEEDS.get(member):
            new = working
        else:
            at = next(i for i, r in enumerate(refs) if r in dead)
            new = [*refs[:at], *working, *refs[at:]]
        new = list(dict.fromkeys(r for r in new if r not in dead))[:MAX_LADDER]
        if not new or new == refs:
            continue
        lists[member] = (list(refs), new)
        needed.update({r: seeds[r] for r in new if r not in known and r in seeds})
    return Proposal(tuple(needed.values()), lists)


def apply(repo: AiRepository, proposal: Proposal, now: datetime) -> None:
    """Register the missing models and write the lists, keeping the old ones in history."""
    for model in proposal.models:
        repo.save_model(model)
    for member, (before, after) in proposal.lists.items():
        repo.add_history(member, before, now, "control center")
        repo.prune_history(member, HISTORY_KEEP)
        repo.set_assignments(member, after)


def _name(ref: str) -> str:
    return ref.split(":", 1)[1]


def describe(proposal: Proposal) -> str:
    if not proposal.lists:
        return "Nothing to change: no model list holds a dead model."
    lines = [f"Register {_name(m.ref)}" for m in proposal.models]
    for member, (before, after) in proposal.lists.items():
        lines.append(f"{member}:")
        lines.append(f"  now:      {', '.join(map(_name, before))}")
        lines.append(f"  proposed: {', '.join(map(_name, after))}")
    return "\n".join(lines)
