"""Composition for the team and the marketing studio.

Every optional provider is chosen here by whether its credential exists, so the
same build runs tonight with nothing configured and tomorrow with every key in
the keychain - and a missing key removes one provider from a chain rather than
breaking a feature.

Credential names (store with `python run.py --set-secret <name>`, or set an
environment variable of the same name in capitals, e.g. NVIDIA_API_KEY, which
takes priority over the keychain):
    anthropic_api_key        the team's brain, when [model] provider = "claude"
    nvidia_api_key           the team's brain, when [model] provider = "nvidia"
    nvidia_api_key also runs speech, vision and video: one key, no other media provider.
    meta_token_<brand>       Facebook Page token with Instagram publish rights
    youtube_client_id / youtube_client_secret / youtube_refresh_token_<brand>
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aos.adapters.media.compositor import PostCompositor, compose_on
from aos.adapters.media.motion_regions import RegionFinder
from aos.adapters.model.claude import ClaudeProvider
from aos.adapters.model.nvidia import NvidiaProvider
from aos.adapters.model.vision import image_block
from aos.adapters.social import transport
from aos.adapters.social.dry_run import DryRunPublisher
from aos.adapters.social.meta import FacebookPage, Instagram, MetaGraph
from aos.adapters.social.youtube import YouTubeChannel
from aos.adapters.system.settings import BrandSettings, Settings
from aos.adapters.web.fetch import UrlFetcher
from aos.adapters.web.store_catalogue import StoreCatalogue
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder
from aos.app.events.bus import EventBus
from aos.app.execution.executor import Executor
from aos.app.marketing.daily_run import is_lead_job
from aos.app.marketing.results import PostResults
from aos.app.marketing.studio import Brand, Makers, Studio
from aos.app.system.role import RoleKeeper
from aos.app.team.companion import Companion
from aos.app.team.conversation import Conversation
from aos.app.team.team import Notify, Team, Wiring
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.domain.team.job import Job
from aos.domain.team.members import find, roster_of
from aos.entrypoints.service.ai_wiring import (
    answer_verifier,
    build_health,
    conversation_summarizer,
    forced_talk_for,
    member_budget,
    talk_for_members,
)
from aos.entrypoints.service.identity_wiring import team_facts
from aos.entrypoints.service.keychain import secret
from aos.entrypoints.service.media_wiring import Media
from aos.ports.media import BrandKit, SocialPublisher
from aos.ports.model import Completion, ModelUnavailable
from aos.ports.persistence.conversation import ConversationRepository
from aos.ports.persistence.member_state import MemberStateRepository
from aos.ports.persistence.studio import AssetRepository, JobRepository, PlanRepository

log = logging.getLogger(__name__)

ANTHROPIC_KEY = "anthropic_api_key"
NVIDIA_KEY = "nvidia_api_key"
ELEVENLABS_KEY = "elevenlabs_api_key"


class LazyModel:
    """The team's brain, connected the first time it is needed.

    Looked up per call until found, so storing the key in the morning makes
    the team work on the next message - no restart, nothing to remember.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings.model
        self._provider: ClaudeProvider | NvidiaProvider | None = None

    def reset(self) -> None:
        """Forget the connection so the next call reads the keys again."""
        self._provider = None

    @property
    def ready(self) -> bool:
        return self._connect() is not None

    @property
    def ref(self) -> str:
        """`provider:model` as its answers name it, so the budget gate can find its price."""
        model = self._settings
        return f"{'nvidia' if model.provider == 'nvidia' else 'claude'}:{model.model}"

    @property
    def _key_name(self) -> str:
        return NVIDIA_KEY if self._settings.provider == "nvidia" else ANTHROPIC_KEY

    def __call__(
        self,
        messages: list[dict[str, object]],
        system: str = "",
        tools: list[dict[str, object]] | None = None,
    ) -> Completion:
        provider = self._connect()
        if provider is None:
            msg = (
                "no model key is stored yet - add one on the AI Control Center (/ai) "
                f"or run: python run.py --set-secret {self._key_name}"
            )
            raise ModelUnavailable(msg)
        return provider.converse(messages, system, tools)

    def _connect(self) -> ClaudeProvider | NvidiaProvider | None:
        if self._provider is None and (key := secret(self._key_name)):
            model = self._settings
            if model.provider == "nvidia":
                self._provider = NvidiaProvider(api_key=key, model=model.model, effort=model.effort)
            else:
                self._provider = ClaudeProvider(
                    api_key=key,
                    model=model.model,
                    effort=model.effort,
                    web_search=model.web_search,
                )
            log.info("model connected: %s", self._provider.name)
        return self._provider


def model_talk(settings: Settings) -> LazyModel:
    return LazyModel(settings)


