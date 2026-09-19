"""Composition root: the one place adapters are chosen.

The environment picks the adapter set, not a flag someone might forget, so a
development run cannot reach a real channel.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from aos.adapters.channel.stub import StubChannel
from aos.adapters.channel.telegram_channel import TelegramChannel
from aos.adapters.execution.filesystem import ListFiles, ReadFile
from aos.adapters.execution.shell_tools import RunCommand, WriteFile
from aos.adapters.execution.work_tools import CreateTask
from aos.adapters.model.claude import ClaudeProvider
from aos.adapters.notification.channel_notifier import ChannelNotifier
from aos.adapters.persistence.sqlite.content_pipeline_repository import SqliteContentRepository
from aos.adapters.persistence.sqlite.content_repository import (
    SqliteDailyCheckLog,
    SqliteFootageRepository,
)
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
from aos.adapters.persistence.sqlite.judgement_repository import (
    SqliteDecisionRepository,
    SqliteExperimentRepository,
)
from aos.adapters.persistence.sqlite.trigger_repository import SqliteTriggerRepository
from aos.adapters.persistence.sqlite.work_repository import (
    SqliteEventStore,
    SqliteProjectRepository,
    SqliteTaskRepository,
    SqliteUserFactRepository,
)
from aos.adapters.system.alarm import SilentAlarm, SystemAlarm
from aos.adapters.system.file_heartbeat import FileHeartbeat
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.adapters.system.system_clock import SystemClock
from aos.app.agent.loop import Agent
from aos.app.briefing.commute import CommuteBriefing
from aos.app.content.footage_watch import FootageWatch
from aos.app.context.modes import Modes
from aos.app.deciding.advisor import Advisor
from aos.app.execution.catalogue import build_registry
from aos.app.execution.executor import Executor
from aos.app.finance.goals import Goals
from aos.app.finance.ledger import Ledger
from aos.app.intake.commute_commands import CommuteCommands
from aos.app.intake.content_commands import ContentCommands
from aos.app.intake.deciding_commands import DecidingCommands
from aos.app.intake.execution_commands import ExecutionCommands
from aos.app.intake.judgement_commands import JudgementCommands
from aos.app.intake.money_commands import MoneyCommands
from aos.app.intake.router import Intake
from aos.app.review.weekly import WeeklyReview
from aos.app.scheduling.scheduler import Scheduler
from aos.app.scheduling.waking import Waking
from aos.app.work.capture import TaskCapture
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.ports.channel import Channel

log = logging.getLogger(__name__)

TELEGRAM_TOKEN = "telegram_token"  # noqa: S105 - the lookup name, not a secret
ANTHROPIC_KEY = "anthropic_api_key"


def _agent_for(executor: Executor, now: Callable[[], datetime]) -> Agent | None:
    """None when no key is stored, so the system runs without one.

    Everything deterministic keeps working; only the "just ask it" path is
    unavailable, and the router says so rather than failing obscurely.
    """
    key = KeyringSecretStore().get(ANTHROPIC_KEY)
    if not key:
        log.info("no model key stored; the agent is unavailable")
        return None

    provider = ClaudeProvider(api_key=key)
    return Agent(executor=executor, talk=provider.converse, now=now)


@dataclass(frozen=True)
class Runtime:
    settings: Settings
    clock: SystemClock
    zone: ZoneInfo
    heartbeat: FileHeartbeat
    triggers: SqliteTriggerRepository
    footage: SqliteFootageRepository
    projects: SqliteProjectRepository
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
    waking: Waking
    scheduler: Scheduler
    footage_watch: FootageWatch
    intake: Intake


def _channels_for(settings: Settings) -> list[Channel]:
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

    return [TelegramChannel(token, settings.telegram.chat_id), console]


def build(settings: Settings) -> Runtime:
    zone = settings.zone
    environment = settings.environment

    engine = create_sqlite_engine(paths.database_file(environment))
    sessions = session_factory(engine)
    triggers = SqliteTriggerRepository(sessions)
    footage = SqliteFootageRepository(sessions)
    projects = SqliteProjectRepository(sessions)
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
    # Confined to the project itself until he says which other trees are fair game.
    roots = (paths.project_root().resolve(),)
    executor = Executor(
        registry=build_registry(),
        tools={
            t.name: t
            for t in (
                ReadFile(roots),
                ListFiles(roots),
                WriteFile(roots),
                CreateTask(capture),
                RunCommand(roots[0]),
            )
        },
        approvals=SqliteApprovalRepository(sessions),
        actions=SqliteActionLog(sessions),
        now=utc_now,
    )
    channels = _channels_for(settings)
    notifier = ChannelNotifier(
        channels=channels,
        policy=settings.notifications.as_policy(),
        zone=zone,
        now=utc_now,
        modes=modes,
    )
    # Only a live run is allowed to make the machine shriek. In dev the noisy
    # adapter is never constructed, so nothing can do it by accident.
    agent = _agent_for(executor, utc_now)
    alarm = SystemAlarm() if settings.is_live else SilentAlarm()
    waking = Waking(notifier=notifier, alarm=alarm, now=utc_now)

    return Runtime(
        settings=settings,
        clock=SystemClock(zone),
        zone=zone,
        heartbeat=FileHeartbeat(paths.state_dir(environment) / "heartbeat"),
        triggers=triggers,
        footage=footage,
        projects=projects,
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
        agent=agent,
        waking=waking,
        scheduler=Scheduler(triggers, notifier, zone, waking),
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
            waking=waking,
            agent=agent,
            zone=zone,
            agent_name=settings.agent_name,
            horizon_days=settings.content.horizon_days,
            now=utc_now,
        ),
    )
