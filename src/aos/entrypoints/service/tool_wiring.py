"""The tools every member can be given, before the team and studio add theirs."""

from __future__ import annotations

from pathlib import Path

from aos.adapters.execution import desktop_tools, repo_tools, system_tools, web_tools
from aos.adapters.execution.filesystem import ListFiles, ReadFile
from aos.adapters.execution.shell_tools import RunCommand, WriteFile
from aos.adapters.execution.work_tools import CreateTask
from aos.adapters.system.settings import Settings
from aos.app.work.capture import TaskCapture
from aos.common import paths
from aos.entrypoints.service.browser_wiring import screen_tools
from aos.entrypoints.service.desktop_wiring import desktop_tools_for
from aos.ports.execution import Tool


def tool_roots(settings: Settings) -> tuple[Path, ...]:
    """The project always, plus whichever configured folders really exist."""
    extra = [Path(r).resolve() for r in settings.access.roots if Path(r).is_dir()]
    return tuple(dict.fromkeys([paths.project_root().resolve(), *extra]))


def screenshots_dir(settings: Settings) -> Path:
    """Where system.screenshot saves."""
    return paths.data_dir(settings.environment) / "screens"


def base_tools(settings: Settings, capture: TaskCapture) -> dict[str, Tool]:
    roots = tool_roots(settings)
    home = roots[0]
    repos = {k: Path(v) for k, v in settings.access.repos.items() if Path(v).is_dir()}
    shots = screenshots_dir(settings)
    found: list[Tool] = [
        ReadFile(roots),
        ListFiles(roots),
        WriteFile(roots),
        CreateTask(capture),
        RunCommand(home),
        web_tools.WebFetch(),
        system_tools.PowerShell(home),
        system_tools.SystemInfo(),
        system_tools.Processes(),
        system_tools.KillProcess(),
        desktop_tools.OpenThing(roots),
        desktop_tools.Screenshot(shots),
        desktop_tools.Power(),
        desktop_tools.Notify(),
        desktop_tools.Clipboard(),
        repo_tools.RepoStatus(repos),
        repo_tools.RepoRead(repos),
        repo_tools.RepoSearch(repos),
        repo_tools.RepoDiff(repos),
        repo_tools.RepoCommit(repos),
        repo_tools.RepoPush(repos),
        repo_tools.RepoPullRequest(repos),
        repo_tools.RepoIssue(repos),
        repo_tools.RepoRun(repos),
    ]
    return (
        {tool.name: tool for tool in found}
        | desktop_tools_for(settings.agent_name)
        | screen_tools(settings, roots)
    )
