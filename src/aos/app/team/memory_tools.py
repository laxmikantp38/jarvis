"""The memory tools: write down and look up what the team knows about a project.

A job that belongs to a project may only touch that project's memory; a job
without one (the chief planning across the businesses) may use any, and may
search every workspace its member works in at once by leaving the project empty.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from aos.app.work.project_memory import ProjectMemory
from aos.domain.work.memory import ProjectMemoryError
from aos.ports.execution import ToolResult

ASSISTANT = "assistant"
"""The source of an entry written by an agent running outside any team job."""
Scope = Callable[[], tuple[str, str]]
"""() -> (the running job's project or empty, the running job's member or empty)."""
MayWork = Callable[[str, str], bool]
"""(member key, project key) -> whether that member works in that workspace."""


def _refused(
    project: str, scope: Scope, memory: ProjectMemory, may_work: MayWork | None
) -> str | None:
    """Why this call may not touch `project`, or None when it may."""
    asked = memory.known(project).key
    own, member = scope()
    if own and own != asked:
        return f"this job belongs to project {own}; it cannot use the memory of project {asked}"
    if member and may_work is not None and not may_work(member, asked):
        return f"{member} does not work in {asked}, so its memory is not theirs to read or write"
    return None


@dataclass(frozen=True)
class Remember:
    memory: ProjectMemory
    scope: Scope
    may_work: MayWork | None = None

    @property
    def name(self) -> str:
        return "memory.remember"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        project = inputs.get("project", "")
        try:
            if reason := _refused(project, self.scope, self.memory, self.may_work):
                return ToolResult(ok=False, error=reason, stage="scope")
            _, member = self.scope()
            entry = self.memory.remember(
                project, inputs.get("text", ""), inputs.get("kind", ""), member or ASSISTANT
            )
        except ProjectMemoryError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="inputs")
        return ToolResult(
            ok=True,
            outputs={"id": str(entry.id), "project": entry.project, "kind": entry.kind.value},
            landed=(f"memory {entry.id} in {entry.project}",),
        )


@dataclass(frozen=True)
class Recall:
    memory: ProjectMemory
    scope: Scope
    may_work: MayWork | None = None

    @property
    def name(self) -> str:
        return "memory.recall"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        project = inputs.get("project", "")
        try:
            query = inputs.get("query", "")
            if not project.strip() and not self.scope()[0]:
                found = self.memory.recall_all(self._workspaces(), query)
            elif reason := _refused(project, self.scope, self.memory, self.may_work):
                return ToolResult(ok=False, error=reason, stage="scope")
            else:
                found = self.memory.recall(project, query)
        except ProjectMemoryError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="inputs")
        lines = [
            f"#{e.id} [{e.kind.value}{', pinned' if e.pinned else ''}] {e.text} "
            f"(by {e.source}, {e.created_at:%Y-%m-%d}, workspace {e.project})"
            for e in found
        ]
        return ToolResult(
            ok=True,
            outputs={
                "entries": "\n".join(lines) or "nothing remembered yet",
                "count": str(len(found)),
            },
        )

    def _workspaces(self) -> list[str]:
        """Every workspace the running member works in (all of them outside a job)."""
        member = self.scope()[1]
        keys = self.memory.workspaces()
        if not member or self.may_work is None:
            return keys
        return [k for k in keys if self.may_work(member, k)]
