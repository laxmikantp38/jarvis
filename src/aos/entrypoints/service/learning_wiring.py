"""Composition for the team learning in free time."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

from aos.adapters.system.settings import Settings
from aos.adapters.web.market_watch import market
from aos.app.growth.day_study import owner_lines
from aos.app.growth.learning import Discussion, Item, Notebook, StudyTime
from aos.app.growth.learning_tools import BringPlan, DiscussIdea, LookAtMarket
from aos.app.growth.reading import unread
from aos.app.growth.study_fields import FIELDS, SHOP
from aos.app.system.presence import presence
from aos.app.team.team import Team, current_job
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.scheduling.trigger import NotificationClass
from aos.domain.team.job import JobStatus
from aos.domain.team.members import CHIEF
from aos.platforms import part
from aos.ports.execution import Tool
from aos.ports.notification import NotificationRequest, Notifier
from aos.ports.web import WebError

log = logging.getLogger(__name__)

PHONE, SCREEN = "telegram", "local-ui"


def free_since(team: Team) -> Callable[[], datetime | None]:
    """When the last job ended; None while one is open that is not waiting on the owner."""
    started = utc_now()

    def read() -> datetime | None:
        if team.running_job_ids():
            return None
        ended = [j.finished_at for j in team.board(20) if j.finished_at is not None]
        return max([started, *ended])

    return read


def attach_learning(
    settings: Settings,
    team: Team,
    tools: dict[str, Tool],
    paused: Callable[[], bool],
    notifier: Notifier | None,
) -> StudyTime:
    plan = settings.learning
    notebook = Notebook(paths.data_dir(settings.environment) / "growth" / SHOP / "learning.json")

    def working() -> str:
        """Whose job is running here."""
        job = team.job(current_job()) if current_job() else None
        return job.member if job is not None else CHIEF

    def name_of(key: str) -> str:
        who = team.member(key)
        return who.name.split()[0] if who else settings.agent_name

    def remember(text: str, channel: str, who: str) -> None:
        """In the conversation, so a reply like "why?" is about this idea: with the Chief of
        Staff, who hears what is said to nobody by name, and with whoever brought it."""
        talk = team.wiring.conversation
        if talk is None:
            return
        for key in dict.fromkeys((CHIEF, who)):
            talk.assistant_said(key, text, channel=channel, project=FIELDS[who].project)

    def on_screen(text: str, who: str) -> None:
        remember(text, SCREEN, who)
        try:
            part("machine").notify(f"{name_of(who)}: an idea", text[:250])
        except OSError:  # it still stands in the chat
            log.warning("the idea could not be shown as a notification", exc_info=True)

    def on_phone(text: str, who: str) -> None:
        if notifier is None:
            on_screen(text, who)
            return
        remember(text, PHONE, who)
        notifier.submit(
            NotificationRequest(
                dedupe_key=f"learning:{uuid4().hex}",
                title="",
                body=text,
                notification_class=NotificationClass.NORMAL,
                due_at=utc_now(),
                project_key=FIELDS[who].project,
            )
        )

    def failed(job_id: str) -> bool:
        job = team.job(job_id)
        return job is not None and job.status is JobStatus.FAILED

    discussion = Discussion(
        notebook, utc_now, settings.zone, at_screen=lambda: presence().state == "desk",
        on_screen=on_screen, on_phone=on_phone, paused=paused, per_day=max(plan.per_day, 1),
        name_of=name_of,
    )  # fmt: skip
    idea = DiscussIdea(discussion, working)

    def look(query: str, who: str) -> dict[str, list[Item]]:
        picked = unread(who, notebook.read().get("links", []))
        try:
            found = market(query, prefer=FIELDS[who].sources if who in FIELDS else ())
        except WebError:
            if not picked:
                raise
            found = {"articles": [], "headlines": [], "videos": []}
        return {**found, "articles": [*picked, *found["articles"]]}

    def talk() -> list[str]:
        kept = team.wiring.conversation
        if kept is None:
            return []
        keys = [m.key for m in team.members]
        return owner_lines(kept.repo.page, keys, utc_now(), settings.zone)

    for tool in (LookAtMarket(look, notebook, working), idea, BringPlan(discussion)):
        tools[tool.name] = tool
    return StudyTime(
        notebook,
        lambda who, brief, title: team.assign(
            who, brief, title=title, project=FIELDS[who].project, priority="low"
        ),
        free_since(team),
        settings.zone,
        window=plan.window,
        members=tuple(m.key for m in team.members),
        per_day=plan.per_day,
        gap=timedelta(minutes=plan.gap_minutes),
        free_for=timedelta(minutes=plan.free_minutes),
        paused=paused,
        enabled=plan.enabled,
        failed=failed,
        night_per_day=plan.night_per_day,
        talk=talk,
    )