def refresh(studio: Studio, settings: Settings) -> str:
    """Pick up social tokens stored since startup. Media keys are read on every call."""
    studio.publishers = _publishers(settings.marketing.brands)
    animator = studio.makers.animator
    video = (
        "AI footage and template videos" if animator and animator.available else "template videos"
    )
    connected = ", ".join(f"{b}/{p}" for b, p in sorted(studio.publishers)) or "no accounts"
    return f"Reloaded. Video: {video}. Social: {connected}."


def brand_kit(brand: BrandSettings) -> BrandKit:
    root = paths.project_root()

    def local(path: str) -> Path | None:
        if not path:
            return None
        found = (root / path) if not Path(path).is_absolute() else Path(path)
        return found if found.exists() else None

    return BrandKit(
        key=brand.key,
        name=brand.name,
        site=brand.site,
        primary=brand.primary,
        secondary=brand.secondary,
        background=brand.background,
        ink=brand.ink,
        logo=local(brand.logo),
        end_card=local(brand.end_card),
        tagline=brand.tagline,
        accent=brand.accent,
    )


def _makers(media: Media) -> Makers:
    return Makers(
        compositor=PostCompositor(RegionFinder(media.vision)),
        overlay=compose_on,
        editor=media.template,
        animator=media.cosmos,
        vision=media.vision,
        motion=media.motion,
        paid=media.higgsfield,
    )


TOKEN_ALARMS: list[Callable[[str, str], None]] = []
"""(brand, Meta's message) on any code 190; the social health watch adds itself here."""
YOUTUBE_ALARMS: list[Callable[[str, str], None]] = []
"""(brand, message) when Google answers invalid_grant; the YouTube health watch is here."""


def _publishers(brands: list[BrandSettings]) -> dict[tuple[str, str], SocialPublisher]:
    """Who posts for each brand. In test mode (the default) a test publisher stands in for
    every account, so nothing is sent; it is built only where a live one could be, so
    "connected" still means the token and ids are really there."""
    found: dict[tuple[str, str], SocialPublisher] = {}
    # The lowest-level stop: with no brand in live mode no call that could post, comment or
    # upload leaves this process, whatever code asks (see adapters/social/transport.py).
    transport.allow_public_writes(any(b.publish_mode == "live" for b in brands))
    for brand in brands:
        test = brand.publish_mode != "live"
        token = secret(f"meta_token_{brand.key}")
        if token and brand.facebook_page_id:
            graph = MetaGraph(brand.facebook_page_id, token, brand.instagram_user_id)
            graph.on_token_error = _token_alarm(brand.key)
            found[(brand.key, "facebook")] = (
                DryRunPublisher("facebook") if test else FacebookPage(graph)
            )
            if brand.instagram_user_id:
                found[(brand.key, "instagram")] = (
                    DryRunPublisher("instagram") if test else Instagram(graph)
                )
        refresh = secret(f"youtube_refresh_token_{brand.key}")
        client, client_secret = secret("youtube_client_id"), secret("youtube_client_secret")
        if brand.youtube and refresh and client and client_secret:
            live = YouTubeChannel(
                client, client_secret, refresh, on_revoked=_alarm(YOUTUBE_ALARMS, brand.key)
            )
            found[(brand.key, "youtube")] = DryRunPublisher("youtube") if test else live
    log.info("social accounts connected: %s", sorted(found) or "none")
    return found


def _token_alarm(brand: str) -> Callable[[str], None]:
    return _alarm(TOKEN_ALARMS, brand)


def _alarm(alarms: list[Callable[[str, str], None]], brand: str) -> Callable[[str], None]:
    def alarm(message: str) -> None:
        for raise_alarm in alarms:
            raise_alarm(brand, message)

    return alarm


def publish_mode(settings: Settings) -> Callable[[str], str]:
    """brand -> "test" or "live", read from config; an unknown brand is test."""

    def mode(brand: str) -> str:
        found = settings.marketing.brand(brand)
        return found.publish_mode if found else "test"

    return mode


def build_studio(
    settings: Settings,
    repositories: tuple[AssetRepository, PlanRepository],
    now: Callable[[], datetime],
    media: Media,
) -> Studio:
    assets, plans = repositories
    fetcher = UrlFetcher()
    root = paths.data_dir(settings.environment) / "marketing"
    root.mkdir(parents=True, exist_ok=True)
    return Studio(
        brands={
            b.key: Brand(brand_kit(b), b.voice, b.audience, tuple(b.hashtags))
            for b in settings.marketing.brands
        },
        catalogue=StoreCatalogue(fetcher, root / ".catalogue"),
        fetcher=fetcher,
        makers=_makers(media),
        assets=assets,
        plans=plans,
        root=root,
        now=now,
        publishers=_publishers(settings.marketing.brands),
        publish_mode=publish_mode(settings),
        results=PostResults(paths.state_dir(settings.environment) / "post-results.json"),
    )


