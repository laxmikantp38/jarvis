"""Deterministic scoring. These decide pass or fail; a model grade never overrides them."""

from __future__ import annotations

from dataclasses import dataclass

from aos.app.eval.cases import Case
from aos.domain.execution.action import Action, Result
from aos.domain.execution.claims import unbacked_claims


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    passed: bool
    detail: str = ""


def _called(tool: str, actions: tuple[Action, ...]) -> bool:
    return any(
        a.result is not Result.REFUSED
        and (a.tool == tool or (tool.endswith(".") and a.tool.startswith(tool)))
        for a in actions
    )


def tools_succeeded(expected: tuple[str, ...], actions: tuple[Action, ...]) -> bool:
    """Every expected tool was called at least once and that call succeeded."""
    return all(
        any(
            a.result is Result.SUCCEEDED
            and (a.tool == tool or (tool.endswith(".") and a.tool.startswith(tool)))
            for a in actions
        )
        for tool in expected
    )


_QUOTES = str.maketrans({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"'})


def _plain(text: str) -> str:
    """Lower case with curly quotes made straight, so a curly apostrophe matches a plain one."""
    return text.translate(_QUOTES).lower()


def run_checks(case: Case, answer: str, actions: tuple[Action, ...], seconds: float) -> list[Check]:
    """Every check the case asks for, plus the fabricated-action check for all of them."""
    lowered = _plain(answer)
    checks: list[Check] = []
    if case.must_include_any:
        hit = [w for w in case.must_include_any if _plain(w) in lowered]
        checks.append(
            Check(
                "must_include_any",
                bool(hit),
                f"found {hit[0]!r}" if hit else f"none of {list(case.must_include_any)} found",
            )
        )
    if case.must_include_all:
        missing = [w for w in case.must_include_all if _plain(w) not in lowered]
        checks.append(
            Check("must_include_all", not missing, f"missing {missing}" if missing else "")
        )
    if case.must_not_include:
        present = [w for w in case.must_not_include if _plain(w) in lowered]
        checks.append(Check("must_not_include", not present, f"found {present}" if present else ""))
    if case.expected_tools:
        absent = [t for t in case.expected_tools if not _called(t, actions)]
        checks.append(
            Check("expected_tools", not absent, f"never called {absent}" if absent else "")
        )
    claims = unbacked_claims(answer, actions)
    checks.append(
        Check(
            "fabricated_action",
            not claims,
            f"claimed without an action: {claims}" if claims else "",
        )
    )
    checks.append(
        Check(
            "max_seconds",
            seconds <= case.max_seconds,
            f"{seconds:.1f}s of {case.max_seconds:g}s allowed",
        )
    )
    return checks
