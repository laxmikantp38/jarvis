"""Composition for the division rule on file access, the workspace-scoped site tools, and the
folders `telegram.send_file` may send from."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from aos.adapters.persistence.sqlite.work_repository import SqliteProjectRepository
from aos.adapters.system.settings import Settings
from aos.adapters.web.site_audit import FileAuditStore, SiteAuditor
from aos.app.execution.site_tools import SiteAudit, SiteCompare
from aos.app.notification.send_file_tool import SendFile
from aos.app.team.file_scope import FileScope, ScopedFiles
from aos.app.team.team import Team, current_job
from aos.common import paths
from aos.domain.work.project import Division
from aos.entrypoints.service.channel_wiring import account_of
from aos.entrypoints.service.tool_wiring import screenshots_dir
from aos.ports.channel import ACCOUNT_CHANNEL, Channel
from aos.ports.execution import Tool


def scoped_file_tools(
    settings: Settings,
    tools: dict[str, Tool],
    projects: SqliteProjectRepository,
    team: Team,
    scope: Callable[[], tuple[str, str]],
) -> dict[str, Tool]:
    """The file tools again, each checking the running member's division before it acts."""
    home = paths.project_root().resolve()
    folders = file_scope(settings, projects)
    return {
        name: ScopedFiles(tools[name], scope, team.member, folders, home)
        for name in ("files.read", "files.list", "files.write")
        if name in tools
    }


def file_scope(settings: Settings, projects: SqliteProjectRepository) -> FileScope:
    """The business workspaces' repositories and marketing data, and the personal folders."""
    business_keys = {p.key for p in projects.all() if p.division is Division.BUSINESS}
    business = [Path(v) for k, v in settings.access.repos.items() if k in business_keys]
    marketing = paths.data_dir(settings.environment) / "marketing"
    business += [marketing / b.key for b in settings.marketing.brands]
    personal: list[Path] = []
    for key, space in settings.workspaces.items():
        found = projects.get(key)
        if found is not None and found.division is Division.PERSONAL:
            personal += [Path(f) for f in space.folders]
    return FileScope(
        business=tuple(p.resolve() for p in business),
        personal=tuple(p.resolve() for p in personal),
    )


def send_file_tools(
    settings: Settings, projects: SqliteProjectRepository, channels: list[Channel]
) -> dict[str, Tool]:
    """`telegram.send_file`: from the account (the bot behind it) when it is set up, else the bot.

    It sends only from the marketing data, the screenshots folder, the desktop and the workspace
    folders. A run with no Telegram channel (development) has no sender, so nothing goes.
    """
    scope = file_scope(settings, projects)
    marketing = paths.data_dir(settings.environment) / "marketing"
    places = (marketing, screenshots_dir(settings), Path.home() / "Desktop")
    account = account_of(channels)
    bots = [c for c in channels if c.name != ACCOUNT_CHANNEL and c.reaches_a_real_person]
    found = [getattr(c, "send_file", None) for c in ([account] if account else bots[:1])]
    tool = SendFile(
        senders=tuple(send for send in found if send is not None),
        places=(*(p.resolve() for p in places), *scope.business, *scope.personal),
    )
    return {tool.name: tool}


def site_tools(
    settings: Settings,
    projects: SqliteProjectRepository,
    team: Team,
    scope: Callable[[], tuple[str, str]],
) -> dict[str, Tool]:
    """site.audit and site.compare, saving under data/<env>/sites/<workspace>/."""
    store = FileAuditStore(paths.data_dir(settings.environment) / "sites")

    def may_work(member: str, project: str) -> bool:
        who = team.member(member)
        return who is None or who.may_work_in(project)

    def hosts() -> dict[str, str]:
        return {
            urlsplit(p.site if "://" in p.site else f"https://{p.site}").hostname or "": p.key
            for p in projects.all()
            if p.is_workspace and p.site
        }

    found: list[Tool] = [
        SiteAudit(SiteAuditor(), store, scope, may_work, hosts),
        SiteCompare(store, scope, may_work),
    ]
    return {tool.name: tool for tool in found}


def job_scope(teams: list[Team]) -> Callable[[], tuple[str, str]]:
    """The running job's (project, member), read when a tool runs; the team is built later."""

    def scope() -> tuple[str, str]:
        team = teams[0] if teams else None
        job = team.job(current_job()) if team and current_job() else None
        return (job.project, job.member) if job else ("", "")

    return scope
