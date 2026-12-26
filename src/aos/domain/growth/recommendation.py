"""A recommendation is a record, not a sentence.

It carries the verified numbers it used (evidence), what it expects to happen, what it costs, the
risk, and where it stands. It is built to be critical rather than flattering: a recommendation
with no evidence is refused, and one that depends on data we do not have says so in `data_gaps`.
The expected effect is words about direction and mechanism; a figure may only appear there if it
is also in the evidence.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any


class Status(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    """He agreed. If it names an employee, the hand-over job exists."""
    DECLINED = "declined"
    DONE = "done"
    SUPERSEDED = "superseded"
    """The data no longer supports it."""

    @property
    def open(self) -> bool:
        return self is Status.PROPOSED


class Kind(StrEnum):
    DATA = "data"
    CHECKOUT = "checkout"
    CATALOGUE = "catalogue"
    MARGIN = "margin"
    CONTENT = "content"
    ATTRIBUTION = "attribution"
    BUDGET = "budget"
    SEO = "seo"
    MERCHANT = "merchant"


@dataclass(frozen=True, slots=True)
class Evidence:
    metric: str
    """A key of `Snapshot.metrics()`, e.g. funnel.placed_pct."""
    label: str
    value: str
    """The shown value, copied from the snapshot, never typed by a model."""
    basis: str = "actual"


class InvalidRecommendation(ValueError):
    """The record breaks a rule: no evidence, no risk stated, a number that is not evidence."""


_NUMBER = re.compile(r"\d[\d,]*\.?\d*")


@dataclass(frozen=True, slots=True)
class Recommendation:
    id: str
    kind: Kind
    title: str
    action: str
    evidence: tuple[Evidence, ...]
    expected_effect: str
    risk: str
    created_at: datetime
    cost: Decimal = Decimal(0)
    """Rupees of external spend it needs (usually 0). Any spend still needs its own approval."""
    status: Status = Status.PROPOSED
    delegate_to: str = ""
    """An employee key (manager, producer) the work would be proposed to; empty for none."""
    data_gaps: tuple[str, ...] = ()
    note: str = ""
    decided_at: datetime | None = None
    job_id: str = ""
    extra: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.title.strip() or not self.action.strip():
            raise InvalidRecommendation("a recommendation needs a title and an action")
        if not self.evidence and not self.data_gaps:
            raise InvalidRecommendation("no evidence: name the numbers it rests on, or the gap")
        if not self.expected_effect.strip() or not self.risk.strip():
            raise InvalidRecommendation("state the expected effect and the risk")
        if self.cost < 0:
            raise InvalidRecommendation("cost cannot be negative")
        shown = " ".join(e.value for e in self.evidence)
        quoted = {n.strip(",") for n in _NUMBER.findall(self.expected_effect)}
        if quoted - {n.strip(",") for n in _NUMBER.findall(shown)}:
            raise InvalidRecommendation("the expected effect quotes a number that is not evidence")

    def with_status(self, status: Status, at: datetime, note: str = "") -> Recommendation:
        return replace(self, status=status, decided_at=at, note=note or self.note)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "title": self.title,
            "action": self.action,
            "evidence": [vars_of(e) for e in self.evidence],
            "expected_effect": self.expected_effect,
            "risk": self.risk,
            "cost": str(self.cost),
            "status": self.status.value,
            "delegate_to": self.delegate_to,
            "data_gaps": list(self.data_gaps),
            "note": self.note,
            "created_at": self.created_at.isoformat(),
            "decided_at": self.decided_at.isoformat() if self.decided_at else None,
            "job_id": self.job_id,
            "extra": dict(self.extra),
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> Recommendation:
        decided = raw.get("decided_at")
        return cls(
            id=str(raw["id"]),
            kind=Kind(raw["kind"]),
            title=str(raw["title"]),
            action=str(raw["action"]),
            evidence=tuple(Evidence(**e) for e in raw.get("evidence", [])),
            expected_effect=str(raw["expected_effect"]),
            risk=str(raw["risk"]),
            created_at=datetime.fromisoformat(raw["created_at"]),
            cost=Decimal(str(raw.get("cost", "0"))),
            status=Status(raw.get("status", "proposed")),
            delegate_to=str(raw.get("delegate_to", "")),
            data_gaps=tuple(raw.get("data_gaps", ())),
            note=str(raw.get("note", "")),
            decided_at=datetime.fromisoformat(decided) if decided else None,
            job_id=str(raw.get("job_id", "")),
            extra={str(k): str(v) for k, v in dict(raw.get("extra", {})).items()},
        )


def vars_of(e: Evidence) -> dict[str, str]:
    return {"metric": e.metric, "label": e.label, "value": e.value, "basis": e.basis}


def recommendation_id(kind: Kind, key: str) -> str:
    """Stable for the same finding, so a daily run updates a recommendation instead of repeating it."""
    return hashlib.sha1(f"{kind.value}:{key}".encode(), usedforsecurity=False).hexdigest()[:8]
