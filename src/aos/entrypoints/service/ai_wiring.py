"""Composition for the AI Control Center: key store, adapters, per-member ladders."""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.model.claude import ClaudeProvider
from aos.adapters.model.nvidia import OpenAICompatibleProvider
from aos.adapters.model.probe import probe
from aos.adapters.persistence.sqlite.budget_repository import SqliteBudgetRepository
from aos.adapters.persistence.sqlite.usage_repository import SqliteUsageRepository
from aos.adapters.persistence.sqlite.work_repository import SqliteProjectRepository
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.app.agent.context import budget_for
from aos.app.ai.budget import BudgetGate, FreeOnlySwitch
from aos.app.ai.health import MINUTE, ModelHealthTracker
from aos.app.ai.ladder import Build, Converser, ModelLadder, Talk
from aos.app.ai.registry import AiRegistry
from aos.app.ai.retired import RetiredModels
from aos.app.ai.usage import UsageRecorder
from aos.app.eval.forced import ForcedLadder, ModelTalk
from aos.app.review.answer_check import Rules, Verifier
from aos.common import paths
from aos.common.logging_setup import register_secret
from aos.domain.ai.budget import Budget, Scope
from aos.domain.ai.registry import VERIFY_LIST, Kind, ModelEntry, Provider
from aos.domain.scheduling.trigger import NotificationClass
from aos.domain.team.members import roster_of
from aos.ports.notification import NotificationRequest, Notifier
from aos.ports.persistence.ai import AiRepository

log = logging.getLogger(__name__)


class SecretKeys:
    """Reads like `secret()` (environment variable first, then the keychain)."""

    def __init__(self, read: Callable[[str], str]) -> None:
        self._read = read
        self._store = KeyringSecretStore()

    def get(self, name: str) -> str:
        return self._read(name)

    def set(self, name: str, value: str) -> None:
        self._store.set(name, value)
        register_secret(value)

    def delete(self, name: str) -> None:
        self._store.delete(name)

    def env_var(self, name: str) -> str:
        return name.upper() if os.environ.get(name.upper(), "").strip() else ""


def build_ai_registry(
    repo: AiRepository,
    settings: Settings,
    read_secret: Callable[[str], str],
    on_key_change: Callable[[], object],
) -> AiRegistry:
    registry = AiRegistry(
        repo=repo,
        keys=SecretKeys(read_secret),
        prober=probe,
        members=tuple(m.key for m in roster_of(settings)),
        on_key_change=on_key_change,
    )
    registry.retired = RetiredModels(paths.state_dir(settings.environment) / "retired_models.json")
    try:
        if registry.seed():
            log.info("AI registry seeded with the default providers and models")
        if registry.ensure_voice_provider():
            log.info("AI registry: ElevenLabs added for the voice key")
        if retired := registry.retire_media_providers():
            log.info("AI registry: removed %d retired media rows", retired)
    except Exception:  # the tables may not exist before the first migration
        log.warning("could not seed the AI registry", exc_info=True)
    return registry


def build_usage(
    settings: Settings,
    sessions: sessionmaker[Session],
    registry: AiRegistry,
    notifier: Notifier,
    job_scope: Callable[[], tuple[str, str]],
) -> tuple[SqliteUsageRepository, BudgetGate]:
    """The usage ledger and the one budget gate that reads it."""
    registry.retired.on_new = _retired_notice(notifier)
    return SqliteUsageRepository(sessions), build_budget(
        settings, sessions, registry, notifier, job_scope
    )


def _retired_notice(notifier: Notifier) -> Callable[[Provider, ModelEntry], None]:
    def send(provider: Provider, model: ModelEntry) -> None:
        label = model.label or model.model_id
        notifier.submit(
            NotificationRequest(
                dedupe_key=f"ai-model-retired:{model.ref}",
                title="A model was retired",
                body=f"{provider.name} no longer serves {label}. It is skipped, and the next "
                "model answers. Pick a replacement on the AI Control Center.",
                notification_class=NotificationClass.NORMAL,
                due_at=datetime.now(UTC),
            )
        )

    return send


def build_budget(
    settings: Settings,
    sessions: sessionmaker[Session],
    registry: AiRegistry,
    notifier: Notifier,
    job_scope: Callable[[], tuple[str, str]],
) -> BudgetGate:
    """The one budget gate: limits from the database, free-only from config or the owner."""
    projects = SqliteProjectRepository(sessions)
    names = {m.key: m.name for m in roster_of(settings)}

    def name_of(budget: Budget) -> str:
        key = budget.key
        match budget.scope:
            case Scope.GLOBAL:
                return "All AI use"
            case Scope.PROVIDER:
                return next((p.name for p in registry.providers() if p.id == key), key)
            case Scope.MODEL:
                return next((m.label for m in registry.models() if m.ref == key), "") or key
            case Scope.MEMBER:
                return names.get(key, key)
            case Scope.WORKSPACE:
                found = projects.get(key)
                return found.name if found is not None else key

    switch = FreeOnlySwitch(
        settings.budget.free_only, paths.state_dir(settings.environment) / "budget.json"
    )
    return BudgetGate(
        SqliteBudgetRepository(sessions),
        switch,
        settings.zone,
        lambda: datetime.now(UTC),
        notifier=notifier,
        workspace=lambda: job_scope()[0],
        name_of=name_of,
    )


