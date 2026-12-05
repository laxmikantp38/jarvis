"""Wiring of the team meeting: its state file, a way to his phone, the project divisions."""

from __future__ import annotations

from collections.abc import Callable

from aos.adapters.persistence.sqlite.work_repository import SqliteProjectRepository
from aos.adapters.system.settings import Settings
from aos.app.events.bus import EventBus
from aos.app.meeting.meeting import Meetings
from aos.app.team.team import Team
from aos.common import paths
from aos.common.timeutil import utc_now


def build_meetings(
    settings: Settings,
    team: Team,
    bus: EventBus,
    projects: SqliteProjectRepository,
    notify: Callable[[str, str, tuple[str, ...]], None],
) -> Meetings:
    return Meetings(
        team=team,
        path=paths.state_dir(settings.environment) / "meeting.json",
        now=utc_now,
        bus=bus,
        projects=projects.all,
        send=lambda text: notify("meeting", text, ()),
    )