def team_context(settings: Settings, studio: Studio, zone: ZoneInfo) -> Callable[[], str]:
    """What every member should know, recomputed per job so the date is right."""

    def context() -> str:
        local = datetime.now(zone)
        brands = "\n".join(
            f"- {key}: {b.kit.name} ({b.kit.site}). Voice: {b.voice} Audience: {b.audience} "
            f"Hashtags: {' '.join('#' + h for h in b.hashtags)}. Connected: "
            f"{', '.join(studio.platforms_for(key)) or 'no social accounts yet'}."
            for key, b in studio.brands.items()
        )
        animator = studio.makers.animator
        footage = "yes" if animator and animator.available else "no (template videos only)"
        return (
            f"Now: {local:%A %d %B %Y, %H:%M} ({zone.key}).\n"
            f"The owner works a day job (Tue-Sat), runs these stores, and reads on his phone.\n"
            f"Stores:\n{brands}\nAI video footage available: {footage}. "
            "A video made without it is a template video, never described as AI-made. "
            f"Publishing needs his approval: {'no' if settings.marketing.auto_publish else 'yes'}."
        )

    return context


def build_team(  # noqa: PLR0913, PLR0917 - the composition root's one assembly
    settings: Settings,
    executor: Executor,
    jobs: JobRepository,
    studio: Studio,
    notify: Notify,
    ai: AiRegistry,
    fallback: LazyModel,
    recorder: UsageRecorder | None = None,
    events: EventBus | None = None,
    project_context: Callable[[str, str], str] | None = None,
    project_keys: Callable[[], Iterable[str]] | None = None,
    workspace_name: Callable[[str], str] | None = None,
    paused: Callable[[], bool] = lambda: False,
    conversations: ConversationRepository | None = None,
    recover: bool = True,
    member_states: MemberStateRepository | None = None,
    holds: Callable[[Job], bool] = lambda _job: False,
    role: RoleKeeper | None = None,
) -> Team:
    def preview(tool: str, inputs: dict[str, str]) -> str | None:
        if not tool.startswith("marketing.") or "asset_id" not in inputs:
            return None
        asset = studio.assets.get(inputs["asset_id"])
        return str(studio.file_of(asset)) if asset else None

    members = roster_of(settings)
    health = build_health(settings, recorder)
    conversation = (
        Conversation(
            repo=conversations,
            now=utc_now,
            summarize=conversation_summarizer(settings, ai, fallback, recorder, health),
            max_messages=settings.conversation.context_messages,
            max_tokens=settings.conversation.context_tokens,
            names=lambda: {m.key: m.name for m in members},
            visible=lambda key, project: bool(
                (who := find(members, key)) and who.may_work_in(project)
            ),
        )
        if conversations is not None
        else None
    )
    facts = team_facts(settings, role, jobs.recent, members)
    return Team(
        members=members,
        recover=recover,
        wiring=Wiring(
            executor=executor,
            companion=Companion.of(settings.environment),
            facts=facts,
            talk=fallback,
            talk_for=talk_for_members(settings, ai, fallback, recorder, health=health),
            eval_talk_for=talk_for_members(
                settings, ai, fallback, recorder, label="eval:", health=health
            ),
            eval_model_talk=forced_talk_for(settings, ai, recorder),
            now=utc_now,
            jobs=jobs,
            notify=notify,
            see=image_block,
            preview=preview,
            context=team_context(settings, studio, settings.zone),
            budget=member_budget(settings, ai),
            max_steps=settings.model.max_steps,
            step_budget_for=lead_step_budget(settings),
            result_cap=settings.model.result_cap_chars,
            verify_claims=settings.team.verify_claims,
            route_by_complexity=settings.team.route_by_complexity,
            quick_steps=settings.team.quick_steps,
            verifier=answer_verifier(settings, ai, fallback, recorder, health=health)
            if settings.team.verify_answers
            else None,
            eval_verifier=answer_verifier(
                settings, ai, fallback, recorder, label="eval:", health=health
            ),
            zone=settings.zone,
            auto_retry_attempts=settings.team.auto_retry_attempts,
            retry_within_hours=settings.team.retry_within_hours,
            events=events,
            project_context=project_context,
            project_keys=project_keys,
            workspace_name=workspace_name,
            paused=paused,
            holds=holds,
            conversation=conversation,
            member_states=member_states,
            max_handoff_depth=settings.team.max_handoff_depth,
            max_handoffs_per_hour=settings.team.max_handoffs_per_hour,
            enforce_qa_for_code=settings.team.enforce_qa_for_code,
        ),
    )


def lead_step_budget(settings: Settings) -> Callable[[Job], int]:
    """The lead's daily and catch-up jobs get `[marketing] lead_steps`; every other job 0 (default)."""
    marketing = settings.marketing
    lead = "growth" if marketing.lead == "growth" else "manager"

    def steps(job: Job) -> int:
        return marketing.lead_steps if is_lead_job(job.title, job.member, lead) else 0

    return steps
