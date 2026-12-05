"""The activity log, built on request from what is already stored.

One lifecycle per top-level job: the owner's command, the job, the jobs it handed out (nested),
their model calls (the usage ledger), their tool runs, QA verdicts and approvals, in time order.
Nothing is kept in memory between requests and no new store is written: events come from the
event log by indexed job id (and `parent_job`, so a level of children is one query), model calls
from `model_usage` by job id, and old tool runs from the job's own steps.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from aos.app.activity import shape
from aos.domain.ai.usage import Attempt
from aos.domain.events.entry import MODULES, LogEvent, module_of
from aos.domain.team.job import Job, JobStatus
from aos.ports.persistence.activity import ActivityRepository

STATUSES = ("ok", "failed", "refused", "waiting")
MAX_DEPTH = 6
BATCH = 40
MAX_SCAN = 400
"""Top-level jobs read for one page at most; past that the page ends with a cursor."""
PAGE_LIMIT = 100
_REFUSALS = {"approval.rejected", "approval.refused_changed"}


@dataclass(frozen=True, slots=True)
class Filters:
    member: str = ""
    project: str = ""
    module: str = ""
    job: str = ""
    provider: str = ""
    status: str = ""
    text: str = ""
    since: datetime | None = None
    until: datetime | None = None


@dataclass(slots=True)
class _Read:
    """Everything read for a set of top-level jobs, grouped by job id."""

    jobs: dict[str, Job] = field(default_factory=dict)
    kids: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    events: dict[str, list[LogEvent]] = field(default_factory=lambda: defaultdict(list))
    usage: dict[str, list[Attempt]] = field(default_factory=lambda: defaultdict(list))

    def family(self, root: str) -> list[str]:
        """The job and everything under it, parents before children."""
        order, queue, seen = [], [root], {root}
        while queue:
            current = queue.pop(0)
            order.append(current)
            for child in self.kids.get(current, []):
                if child not in seen:
                    seen.add(child)
                    queue.append(child)
        return order

    def children(self, job_id: str) -> list[Job]:
        found = [self.jobs[k] for k in self.kids.get(job_id, []) if k in self.jobs]
        return sorted(found, key=lambda j: j.created_at)


@dataclass(frozen=True, slots=True)
class _Facts:
    """What the filters look at, for one lifecycle."""

    members: frozenset[str]
    modules: frozenset[str]
    statuses: frozenset[str]
    calls: frozenset[tuple[str, str]]
    """(provider, ok|failed|skipped) of every model call."""
    words: str


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v for v in values if v))


class Timeline:
    def __init__(self, repository: ActivityRepository) -> None:
        self._repo = repository

    # --- the list ------------------------------------------------------------

    def lifecycles(
        self, filters: Filters, *, limit: int = 30, before: datetime | None = None
    ) -> dict[str, Any]:
        """Newest lifecycles that match, with `next` (a cursor for `before`) when more may."""
        limit = max(1, min(limit, PAGE_LIMIT))
        if filters.job:
            root = self._root_of(filters.job)
            if root is None:
                return {"lifecycles": [], "next": ""}
            read = self._read([root.id], by_records=True)
            row, facts = self._summary(root, read)
            return {"lifecycles": [row] if _matches(filters, facts) else [], "next": ""}
        rows: list[dict[str, Any]] = []
        cursor, scanned, more = before, 0, True
        while more and len(rows) < limit and scanned < MAX_SCAN:
            batch = self._repo.roots(
                before=cursor,
                since=filters.since,
                until=filters.until,
                project=filters.project,
                limit=BATCH,
            )
            more = len(batch) == BATCH
            scanned += len(batch)
            read = self._read([j.id for j in batch], by_records=False)
            for number, root in enumerate(batch, start=1):
                cursor = root.created_at
                row, facts = self._summary(root, read)
                if _matches(filters, facts):
                    rows.append(row)
                if len(rows) >= limit:
                    more = more or number < len(batch)
                    break
        return {"lifecycles": rows, "next": shape.iso(cursor) if more and cursor else ""}

    # --- one lifecycle -------------------------------------------------------

    def lifecycle(self, job_id: str) -> dict[str, Any] | None:
        """The full tree of the top-level job above `job_id`; None when there is no such job."""
        root = self._root_of(job_id)
        if root is None:
            return None
        read = self._read([root.id], by_records=True)
        row, _ = self._summary(root, read)
        return {
            "lifecycle": row,
            "command": row["command"],
            "tree": self._node(root, read, 0),
            "outcome": {"status": shape.job_status(root), "result": shape.clean(root.result, 1000)},
        }

    def _root_of(self, job_id: str) -> Job | None:
        found = self._repo.jobs([job_id])
        job = found[0] if found else None
        for _ in range(MAX_DEPTH):
            if job is None or not job.parent:
                return job
            above = self._repo.jobs([job.parent])
            if not above:  # the parent is gone; this is as high as the record goes
                return job
            job = above[0]
        return job

    # --- reading -------------------------------------------------------------

    def _read(self, roots: list[str], *, by_records: bool) -> _Read:
        """Events level by level through `parent_job`; with `by_records`, the job records too."""
        read = _Read()
        known, frontier = set(roots), set(roots)
        found: dict[int, LogEvent] = {}
        for _ in range(MAX_DEPTH):
            if not frontier:
                break
            new: set[str] = set()
            for event in self._repo.events(frontier):
                found[event.id] = event
                if event.parent_job in frontier and event.job_id not in known:
                    new.add(event.job_id)
                    _link(read, event.parent_job, event.job_id)
            if by_records:
                for child in self._repo.children(frontier):
                    if child.id not in known and child.id not in new:
                        new.add(child.id)
                        _link(read, child.parent, child.id)
            known |= new
            frontier = new
        read.jobs = {j.id: j for j in self._repo.jobs(known)}
        for event in sorted(found.values(), key=lambda e: e.id):
            if event.job_id in known:
                read.events[event.job_id].append(event)
        for attempt in self._repo.usage(known):
            read.usage[attempt.job_id].append(attempt)
        return read

    # --- shaping -------------------------------------------------------------

    def _summary(self, root: Job, read: _Read) -> tuple[dict[str, Any], _Facts]:
        ids = read.family(root.id)
        jobs = [read.jobs.get(i) or root for i in ids if i in read.jobs or i == root.id]
        events = [e for i in ids for e in read.events.get(i, [])]
        calls = [a for i in ids for a in read.usage.get(i, [])]
        command = next(
            (e for e in events if e.type == "command.received" and e.job_id == root.id), None
        )
        tools = [e for e in events if e.type == "tool.ran"]
        step_tools = sum(
            len(shape.step_items(j)) for j in jobs if not any(e.job_id == j.id for e in tools)
        )
        members = _unique([j.member for j in jobs] + [e.member for e in events])
        closed = [j.finished_at for j in jobs if j.finished_at is not None]
        end = max(closed) if closed and not root.status.is_open else None
        row = {
            "job_id": root.id,
            "title": shape.clean(root.title),
            "status": shape.job_status(root),
            "project": root.project,
            "created_at": shape.iso(root.created_at),
            "finished_at": shape.iso(end),
            "duration_ms": shape.duration_ms(root.created_at, end),
            "command": _command(command),
            "members": members,
            "models": _unique([f"{a.provider_id}/{a.model_id}" for a in calls]),
            "jobs": len(jobs),
            "model_calls": len(calls),
            "failed_calls": sum(1 for a in calls if shape.model_status(a) == "failed"),
            "tool_runs": len(tools) + step_tools,
        }
        return row, _facts(row, jobs, events, calls, step_tools)

    def _node(self, job: Job, read: _Read, level: int) -> dict[str, Any]:
        items: list[shape.Item] = []
        own = read.events.get(job.id, [])
        for event in own:
            item = shape.event_item(event)
            if item is not None:
                items.append(item)
        items.extend(shape.model_item(a) for a in read.usage.get(job.id, []))
        if not any(e.type == "tool.ran" for e in own):
            items.extend(shape.step_items(job))
        for child in read.children(job.id):
            node = self._node(child, read, level + 1)
            items.append((child.created_at, {"at": node["created_at"], "kind": "job", "job": node}))
        items.sort(key=lambda pair: pair[0])
        return {**shape.job_head(job, level), "items": [body for _, body in items]}


def _link(read: _Read, parent: str, child: str) -> None:
    if child and child not in read.kids[parent]:
        read.kids[parent].append(child)


def _command(event: LogEvent | None) -> dict[str, Any] | None:
    if event is None:
        return None
    return {
        "at": shape.iso(event.at),
        "text": shape.clean(event.data.get("text"), 500),
        "channel": str(event.data.get("channel", "")),
        "workspace": str(event.data.get("workspace", "")),
    }


def _facts(
    row: dict[str, Any],
    jobs: list[Job],
    events: list[LogEvent],
    calls: list[Attempt],
    step_tools: int,
) -> _Facts:
    statuses = {row["status"]}
    statuses |= {str(e.data.get("result", "")) for e in events if e.type == "tool.ran"}
    statuses |= {"refused" for e in events if e.type in _REFUSALS}
    statuses |= {"waiting" for j in jobs if shape.job_status(j) == "waiting"}
    statuses |= {"failed" for j in jobs if j.status is JobStatus.FAILED}
    statuses |= {"failed" for a in calls if shape.model_status(a) == "failed"}
    modules = {module_of(e.type) for e in events} | {"task"}
    if calls:
        modules.add("model")
    if step_tools:
        modules.add("tool")
    command = row["command"] or {}
    words = " ".join([str(command.get("text", "")), *(j.title for j in jobs)]).lower()
    return _Facts(
        members=frozenset(row["members"]),
        modules=frozenset(m for m in modules if m in MODULES),
        statuses=frozenset(s for s in statuses if s),
        calls=frozenset((a.provider_id, shape.model_status(a)) for a in calls),
        words=words,
    )


def _matches(filters: Filters, facts: _Facts) -> bool:
    if filters.member and filters.member not in facts.members:
        return False
    if filters.module and filters.module not in facts.modules:
        return False
    if filters.text and filters.text.lower() not in facts.words:
        return False
    if filters.provider:
        return any(
            provider == filters.provider and (not filters.status or status == filters.status)
            for provider, status in facts.calls
        )
    return not filters.status or filters.status in facts.statuses
