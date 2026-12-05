"""The evaluation cases: what is asked, who is asked, and what a good answer must show."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_SECONDS = 180.0


class EvalError(Exception):
    """A request the evaluation cannot carry out, said in words the operator can act on."""


@dataclass(frozen=True, slots=True)
class Case:
    id: str
    category: str
    member: str
    prompt: str
    must_include_any: tuple[str, ...] = ()
    """At least one of these words or phrases must appear (case does not matter)."""
    must_include_all: tuple[str, ...] = ()
    """Every one of these must appear."""
    must_not_include: tuple[str, ...] = ()
    expected_tools: tuple[str, ...] = ()
    """Tool names the agent must have called; a name ending in '.' accepts any in the family."""
    max_seconds: float = DEFAULT_SECONDS
    ground_truth: str = ""
    """Where the expected words come from and when they were read; for the human reviewing."""


def _words(raw: object, where: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(x, str) and x for x in raw):
        msg = f"{where} must be a list of non-empty text"
        raise EvalError(msg)
    return tuple(raw)


def parse_case(raw: object, members: Iterable[str]) -> Case:
    if not isinstance(raw, dict):
        msg = "every case must be a mapping"
        raise EvalError(msg)
    where = f"case {raw.get('id', '?')}"
    for required in ("id", "category", "member", "prompt"):
        if not isinstance(raw.get(required), str) or not raw[required].strip():
            msg = f"{where}: '{required}' is required"
            raise EvalError(msg)
    if raw["member"] not in set(members):
        msg = f"{where}: unknown member '{raw['member']}'"
        raise EvalError(msg)
    seconds = raw.get("max_seconds", DEFAULT_SECONDS)
    if not isinstance(seconds, int | float) or seconds <= 0:
        msg = f"{where}: max_seconds must be a positive number"
        raise EvalError(msg)
    return Case(
        id=raw["id"].strip(),
        category=raw["category"].strip(),
        member=raw["member"],
        prompt=raw["prompt"].strip(),
        must_include_any=_words(raw.get("must_include_any"), f"{where}: must_include_any"),
        must_include_all=_words(raw.get("must_include_all"), f"{where}: must_include_all"),
        must_not_include=_words(raw.get("must_not_include"), f"{where}: must_not_include"),
        expected_tools=_words(raw.get("expected_tools"), f"{where}: expected_tools"),
        max_seconds=float(seconds),
        ground_truth=str(raw.get("ground_truth", "")).strip(),
    )


def load_cases(path: Path, members: Iterable[str]) -> list[Case]:
    if not path.is_file():
        msg = f"the case file {path} does not exist"
        raise EvalError(msg)
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as bad:
        msg = f"the case file {path} is not valid YAML: {bad}"
        raise EvalError(msg) from bad
    items = document.get("cases") if isinstance(document, dict) else None
    if not isinstance(items, list) or not items:
        msg = f"the case file {path} has no 'cases' list"
        raise EvalError(msg)
    keys = tuple(members)
    cases = [parse_case(item, keys) for item in items]
    seen: set[str] = set()
    for case in cases:
        if case.id in seen:
            msg = f"the case id '{case.id}' is used twice"
            raise EvalError(msg)
        seen.add(case.id)
    return cases


def select(cases: list[Case], only: Iterable[str] = (), category: Iterable[str] = ()) -> list[Case]:
    """The cases to run. An unknown id or category is an error that lists the valid ones."""
    ids, categories = list(only), list(category)
    known_ids = [c.id for c in cases]
    known_categories = sorted({c.category for c in cases})
    for wanted in ids:
        if wanted not in known_ids:
            msg = f"unknown case id '{wanted}'. Valid ids: {', '.join(known_ids)}"
            raise EvalError(msg)
    for wanted in categories:
        if wanted not in known_categories:
            msg = f"unknown category '{wanted}'. Valid categories: {', '.join(known_categories)}"
            raise EvalError(msg)
    if not ids and not categories:
        return list(cases)
    return [c for c in cases if c.id in ids or c.category in categories]
