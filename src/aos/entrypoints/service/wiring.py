"""Composition root: the one place adapters are chosen.

The environment picks the adapter set, not a flag someone might forget, so a
development run cannot reach a real channel.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo

from aos.adapters.notification.channel_notifier import ChannelNotifier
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
from aos.adapters.persistence.sqlite.member_state_repository import SqliteMemberStateRepository
from aos.adapters.persistence.sqlite.studio_repository import (
    SqliteAssetRepository,
    SqliteJobRepository,
    SqlitePlanRepository,
)
from aos.adapters.persistence.sqlite.trigger_repository import SqliteTriggerRepository
from aos.adapters.persistence.sqlite.work_repository import (
    SqliteEventStore,
    SqliteProjectMemoryRepository,
    SqliteProjectRepository,
    SqliteSocialAccountRepository,
    SqliteTaskRepository,
    SqliteUserFactRepository,
)
from aos.adapters.system.file_heartbeat import FileHeartbeat
from aos.adapters.system.settings import Settings
from aos.adapters.system.system_clock import SystemClock
from aos.app.activity.timeline import Timeline
from aos.app.agent.loop import Agent
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder, UsageService
from aos.app.briefing.commute import CommuteBriefing
from aos.app.computer.control import ComputerControl
from aos.app.content.footage_watch import FootageWatch
from aos.app.context.modes import Modes
from aos.app.deciding.advisor import Advisor
from aos.app.events.bus import EventBus, announcer
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.feedback.service import FeedbackService
from aos.app.finance.goals import Goals
from aos.app.finance.ledger import Ledger
from aos.app.growth.service import GrowthService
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
from aos.app.marketing.social_health import SocialHealth
from aos.app.marketing.studio import Studio
from aos.app.meeting.meeting import Meetings
from aos.app.notification.escalator import Escalator
from aos.app.review.weekly import WeeklyReview
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import Waking
from aos.app.system.actions import SystemActions
from aos.app.system.health import HealthService
from aos.app.system.lifecycle import Lifecycle
from aos.app.system.loop import TickLoop
from aos.app.system.quit import QuitSwitch
from aos.app.system.role import RoleKeeper
from aos.app.system.state import SystemState
from aos.app.system.talking import Talking
from aos.app.system.watchdog import Watchdog
from aos.app.team.team import Team, current_job
from aos.app.work.capture import TaskCapture
from aos.app.work.project_memory import ProjectMemory
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.team.members import roster_of
from aos.entrypoints.service.ai_wiring import build_ai_registry, build_usage
from aos.entrypoints.service.automation_wiring import Automations, automations_for, quiet
from aos.entrypoints.service.autopilot_wiring import autopilot_of, workspace_of
from aos.entrypoints.service.browser_wiring import hold_screen
from aos.entrypoints.service.call_wiring import member_talk, owner_ring
from aos.entrypoints.service.channel_wiring import account_of, approvals_waiting
from aos.entrypoints.service.channel_wiring import channels_for as _channels_for
from aos.entrypoints.service.computer_wiring import with_computer
from aos.entrypoints.service.device_wiring import Devices
from aos.entrypoints.service.event_wiring import activity_timeline, approval_announcer, event_bus
from aos.entrypoints.service.feedback_wiring import build_feedback, feedback_commands
from aos.entrypoints.service.growth_wiring import attach_growth
from aos.entrypoints.service.insight_wiring import with_insights
from aos.entrypoints.service.keychain import secret
from aos.entrypoints.service.lead_wiring import LeadRun, attach_lead
from aos.entrypoints.service.live_call_wiring import live_calls
from aos.entrypoints.service.media_wiring import Media, build_media
from aos.entrypoints.service.meeting_wiring import build_meetings
from aos.entrypoints.service.notify_wiring import TeamNotify
from aos.entrypoints.service.post_wiring import PostFlow, attach_posts, publish_tools
from aos.entrypoints.service.role_wiring import build_role, gated
from aos.entrypoints.service.scope_wiring import (
    job_scope,
    scoped_file_tools,
    send_file_tools,
    site_tools,
)
from aos.entrypoints.service.social_wiring import attach_social, health_alert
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
)
from aos.entrypoints.service.tool_wiring import base_tools
from aos.entrypoints.service.talking_wiring import talking_of, voice_of
from aos.entrypoints.service.voice_wiring import VoiceLive
from aos.ports.channel import Channel
from aos.ports.persistence.inbound import InboundRepository

log = logging.getLogger(__name__)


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
    role: RoleKeeper
    footage_watch: FootageWatch
    intake: Intake
    meetings: Meetings
    system: SystemActions
    health: HealthService
    watchdog: Watchdog
    lifecycle: Lifecycle
    loop: TickLoop
    escalation: Escalator
    inbound: InboundRepository
    feedback: FeedbackService
    activity: Timeline
    voice_live: VoiceLive = field(default_factory=VoiceLive)
    talking: Talking = field(default_factory=Talking)
    automations: Automations | None = None
    quit: QuitSwitch | None = None
    social_health: SocialHealth | None = None
    posts: PostFlow | None = None
    growth: GrowthService | None = None
    lead: LeadRun | None = None
    computer: ComputerControl | None = None
    devices: Devices | None = None


def build(settings: Settings, *, eval_mode: bool = False, service: bool = False) -> Runtime:
    # eval_mode leaves the job queue alone, so an evaluation can run beside the service.
    zone = settings.zone

    sessions = session_factory(create_sqlite_engine(paths.database_file(settings.environment)))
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
    role = build_role(settings, bus, service=service)  # which computer is the main one
    hold_screen(executor, role, pause)  # the browser waits on standby and while off
    channels = gated(_channels_for(settings, media, approvals_waiting(executor), role), role)
    notifier = ChannelNotifier(
        channels=[c for c in channels if c is not account_of(channels)],
        account=account_of(channels),
        policy=settings.notifications.as_policy(),
        zone=zone,
        now=utc_now,
        modes=modes,
        workspace_name=lambda key: _workspace_name(projects, key),
        switched_off=switched_off(pause),
        standby=role.refusal,
        **spoken_delivery(settings, media, bus),
    )
    # Only a live run is allowed to make the machine shriek. In dev the noisy
    # adapter is never constructed, so nothing can do it by accident.
    studio = with_insights(
        build_studio(
            settings,
            (SqliteAssetRepository(sessions), SqlitePlanRepository(sessions)),
            utc_now,
            media,
        ),
        sessions,
        settings,
    )
    tools.update(publish_tools(studio, executor, teams, role))
    fallback = model_talk(settings)

    def reload_studio() -> str:
        said = refresh(studio, settings)
        sync_connected(social_accounts, projects, studio.publishers)
        return said

    def keys_changed() -> None:
        reload_studio()
        fallback.reset()

    ai = build_ai_registry(SqliteAiRepository(sessions), settings, secret, keys_changed)
    usage_repo, budget = build_usage(settings, sessions, ai, notifier, job_scope(teams))
    team = build_team(
        settings,
        executor,
        SqliteJobRepository(sessions),
        studio,
        quiet(TeamNotify(channels), sessions, teams),
        ai,
        fallback,
        UsageRecorder(usage_repo, current_job, utc_now, budget=budget),
        bus,
        project_memory.context_for,
        lambda: [p.key for p in projects.all()],
        lambda key: _workspace_name(projects, key),
        paused=lambda: pause.paused,
        conversations=SqliteConversationRepository(sessions),
        recover=not eval_mode,
        member_states=SqliteMemberStateRepository(sessions),
        holds=lambda job: role.holds(job.created_at),
        role=role,
    )
    teams.append(team)
    studio.guard = PublishGuard(projects, social_accounts, team.member, executor.actions, utc_now)
    tools.update(
        {t.name: t for t in team_and_memory_tools(team, project_memory)}
        | scoped_file_tools(settings, tools, projects, team, job_scope(teams))
        | site_tools(settings, projects, team, job_scope(teams))
        | send_file_tools(settings, projects, channels)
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
        role=role,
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
            ring=owner_ring(  # live "call me" pauses the PC voice, so both share one VoiceLive
                notifier,
                utc_now,
                starts := live_calls(
                    settings, voice_live := voice_of(settings, talking := talking_of(settings)), notifier, announcer(bus), utc_now
                ),
            ),
            speaker=lambda: job_scope(teams)()[1],
        )
        | always_on.tools
    )
    always_on.escalation.talk_as = member_talk(
        notifier,
        starts,
        executor.approvals.get,
        lambda key: (team.member(key).name.split()[0] if team.member(key) else key),
        enabled=settings.telegram_caller.member_calls,
        limit_s=settings.telegram_caller.member_call_seconds,
    )
    return with_computer(
        Runtime(
            posts=(
                posts := attach_posts(
                    settings, studio, executor, sessions, channels, team, (ai, fallback, None)
                )
            ),
            voice_live=voice_live,
            talking=talking,
            role=role,
            social_health=(social := attach_social(settings, studio, sessions, health_alert(channels))),
            quit=QuitSwitch(paths.quit_flag(settings.environment), bus.emit, utc_now),
            settings=settings,
            automations=automations_for(settings, sessions, team, review, tools),
            growth=attach_growth(
                settings, team, executor, tools, pause, notifier,
                briefs=posts.chiku.briefs if posts.chiku is not None else None,
            ),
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
            usage=UsageService(usage_repo, ai, zone, utc_now, budget=budget),
            studio=studio,
            media=media,
            autopilot=(
                autopilot := autopilot_of(
                    settings, team, projects, studio, lambda: pause.paused, social=social
                )
            ),
            lead=attach_lead(
                settings,
                team,
                studio,
                executor,
                autopilot,
                lambda: workspace_of(projects, autopilot.brands[0] if autopilot.brands else ""),
                lambda: pause.paused,
                notifier,
            ),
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
                talking=talking,
                meetings=(meetings := build_meetings(settings, team, bus, projects, TeamNotify(channels))),
                models=ModelCommand(ai, lambda: roster_of(settings), zone, utc_now),
                feedback=feedback_commands(feedback, utc_now),
                posts=posts.commands,
            ),
            meetings=meetings,
            system=always_on.actions,
            health=always_on.health,
            watchdog=always_on.watchdog,
            lifecycle=always_on.lifecycle,
            loop=always_on.loop,
            escalation=always_on.escalation,
        )
    )


def _workspace_name(projects: SqliteProjectRepository, key: str) -> str:
    found = projects.get(key)
    return found.name if found is not None and found.is_workspace else ""
