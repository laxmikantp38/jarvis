"""Words GHUMR never says: Cash on Delivery, discounts, free shipping, invented offers.

One check for the captions Chiku sends and for every first comment, so the same sentence cannot
pass in one place and fail in another.
"""

from __future__ import annotations

import re

_FLAGS = re.IGNORECASE
FORBIDDEN = (
    (re.compile(r"\bcash\s+on\s+delivery\b|\bCOD\b", _FLAGS), "Cash on Delivery"),
    (re.compile(r"\bdiscounts?\b", _FLAGS), "a discount"),
    (re.compile(r"%\s*off\b|\bpercent\s+off\b|\b\d+\s*off\b|\bflat\s+\d", _FLAGS), "a % off"),
    (re.compile(r"\bfree\s+(?:shipping|delivery)\b", _FLAGS), "free shipping"),
    (re.compile(r"\bsales?\b", _FLAGS), "a sale"),
    (re.compile(r"\boffers?\b", _FLAGS), "an offer"),
)


def forbidden_claim(words: str) -> str:
    """What the words claim that GHUMR does not offer, or empty when they are clean."""
    for pattern, what in FORBIDDEN:
        if pattern.search(words):
            return what
    return ""
