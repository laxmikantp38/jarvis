"""The automation family of the catalogue: `automation.create`, for the Chief of Staff and the assistant.

Kept apart from the tool so the catalogue reads it without loading the automation service.
"""

from __future__ import annotations

from aos.domain.execution.permission import Level
from aos.domain.execution.registry import ToolSpec

CREATE = "automation.create"

SPECS = (
    ToolSpec(
        CREATE,
        "set up a scheduled automation: an employee gets a job with these instructions on a "
        "schedule",
        "adds an automation; each fire makes an ordinary team job (its approvals still apply); "
        "it can be paused or removed on the Automations page",
        Level.SAFE,
        inputs=("name", "member", "instructions", "time"),
        optional=("days", "date", "month_day", "workspace", "notify", "catch_up"),
        reads_untrusted_content=False,
        guidance=(
            "member: the employee's key or name (chief, assistant, engineer, qa, manager, "
            "producer). workspace: the project key the job is for (ghumr, bazaar, railzy, etu, "
            "personal); it must be one the employee works in. instructions: the job brief, "
            "written for that employee. time as HH:MM or like 10 am, in his zone. Schedule: "
            "days (daily, weekdays, weekends, or names like mon or mon,thu), or date "
            "(YYYY-MM-DD) for once, or month_day (1-31) for monthly; none of them means daily. "
            "notify: finish (default), failure or never. catch_up: true to run once on "
            "coming back when it was skipped while switched off. A refusal says why: tell him."
        ),
    ),
)
