"""Each provider's last hour, for the Command Center: calls, latency, cooling models, key trouble.

Read-only. Built from the usage ledger; cooling is worked out the way the live health tracker
works it out (the same replay it does at start), so the card and the ladder agree. Evaluation
rows are left out: a benchmark is not live traffic.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from aos.app.ai.health import EVAL_LABEL, MINUTE, ModelHealthTracker
from aos.domain.ai.registry import ModelEntry, Provider
from aos.domain.ai.usage import Attempt, Outcome

if TYPE_CHECKING:
    from aos.app.ai.registry import AiRegistry
    from aos.app.ai.usage import UsageService

HOUR = timedelta(hours=1)
_NO_CREDITS = ("insufficient_quota", "insufficient quota", "quota", "credit", "billing", "402")
_BAD_KEY = ("401", "403", "unauthorized", "unauthorised", "forbidden", "invalid api key")
_BAD_KEY_MORE = ("invalid_api_key", "authentication", "api key")


def key_trouble(error: str) -> str:
    """'no credits' or 'key rejected' when an error message says so; otherwise ''."""
    said = error.lower()
    if any(word in said for word in _NO_CREDITS):
        return "no credits"
    if any(word in said for word in (*_BAD_KEY, *_BAD_KEY_MORE)):
        return "key rejected"
    return ""


def _stamp(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).isoformat().replace("+00:00", "Z")


def provider_health(  # noqa: PLR0913 - the registry's facts, the ledger and the breaker rules
    providers: list[Provider],
    models: list[ModelEntry],
    has_key: Callable[[Provider], bool],
    attempts: Iterable[Attempt],
    now: datetime,
    *,
    failures: int = 3,
    window_min: float = 15,
    cooldown_min: float = 10,
) -> list[dict[str, Any]]:
    live = sorted((a for a in attempts if not a.member.startswith(EVAL_LABEL)), key=lambda a: a.at)
    tracker = ModelHealthTracker(
        failures=failures,
        window_min=window_min,
        cooldown_min=cooldown_min,
        clock=now.timestamp,
    )
    tracker.seed(live)
    hour = [a for a in live if a.at >= now - HOUR]
    rows: list[dict[str, Any]] = []
    for provider in providers:
        if not provider.kind.talks:
            continue
        keyed = has_key(provider)
        own = [m for m in models if m.provider_id == provider.id and m.chats]
        usable = [m for m in own if m.enabled and provider.enabled and keyed]
        calls = [a for a in hour if a.provider_id == provider.id]
        ok = [a for a in calls if a.outcome is Outcome.OK]
        failed = [a for a in calls if a.outcome in (Outcome.FAILED, Outcome.TIMEOUT)]
        tried = [a for a in calls if a.outcome is not Outcome.SKIPPED]
        last = tried[-1] if tried else None
        error = last.error if last is not None and last.outcome is not Outcome.OK else ""
        unkeyed = provider.enabled and own and not keyed
        if unkeyed or (last is not None and last.outcome is Outcome.NO_KEY):
            problem = "no key"
        else:
            problem = key_trouble(error)
        cooling = [
            {
                "ref": m.ref,
                "label": m.label or m.model_id,
                "until": _stamp(tracker.last_failure(m.ref) + cooldown_min * MINUTE),
            }
            for m in own
            if tracker.cooling(m.ref)
        ]
        rows.append(
            {
                "id": provider.id,
                "name": provider.name,
                "enabled": provider.enabled,
                "usable": [{"ref": m.ref, "label": m.label or m.model_id} for m in usable],
                "ok": len(ok),
                "failed": len(failed),
                "avg_latency_ms": round(sum(a.latency_ms for a in ok) / len(ok)) if ok else None,
                "cooling": cooling,
                "problem": problem,
                "last_error": error,
            }
        )
    return rows


def provider_health_now(ai: AiRegistry, usage: UsageService, rules: object) -> list[dict[str, Any]]:
    """The last hour per provider now; cooling follows the breaker settings the ladder uses."""
    window = float(getattr(rules, "breaker_window_min", 15))
    now = datetime.now(UTC)
    return provider_health(
        ai.providers(),
        ai.models(),
        lambda p: bool(ai.env_source(p)) or ai.has_key(p),
        usage.attempts_since(now - timedelta(minutes=max(60.0, window))),
        now,
        failures=int(getattr(rules, "breaker_failures", 3)),
        window_min=window,
        cooldown_min=float(getattr(rules, "breaker_cooldown_min", 10)),
    )
