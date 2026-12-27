"""Retired models on the AI Control Center: the mark, the suggestion and the one-click swap."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI
from fastapi import Request as HttpRequest
from fastapi.params import Depends
from fastapi.responses import JSONResponse

from aos.app.ai.retired import suggest_replacement
from aos.domain.ai.registry import ModelEntry
from aos.entrypoints.api.guard import json_body, text

if TYPE_CHECKING:
    from aos.app.ai.registry import AiRegistry

Change = Callable[[Callable[["AiRegistry"], dict[str, Any]]], Awaitable[JSONResponse]]


def retirement_rows(ai: AiRegistry, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each model row, with whether its provider retired it and what could take its place.

    A replacement is offered only while the retired model is still on a list.
    """
    providers = {p.id: p for p in ai.providers()}
    models = ai.models()

    def retired(m: ModelEntry) -> bool:
        provider = providers.get(m.provider_id)
        return provider is not None and ai.retired.retired(provider, m.ref)

    def usable(m: ModelEntry) -> bool:
        p = providers.get(m.provider_id)
        keyed = p is not None and p.enabled and p.kind.talks and ai.has_key(p)
        return m.enabled and keyed and not retired(m)

    listed = {ref for refs in ai.assignments().values() for ref in refs}
    by_ref = {m.ref: m for m in models}
    out = []
    for row in rows:
        ref = row["ref"]
        gone = retired(by_ref[ref])
        found = suggest_replacement(ref, models, usable) if gone and ref in listed else None
        offer = {"ref": found.ref, "label": found.label or found.model_id} if found else None
        out.append({**row, "retired": gone, "replacement": offer})
    return out


def register_replace(app: FastAPI, guard: Sequence[Depends], change: Change) -> None:
    @app.post("/api/ai/models/replace", dependencies=guard)
    async def replace_model(http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            changed = ai.swap_model(text(b, "ref"), text(b, "replacement"))
            return {"message": f"Replaced on {len(changed)} model lists.", "lists": changed}

        return await change(work)
