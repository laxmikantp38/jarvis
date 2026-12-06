"""`automation.create`: the owner says "every Monday at 10 ask Meera to plan the week's posts".

The tool only turns his words into the automation form; the automation service does every
check, the same ones as the Automations page: the employee exists and may work in that
workspace, the schedule is real, the time of a one-off is ahead. A refusal comes back as a
sentence to say to him.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aos.app.execution.automation_specs import CREATE
from aos.app.scheduling.alarms import AlarmError
from aos.app.scheduling.automations import AutomationError, AutomationService
from aos.app.scheduling.routine_tools import clock_of, days_of
from aos.domain.scheduling.recurrence import EVERY_DAY, WEEKDAYS
from aos.ports.execution import ToolResult


def form_of(inputs: dict[str, str]) -> dict[str, Any]:
    """His words as the automation form; AlarmError for a time or days that do not parse."""
    body: dict[str, Any] = {
        "name": inputs.get("name", "").strip(),
        "member": inputs.get("member", "").strip(),
        "instructions": inputs.get("instructions", "").strip(),
        "workspace": inputs.get("workspace", "").strip(),
        "notify": inputs.get("notify", "").strip() or None,
        "catch_up": inputs.get("catch_up", "").strip() or None,
        "time": clock_of(inputs.get("time", "")),
    }
    on = inputs.get("date", "").strip()
    month_day = inputs.get("month_day", "").strip()
    days = days_of(inputs.get("days", "").strip() or "daily")
    if on:
        return body | {"schedule": "once", "date": on}
    if month_day:
        return body | {"schedule": "monthly", "month_day": month_day}
    if days == EVERY_DAY:
        return body | {"schedule": "daily"}
    if days == WEEKDAYS:
        return body | {"schedule": "weekdays"}
    return body | {"schedule": "weekly", "days": sorted(days)}


@dataclass(frozen=True)
class CreateAutomation:
    service: AutomationService

    @property
    def name(self) -> str:
        return CREATE

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            made = self.service.create(form_of(inputs))
        except (AutomationError, AlarmError) as refusal:
            reason = str(refusal)
            return ToolResult(
                ok=False,
                error=reason,
                stage="automation",
                outputs={"status": "failed", "reason": reason},
            )
        who = next((m.name for m in self.service.members if m.key == made.member), made.member)
        nxt = made.next_due_at.astimezone(self.service.zone) if made.next_due_at else None
        return ToolResult(
            ok=True,
            outputs={
                "status": "done",
                "id": made.id,
                "name": made.name,
                "who": who,
                "workspace": made.workspace or "none",
                "schedule": made.recurrence.describe(),
                "next_run": f"{nxt:%a} {nxt.day} {nxt:%b}, {nxt:%H:%M}" if nxt else "none",
            },
            landed=(f"automation {made.id} ({made.name})",),
        )
