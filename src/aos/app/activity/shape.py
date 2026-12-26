"""How one job's records read in the activity log: events, model calls and tool runs as items.

Pure functions over what was stored; nothing here reads the database. Every free text that
leaves goes through the redactor once more, so a secret stored before redaction existed still
never reaches the page.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from aos.common.logging_setup import redact
from aos.domain.ai.usage import Attempt, Outcome
from aos.domain.events.entry import LogEvent
from aos.domain.team.job import Job, JobStatus

RESULT_LIMIT = 1000
LINE_LIMIT = 240

Item = tuple[datetime, dict[str, Any]]

_JOB_STATUS = {
    JobStatus.COMPLETED: "ok",
    JobStatus.VERIFIED: "ok",
    JobStatus.FAILED: "failed",
    JobStatus.CANCELLED: "cancelled",
    JobStatus.WAITING_APPROVAL: "waiting",
    JobStatus.WAITING_INPUT: "waiting",
}
_SKIPPED_TYPES = frozenset({"command.received", "agent.started", "agent.completed"})
"""The command is the lifecycle's header; agent start and end repeat the task's own."""


def clean(text: object, limit: int = LINE_LIMIT) -> str:
    return redact(str(text or "")).strip()[:limit]


def job_status(job: Job) -> str:
    """ok, failed, cancelled, waiting, or running for anything still open."""
    return _JOB_STATUS.get(job.status, "running")


def model_status(attempt: Attempt) -> str:
    if attempt.outcome is Outcome.OK:
        return "ok"
    if attempt.outcome is Outcome.SKIPPED:
        return "skipped"
    return "failed"


def iso(moment: datetime | None) -> str:
    return moment.isoformat() if moment is not None else ""


def duration_ms(start: datetime | None, end: datetime | None) -> int | None:
    if start is None or end is None:
        return None
    return max(0, int((end - start).total_seconds() * 1000))


def _number(value: object) -> int:
    try:
        return int(str(value))
    except ValueError:
        return 0


def event_item(event: LogEvent) -> Item | None:
    """One event as a timeline item, or None for the ones the timeline shows elsewhere."""
    if event.type in _SKIPPED_TYPES:
        return None
    data = event.data
    kind, _, state = event.type.partition(".")
    if event.type == "tool.ran":
        body: dict[str, Any] = {
            "kind": "tool",
            "tool": str(data.get("tool", "")),
            "result": str(data.get("result", "")),
            "duration_ms": _number(data.get("duration_ms", 0)),
            "summary": clean(data.get("summary")),
            "partial": data.get("partial") == "yes",
        }
    elif event.type == "qa.result":
        body = {
            "kind": "qa",
            "verdict": str(data.get("verdict", "")),
            "summary": clean(data.get("summary")),
        }
    elif kind == "approval":
        body = {
            "kind": "approval",
            "state": state,
            "tool": str(data.get("tool", "")),
            "target": clean(data.get("target")),
            "approval_id": str(data.get("approval_id", "")),
        }
    elif kind == "task":
        detail = data.get("result") if state in {"completed", "failed"} else ""
        body = {"kind": "status", "state": state, "text": clean(detail)}
    else:
        words = data.get("title") or data.get("detail") or data.get("text") or ""
        body = {"kind": "event", "type": event.type, "text": clean(words)}
    return event.at, {"at": iso(event.at), "member": event.member, **body}


def model_item(attempt: Attempt) -> Item:
    return attempt.at, {
        "at": iso(attempt.at),
        "kind": "model",
        "member": attempt.member,
        "provider": attempt.provider_id,
        "model": attempt.model_id,
        "status": model_status(attempt),
        "outcome": attempt.outcome.value,
        "latency_ms": attempt.latency_ms,
        "tokens": attempt.input_tokens + attempt.output_tokens,
        "cost_usd": round(attempt.cost_usd, 6),
        "fallback_from": attempt.fallback_from,
        "error": clean(attempt.error),
    }


def step_items(job: Job) -> list[Item]:
    """Tool steps from the job's own record, for runs logged before `tool.ran` existed."""
    return [
        (
            step.at,
            {
                "at": iso(step.at),
                "kind": "tool",
                "member": job.member,
                "tool": clean(step.detail),
                "result": "",
                "duration_ms": 0,
                "summary": "",
                "partial": False,
                "from_steps": True,
            },
        )
        for step in job.steps
        if step.kind == "tool"
    ]


def job_head(job: Job, level: int) -> dict[str, Any]:
    end = job.finished_at
    return {
        "job_id": job.id,
        "member": job.member,
        "title": clean(job.title),
        "status": job_status(job),
        "state": job.status.value,
        "level": level,
        "project": job.project,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at),
        "finished_at": iso(end),
        "duration_ms": duration_ms(job.started_at or job.created_at, end),
        "result": clean(job.result, RESULT_LIMIT),
    }
