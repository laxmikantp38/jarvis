"""One record per model attempt, and what a day of them adds up to."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from aos.domain.ai.registry import ModelEntry

PER_MILLION = 1_000_000
MAX_ERROR = 200


class Outcome(StrEnum):
    OK = "ok"
    FAILED = "failed"
    NO_KEY = "no_key"
    TIMEOUT = "timeout"
    SKIPPED = "skipped"
    """Not called: cooling down after failures, or stopped by a budget or free-only mode."""


@dataclass(frozen=True, slots=True)
class Attempt:
    at: datetime
    member: str
    job_id: str
    provider_id: str
    model_id: str
    outcome: Outcome
    error: str = ""
    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    priced: bool = False
    fallback_from: str = ""


@dataclass(frozen=True, slots=True)
class Totals:
    calls: int = 0
    tokens: int = 0
    cost_usd: float = 0.0


@dataclass(frozen=True, slots=True)
class UsageLine:
    """Today's total for one employee or one model."""

    key: str
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


@dataclass(frozen=True, slots=True)
class ModelHealth:
    ref: str
    last_outcome: str = ""
    last_at: datetime | None = None
    last_ok_at: datetime | None = None
    failures_last_hour: int = 0
    skipped_last_hour: int = 0


def cost_of(model: ModelEntry | None, input_tokens: int, output_tokens: int) -> tuple[float, bool]:
    """(cost in USD, whether the model has a price). No price never means a guess."""
    if model is None or (model.price_in is None and model.price_out is None):
        return 0.0, False
    cost = (
        input_tokens * (model.price_in or 0.0) + output_tokens * (model.price_out or 0.0)
    ) / PER_MILLION
    return cost, True
