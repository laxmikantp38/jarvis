"""Reading the optional fields of a new job: project, priority, deadline, dependencies.

Plain functions with no state. They raise `ValueError` with a sentence the
owner (or the model that is delegating) can act on; the team turns it into a
`TeamError`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import UTC, datetime, time, tzinfo

from aos.app.execution.screen_specs import ACTING
from aos.domain.team.job import Job, Priority

PROJECTS = ("ghumr", "bazaar", "railzy", "etu", "personal")


def parse_project(text: str, known: Iterable[str] = PROJECTS) -> str:
    """The project key, checked against `known` (the project repository's keys)."""
    keys = tuple(known)
    wanted = text.strip().lower()
    if wanted and wanted not in keys:
        msg = f"project must be one of {', '.join(keys)} or empty, not {text!r}"
        raise ValueError(msg)
    return wanted


def parse_priority(text: str) -> Priority:
    wanted = text.strip().lower() or Priority.NORMAL.value
    try:
        return Priority(wanted)
    except ValueError as bad:
        known = ", ".join(p.value for p in Priority)
        msg = f"priority must be one of {known}, not {text!r}"
        raise ValueError(msg) from bad


def parse_deadline(text: str, zone: tzinfo = UTC) -> datetime | None:
    """An ISO date or date-time in the configured zone; a bare date means the end of that day."""
    raw = text.strip()
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError as bad:
        msg = f"deadline must be an ISO date or date-time like 2026-12-01T17:30, not {text!r}"
        raise ValueError(msg) from bad
    if "T" not in raw.upper() and " " not in raw:
        moment = datetime.combine(moment.date(), time(23, 59, 59))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone)
    return moment.astimezone(UTC)


def parse_ids(text: str) -> tuple[str, ...]:
    found = (part.strip().lower() for part in text.replace(" ", ",").split(","))
    return tuple(dict.fromkeys(part for part in found if part))


def find_cycle(
    new_id: str, depends_on: tuple[str, ...], lookup: Callable[[str], Job | None]
) -> list[str] | None:
    """The chain of ids that leads from the new job back to itself, if there is one."""
    seen: set[str] = set()

    def walk(node: str, path: list[str]) -> list[str] | None:
        if node == new_id:
            return [*path, node]
        if node in seen:
            return None
        seen.add(node)
        job = lookup(node)
        for dep in job.depends_on if job else ():
            found = walk(dep, [*path, node])
            if found:
                return found
        return None

    for dep in depends_on:
        found = walk(dep, [new_id])
        if found:
            return found
    return None


def observes(spec: object) -> bool:
    """A tool a read-only job may use: it observes, or it only hands read-only work on."""
    if spec.name in ACTING:  # type: ignore[attr-defined] # opening pages or playing is not reading
        return False
    return bool(getattr(spec.level, "value", 1) == 0 or spec.name == "team.delegate")  # type: ignore[attr-defined]
