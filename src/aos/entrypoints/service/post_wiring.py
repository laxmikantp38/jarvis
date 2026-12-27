"""Composition for a post's road to his approval: QA gate, the card, its buttons, the schedule.

- `marketing.qa_check` is the QA tool, and the same checks gate every publish approval;
- a publish approval goes to his phone as a card (media, every word, real buttons);
- the publish tool reports each result to his phone;
- scheduled posts are checked from the existing scheduler loop;
- a paid (Higgsfield) version of a video is offered on its own cost card, and made only after
  he taps Approve on it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from aos.adapters.media.chiku_brand import brand_and_mix
from aos.adapters.media.ffmpeg_tools import mean_volume
from aos.adapters.media.ffmpeg_video import mix_local_mp3
from aos.adapters.media.gemini_vision import FallbackVision, GeminiVision
from aos.adapters.media.probe import probe_media
from aos.adapters.media.story_card import story_picture
from aos.adapters.persistence.sqlite.qa_repository import SqliteQaRepository
from aos.adapters.system.keyring_secrets import KeyringSecretStore
from aos.adapters.system.settings import Settings
from aos.app.ai.ladder import ModelLadder, Talk
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder
from aos.app.execution.executor import Executor
from aos.app.growth import plan as plans
from aos.app.intake.post_commands import PostCommands
from aos.app.marketing.chiku.briefs import BriefDesk
from aos.app.marketing.chiku.followups import FollowUps
from aos.app.marketing.chiku.inbox import ChikuInbox
from aos.app.marketing.chiku.media import ReelMaker
from aos.app.marketing.granted_publish import GrantedPublishes
from aos.app.marketing.higgsfield_health import HiggsfieldHealth
from aos.app.marketing.paid_video import PaidVideos
from aos.app.marketing.post_card import TOOL, Card, Cards, Rows, asset_of
from aos.app.marketing.post_report import ReportingPublish
from aos.app.marketing.post_schedule import ScheduledPosts
from aos.app.marketing.post_snapshot import TOOL as PUBLISH
from aos.app.marketing.post_snapshot import PostSnapshots, open_publish_approvals
from aos.app.marketing.qa import PROOF_SYSTEM, QA_CHECK, ContentQa
from aos.app.marketing.studio import Studio
from aos.app.marketing.tools import StudioTool, studio_tools
from aos.app.system.role import RoleKeeper
from aos.app.team.team import Team
from aos.common import paths
from aos.common.timeutil import utc_now
from aos.entrypoints.service import notify_wiring
from aos.entrypoints.service.ai_wiring import _prose_of, adapter_builder
from aos.entrypoints.service.role_wiring import hold_publishing
from aos.entrypoints.service.scope_wiring import job_scope
from aos.entrypoints.service.team_wiring import brand_kit
from aos.ports.channel import Channel
from aos.ports.execution import Tool


@dataclass(frozen=True)
class PostFlow:
    qa: ContentQa
    commands: PostCommands
    schedule: ScheduledPosts
    videos: PaidVideos
    sweep: GrantedPublishes
    chiku: ChikuInbox | None = None


def attach_posts(  # noqa: PLR0913, PLR0917 - the composition root's collaborators
    settings: Settings,
    studio: Studio,
    executor: Executor,
    sessions: sessionmaker[Session],
    channels: list[Channel],
    team: Team,
    models: tuple[AiRegistry, Talk, UsageRecorder | None],
) -> PostFlow:
    qa = ContentQa(
        studio,
        SqliteQaRepository(sessions),
        utc_now,
        probe=probe_media,
        volume=mean_volume,
        proofread=proofreader(settings, models),
    )
    executor.gates[TOOL] = qa.gate
    send = phone(channels)
    executor.tools[QA_CHECK] = StudioTool(QA_CHECK, qa.tool)
    if TOOL in executor.tools:
        executor.tools[TOOL] = ReportingPublish(executor.tools[TOOL], studio, send)
    cards = Cards(studio, qa.current, settings.zone)
    notify_wiring.CARD_MAKERS[:] = [lambda approval_id: card_for(executor, cards, approval_id)]
    notify_wiring.CARD_SENT[:] = [lambda approval_id: queued(executor, studio, approval_id)]
    schedule = ScheduledPosts(studio, send, settings.zone)
    state = paths.state_dir(settings.environment)
    videos = PaidVideos(
        studio,
        executor,
        HiggsfieldHealth(state / "higgsfield-health.json", utc_now),
        send,
        state / "higgsfield-plans.json",
    )
    studio.offers = videos.offer
    commands = PostCommands(
        executor,
        studio,
        qa,
        schedule,
        send,
        utc_now,
        decided=lambda ref, granted: team.decided(ref, granted=granted),
        videos=videos.handle,
    )
    sweep = GrantedPublishes(
        executor,
        studio,
        send,
        utc_now,
        held=lambda ref: team.job_waiting_on(ref) is not None,
        state=state / "granted-publish-sweep.json",
    )
    chiku = None
    inbox = settings.studio.chiku_inbox.strip()
    if inbox:
        raw_music = settings.studio.music_folder.strip()
        music = None
        if raw_music:
            candidate = Path(raw_music)
            music = candidate if candidate.is_absolute() else paths.project_root() / candidate
        chiku = ChikuInbox(
            Path(inbox), studio, executor,
            notify_wiring.TeamNotify(channels).approval, utc_now,
            approval_required=not settings.marketing.auto_publish,
            reels=ReelMaker(music, _chiku_mixer(settings), mean_volume),
            followups=FollowUps(studio, utc_now, story_picture_of),
            briefs=brief_desk(settings, executor, team, Path(inbox)),
            vision=FallbackVision(
                studio.makers.vision, GeminiVision(_gemini_key),
                GeminiVision(_gemini_key, "gemini-3.5-flash-lite")),
            check_screen=True,
        )
    if chiku is not None:
        commands.chiku_approval = chiku.approval_for
    return PostFlow(qa, commands, schedule, videos, sweep, chiku)


def _gemini_key() -> str:
    """Read on each use from the keyring; never stored or logged."""
    return KeyringSecretStore().get("gemini_api_key") or ""


def _chiku_mixer(settings: Settings) -> Callable[[Path, Path, Path, float, float], None]:
    """Chiku reels: GHUMR logo on top, its end card last; music only if the kit is missing."""
    brand = next((b for b in settings.marketing.brands if b.key == "ghumr"), None)
    kit = brand_kit(brand) if brand is not None else None
    if kit is None or kit.logo is None or kit.end_card is None:
        return mix_local_mp3
    return partial(brand_and_mix, logo=kit.logo, end_card=kit.end_card)


def brief_desk(settings: Settings, executor: Executor, team: Team, inbox: Path) -> BriefDesk:
    """Kabir's briefs for Chiku: gated on the day's approved plan, capped by `reels_per_day`."""
    marketing, zone = settings.marketing, settings.zone
    outbox = settings.studio.chiku_outbox.strip()

    def plan_ok() -> bool:
        now = utc_now()
        state = plans.plan_state(
            executor.approvals.recent(100), now.astimezone(zone).date(), zone, now,
            required=marketing.plan_approval and marketing.lead == "growth",
        )
        return state.go

    def seconds(video: Path) -> float | None:
        try:
            return probe_media(video)[2] or None
        except Exception:  # unreadable: the review says so, it never blocks
            return None

    def tell(title: str, text: str) -> None:
        team.assign("growth", text, title=title, origin="telegram", project="ghumr")

    return BriefDesk(
        Path(outbox) if outbox else inbox.parent / "outbox", inbox, utc_now, zone, plan_ok,
        marketing.reels_per_day, seconds, tell,
    )


def story_picture_of(video: Path, out: Path, name: str, price: str, sizes: str) -> Path:
    return story_picture(video, out, name=name, price=price, sizes=sizes)


def card_for(executor: Executor, cards: Cards, approval_id: str) -> Card | None:
    request = executor.approvals.get(approval_id)
    return cards.for_request(request) if request is not None else None


def queued(executor: Executor, studio: Studio, approval_id: str) -> None:
    """The card went out: the post now waits on him (the dashboard's pending count)."""
    request = executor.approvals.get(approval_id)
    asset = studio.assets.get(asset_of(request)) if request else None
    if asset is not None:
        studio.assets.save(asset.queued())


def phone(channels: list[Channel]) -> Callable[[str, Rows], None]:
    """Text with buttons to his phone through the bot; text only where no buttons can go."""
    plain = notify_wiring.TeamNotify(channels)

    def send(text: str, rows: Rows) -> None:
        for channel in channels:
            sender = getattr(channel, "send_card", None)
            if sender is None:
                continue
            result = sender(text, (), rows)
            if result is None or result.delivered:
                return
        plain("approval", text, ())

    return send


def proofreader(
    settings: Settings, models: tuple[AiRegistry, Talk, UsageRecorder | None]
) -> Callable[[str], str]:
    """Spelling and grammar on QA's own model list, cheapest first; strict JSON back."""
    registry, fallback, recorder = models
    ladder = ModelLadder(
        "qa:proofread",
        registry,
        adapter_builder(settings),
        fallback,
        recorder,
        borrows="qa",
        cheapest_first=True,
    )

    def proofread(words: str) -> str:
        done = ladder([{"role": "user", "content": words}], PROOF_SYSTEM, [])
        return _prose_of(done.text)

    return proofread


def publish_tools(
    studio: Studio, executor: Executor, teams: list[Team], role: RoleKeeper
) -> dict[str, Tool]:
    """The studio's tools; a publish approval pins the exact post (media, caption, where, when)."""
    hold_publishing(role, executor, studio)
    executor.snapshots[PUBLISH] = PostSnapshots(studio)
    open_approvals = open_publish_approvals(executor.approvals, utc_now)
    return {t.name: t for t in studio_tools(studio, job_scope(teams), open_approvals)}
