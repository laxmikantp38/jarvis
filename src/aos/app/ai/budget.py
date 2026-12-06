"""The budget gate: asked before every paid model call, and the month's spend per scope.

Light on purpose: the budgets and this month's spend are read in one go and kept for a
minute, with no thread of its own. A free model is never stopped. A paid model (one with
no price counts as paid) is stopped when free-only mode is on, or when any budget that
covers the call has reached its limit. Crossing a budget's alert line, and reaching its
limit, each send the owner one notice per budget per month.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from aos.domain.ai.budget import (
    ALERT,
    FREE_ONLY,
    LEVELS,
    LIMIT,
    Budget,
    Call,
    MonthSpend,
    Scope,
    Spent,
    new_budget,
)
from aos.domain.ai.registry import ModelEntry
from aos.domain.scheduling.trigger import NotificationClass
from aos.ports.notification import NotificationRequest, Notifier
from aos.ports.persistence.budget import BudgetRepository

log = logging.getLogger(__name__)

CACHE_S = 60.0
ORDER = tuple(Scope)
"""Budgets are checked, and listed, broadest first."""


class FreeOnlySwitch:
    """Free-only mode: the config value until the owner flips it, then kept in a small file."""

    def __init__(self, default: bool, path: Path | None = None) -> None:
        self._path = path
        self._on = default
        if path is not None and path.exists():
            try:
                self._on = bool(json.loads(path.read_text(encoding="utf-8"))["free_only"])
            except (OSError, ValueError, KeyError, TypeError):
                log.warning("could not read %s; using the config value", path)

    @property
    def on(self) -> bool:
        return self._on

    def set(self, on: bool) -> None:
        self._on = on
        if self._path is None:
            return
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps({"free_only": on}), encoding="utf-8")


@dataclass(frozen=True, slots=True)
class _Snapshot:
    at: float
    month: str
    budgets: tuple[Budget, ...]
    spend: MonthSpend
    with_spend: bool


def usd(amount: float) -> str:
    return f"${amount:,.0f}" if amount == int(amount) else f"${amount:,.2f}"


class BudgetGate:
    def __init__(  # noqa: PLR0913 - the collaborators, then keyword-only options
        self,
        repo: BudgetRepository,
        switch: FreeOnlySwitch,
        zone: ZoneInfo,
        now: Callable[[], datetime],
        *,
        notifier: Notifier | None = None,
        workspace: Callable[[], str] = lambda: "",
        name_of: Callable[[Budget], str] | None = None,
        cache_s: float = CACHE_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._repo = repo
        self._switch = switch
        self._zone = zone
        self._now = now
        self._notifier = notifier
        self._workspace = workspace
        self._name_of = name_of or _plain_name
        self._cache_s = cache_s
        self._clock = clock
        self._lock = threading.Lock()
        self._snapshot: _Snapshot | None = None

    # --- the gate ---------------------------------------------------------------

    @property
    def free_only(self) -> bool:
        return self._switch.on

    def set_free_only(self, on: bool) -> None:
        self._switch.set(on)

    def refusal(self, member: str, model: ModelEntry | None, provider_id: str = "") -> str:
        """Why this call may not be made, or "" when it may. Never raises.

        `model` None is a model the registry does not know (the global fallback): paid.
        """
        if model is not None and model.free:
            return ""
        if self.free_only:
            return FREE_ONLY
        snapshot = self._fresh()
        if snapshot is None or not snapshot.budgets:
            return ""
        call = Call(
            member=member,
            workspace=self._current_workspace(),
            provider_id=provider_id or (model.provider_id if model else ""),
            model_ref=model.ref if model else "",
        )
        for budget in snapshot.budgets:
            spent = snapshot.spend.of(budget.scope, budget.key).total_usd
            if call.matches(budget) and spent >= budget.limit_usd:
                return f"budget reached: {budget.name}"
        return ""

    # --- the owner's view and changes ---------------------------------------------

    def add(self, scope: str, key: str, limit: object, alert: object = None) -> Budget:
        saved = self._repo.save(new_budget(scope, key, limit, alert))
        self.forget()
        return saved

    def delete(self, budget_id: int) -> bool:
        gone = self._repo.delete(budget_id)
        self.forget()
        return gone

    def forget(self) -> None:
        """Drop the cached minute, so the next check reads the budgets again."""
        with self._lock:
            self._snapshot = None

    def board(self) -> dict[str, Any]:
        snapshot = self._fresh()
        budgets = snapshot.budgets if snapshot else ()
        spend = snapshot.spend if snapshot else MonthSpend([])
        return {
            "free_only": self.free_only,
            "month": snapshot.month if snapshot else self._month(),
            "budgets": [self._line(b, spend.of(b.scope, b.key)) for b in budgets],
        }

    def month_spend(self) -> dict[str, Any]:
        """This month to date: the total, and per provider, model, employee and workspace."""
        snapshot = self._fresh(always=True)
        spend = snapshot.spend if snapshot else MonthSpend([])
        total = spend.of(Scope.GLOBAL)

        def lines(scope: Scope) -> list[dict[str, Any]]:
            return [
                {"key": key, "spent_usd": s.total_usd, "eval_usd": s.eval_usd}
                for key, s in spend.by(scope)
            ]

        return {
            "month": snapshot.month if snapshot else self._month(),
            "spent_usd": total.total_usd,
            "eval_usd": total.eval_usd,
            "by_provider": lines(Scope.PROVIDER),
            "by_model": lines(Scope.MODEL),
            "by_member": lines(Scope.MEMBER),
            "by_workspace": lines(Scope.WORKSPACE),
        }

    def _line(self, budget: Budget, spent: Spent) -> dict[str, Any]:
        pct = round(spent.total_usd * 100 / budget.limit_usd, 1)
        state = "reached" if pct >= 100 else "alert" if pct >= budget.alert_pct else "ok"  # noqa: PLR2004
        return {
            "id": budget.id,
            "scope": budget.scope.value,
            "key": budget.key,
            "name": self._name_of(budget),
            "limit_usd": budget.limit_usd,
            "alert_pct": budget.alert_pct,
            "spent_usd": spent.total_usd,
            "eval_usd": spent.eval_usd,
            "pct": pct,
            "state": state,
        }

    # --- the cached minute ------------------------------------------------------

    def _month_start(self) -> datetime:
        local = self._now().astimezone(self._zone)
        return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _month(self) -> str:
        return self._now().astimezone(self._zone).strftime("%Y-%m")

    def _fresh(self, *, always: bool = False) -> _Snapshot | None:
        """The budgets and spend, read at most once a minute (and again in a new month).

        With no budget set the spend is not read, unless `always` asks (the usage page).
        """
        with self._lock:
            month = self._month()
            held = self._snapshot
            if (
                held is not None
                and held.month == month
                and self._clock() - held.at < self._cache_s
                and (held.with_spend or not always)
            ):
                return held
            try:
                budgets = tuple(sorted(self._repo.all(), key=lambda b: ORDER.index(b.scope)))
                with_spend = bool(budgets) or always
                rows = self._repo.spend_since(self._month_start()) if with_spend else []
            except Exception:  # a broken read must not stop the turn; free models go on
                log.warning("could not read the AI budgets", exc_info=True)
                return held
            snapshot = _Snapshot(self._clock(), month, budgets, MonthSpend(rows), with_spend)
            self._snapshot = snapshot
        self._alert(snapshot)
        return snapshot

    def _current_workspace(self) -> str:
        try:
            return self._workspace()
        except Exception:
            log.warning("could not tell the running job's workspace", exc_info=True)
            return ""

    # --- notices ----------------------------------------------------------------

    def _alert(self, snapshot: _Snapshot) -> None:
        for budget in snapshot.budgets:
            spent = snapshot.spend.of(budget.scope, budget.key).total_usd
            if spent >= budget.limit_usd:
                level = LIMIT
            elif spent * 100 >= budget.limit_usd * budget.alert_pct:
                level = ALERT
            else:
                continue
            if LEVELS.index(level) <= LEVELS.index(budget.level_sent(snapshot.month)):
                continue
            try:  # marked first: a crash mid-send must not send it twice
                self._repo.mark_alerted(budget.id, snapshot.month, level)
                self._send(budget, spent, level, snapshot.month)
            except Exception:
                log.warning("could not send the budget notice for %s", budget.name, exc_info=True)

    def _send(self, budget: Budget, spent: float, level: str, month: str) -> None:
        if self._notifier is None:
            return
        name, limit = self._name_of(budget), usd(budget.limit_usd)
        if level == LIMIT:
            body = (
                f"{name} has reached its {limit} monthly budget ({usd(spent)} spent). "
                "Its paid models are skipped until next month; free models carry on."
            )
        else:
            pct = spent * 100 / budget.limit_usd
            body = f"{name} is at {pct:.0f}% of its {limit} monthly budget ({usd(spent)} spent)."
        self._notifier.submit(
            NotificationRequest(
                dedupe_key=f"budget:{budget.id}:{month}:{level}",
                title="AI budget",
                body=body,
                notification_class=NotificationClass.IMPORTANT,
                due_at=self._now(),
            )
        )


def _plain_name(budget: Budget) -> str:
    return "All AI use" if budget.scope is Scope.GLOBAL else budget.key
