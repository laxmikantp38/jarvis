"""Composition for the division rule on file access, and the workspace-scoped site tools."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from aos.adapters.persistence.sqlite.work_repository import SqliteProjectRepository
from aos.adapters.system.settings import Settings
from aos.adapters.web.site_audit import FileAuditStore, SiteAuditor
from aos.app.execution.site_tools import SiteAudit, SiteCompare
from aos.app.team.file_scope import FileScope, ScopedFiles
from aos.app.team.team import Team
from aos.common import paths
from aos.domain.work.project import Division
from aos.ports.execution import Tool


def scoped_file_tools(
    settings: Settings,
    tools: dict[str, Tool],
    projects: SqliteProjectRepository,
    team: Team,
    scope: Callable[[], tuple[str, str]],
) -> dict[str, Tool]:
    """The file tools again, each checking the running member's division before it acts."""
    business_keys = {p.key for p in projects.all() if p.division is Division.BUSINESS}
    business = [Path(v) for k, v in settings.access.repos.items() if k in business_keys]
    marketing = paths.data_dir(settings.environment) / "marketing"
    business += [marketing / b.key for b in settings.marketing.brands]
    personal: list[Path] = []
    for key, space in settings.workspaces.items():
        found = projects.get(key)
        if found is not None and found.division is Division.PERSONAL:
            personal += [Path(f) for f in space.folders]
    home = paths.project_root().resolve()
    folders = FileScope(
        business=tuple(p.resolve() for p in business),
        personal=tuple(p.resolve() for p in personal),
    )
    return {
        name: ScopedFiles(tools[name], scope, team.member, folders, home)
        for name in ("files.read", "files.list", "files.write")
        if name in tools
    }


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