def adapter_builder(settings: Settings) -> Build:
    effort = settings.model.effort
    web_search = settings.model.web_search

    def build(provider: Provider, model: ModelEntry, key: str) -> Converser:
        if provider.kind is Kind.ANTHROPIC:
            return ClaudeProvider(
                api_key=key, model=model.model_id, effort=effort, web_search=web_search
            )
        return OpenAICompatibleProvider(
            api_key=key,
            model=model.model_id,
            effort=effort,
            base_url=provider.base_url,
            label=provider.id,
            vision=model.sees,
            no_thinking=model.no_thinking,
        )

    return build


def build_health(settings: Settings, recorder: UsageRecorder | None = None) -> ModelHealthTracker:
    """The one health tracker for the process, seeded from the last window of the ledger."""
    model = settings.model
    tracker = ModelHealthTracker(
        failures=model.breaker_failures,
        window_min=model.breaker_window_min,
        cooldown_min=model.breaker_cooldown_min,
        clock=time.time,
    )
    if recorder is not None:
        try:
            since = datetime.now(UTC) - timedelta(seconds=model.breaker_window_min * MINUTE)
            tracker.seed(recorder.recent_attempts(since))
        except Exception:  # the ledger may not exist before the first migration
            log.warning("could not seed model health from the ledger", exc_info=True)
    return tracker


def talk_for_members(  # noqa: PLR0913 - the collaborators, plus two keyword-only options
    settings: Settings,
    registry: AiRegistry,
    fallback: Talk,
    recorder: UsageRecorder | None = None,
    *,
    label: str = "",
    health: ModelHealthTracker | None = None,
) -> Callable[[str], Talk]:
    """Each member's model list. `label` prefixes the member in the usage ledger."""
    build = adapter_builder(settings)
    ladders = {
        m.key: ModelLadder(
            label + m.key, registry, build, fallback, recorder, borrows=m.key, health=health
        )
        for m in roster_of(settings)
    }

    def talk_for(member: str) -> Talk:
        return ladders.get(member) or fallback

    return talk_for


def forced_talk_for(
    settings: Settings, registry: AiRegistry, recorder: UsageRecorder | None = None
) -> ModelTalk:
    """(member, model ref) -> that one model alone, for `eval --model`; ledger rows `eval:`."""
    build = adapter_builder(settings)
    ladders: dict[tuple[str, str], ForcedLadder] = {}

    def talk(member: str, ref: str) -> Talk:
        key = (member, ref)
        if key not in ladders:
            ladders[key] = ForcedLadder("eval:" + member, registry, build, recorder, ref=ref)
        return ladders[key]

    return talk


def member_budget(settings: Settings, registry: AiRegistry) -> Callable[[str], int]:
    """Each member's prompt budget: the smallest real context limit on their list, if any."""

    def budget(member: str) -> int:
        try:
            limits = [rung.model.context_tokens for rung in registry.ladder(member)]
        except Exception:  # no readable list: the working cap alone
            limits = []
        return budget_for(limits, settings.model)

    return budget


def answer_verifier(  # noqa: PLR0913 - the collaborators, plus two keyword-only options
    settings: Settings,
    registry: AiRegistry,
    fallback: Talk,
    recorder: UsageRecorder | None = None,
    *,
    label: str = "",
    health: ModelHealthTracker | None = None,
) -> Verifier:
    """The independent answer check, on the shared `task:verify` list."""
    ladder = ModelLadder(
        label + "verify",
        registry,
        adapter_builder(settings),
        fallback,
        recorder,
        borrows=VERIFY_LIST,
        health=health,
    )
    team = settings.team
    return Verifier(
        ladder.ask, Rules(team.verify_min_tools, team.verify_min_steps, team.verify_min_chars)
    )


SUMMARY_SYSTEM = (
    "You keep a short running memory of a conversation between an owner and his assistant. "
    "Merge the earlier summary with the new messages into one summary of at most 150 words: "
    "decisions made, facts he gave, what is still open, and which workspace each thing is about. "
    "Never include passwords, keys or tokens. Reply with the summary only."
)


def _prose_of(completion_text: str) -> str:
    try:
        blocks = json.loads(completion_text)
    except json.JSONDecodeError:
        return completion_text.strip()
    if not isinstance(blocks, list):
        return completion_text.strip()
    return "\n".join(
        str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text"
    ).strip()


def conversation_summarizer(
    settings: Settings,
    registry: AiRegistry,
    fallback: Talk,
    recorder: UsageRecorder | None = None,
    health: ModelHealthTracker | None = None,
) -> Callable[[str, str, str], str]:
    """Folds new messages into a thread's rolling summary on the cheapest model of its own list.

    A thread is summarised only by its own member's models, so a personal thread stays on
    the personal member's models. Each attempt lands in the usage ledger.
    """
    ladders: dict[str, ModelLadder] = {}

    def summarize(member: str, previous: str, transcript: str) -> str:
        if member not in ladders:
            ladders[member] = ModelLadder(
                "conversation",
                registry,
                adapter_builder(settings),
                fallback,
                recorder,
                borrows=member,
                cheapest_first=True,
                health=health,
            )
        shown = previous or "(none yet)"
        prompt = (
            "Summary so far:"
            + chr(10)
            + shown
            + chr(10) * 2
            + "New messages:"
            + chr(10)
            + transcript
        )
        done = ladders[member]([{"role": "user", "content": prompt}], SUMMARY_SYSTEM, [])
        return _prose_of(done.text)

    return summarize
