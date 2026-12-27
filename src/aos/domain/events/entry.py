"""One entry in the assistant's event log: something that happened, once, in order.

Not the owner `event` table (captured tasks and decisions): this is the live
record every surface subscribes to.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

TEXT_LIMIT = 500

TYPES = frozenset(
    {
        "agent.status_changed",
        "agent.started",
        "agent.completed",
        "task.created",
        "task.assigned",
        "task.started",
        "task.progress_updated",
        "task.completed",
        "task.failed",
        "task.paused",
        "task.resumed",
        "task.cancelled",
        "task.retried",
        "task.handed_off",
        "approval.requested",
        "approval.approved",
        "approval.rejected",
        "approval.refused_changed",
        "system.started",
        "system.stopped",
        "system.quit_requested",
        "system.health_changed",
        "system.role_changed",
        "system.device_paired",
        "system.device_removed",
        "system.device_refused",
        "project.memory_added",
        "project.memory_removed",
        "project.memory_pinned",
        "alarm.fired",
        "alarm.acknowledged",
        "alarm.snoozed",
        "alarm.changed",
        "automation.fired",
        "meeting.started",
        "meeting.ended",
        "notify.voice",
        "notify.call",
        "notify.escalation",
        "command.received",
        "tool.ran",
        "qa.result",
        "voice.state",
    }
)
TRANSIENT = frozenset({"voice.state", "talking.state"})
"""Types that are only broadcast to live streams, never written to the log (id 0)."""

MODULES = (
    "command",
    "task",
    "agent",
    "tool",
    "model",
    "qa",
    "approval",
    "system",
    "memory",
    "alarm",
    "automation",
    "meeting",
    "notify",
)
"""What the activity log filters by; `model` is the usage ledger, the rest come from the type."""


def module_of(type: str) -> str:
    """The module an event type belongs to: its prefix, with `project.memory_*` as memory."""
    prefix = type.split(".", 1)[0]
    return "memory" if prefix == "project" else prefix


def trimmed(data: dict[str, Any]) -> dict[str, Any]:
    """The same data made JSON-safe, with every text value cut to `TEXT_LIMIT` characters."""
    return {str(k): _cut(v) for k, v in data.items()}


def _cut(value: Any) -> Any:
    if isinstance(value, str):
        return value[:TEXT_LIMIT]
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, dict):
        return {str(k): _cut(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_cut(v) for v in value]
    return str(value)[:TEXT_LIMIT]  # a datetime, an Enum, a Path: readable text, never a lost event


@dataclass(frozen=True, slots=True)
class LogEvent:
    id: int
    at: datetime
    type: str
    member: str = ""
    job_id: str = ""
    project: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    parent_job: str = ""
    """The parent of `job_id` when it has one; read by the activity log, not sent to streams."""

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "at": self.at.isoformat(),
            "type": self.type,
            "member": self.member,
            "job_id": self.job_id,
            "project": self.project,
            "data": self.data,
        }
