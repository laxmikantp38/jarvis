"""One QA check of one content version: passed or not, and why.

A package goes to the owner for approval only when the latest check of its current
version passed. Any edit makes a new version, which has no check yet, so it is checked
again before anything is sent.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class QaResult:
    id: str
    asset_id: str
    content_version: str
    passed: bool
    checked_at: datetime
    problems: tuple[str, ...] = ()
    """What must be fixed, one plain line each."""
    notes: tuple[str, ...] = ()
    """What was not checked, or passed with a remark."""
    checked_by: str = ""

    def describe(self) -> str:
        head = "QA passed" if self.passed else "QA failed"
        lines = [f"{head} (version {self.content_version[:8]})"]
        lines.extend(f"- {p}" for p in self.problems)
        lines.extend(f"note: {n}" for n in self.notes)
        return "\n".join(lines)
