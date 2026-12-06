"""Money limits on model calls: one monthly limit per scope, and what the month has spent.

A scope is the whole bill, one provider, one model, one employee or one workspace. A model
priced at zero on purpose is free and never limited; a model with no price counts as paid,
because no price never means free.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from enum import StrEnum

from aos.domain.ai.registry import ModelEntry

DEFAULT_ALERT_PCT = 80
MAX_LIMIT_USD = 100_000.0
EVAL_PREFIX = "eval:"
FREE_ONLY = "free-only mode"
ALERT = "alert"
LIMIT = "limit"
LEVELS = ("", ALERT, LIMIT)
"""In order: nothing sent yet, the alert sent, the limit sent."""


class Scope(StrEnum):
    GLOBAL = "global"
    PROVIDER = "provider"
    MODEL = "model"
    MEMBER = "member"
    WORKSPACE = "workspace"


class BudgetError(ValueError):
    """A budget that cannot be saved as asked."""


@dataclass(frozen=True, slots=True)
class Budget:
    scope: Scope
    key: str
    """Empty for the global scope; `provider:model` for a model; else the provider, member
    or workspace key."""
    limit_usd: float
    alert_pct: int = DEFAULT_ALERT_PCT
    id: int = 0
    alerted_month: str = ""
    """The month (`YYYY-MM`) of the last notification for this budget."""
    alerted_level: str = ""
    """`alert` or `limit`: how far that month's notifications have gone."""

    @property
    def name(self) -> str:
        return "global" if self.scope is Scope.GLOBAL else f"{self.scope.value} {self.key}"

    def level_sent(self, month: str) -> str:
        return self.alerted_level if self.alerted_month == month else ""


def new_budget(scope: str, key: str, limit: object, alert: object = None) -> Budget:
    """A checked budget from a form's raw values, or a BudgetError naming what is wrong."""
    try:
        chosen = Scope(scope.strip().lower())
    except ValueError as bad:
        valid = ", ".join(s.value for s in Scope)
        msg = f"unknown scope '{scope}'. Use one of: {valid}"
        raise BudgetError(msg) from bad
    key = "" if chosen is Scope.GLOBAL else key.strip()
    if chosen not in {Scope.GLOBAL, Scope.MODEL}:
        key = key.lower()
    if chosen is not Scope.GLOBAL and not key:
        msg = f"a {chosen.value} budget needs a {chosen.value}"
        raise BudgetError(msg)
    if chosen is Scope.MODEL and ":" not in key:
        msg = "a model budget needs the model as provider:model"
        raise BudgetError(msg)
    return Budget(chosen, key, _limit(limit), _alert(alert))


def _limit(value: object) -> float:
    try:
        limit = float(str(value).strip().lstrip("$"))
    except ValueError as bad:
        msg = f"the monthly limit must be an amount in USD, not {value!r}"
        raise BudgetError(msg) from bad
    if not 0 < limit <= MAX_LIMIT_USD:
        msg = f"the monthly limit must be more than $0 and at most ${MAX_LIMIT_USD:,.0f}"
        raise BudgetError(msg)
    return round(limit, 2)


def _alert(value: object) -> int:
    if value in (None, ""):
        return DEFAULT_ALERT_PCT
    try:
        pct = int(str(value).strip().rstrip("%"))
    except ValueError as bad:
        msg = f"the alert must be a percentage, not {value!r}"
        raise BudgetError(msg) from bad
    if not 1 <= pct <= 100:  # noqa: PLR2004 - a percentage
        msg = "the alert must be between 1% and 100%"
        raise BudgetError(msg)
    return pct


def paid(model: ModelEntry) -> bool:
    """Every model that is not priced at zero on purpose, unpriced ones included."""
    return not model.free


def plain_member(label: str) -> str:
    """The employee behind a ledger label: `eval:ananya` is Ananya's eval run."""
    return label.removeprefix(EVAL_PREFIX)


@dataclass(frozen=True, slots=True)
class SpendRow:
    """One group of this month's ledger: who, on what, for which workspace, and the cost."""

    provider_id: str
    model_id: str
    member: str
    workspace: str
    cost_usd: float

    @property
    def is_eval(self) -> bool:
        return self.member.startswith(EVAL_PREFIX)


@dataclass(frozen=True, slots=True)
class Spent:
    total_usd: float = 0.0
    eval_usd: float = 0.0
    """The part of the total spent by eval runs."""


class MonthSpend:
    """This month's spend per scope, eval runs included in each total and also shown apart."""

    def __init__(self, rows: list[SpendRow]) -> None:
        sums: dict[tuple[Scope, str], list[float]] = defaultdict(lambda: [0.0, 0.0])
        for row in rows:
            for scope, key in _keys(row):
                pair = sums[scope, key]
                pair[0] += row.cost_usd
                if row.is_eval:
                    pair[1] += row.cost_usd
        self._sums = {k: Spent(round(t, 6), round(e, 6)) for k, (t, e) in sums.items()}

    def of(self, scope: Scope, key: str = "") -> Spent:
        return self._sums.get((scope, key), Spent())

    def by(self, scope: Scope) -> list[tuple[str, Spent]]:
        """Every key of one scope, the biggest spend first."""
        found = [(key, spent) for (s, key), spent in self._sums.items() if s is scope]
        return sorted(found, key=lambda pair: (-pair[1].total_usd, pair[0]))


def _keys(row: SpendRow) -> list[tuple[Scope, str]]:
    keys = [
        (Scope.GLOBAL, ""),
        (Scope.PROVIDER, row.provider_id),
        (Scope.MODEL, f"{row.provider_id}:{row.model_id}"),
        (Scope.MEMBER, plain_member(row.member)),
    ]
    if row.workspace:
        keys.append((Scope.WORKSPACE, row.workspace))
    return keys


@dataclass(frozen=True, slots=True)
class Call:
    """What a model call is about to be: who asks, for which workspace, on which model."""

    member: str
    workspace: str = ""
    provider_id: str = ""
    model_ref: str = ""

    def matches(self, budget: Budget) -> bool:
        match budget.scope:
            case Scope.GLOBAL:
                return True
            case Scope.PROVIDER:
                return bool(self.provider_id) and budget.key == self.provider_id
            case Scope.MODEL:
                return bool(self.model_ref) and budget.key == self.model_ref
            case Scope.MEMBER:
                return budget.key == plain_member(self.member)
            case Scope.WORKSPACE:
                return bool(self.workspace) and budget.key == self.workspace
