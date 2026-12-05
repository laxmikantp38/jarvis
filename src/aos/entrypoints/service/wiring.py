"""Composition root: the one place adapters are chosen.

The environment picks the adapter set, not a flag someone might forget, so a
development run cannot reach a real channel.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from aos.adapters.channel.stub import StubChannel
from aos.adapters.channel.telegram_channel import TelegramChannel
from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.notification.rate_limited import RateLimitedChannel, run_later
from aos.adapters.persistence.sqlite.ai_repository import SqliteAiRepository
from aos.adapters.persistence.sqlite.content_pipeline_repository import SqliteContentRepository
from aos.adapters.persistence.sqlite.content_repository import (
    SqliteDailyCheckLog,
    SqliteFootageRepository,
)
from aos.adapters.persistence.sqlite.conversation_repository import SqliteConversationRepository
from aos.adapters.persistence.sqlite.engine import create_sqlite_engine, session_factory
from aos.adapters.persistence.sqlite.execution_repository import (
    SqliteActionLog,
    SqliteApprovalRepository,
)
from aos.adapters.persistence.sqlite.finance_repository import (
    SqliteExpenseRepository,
    SqliteGoalRepository,
    SqliteRevenueRepository,
)
from aos.adapters.persistence.sqlite.inbound_repository import SqliteInboundRepository
from aos.adapters.persistence.sqlite.judgement_repository import (
    SqliteDecisionRepository,
    SqliteExperimentRepository,
)
from aos.adapters.persistence.sqlite.studio_repository import (
    SqliteAssetRepository,
    SqliteJobRepository,
    SqlitePlanRepository,
)
from aos.adapters.persistence.sqlite.trigger_repository import SqliteTriggerRepository
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.adapters.persistence.sqlite.work_repository import (
    SqliteEventStore,
    SqliteProjectMemoryRepository,
    SqliteProjectRepository,
    SqliteSocialAccountRepository,
    SqliteTaskRepository,
    SqliteUserFactRepository,
)
from aos.adapters.system.file_heartbeat import FileHeartbeat
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.adapters.system.system_clock import SystemClock
from aos.app.activity.timeline import Timeline
from aos.app.agent.loop import Agent
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder, UsageService
from aos.app.briefing.commute import CommuteBriefing
from aos.app.content.footage_watch import FootageWatch
from aos.app.context.modes import Modes
from aos.app.deciding.advisor import Advisor
from aos.app.events.bus import EventBus
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.feedback.service import FeedbackService
from aos.app.finance.goals import Goals
from aos.app.finance.ledger import Ledger
from aos.app.intake.commute_commands import CommuteCommands
from aos.app.intake.content_commands import ContentCommands
from aos.app.intake.deciding_commands import DecidingCommands
from aos.app.intake.execution_commands import ExecutionCommands
from aos.app.intake.judgement_commands import JudgementCommands
from aos.app.intake.model_command import ModelCommand
from aos.app.intake.money_commands import MoneyCommands
from aos.app.intake.router import Intake
from aos.app.intake.slash import recent_videos
from aos.app.marketing.autopilot import Autopilot
from aos.app.marketing.destinations import PublishGuard, sync_connected
from aos.app.marketing.post_snapshot import TOOL as PUBLISH
from aos.app.marketing.post_snapshot import PostSnapshots, open_publish_approvals
from aos.app.marketing.studio import Studio
from aos.app.marketing.tools import studio_tools
from aos.app.meeting.meeting import Meetings
from aos.app.review.weekly import WeeklyReview
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import Waking
from aos.app.system.actions import SystemActions
from aos.app.system.health import HealthService
from aos.app.system.lifecycle import Lifecycle
from aos.app.system.loop import TickLoop
from aos.app.system.state import SystemState
from aos.app.system.watchdog import Watchdog
from aos.app.team.team import Team, current_job
from aos.app.work.capture import TaskCapture
from aos.app.work.project_memory import ProjectMemory
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.team.members import roster
from aos.entrypoints.service.ai_wiring import build_ai_registry
from aos.entrypoints.service.event_wiring import activity_timeline, approval_announcer, event_bus
from aos.entrypoints.service.feedback_wiring import build_feedback, feedback_commands
from aos.entrypoints.service.media_wiring import Media, build_media
from aos.entrypoints.service.meeting_wiring import build_meetings
from aos.entrypoints.service.notify_wiring import TeamNotify
from aos.entrypoints.service.scope_wiring import scoped_file_tools, site_tools
from aos.entrypoints.service.spoken_wiring import spoken_delivery
from aos.entrypoints.service.system_wiring import build_always_on, switched_off
from aos.entrypoints.service.team_tools_wiring import routine_tools_for, team_and_memory_tools
from aos.entrypoints.service.team_wiring import (
    ELEVENLABS_KEY,
    NVIDIA_KEY,
    build_studio,
    build_team,
    model_talk,
    refresh,
    secret,
)
from aos.entrypoints.service.tool_wiring import base_tools
from aos.entrypoints.service.voice_wiring import VoiceLive
from aos.ports.channel import Channel
from aos.ports.execution import Tool
from aos.ports.persistence.inbound import InboundRepository

log = logging.getLogger(__name__)

TELEGRAM_TOKEN = "telegram_token"  # noqa: S105 - the lookup name, not a secret


@dataclass(frozen=True)
class Runtime:
    settings: Settings
    clock: SystemClock
    zone: ZoneInfo
    heartbeat: FileHeartbeat
    triggers: SqliteTriggerRepository
    footage: SqliteFootageRepository
    projects: SqliteProjectRepository
    social_accounts: SqliteSocialAccountRepository
    project_memory: ProjectMemory
    tasks: SqliteTaskRepository
    events: SqliteEventStore
    facts: SqliteUserFactRepository
    goals: SqliteGoalRepository
    ledger: Ledger
    goal_engine: Goals
    channels: list[Channel]
    notifier: ChannelNotifier
    advisor: Advisor
    modes: Modes
    briefing: CommuteBriefing
    reels: SqliteContentRepository
    decisions: SqliteDecisionRepository
    experiments: SqliteExperimentRepository
    review: WeeklyReview
    executor: Executor
    agent: Agent | None
    team: Team
    bus: EventBus
    ai: AiRegistry
    usage: UsageService
    studio: Studio
    media: Media
    autopilot: Autopilot
    waking: Waking
    scheduler: Scheduler
    footage_watch: FootageWatch
    intake: Intake
    meetings: Meetings
    system: SystemActions
    health: HealthService
    watchdog: Watchdog
    lifecycle: Lifecycle
    loop: TickLoop
    inbound: InboundRepository
    feedback: FeedbackService
    activity: Timeline
    voice_live: VoiceLive = field(default_factory=VoiceLive)


def _channels_for(settings: Settings, media: Media | None = None) -> list[Channel]:
    """Ordered by preference. The last one always works, so nothing is lost."""
    console = StubChannel("console")

    if not settings.is_live:
        # Not a policy check that could be bypassed: in dev the real adapter is
        # never constructed, so there is nothing to accidentally send through.
        return [console]

    if not settings.telegram.usable:
        log.info("telegram not configured; delivering to the console only")
        return [console]

    token = KeyringSecretStore().get(TELEGRAM_TOKEN)
    if not token:
        log.warning(
            "telegram is enabled but no token is stored; run: python run.py --set-secret %s",
            TELEGRAM_TOKEN,
        )
        return [console]

    telegram = TelegramChannel(
        token,
        settings.telegram.chat_id,
        media.voice.transcribe_file if media else None,
        media.voice.voice_note if media else None,
        paths.data_dir(settings.environment) / "media" / "voice",
    )
    limited = RateLimitedChannel(
        telegram, settings.telegram.max_per_minute, time.monotonic, run_later
    )
    return [limited, console]


def _studio_tools(studio: Studio, executor: Executor, teams: list[Team]) -> dict[str, Tool]:
    """The studio's tools; a publish approval pins the exact post (media, caption, where, when)."""
    executor.snapshots[PUBLISH] = PostSnapshots(studio)
    open_approvals = open_publish_approvals(executor.approvals, utc_now)
    return {t.name: t for t in studio_tools(studio, _job_scope(teams), open_approvals)}


