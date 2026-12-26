"""The team's own tools: hand work over, wait for it, see who is busy."""

from __future__ import annotations

from dataclasses import dataclass

from aos.app.team.team import Team, TeamError
from aos.ports.execution import ToolResult


@dataclass(frozen=True)
class Delegate:
    team: Team

    @property
    def name(self) -> str:
        return "team.delegate"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        try:
            job = self.team.assign(
                inputs.get("member", ""),
                inputs.get("brief", ""),
                title=inputs.get("title", ""),
                project=inputs.get("project", ""),
                priority=inputs.get("priority", ""),
                deadline=inputs.get("deadline", ""),
                depends_on=inputs.get("depends_on", ""),
                expected_output=inputs.get("expected_output", ""),
            )
        except TeamError as refusal:
            return ToolResult(ok=False, error=str(refusal), stage="team")
        who = self.team.member(job.member)
        return ToolResult(
            ok=True,
            outputs={"job_id": job.id, "member": who.name if who else job.member},
            landed=(f"job {job.id} to {job.member}",),
        )


@dataclass(frozen=True)
class Wait:
    team: Team

    @property
    def name(self) -> str:
        return "team.wait"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        ids = [
            i.strip() for i in inputs.get("job_ids", "").replace(" ", ",").split(",") if i.strip()
        ]
        if not ids:
            return ToolResult(ok=False, error="no job ids given", stage="inputs")
        try:
            timeout = float(inputs.get("timeout_seconds") or 600)
        except ValueError:
            timeout = 600.0
        jobs = self.team.wait(ids, timeout)
        lines = [f"job {j.id} ({j.member}) {j.status.value}:\n{j.result or j.doing}" for j in jobs]
        files = [f for j in jobs for f in j.files]
        outputs = {"results": "\n\n".join(lines) or "no such jobs"}
        if files:
            outputs["files"] = "\n".join(files)
        return ToolResult(ok=True, outputs=outputs)


@dataclass(frozen=True)
class Status:
    team: Team

    @property
    def name(self) -> str:
        return "team.status"

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        lines = []
        states = self.team.states()
        for member in self.team.members:
            now = self.team.presence.presence(member.key)
            state = states.get(member.key, now.state).value
            lines.append(f"{member.name} ({member.title}): {state} {now.doing}".strip())
        return ToolResult(ok=True, outputs={"team": "\n".join(lines)})
