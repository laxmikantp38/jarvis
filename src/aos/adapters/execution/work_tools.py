"""Tools that act on the user's own work.

These are the L1 end of the registry: real changes, but local and reversible.
They go through the same executor as everything else, so a task the agent
captures is as auditable as a branch it pushes.
"""

from __future__ import annotations

from dataclasses import dataclass

from aos.app.work.capture import TaskCapture
from aos.ports.execution import ToolResult


@dataclass(frozen=True)
class CreateTask:
    capture: TaskCapture

    @property
    def name(self) -> str:
        return "task.create"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        title = inputs.get("title", "").strip()
        if not title:
            return ToolResult(ok=False, error="no title given", stage="inputs")

        project = inputs.get("project", "").strip()
        phrase = f"{project}: {title}" if project else title

        try:
            result = self.capture.capture(phrase)
        except ValueError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="capture")

        where = result.project.name if result.project else result.task.project_key
        return ToolResult(
            ok=True,
            outputs={
                "task_id": result.task.id,
                "project": result.task.project_key,
                # Said plainly, because a guessed project is a thing he may
                # want to correct and will not if it is not mentioned.
                "guessed_project": "yes" if result.guessed_project else "no",
            },
            landed=(f"task '{title}' against {where}",),
        )
