"""Recording model attempts, and reading the day back as totals and health."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from aos.app.ai.registry import AiRegistry
from aos.common.logging_setup import redact
from aos.domain.ai.registry import ModelEntry
from aos.domain.ai.usage import MAX_ERROR, Attempt, Outcome, Totals, UsageLine, cost_of
from aos.ports.model import Completion
from aos.ports.persistence.usage import UsageRepository

if TYPE_CHECKING:
    from aos.app.ai.budget import BudgetGate

log = logging.getLogger(__name__)

RECENT = 20


class UsageRecorder:
    """Turns one finished attempt into a ledger row. Never raises into a turn.

    It also carries the budget gate, since every ladder (work, eval, checks) shares it.
    """

    def __init__(
        self,
        repo: UsageRepository,
        job: Callable[[], str],
        now: Callable[[], datetime],
        clock: Callable[[], float] = time.monotonic,
        budget: BudgetGate | None = None,
    ) -> None:
        self._repo = repo
        self._job = job
        self._now = now
        self.clock = clock
        self.budget = budget

    def recent_attempts(self, since: datetime) -> list[Attempt]:
        """Ledger rows since `since`, for seeding the health tracker at start."""
        return self._repo.attempts_since(since)

    def note(  # noqa: PLR0913 - one ledger row's worth of facts
        self,
        *,
        member: str,
        provider_id: str,
        model_id: str,
        outcome: Outcome,
        started: float,
        error: str = "",
        secret: str = "",
        done: Completion | None = None,
        model: ModelEntry | None = None,
        fallback_from: str = "",
    ) -> None:
        tokens_in = done.input_tokens if done else 0
        tokens_out = done.output_tokens if done else 0
        cost, priced = cost_of(model, tokens_in, tokens_out)
        try:
            self._repo.record(
                Attempt(
                    at=self._now(),
                    member=member,
                    job_id=self._job(),
                    provider_id=provider_id,
                    model_id=model_id,
                    outcome=outcome,
                    error=_clean(error, secret),
                    latency_ms=int((self.clock() - started) * 1000),
                    input_tokens=tokens_in,
                    output_tokens=tokens_out,
                    cost_usd=cost,
                    priced=priced,
                    fallback_from=fallback_from,
                )
            )
        except Exception:  # the ledger is a record, never a reason to fail a turn
            log.warning("could not record a model attempt", exc_info=True)


def _clean(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "[hidden]")
    return redact(" ".join(text.split()))[:MAX_ERROR]


@dataclass(frozen=True, slots=True)
class UsageBoard:
    totals: Totals
    by_member: list[UsageLine]
    by_model: list[UsageLine]
    recent: list[Attempt]


class UsageService:
    def __init__(
        self,
        repo: UsageRepository,
        registry: AiRegistry,
        zone: ZoneInfo,
        now: Callable[[], datetime],
        budget: BudgetGate | None = None,
    ) -> None:
        self._repo = repo
        self._registry = registry
        self._zone = zone
        self._now = now
        self.budget = budget
        """The month's spend per scope and the owner's limits, for the usage page."""

    def since(self) -> datetime:
        """Local midnight, as a moment."""
        local = self._now().astimezone(self._zone)
        return local.replace(hour=0, minute=0, second=0, microsecond=0)

    def totals(self) -> Totals:
        return self._repo.totals(self.since())

    def attempts_since(self, since: datetime) -> list[Attempt]:
        return self._repo.attempts_since(since)

    def recent(self, limit: int) -> list[Attempt]:
        """The newest attempts first, whatever the day."""
        return self._repo.recent(limit)

    def board(self) -> UsageBoard:
        since = self.since()
        return UsageBoard(
            totals=self._repo.totals(since),
            by_member=self._repo.today_by_member(since),
            by_model=self._repo.today_by_model(since),
            recent=self._repo.recent(RECENT),
        )

    def prune(self, keep_days: int) -> int:
        return self._repo.prune(self._now() - timedelta(days=keep_days))

    def health(self) -> list[dict[str, Any]]:
        """One entry per registry chat model: last outcome, last success, failures, listed."""
        seen = self._repo.health(self._now())
        providers = {p.id: p for p in self._registry.providers()}
        rows: list[dict[str, Any]] = []
        for model in self._registry.models():
            provider = providers.get(model.provider_id)
            if not model.chats or provider is None:
                continue
            ids = self._registry.listing(provider)
            record = seen.get(model.ref)
            rows.append(
                {
                    "provider": provider.id,
                    "model": model.model_id,
                    "label": model.label,
                    "enabled": model.enabled and provider.enabled,
                    "timeout_s": model.timeout,
                    "listed": None if ids is None else model.model_id in ids,
                    "last_outcome": record.last_outcome if record else "",
                    "last_at": _iso(record.last_at) if record else "",
                    "last_ok_at": _iso(record.last_ok_at) if record else "",
                    "failures_last_hour": record.failures_last_hour if record else 0,
                    "skipped_last_hour": record.skipped_last_hour if record else 0,
                }
            )
        return rows


def _iso(moment: datetime | None) -> str:
    return moment.isoformat().replace("+00:00", "Z") if moment else ""
