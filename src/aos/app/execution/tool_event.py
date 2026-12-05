"""What one finished tool call says in the activity log: `tool.ran`.

Built from the recorded action, so the log can never claim more than the action record does.
The summary is masked for secrets and cut short; the full outputs stay in the action log.
"""

from __future__ import annotations

from aos.common.logging_setup import redact
from aos.domain.execution.action import Action, Result

SUMMARY_LIMIT = 240

_RESULT = {
    Result.SUCCEEDED: "ok",
    Result.PARTIAL: "failed",  # not all of it landed; `partial` says so
    Result.FAILED: "failed",
    Result.REFUSED: "refused",
}


def summary_of(action: Action) -> str:
    if action.error:
        text = action.error
    elif action.outputs:
        text = "; ".join(f"{key}: {value}" for key, value in action.outputs.items())
    else:
        text = ""
    flat = " ".join(redact(text).split())
    return flat[:SUMMARY_LIMIT]


def tool_ran(action: Action) -> dict[str, str]:
    """The event's data: tool, result (ok, failed or refused), duration and a short summary."""
    took = action.finished_at - action.started_at
    data = {
        "tool": action.tool,
        "result": _RESULT[action.result],
        "duration_ms": str(max(0, int(took.total_seconds() * 1000))),
        "summary": summary_of(action),
        "action_id": action.id,
        "level": str(action.level.value),
    }
    if action.result is Result.PARTIAL:
        data["partial"] = "yes"
    if action.stage:
        data["stage"] = action.stage
    return data
