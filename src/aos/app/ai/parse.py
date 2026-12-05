"""Reading the registry forms: a price, a timeout and a context limit typed as text."""

from __future__ import annotations

import math

from aos.domain.ai.registry import MAX_TIMEOUT_S, MIN_TIMEOUT_S, AiError


def price(value: str) -> float | None:
    text = value.strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        raise AiError(f"{text!r} is not a price") from None
    if not math.isfinite(number):
        raise AiError(f"{text!r} is not a price")
    if number < 0:
        raise AiError("a price cannot be negative")
    return number


def timeout(value: str) -> int | None:
    text = value.strip()
    if not text:
        return None
    try:
        seconds = int(text)
    except ValueError:
        raise AiError(f"{text!r} is not a whole number of seconds") from None
    if not MIN_TIMEOUT_S <= seconds <= MAX_TIMEOUT_S:
        raise AiError(f"the timeout must be {MIN_TIMEOUT_S} to {MAX_TIMEOUT_S} seconds")
    return seconds


def context_tokens(value: str) -> int | None:
    text = value.strip()
    if not text:
        return None
    try:
        tokens = int(text)
    except ValueError:
        raise AiError(f"{text!r} is not a whole number of tokens") from None
    if tokens < 1:
        raise AiError("the context limit must be at least 1 token")
    return tokens