def build(settings: Settings, *, eval_mode: bool = False) -> Runtime:
    # eval_mode leaves the job queue alone, so an evaluation can run beside the service.
    zone = settings.zone

    engine = create_sqlite_engine(paths.database_file(settings.environment))
    sessions = session_factory(engine)
    triggers = SqliteTriggerRepository(sessions)
    footage = SqliteFootageRepository(sessions)
    projects = SqliteProjectRepository(sessions)
    social_accounts = SqliteSocialAccountRepository(sessions)
    tasks = SqliteTaskRepository(sessions)
    events = SqliteEventStore(sessions)
    facts = SqliteUserFactRepository(sessions)
    goal_store = SqliteGoalRepository(sessions)
    revenue = SqliteRevenueRepository(sessions)
    expenses = SqliteExpenseRepository(sessions)
    ledger = Ledger(revenue=revenue, expenses=expenses, events=events, now=utc_now)
    goal_engine = Goals(goals=goal_store, revenue=revenue, now=utc_now)
    capture = TaskCapture(projects=projects, tasks=tasks, events=events, now=utc_now)
    advisor = Advisor(tasks=tasks, projects=projects, now=utc_now)
    modes = Modes(facts=facts, zone=zone, now=utc_now)
    reels = SqliteContentRepository(sessions)
    decisions = SqliteDecisionRepository(sessions)
    experiments = SqliteExperimentRepository(sessions)
    review = WeeklyReview(
        advisor=advisor,
        ledger=ledger,
        goals=goal_engine,
        projects=projects,
        tasks=tasks,
        events=events,
        zone=zone,
        now=utc_now,
    )
    briefing = CommuteBriefing(advisor=advisor, goals=goal_engine, zone=zone, now=utc_now)
    tools = base_tools(settings, capture)
    pause = SystemState(paths.state_dir(settings.environment) / "system.json")
    bus = event_bus(sessions, utc_now)
    project_memory = ProjectMemory(projects, SqliteProjectMemoryRepository(sessions), utc_now, bus)
    teams: list[Team] = []
    executor = Executor(
        registry=build_registry(
            trusted_shell=settings.access.trusted_shell,
            auto_publish=settings.marketing.auto_publish,
        ),
        tools=tools,
        approvals=SqliteApprovalRepository(sessions),
        actions=SqliteActionLog(sessions),
        now=utc_now,
        announce=approval_announcer(bus, lambda: teams[0] if teams else None),
    )
    media = build_media(
        settings, lambda: secret(NVIDIA_KEY), lambda: secret(ELEVENLABS_KEY), utc_now
    )
    channels = _channels_for(settings, media)
    notifier = ChannelNotifier(
        channels=channels,
        policy=settings.notifications.as_policy(),
        zone=zone,
        now=utc_now,
        modes=modes,
        workspace_name=lambda key: _workspace_name(projects, key),
        switched_off=switched_off(pause),
        **spoken_delivery(settings, media, bus),
    )
    # Only a live run is allowed to make the machine shriek. In dev the noisy
    # adapter is never constructed, so nothing can do it by accident.
    studio = build_studio(
        settings,
        (SqliteAssetRepository(sessions), SqlitePlanRepository(sessions)),
        utc_now,
        media,
    )
    tools.update(_studio_tools(studio, executor, teams))
    fallback = model_talk(settings)

    def reload_studio() -> str:
        said = refresh(studio, settings)
        sync_connected(social_accounts, projects, studio.publishers)
        return said

    def keys_changed() -> None:
        reload_studio()
        fallback.reset()

    ai = build_ai_registry(SqliteAiRepository(sessions), settings, secret, keys_changed)
    usage_repo = SqliteUsageRepository(sessions)
    team = build_team(
        settings,
        executor,
        SqliteJobRepository(sessions),
        studio,
        _notify(channels),
        ai,
        fallback,
        UsageRecorder(usage_repo, current_job, utc_now),
        bus,
        project_memory.context_for,
        lambda: [p.key for p in projects.all()],
        lambda key: _workspace_name(projects, key),
        paused=lambda: pause.paused,
        conversations=SqliteConversationRepository(sessions),
        recover=not eval_mode,
    )
    teams.append(team)
    studio.guard = PublishGuard(projects, social_accounts, team.member, executor.actions, utc_now)
    tools.update(
        {t.name: t for t in team_and_memory_tools(team, project_memory)}
        | scoped_file_tools(settings, tools, projects, team, _job_scope(teams))
        | site_tools(settings, projects, team, _job_scope(teams))
    )
    always_on = build_always_on(
        settings=settings,
        state=pause,
        team=team,
        triggers=triggers,
        notifier=notifier,
        bus=bus,
        events=events,
        sessions=sessions,
        usage_repo=usage_repo,
        ai=ai,
        channels=channels,
    )

    tools.update(
        routine_tools_for(
            triggers=triggers,
            zone=zone,
            now=utc_now,
            waking=always_on.waking,
            scheduler=always_on.scheduler,
            bus=bus,
            executor=executor,
        )
    )
    meetings = build_meetings(settings, team, bus, projects, _notify(channels))
    return Runtime(
        settings=settings,
        inbound=SqliteInboundRepository(sessions),
        feedback=(feedback := build_feedback(sessions, project_memory, utc_now)),
        activity=activity_timeline(sessions),
        clock=SystemClock(zone),
        zone=zone,
        heartbeat=always_on.heartbeat,
        triggers=triggers,
        footage=footage,
        projects=projects,
        social_accounts=social_accounts,
        project_memory=project_memory,
        tasks=tasks,
        events=events,
        facts=facts,
        goals=goal_store,
        ledger=ledger,
        goal_engine=goal_engine,
        channels=channels,
        notifier=notifier,
        advisor=advisor,
        modes=modes,
        briefing=briefing,
        reels=reels,
        decisions=decisions,
        experiments=experiments,
        review=review,
        executor=executor,
        agent=None,
        team=team,
        bus=bus,
        ai=ai,
        usage=UsageService(usage_repo, ai, zone, utc_now),
        studio=studio,
        media=media,
        autopilot=_autopilot(settings, team, projects, lambda: pause.paused),
        waking=always_on.waking,
        scheduler=always_on.scheduler,
        footage_watch=FootageWatch(
            footage=footage,
            checks=SqliteDailyCheckLog(sessions),
            notifier=notifier,
            zone=zone,
            check_at=settings.content.check_time,
            horizon_days=settings.content.horizon_days,
        ),
        intake=Intake(
            triggers=triggers,
            footage=footage,
            projects=projects,
            tasks=tasks,
            capture=capture,
            money=MoneyCommands(ledger=ledger, goals=goal_engine),
            deciding=DecidingCommands(advisor=advisor, zone=zone, now=utc_now),
            execution=ExecutionCommands(executor=executor, zone=zone, now=utc_now),
            commute=CommuteCommands(modes=modes, briefing=briefing),
            reels=ContentCommands(content=reels, footage=footage, zone=zone, now=utc_now),
            judgement=JudgementCommands(
                decisions=decisions, experiments=experiments, zone=zone, now=utc_now
            ),
            review=review,
            waking=always_on.waking,
            agent=None,
            zone=zone,
            agent_name=settings.agent_name,
            horizon_days=settings.content.horizon_days,
            now=utc_now,
            team=team,
            reload=reload_studio,
            videos=lambda: recent_videos(SqliteAssetRepository(sessions)),
            system=always_on.actions,
            meetings=meetings,
            models=ModelCommand(ai, lambda: roster(settings.agent_name), zone, utc_now),
            feedback=feedback_commands(feedback, utc_now),
        ),
        meetings=meetings,
        system=always_on.actions,
        health=always_on.health,
        watchdog=always_on.watchdog,
        lifecycle=always_on.lifecycle,
        loop=always_on.loop,
    )


def _job_scope(teams: list[Team]) -> Callable[[], tuple[str, str]]:
    """The running job's (project, member), read when a tool runs; the team is built later."""

    def scope() -> tuple[str, str]:
        team = teams[0] if teams else None
        job = team.job(current_job()) if team and current_job() else None
        return (job.project, job.member) if job else ("", "")

    return scope


def _workspace_name(projects: SqliteProjectRepository, key: str) -> str:
    found = projects.get(key)
    return found.name if found is not None and found.is_workspace else ""


def _notify(channels: list[Channel]) -> TeamNotify:
    """Team results and approvals; see `TeamNotify`."""
    return TeamNotify(channels)


def _autopilot(
    settings: Settings,
    team: Team,
    projects: SqliteProjectRepository,
    paused: Callable[[], bool] = lambda: False,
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
        workspace_of=lambda brand: next(
            (p.key for p in projects.all() if p.is_workspace and p.brand == brand), ""
        ),
    )
