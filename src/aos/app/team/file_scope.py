"""File access by division: personal and business work never read each other's folders.

The file tools are confined to a few roots, which says nothing about whose folders those
are. This wraps them: a personal-division member may read only the folders configured for
a personal workspace (`[workspaces.etu] folders`, empty until he lists some), and never a
business workspace's repository or marketing data; a business member may not read a
personal workspace's folders. The chief is not restricted. A refusal says why, and the
executor records it in the action log.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from aos.domain.team.members import Member
from aos.domain.work.project import Division
from aos.ports.execution import Tool, ToolResult

Scope = Callable[[], tuple[str, str]]
"""() -> (the running job's project or empty, the running job's member or empty)."""


def _under(path: Path, folders: tuple[Path, ...]) -> bool:
    return any(path == f or f in path.parents for f in folders)


@dataclass(frozen=True)
class FileScope:
    business: tuple[Path, ...]
    """Business workspaces' repositories and marketing data folders."""
    personal: tuple[Path, ...]
    """The folders configured for personal workspaces."""

    def reason(self, division: Division | None, path: Path) -> str | None:
        """Why a member of this division may not touch `path`, or None when they may."""
        if division is Division.PERSONAL:
            if _under(path, self.business):
                return f"{path} belongs to a business workspace; personal work may not read it"
            if not _under(path, self.personal):
                return (
                    f"{path} is not one of the personal workspace's folders "
                    "(list them under [workspaces.etu] folders in the config)"
                )
        if division is Division.BUSINESS and _under(path, self.personal):
            return f"{path} belongs to the personal workspace; business work may not read it"
        return None


@dataclass(frozen=True)
class ScopedFiles:
    """A file tool that checks the path against the running member's division first."""

    tool: Tool
    scope: Scope
    member: Callable[[str], Member | None]
    folders: FileScope
    home: Path

    @property
    def name(self) -> str:
        return self.tool.name

    def invoke(self, inputs: dict[str, str]) -> ToolResult:
        _, key = self.scope()
        who = self.member(key) if key else None
        if who is not None and who.division is not None:
            raw = Path(inputs.get("path", ".") or ".").expanduser()
            path = (raw if raw.is_absolute() else self.home / raw).resolve()
            if why := self.folders.reason(who.division, path):
                return ToolResult(ok=False, error=why, stage="division")
        return self.tool.invoke(inputs)
