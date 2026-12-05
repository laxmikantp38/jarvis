"""The publish guard: a post may only go to an account its own workspace owns.

Three rules, checked before anything is sent and in this order:

1. the job must belong to a workspace, and the post must be going to that same workspace;
2. the workspace's division (business or personal) must be the publishing member's division;
3. the account must exist and be connected.

Every refusal is written to the action log with its reason. Nothing is ever published to a
second workspace on the side: cross-posting is a separate decision for him to make.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from uuid import uuid4

from aos.domain.execution.action import Action, Result
from aos.domain.execution.permission import Level
from aos.domain.team.members import Member
from aos.domain.work.project import Project, resolve_key
from aos.domain.work.social import SocialAccount, credential_key
from aos.ports.execution import ActionLog
from aos.ports.persistence.work import ProjectRepository, SocialAccountRepository

log = logging.getLogger(__name__)

TOOL = "marketing.publish"
OWNER = "owner"
"""The member name of a publish he pressed himself in the local interface."""

_by_owner: ContextVar[bool] = ContextVar("publish_by_owner", default=False)


@contextmanager
def as_owner() -> Iterator[None]:
    """Mark publishes made inside as the owner's own click; only the local UI uses this."""
    token = _by_owner.set(True)
    try:
        yield
    finally:
        _by_owner.reset(token)


def owner_is_publishing() -> bool:
    return _by_owner.get()


class PublishGuard:
    def __init__(
        self,
        projects: ProjectRepository,
        accounts: SocialAccountRepository,
        member: Callable[[str], Member | None],
        actions: ActionLog,
        now: Callable[[], datetime],
    ) -> None:
        self._projects = projects
        self._accounts = accounts
        self._member = member
        self._actions = actions
        self._now = now

    def owner_of(self, brand: str) -> Project | None:
        """The workspace that owns a marketing brand, or None."""
        return next((p for p in self._projects.all() if p.brand and p.brand == brand), None)

    def destination(self, brand: str, workspace: str = "") -> str:
        """The workspace a post goes to: always the asset brand's owner, never a free choice."""
        owner = self.owner_of(brand)
        return owner.key if owner else ""

    def account(self, brand: str, platform: str) -> str:
        """The account a post on this platform would land on, as `workspace/handle`, or empty.

        Read-only: for showing and pinning the destination in an approval, never for deciding.
        """
        owner = self.owner_of(brand)
        found = self._accounts.get(owner.key, platform) if owner else None
        return f"{found.workspace}/{found.handle}" if found else ""

    def check(
        self,
        *,
        job_project: str,
        member: str,
        brand: str,
        platform: str,
        workspace: str = "",
    ) -> str | None:
        """Why this post may not go out, or None when it may. A refusal is logged."""
        by_owner = member == OWNER and owner_is_publishing()
        if by_owner:
            job_project = self.destination(brand)
        reason = self._disagreement(brand, workspace) or self._reason(
            job_project, member, self.destination(brand), platform, by_owner=by_owner
        )
        if reason:
            self._log(
                reason,
                {
                    "job_project": job_project,
                    "member": member,
                    "brand": brand,
                    "platform": platform,
                    "workspace": workspace,
                },
            )
        return reason

    def _disagreement(self, brand: str, workspace: str) -> str | None:
        """An explicitly named destination that is not where this asset's brand belongs."""
        owner = self.owner_of(brand)
        named = self._workspace(workspace) if workspace.strip() else None
        if not workspace.strip() or owner is None:
            return None
        if named is None:
            return f"the destination {workspace!r} is not a workspace"
        if named.key == owner.key:
            return None
        return (
            f"this {brand} asset belongs to {owner.name} ({_division(owner)}); "
            f"it cannot go to {named.name} ({_division(named)})"
        )

    def _reason(
        self, job_project: str, member: str, target: str, platform: str, *, by_owner: bool = False
    ) -> str | None:
        mine = self._workspace(job_project)
        if mine is None:
            return "publishing needs a job that belongs to a workspace; this one has none"
        there = self._workspace(target)
        if there is None:
            return f"the destination {target or 'unknown'!r} is not a workspace"
        if there.key != mine.key:
            return (
                f"a {mine.name} ({_division(mine)}) job cannot publish to "
                f"{there.name} ({_division(there)}): cross-workspace publishing is refused"
            )
        who = None if by_owner else self._member(member)
        wanted = who.division if who else None
        if not by_owner and (wanted is None or wanted != mine.division):
            have = wanted.value if wanted else "no"
            return (
                f"{who.name if who else member or 'this member'} works in the {have} division; "
                f"{mine.name} is {_division(mine)}, so they may not publish there"
            )
        account = self._accounts.get(mine.key, platform)
        if account is None:
            return f"{mine.name} has no {platform} account registered"
        if not account.connected:
            return f"{mine.name} {platform} ({account.handle}) is not connected yet"
        return None

    def _workspace(self, key: str) -> Project | None:
        found = self._projects.get(resolve_key(key)) if key.strip() else None
        return found if found is not None and found.is_workspace else None

    def _log(self, reason: str, inputs: dict[str, str]) -> None:
        when = self._now()
        self._actions.append(
            Action(
                id=uuid4().hex[:8],
                tool=TOOL,
                level=Level.APPROVAL,
                inputs=inputs,
                started_at=when,
                finished_at=when,
                result=Result.REFUSED,
                fingerprint=f"publish-guard:{uuid4().hex}",
                error=reason,
                stage="publish-guard",
            )
        )
        log.warning("publish refused: %s", reason)


def _division(project: Project) -> str:
    return project.division.value if project.division else "no division"


def sync_connected(
    accounts: SocialAccountRepository,
    projects: ProjectRepository,
    live: Iterable[tuple[str, str]],
) -> None:
    """Mark an account connected exactly when a live publisher exists for it.

    `live` is the (brand, platform) pairs the studio could build a publisher for, which
    needs the token. Each brand is mapped to the workspace that owns it; a configured brand
    whose workspace has no registry row for that platform gets one, so a connected account
    can always publish. A registry entry never claims more than the keychain holds.
    """
    owners = {p.brand: p for p in projects.all() if p.brand and p.is_workspace}
    ready: set[tuple[str, str]] = set()
    missing: list[SocialAccount] = []
    for brand, platform in live:
        owner = owners.get(brand)
        if owner is None:
            continue
        ready.add((owner.key, platform))
        if accounts.get(owner.key, platform) is None:
            missing.append(
                SocialAccount(
                    owner.key,
                    platform,
                    owner.name,
                    owner.site,
                    True,
                    credential_key(brand, platform),
                )
            )
    if missing:
        accounts.add_missing(missing)
    for account in accounts.all():
        connected = (account.workspace, account.platform) in ready
        if connected != account.connected:
            accounts.set_connected(account.workspace, account.platform, connected=connected)
