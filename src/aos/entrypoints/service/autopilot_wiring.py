"""The daily marketing run's wiring: who leads it and what it is given."""

from __future__ import annotations

from collections.abc import Callable

from aos.adapters.persistence.sqlite.work_repository import SqliteProjectRepository
from aos.adapters.system.settings import Settings
from aos.app.marketing.autopilot import Autopilot
from aos.app.marketing.social_health import SocialHealth
from aos.app.marketing.studio import Studio
from aos.app.team.team import Team
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.entrypoints.service.social_wiring import daily_social_checks


def autopilot_of(  # noqa: PLR0913 - the daily run's collaborators
    settings: Settings,
    team: Team,
    projects: SqliteProjectRepository,
    studio: Studio,
    paused: Callable[[], bool] = lambda: False,
    *,
    social: SocialHealth | None = None,
) -> Autopilot:
    marketing = settings.marketing

    def assign(member: str, brief: str, title: str, project: str) -> object:
        return team.assign(member, brief, title=title, origin="telegram", project=project)

    return Autopilot(
        assign=assign,
        brands=tuple(b.key for b in marketing.brands),
        at=marketing.autopilot_time,
        zone=settings.zone,
        marker=paths.state_dir(settings.environment) / "marketing-autopilot",
        posts_per_day=marketing.posts_per_day,
        video_days=tuple(d.lower()[:3] for d in marketing.video_days),
        enabled=marketing.autopilot,
        paused=paused,
        learnings=lambda brand: studio.what_works(brand, refresh=True),
        daily_checks=lambda: daily_social_checks(studio, social),
        workspace_of=lambda brand: workspace_of(projects, brand),
        lead=marketing.lead,
        reels_per_day=marketing.reels_per_day,
        plan_required=marketing.plan_approval,
        ideas_per_day=settings.growth.ideas_per_day,
        plan_max=marketing.plan_max_per_day,
        plan_gap=marketing.plan_gap_minutes,
        now=utc_now,
    )


def workspace_of(projects: SqliteProjectRepository, brand: str) -> str:
    return next((p.key for p in projects.all() if p.is_workspace and p.brand == brand), "")
