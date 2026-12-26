"""The owner's hand on his workforce: who is switched on, and which work counts as a code change.

An employee switched off takes no new work; what is already queued for them waits, so nothing
is lost. A code change by the engineer is checked by QA before anyone calls it done.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from aos.domain.execution.action import Action
from aos.domain.team.members import Member

CODE_WRITES = frozenset(
    {"files.write", "files.delete", "repo.branch_and_commit", "repo.push", "repo.pull_request"}
)
"""Tools whose success changes code: QA checks the job that used them."""

_COMMON = ("team.", "files.read", "files.list", "web.fetch", "memory.")
"""Tools nearly everyone holds; they say nothing about who else can do a job."""


@dataclass(frozen=True, slots=True)
class MemberState:
    member: str
    enabled: bool = True
    reason: str = ""
    changed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class CodeChange:
    repos: tuple[str, ...] = ()
    files: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.repos or self.files)

    def describe(self) -> str:
        lines = []
        if self.repos:
            lines.append("Repository: " + ", ".join(self.repos))
        if self.files:
            lines.append("Changed files:\n" + "\n".join(f"- {f}" for f in self.files))
        return "\n".join(lines)


def code_change(actions: Iterable[Action]) -> CodeChange:
    """The repositories and files a run changed with a successful code-changing tool."""
    repos: list[str] = []
    files: list[str] = []
    for action in actions:
        if action.tool not in CODE_WRITES or not action.succeeded:
            continue
        if repo := action.inputs.get("repo", "").strip():
            repos.append(repo)
        if path := action.inputs.get("path", "").strip():
            files.append(path)
        if action.tool.startswith("repo.") and not repo:
            repos.append("(unnamed)")
    return CodeChange(tuple(dict.fromkeys(repos)), tuple(dict.fromkeys(files)))


def tools_used(steps: Iterable[tuple[str, str]]) -> tuple[str, ...]:
    """Tool names from a job's step log: `tool` steps start with the tool's name."""
    found = [detail.split()[0] for kind, detail in steps if kind == "tool" and detail.strip()]
    return tuple(dict.fromkeys(t for t in found if "." in t))


def lacks(who: Member, tools: Iterable[str]) -> tuple[str, ...]:
    return tuple(t for t in tools if not who.holds(t))


def _distinctive(who: Member) -> tuple[str, ...]:
    return tuple(t for t in who.tools if not any(t.startswith(c) for c in _COMMON))


def stand_ins(
    absent: Member, members: Iterable[Member], project: str, enabled: Iterable[str]
) -> tuple[Member, ...]:
    """Others who are switched on, may work in `project` and share some of `absent`'s tools.

    Most shared tools first, then in roster order.
    """
    on = set(enabled)
    own = _distinctive(absent)
    found: list[tuple[int, int, Member]] = []
    for index, other in enumerate(members):
        if other.key == absent.key or other.key not in on or not other.may_work_in(project):
            continue
        shared = sum(1 for t in own if other.holds(t) or t in other.tools)
        if shared or not own:
            found.append((-shared, index, other))
    return tuple(m for _, _, m in sorted(found, key=lambda f: (f[0], f[1])))
