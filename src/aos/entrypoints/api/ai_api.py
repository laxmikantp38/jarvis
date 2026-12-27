"""The AI Control Center as JSON: providers, keys, models, each employee's list, usage, health.

Keys are write-only: a response says `stored`, `env` or `missing` and never carries
a value. Every change is refused unless it comes from this interface's own host, so
another website cannot drive these endpoints from the owner's browser. The rules
(names, prices, timeouts, list limits) live in `AiRegistry`; nothing here repeats them.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi import Request as HttpRequest
from fastapi.responses import JSONResponse
from keyring.errors import KeyringError
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from aos.app.ai.model_test import run_model_test
from aos.app.ai.provider_health import provider_health_now
from aos.domain.ai.registry import (
    DEFAULT_LIST,
    DEFAULT_TIMEOUT_S,
    MAX_LADDER,
    MAX_TIMEOUT_S,
    MIN_TIMEOUT_S,
    QUICK_LIST,
    VERIFY_LIST,
    VISION_LIST,
    AiError,
    Capability,
    HistoryEntry,
    Kind,
    ModelEntry,
    Override,
    Provider,
)
from aos.domain.team.members import roster_of
from aos.entrypoints.api.ai_retired_api import register_replace, retirement_rows
from aos.entrypoints.api.guard import json_body, local_only, text
from aos.entrypoints.service.ai_wiring import adapter_builder

if TYPE_CHECKING:
    from aos.app.ai.registry import AiRegistry
    from aos.domain.ai.usage import Attempt, UsageLine
    from aos.entrypoints.service.wiring import Runtime

log = logging.getLogger(__name__)
NO_STORE = {"Cache-Control": "no-store"}


SHARED_LIST_LABELS = (
    (DEFAULT_LIST, "Default list", "Used by anyone with no list of their own"),
    (VISION_LIST, "Images", "Tried when a turn carries an image and the own models cannot see"),
    (
        VERIFY_LIST,
        "Answer check",
        "Reads substantial answers before you do; skips the model that wrote the answer",
    ),
    (
        QUICK_LIST,
        "Quick replies",
        "Tried first for simple messages (greetings, short questions); then the employee's list",
    ),
)


def _registry(runtime: Runtime) -> AiRegistry:
    ai: AiRegistry | None = getattr(runtime, "ai", None)
    if ai is None:
        raise HTTPException(503, "The AI registry is not running.")
    return ai


def _provider(ai: AiRegistry, p: Provider) -> dict[str, Any]:
    env = ai.env_source(p)
    stored = ai.has_key(p)
    return {
        "id": p.id,
        "name": p.name,
        "kind": p.kind.value,
        "base_url": p.base_url,
        "secret_name": p.secret_name,
        "enabled": p.enabled,
        "talks": p.kind.talks,
        "key": "env" if env else ("stored" if stored else "missing"),
        "env_var": env,
    }


def _model(m: ModelEntry) -> dict[str, Any]:
    return {
        "ref": m.ref,
        "provider": m.provider_id,
        "model_id": m.model_id,
        "label": m.label,
        "capabilities": [c.value for c in m.capabilities],
        "price_in": m.price_in,
        "price_out": m.price_out,
        "enabled": m.enabled,
        "timeout_s": m.timeout_s,
        "context_tokens": m.context_tokens,
        "pricing": m.pricing,
        "free": m.free,
        "chats": m.chats,
        "no_thinking": m.no_thinking,
        "verified": m.verified,
    }


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def _override(o: Override) -> dict[str, Any]:
    return {
        "member": o.member,
        "model": o.model_ref,
        "expires_at": _stamp(o.expires_at),
        "set_at": _stamp(o.set_at),
    }


def _history_entry(h: HistoryEntry) -> dict[str, Any]:
    return {
        "id": h.id,
        "member": h.member,
        "models": list(h.refs),
        "changed_at": _stamp(h.changed_at),
        "source": h.source,
    }


def registry_of(runtime: Runtime) -> dict[str, Any]:
    ai = _registry(runtime)
    assigned = ai.assignments()
    held = {o.member: _override(o) for o in ai.overrides()}
    return {
        "kinds": [k.value for k in Kind if k.talks],
        "capabilities": [c.value for c in Capability],
        "limits": {
            "max_models": MAX_LADDER,
            "timeout_min": MIN_TIMEOUT_S,
            "timeout_max": MAX_TIMEOUT_S,
            "timeout_default": DEFAULT_TIMEOUT_S,
        },
        "providers": [_provider(ai, p) for p in ai.providers()],
        "models": retirement_rows(ai, [_model(m) for m in ai.models()]),
        "suggestions": {pid: list(ids) for pid, ids in ai.listed().items()},
        "employees": [
            {
                "key": m.key,
                "name": m.name,
                "title": m.title,
                "models": assigned.get(m.key, []),
                "usable": bool(ai.ladder(m.key)),
                "override": held.get(m.key),
            }
            for m in roster_of(runtime.settings)
        ],
        "shared_lists": [
            {
                "key": key,
                "name": name,
                "title": title,
                "models": assigned.get(key, []),
                "usable": bool(ai.ladder(key)),
            }
            for key, name, title in SHARED_LIST_LABELS
        ],
    }


def _line(line: UsageLine, names: dict[str, str]) -> dict[str, Any]:
    return {
        "key": line.key,
        "name": names.get(line.key, line.key.replace(":", " / ", 1)),
        "calls": line.calls,
        "input_tokens": line.input_tokens,
        "output_tokens": line.output_tokens,
        "cost_usd": line.cost_usd,
    }


def _attempt(a: Attempt, names: dict[str, str]) -> dict[str, Any]:
    return {
        "at": a.at.isoformat(),
        "member": a.member,
        "member_name": names.get(a.member, a.member),
        "model": f"{a.provider_id}:{a.model_id}",
        "outcome": a.outcome.value,
        "latency_ms": a.latency_ms,
        "input_tokens": a.input_tokens,
        "output_tokens": a.output_tokens,
        "cost_usd": a.cost_usd,
        "priced": a.priced,
        "fallback_from": a.fallback_from,
        "error": a.error,
    }


def usage_of(runtime: Runtime) -> dict[str, Any]:
    usage = getattr(runtime, "usage", None)
    if usage is None:
        raise HTTPException(503, "The AI registry is not running.")
    names = {m.key: m.name for m in roster_of(runtime.settings)}
    board = usage.board()
    budget = getattr(usage, "budget", None)
    return {
        "month": budget.month_spend() if budget is not None else None,
        "totals": {
            "calls": board.totals.calls,
            "tokens": board.totals.tokens,
            "cost_usd": board.totals.cost_usd,
        },
        "by_member": [_line(x, names) for x in board.by_member],
        "by_model": [_line(x, {}) for x in board.by_model],
        "recent": [_attempt(a, names) for a in board.recent],
        "health": usage.health(),
    }


def _list_of(body: dict[str, Any], name: str) -> list[str]:
    value = body.get(name)
    return [str(v) for v in value] if isinstance(value, list) else []


def register_ai_api(app: FastAPI, runtime: Runtime) -> None:  # noqa: PLR0915 - one handler per change
    guard = [Depends(local_only(runtime))]

    async def change(work: Callable[[AiRegistry], dict[str, Any]]) -> JSONResponse:
        ai = _registry(runtime)
        try:
            result = await run_in_threadpool(work, ai)
        except AiError as failure:
            return JSONResponse({"ok": False, "message": str(failure)}, status_code=400)
        except (KeyringError, SQLAlchemyError) as failure:
            log.warning("AI control center change failed: %s", type(failure).__name__)
            return JSONResponse(
                {"ok": False, "message": f"The change failed ({type(failure).__name__})."},
                status_code=500,
            )
        return JSONResponse({"ok": True, **result}, headers=NO_STORE)

    @app.get("/api/ai")
    def registry() -> JSONResponse:
        try:
            return JSONResponse(registry_of(runtime), headers=NO_STORE)
        except (KeyringError, SQLAlchemyError) as failure:
            log.warning("AI registry read failed: %s", type(failure).__name__)
            return JSONResponse(
                {
                    "ok": False,
                    "message": f"The registry could not be read ({type(failure).__name__}).",
                },
                status_code=503,
                headers=NO_STORE,
            )

    @app.get("/api/ai/usage")
    def usage() -> JSONResponse:
        try:
            return JSONResponse(usage_of(runtime), headers=NO_STORE)
        except HTTPException:
            raise
        except Exception as failure:  # the screen that fixes model problems must still open
            log.warning("usage section failed", exc_info=True)
            return JSONResponse({"error": type(failure).__name__}, status_code=503)

    @app.get("/api/ai/provider-health")
    def health_by_provider() -> JSONResponse:
        try:
            usage = getattr(runtime, "usage", None)
            if usage is None:
                raise HTTPException(503, "The AI registry is not running.")
            rows = provider_health_now(_registry(runtime), usage, runtime.settings.model)
            return JSONResponse({"providers": rows}, headers=NO_STORE)
        except (KeyringError, SQLAlchemyError) as failure:
            log.warning("provider health failed: %s", type(failure).__name__)
            return JSONResponse({"error": type(failure).__name__}, status_code=503)

    # --- providers and keys ---------------------------------------------------

    @app.post("/api/ai/providers", dependencies=guard)
    async def add_provider(http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            p = ai.add_provider(
                text(b, "name"),
                text(b, "kind"),
                text(b, "base_url"),
                text(b, "secret_name"),
                text(b, "key"),
            )
            return {"message": f"Added {p.name}.", "id": p.id}

        return await change(work)

    @app.post("/api/ai/providers/{provider_id}", dependencies=guard)
    async def save_provider(provider_id: str, http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.update_provider(
                provider_id, text(b, "name"), text(b, "base_url"), enabled=b.get("enabled") is True
            )
            return {"message": "Provider saved."}

        return await change(work)

    @app.delete("/api/ai/providers/{provider_id}", dependencies=guard)
    async def delete_provider(provider_id: str) -> JSONResponse:
        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.remove_provider(provider_id)
            return {"message": "Provider removed. Its key is still in the keychain."}

        return await change(work)

    @app.post("/api/ai/providers/{provider_id}/key", dependencies=guard)
    async def set_key(provider_id: str, http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.set_key(provider_id, text(b, "key"))
            return {"message": "Key stored. Media makers have reloaded."}

        return await change(work)

    @app.delete("/api/ai/providers/{provider_id}/key", dependencies=guard)
    async def forget_key(provider_id: str) -> JSONResponse:
        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.forget_key(provider_id)
            return {"message": "Key forgotten."}

        return await change(work)

    @app.post("/api/ai/providers/{provider_id}/test", dependencies=guard)
    async def test_provider(provider_id: str) -> JSONResponse:
        def work(ai: AiRegistry) -> dict[str, Any]:
            try:
                result = ai.test(provider_id)
            except AiError:
                raise
            except Exception as failure:  # a dead network is an answer, not a server error
                log.warning("provider test failed: %s", type(failure).__name__)
                reason = f"Could not reach the provider ({type(failure).__name__})."
                return {"connected": False, "message": reason, "found": 0}
            return {"connected": result.ok, "message": result.message, "found": len(result.models)}

        return await change(work)

    # --- models ----------------------------------------------------------------

    @app.post("/api/ai/models", dependencies=guard)
    async def add_model(http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            m = ai.add_model(
                text(b, "provider"),
                text(b, "model_id"),
                text(b, "label"),
                _list_of(b, "capabilities"),
                text(b, "price_in"),
                text(b, "price_out"),
                text(b, "timeout_s"),
                text(b, "context_tokens"),
            )
            return {"message": "Model added.", "ref": m.ref}

        return await change(work)

    @app.post("/api/ai/models/enabled", dependencies=guard)
    async def toggle_model(http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.set_model_enabled(text(b, "ref"), enabled=b.get("enabled") is True)
            return {"message": "Model updated."}

        return await change(work)

    @app.post("/api/ai/models/timeout", dependencies=guard)
    async def model_timeout(http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.set_model_timeout(text(b, "ref"), text(b, "timeout_s"))
            return {"message": "Timeout saved."}

        return await change(work)

    @app.post("/api/ai/models/context", dependencies=guard)
    async def model_context(http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.set_model_context(text(b, "ref"), text(b, "context_tokens"))
            return {"message": "Context limit saved."}

        return await change(work)

    @app.post("/api/ai/models/test", dependencies=guard)
    async def test_model(http: HttpRequest) -> JSONResponse:
        b = await json_body(http)
        build = adapter_builder(runtime.settings)

        def work(ai: AiRegistry) -> dict[str, Any]:
            result = run_model_test(ai, build, text(b, "ref"))
            return {"message": "Model tested.", **result}

        return await change(work)

    @app.delete("/api/ai/models", dependencies=guard)
    async def delete_model(ref: str = "") -> JSONResponse:
        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.remove_model(ref)
            return {"message": "Model removed."}

        return await change(work)

    register_replace(app, guard, change)

    # --- employees ---------------------------------------------------------------

    @app.post("/api/ai/employees/{member}", dependencies=guard)
    async def save_employee(member: str, http: HttpRequest) -> JSONResponse:
        b = await json_body(http)

        def work(ai: AiRegistry) -> dict[str, Any]:
            ai.set_ladder(member, _list_of(b, "models"))
            return {"message": "Model list saved. The next turn uses it."}

        return await change(work)

    # --- temporary overrides and list history ---------------------------------------

    @app.get("/api/ai/overrides")
    def overrides() -> JSONResponse:
        ai = _registry(runtime)
        return JSONResponse({"overrides": [_override(o) for o in ai.overrides()]}, headers=NO_STORE)

    @app.delete("/api/ai/overrides/{member}", dependencies=guard)
    async def clear_override(member: str) -> JSONResponse:
        def work(ai: AiRegistry) -> dict[str, Any]:
            gone = ai.clear_override(member)
            return {"message": "Back on the saved list." if gone else "Nothing was switched."}

        return await change(work)

    @app.get("/api/ai/history")
    def history(member: str = "") -> JSONResponse:
        ai = _registry(runtime)
        try:
            found = ai.history(member)
        except AiError as failure:
            return JSONResponse({"ok": False, "message": str(failure)}, status_code=400)
        return JSONResponse({"history": [_history_entry(h) for h in found]}, headers=NO_STORE)

    @app.post("/api/ai/history/{entry_id}/restore", dependencies=guard)
    async def restore_list(entry_id: int) -> JSONResponse:
        def work(ai: AiRegistry) -> dict[str, Any]:
            kept, skipped = ai.restore(entry_id)
            note = f" Skipped models that no longer exist: {', '.join(skipped)}." if skipped else ""
            said = f"Earlier list restored. The next turn uses it.{note}"
            return {"message": said, "models": kept, "skipped": skipped}

        return await change(work)
