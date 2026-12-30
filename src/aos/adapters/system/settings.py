"""Configuration: a TOML file on disk, overridable by AOS_ environment variables.

The assistant's name lives here as configuration and nowhere in source (AD-9).
Secrets are deliberately absent — those come from the credential store.
"""

from __future__ import annotations

from datetime import date, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import (
    BaseSettings,
    InitSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    TomlConfigSettingsSource,
)

from aos.adapters.system.browser_settings import BrowserSettings
from aos.adapters.system.computer_settings import ComputerSettings
from aos.adapters.system.device_settings import DevicesSettings
from aos.adapters.system.growth_settings import GrowthSettings
from aos.adapters.system.identity_settings import IdentitySettings
from aos.adapters.system.learning_settings import LearningSettings
from aos.adapters.system.marketing_settings import (  # noqa: F401
    MAX_REELS,
    MIN_REELS,
    BrandSettings,
    MarketingSettings,
)
from aos.adapters.system.voice_app_settings import (
    VoiceAppSettings as VoiceAppSettings,  # noqa: PLC0414
)
from aos.common import paths
from aos.common.assistant_name import assistant_name
from aos.domain.finance.money import Money
from aos.domain.notification.policy import NotificationPolicy, TimeWindow
from aos.domain.voice import pronounce

Environment = Literal["dev", "live"]


class LoggingSettings(BaseModel):
    level: str = "INFO"
    json_file: bool = True
    # Daily log files older than this are deleted.
    keep_days: int = Field(default=7, ge=1)


class NotificationSettings(BaseModel):
    daily_budget: int = Field(default=12, ge=1)
    quiet_hours: str = ""
    blackouts: list[str] = Field(default_factory=list)

    def as_policy(self) -> NotificationPolicy:
        return NotificationPolicy(
            daily_budget=self.daily_budget,
            quiet_hours=TimeWindow.parse(self.quiet_hours) if self.quiet_hours else None,
            blackouts=tuple(TimeWindow.parse(w) for w in self.blackouts),
        )

    @field_validator("quiet_hours")
    @classmethod
    def parseable_window(cls, value: str) -> str:
        if value:
            TimeWindow.parse(value)  # fail at startup, not at 06:00
        return value

    @field_validator("blackouts")
    @classmethod
    def parseable_windows(cls, value: list[str]) -> list[str]:
        for window in value:
            TimeWindow.parse(window)
        return value


class GoalSettings(BaseModel):
    """The headline target, as configuration. Nothing in source names it."""

    target: str = ""
    start: str = ""
    deadline: str = ""

    @property
    def target_money(self) -> Money | None:
        return Money.of(self.target) if self.target else None

    @property
    def start_date(self) -> date:
        return date.fromisoformat(self.start) if self.start else date.today()

    @property
    def deadline_date(self) -> date:
        if self.deadline:
            return date.fromisoformat(self.deadline)
        return self.start_date + timedelta(days=180)


class ContentSettings(BaseModel):
    check_at: str = "10:00"
    horizon_days: int = Field(default=2, ge=1)

    @property
    def check_time(self) -> time:
        return time.fromisoformat(self.check_at)

    @field_validator("check_at")
    @classmethod
    def parseable_time(cls, value: str) -> str:
        try:
            time.fromisoformat(value)
        except ValueError as exc:
            msg = f"expected a time like '10:00', got {value!r}"
            raise ValueError(msg) from exc
        return value


class ServerSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8420

    @field_validator("host")
    @classmethod
    def loopback_only(cls, value: str) -> str:
        """AD-5: the local host never accepts an inbound connection."""
        if value not in {"127.0.0.1", "localhost", "::1"}:
            msg = f"server.host must be loopback, got {value!r} (AD-5)"
            raise ValueError(msg)
        return value


class TelegramSettings(BaseModel):
    enabled: bool = False
    chat_id: str = ""
    owner_user_id: str = ""
    """His own Telegram user id; only his messages and taps count. Empty uses chat_id,
    which is his user id in a private chat with the bot."""
    max_per_minute: int = Field(default=20, ge=1)
    """Messages to the chat per minute; the rest are folded into one digest."""
    voice_messages: bool = True
    """Alarms marked deliver=voice (or a call that cannot ring) go as spoken voice notes."""
    sender: Literal["account", "bot"] = "account"
    """Who sends approvals, escalation reminders and important messages: the assistant's own
    account (from `[telegram_caller]`, replies by id), or the bot. The bot stays the fallback
    and keeps everything else either way."""

    @property
    def usable(self) -> bool:
        """Enabled is an intent; usable is whether it can actually deliver."""
        return self.enabled and bool(self.chat_id)


class TelegramCallerSettings(BaseModel):
    """Real Telegram calls for reminders, from the assistant's own user account.

    Its api id, api hash and session live in the OS keychain only (`run.py telegram-login`).
    """

    enabled: bool = False
    call_target: str = ""
    """The owner's Telegram username: the only account it ever calls."""
    max_per_hour: int = Field(default=6, ge=1)
    max_per_day: int = Field(default=30, ge=1)
    ring_seconds: int = Field(default=30, ge=10, le=120)
    retry_after_min: int = Field(default=5, ge=1, le=60)
    member_calls: bool = True
    """An unanswered plan or growth-idea approval of Zara's is rung as Zara, live."""
    member_call_seconds: int = Field(default=180, ge=60, le=600)
    """The longest such a call runs (the assistant's own calls keep their 15 minutes)."""


class EscalationSettings(BaseModel):
    """Important approvals and jobs: reminders, then calls, then it stops."""

    enabled: bool = True
    reminder_gap_min: int = Field(default=5, ge=1, le=240)
    reminders: int = Field(default=3, ge=1, le=10)
    """Including the first, which is the approval card or the job's report itself."""
    calls: int = Field(default=3, ge=0, le=3)
    call_gap_min: int = Field(default=5, ge=1, le=240)


class BudgetSettings(BaseModel):
    """Money limits on model calls. The limits themselves are set on the AI Control Center."""

    free_only: bool = False
    """Only models priced at zero; a model with no price counts as paid. The owner's switch on
    the Budgets tab, once used, is kept in the state folder and wins over this value."""


class ModelSettings(BaseModel):
    """Which hosted model does the thinking, and how hard it thinks.

    `provider` picks the adapter; `model` is that provider's model id. Web
    search only exists on Claude.
    """

    provider: Literal["claude", "nvidia"] = "claude"
    model: str = "claude-opus-5-5"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    web_search: bool = True
    max_steps: int = Field(default=30, ge=1, le=100)
    working_tokens: int = Field(default=24000, ge=4000)
    """The most a prompt may grow to (estimated); a model's real limit can only lower it."""
    reserve_tokens: int = Field(default=4000, ge=0)
    """Room kept free for the answer."""
    result_cap_chars: int = Field(default=10000, ge=1000)
    """The most characters of one tool result kept when it arrives (head and tail)."""
    breaker_failures: int = Field(default=3, ge=1, le=20)
    """Failures or timeouts within the window that make a model cool down."""
    breaker_window_min: int = Field(default=15, ge=1, le=240)
    breaker_cooldown_min: int = Field(default=10, ge=1, le=240)


class AccessSettings(BaseModel):
    """How much of this machine the team may touch.

    `roots` widens file access beyond the project. `trusted_shell` drops the
    shell and the machine-control tools to L1, so they run without a tap on
    the phone; it defaults off because that is the one switch that lets a
    model act on the whole machine unattended.
    """

    roots: list[str] = Field(default_factory=lambda: ["D:/projects"])
    repos: dict[str, str] = Field(default_factory=dict)
    trusted_shell: bool = False


class WorkspaceSettings(BaseModel):
    """Per-workspace settings, as `[workspaces.<key>]`."""

    folders: list[str] = Field(default_factory=list)
    """Folders that workspace's work may read. Empty means none, the safe default."""


class TeamSettings(BaseModel):
    """How the team treats work that a restart cut short."""

    auto_retry_attempts: int = Field(default=1, ge=0, le=5)
    """Extra attempts a restart-interrupted job gets; 0 leaves it failed."""
    retry_within_hours: int = Field(default=6, ge=0, le=168)
    """A job cut short is retried only while it is younger than this; older ones stay failed."""
    verify_claims: bool = True
    """Check each final reply for an action no tool performed; one corrective turn, then a note."""
    verify_answers: bool = True
    """Have an independent model check substantial answers; one revision if it finds a gap."""
    verify_min_tools: int = Field(default=2, ge=1)
    """An answer is substantial after this many successful tool calls..."""
    verify_min_steps: int = Field(default=4, ge=1)
    """...or this many steps..."""
    verify_min_chars: int = Field(default=700, ge=1)
    """...or a reply of this many characters."""
    route_by_complexity: bool = True
    """Size up each request first: a simple one tries the `task:quick` list first, multi-step
    work is asked for a short plan. False sends every request down the same path."""
    quick_steps: int = Field(default=4, ge=1, le=30)
    """Steps a simple request gets on the quick list; one still working then goes on normally."""
    max_handoff_depth: int = Field(default=4, ge=1, le=10)
    """How many jobs deep a chain of hand-offs between members may go."""
    max_handoffs_per_hour: int = Field(default=20, ge=1, le=200)
    """The most jobs one member may hand to others in an hour, so agents cannot ping-pong."""
    enforce_qa_for_code: bool = True
    """A finished job in which the engineer changed code goes to QA before it is reported:
    a pass marks it verified, a fail reports "QA failed"."""


class TalkingSettings(BaseModel):
    """The owner's talk comes first: the team waits during it and goes on afterwards."""

    pause_team: bool = True
    resume_after_s: float = Field(default=60, ge=10, le=3600)
    """Quiet for this long after the last words means the discussion is over."""
    report_after_s: float = Field(default=5, ge=1, le=60)
    own_process: bool = True
    """The voice in a process of its own, so work can never slow it down."""


class ConversationSettings(BaseModel):
    """How much of the earlier conversation goes into each new run."""

    context_messages: int = Field(default=30, ge=1, le=200)
    """The newest messages put before a request."""
    context_tokens: int = Field(default=6000, ge=200)
    """The most the thread may take of a prompt; the oldest messages go first."""


class VoiceSettings(BaseModel):
    """The assistant's spoken voice: NVIDIA Magpie, one voice per language."""

    hindi_voice: str = "Magpie-Multilingual.HI-IN.Aria"
    english_voice: str = "Magpie-Multilingual.EN-US.Aria"
    rate: float = Field(default=1.0, ge=0.7, le=1.3)
    """Speaking speed; 1.0 is as the voice speaks."""
    spoken_replies: bool = False
    """Whether the command bar reads replies aloud when the owner has not chosen yet."""
    keep_days: int = Field(default=7, ge=1)
    """Generated and received audio is deleted after this many days."""
    elevenlabs_model: str = "eleven_multilingual_v2"
    """The primary voice engine's model; eleven_flash_v2_5 is faster."""
    elevenlabs_english: str = "EXAVITQu4vr4xnSDxMaL"
    """ElevenLabs voice id (Sarah) for English."""
    elevenlabs_hindi: str = "EXAVITQu4vr4xnSDxMaL"
    """The multilingual model speaks Hindi in the same voice."""
    pronounce: dict[str, dict[str, str]] = Field(default_factory=pronounce.seeded)
    """Words said differently from how they are spelt: {word: {en = ..., hi = ...}}."""
    members: dict[str, str] = Field(
        default_factory=lambda: {
            "assistant": "EXAVITQu4vr4xnSDxMaL",  # Sarah
            "engineer": "XrExE9yKIg1WjnnlVkGX",  # Matilda
            "qa": "Xb7hH8MSUJpSbSDYk0k2",  # Alice
            "manager": "FGY2WhTYpPnrIDTdsKH5",  # Laura
            "producer": "cgSgspJ2msm6clMCkdW9",  # Jessica
            "growth": "pFZP5JQG7iQjIQuC4Bku",  # Lily
        }
    )
    """ElevenLabs voice id per team member key, so each answers in their own voice.
    A member left out (and the Chief of Staff) speaks in the saved voice."""


class StudioSettings(BaseModel):
    """Content studio extras."""

    music_folder: str = ""
    """A folder of .mp3/.wav tracks mixed quietly under template videos; empty means none.
    Chiku jobs resolve/pick local tracks only inside this folder (random by type/mood, or exact).
    Env: AOS_STUDIO__MUSIC_FOLDER."""
    chiku_inbox: str = ""
    """Where Chiku bridge jobs land (inbox/<job_id>/job.json + reel-muted.mp4).
    Empty disables the Chiku inbox importer. Env: AOS_STUDIO__CHIKU_INBOX."""
    chiku_outbox: str = ""
    """Where Zara's briefs for Chiku are written (outbox/<job_id>/brief.json; the bridge kit serves
    them). Empty means an `outbox` folder beside the inbox. Env: AOS_STUDIO__CHIKU_OUTBOX."""


class BackupSettings(BaseModel):
    copy_to: str = ""
    """A second folder (ideally cloud-synced, e.g. OneDrive) for a copy of each daily backup."""
    copy_keep_days: int = 14


class SystemSettings(BaseModel):
    """Several computers may run this; only one is the main one (`app/system/role.py`)."""

    role: Literal["auto", "active", "standby"] = "auto"
    """auto: whoever is alone, or takes over. active / standby: fixed, never changed."""


class AppSettings(BaseModel):
    """The desktop app window (`python run.py app`)."""

    window_width: int = Field(default=1600, ge=640, le=7680)
    window_height: int = Field(default=960, ge=480, le=4320)
    zoom: float = Field(default=0.75, ge=0.5, le=2.0)
    """Page zoom in the app window; 0.75 looks like a browser at 75%."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AOS_",
        env_nested_delimiter="__",
        toml_file=paths.config_file(),
        env_file=paths.project_root() / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # The name of the computer it runs on (assistant-names.toml), or ASSISTANT_NAME in .env:
    # never written in source (AD-9).
    agent_name: str = Field(default_factory=assistant_name)
    # Shown in the greeting. AOS_OWNER_NAME in .env; never a real name in source.
    owner_name: str = "Owner"
    environment: Environment = "dev"
    timezone: str = "UTC"

    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    notifications: NotificationSettings = Field(default_factory=NotificationSettings)
    content: ContentSettings = Field(default_factory=ContentSettings)
    goals: GoalSettings = Field(default_factory=GoalSettings)
    server: ServerSettings = Field(default_factory=ServerSettings)
    telegram: TelegramSettings = Field(default_factory=TelegramSettings)
    telegram_caller: TelegramCallerSettings = Field(default_factory=TelegramCallerSettings)
    escalation: EscalationSettings = Field(default_factory=EscalationSettings)
    budget: BudgetSettings = Field(default_factory=BudgetSettings)
    model: ModelSettings = Field(default_factory=ModelSettings)
    access: AccessSettings = Field(default_factory=AccessSettings)
    browser: BrowserSettings = Field(default_factory=BrowserSettings)
    computer: ComputerSettings = Field(default_factory=ComputerSettings)
    devices: DevicesSettings = Field(default_factory=DevicesSettings)
    workspaces: dict[str, WorkspaceSettings] = Field(default_factory=dict)
    marketing: MarketingSettings = Field(default_factory=MarketingSettings)
    team: TeamSettings = Field(default_factory=TeamSettings)
    growth: GrowthSettings = Field(default_factory=GrowthSettings)
    learning: LearningSettings = Field(default_factory=LearningSettings)
    talking: TalkingSettings = Field(default_factory=TalkingSettings)
    conversation: ConversationSettings = Field(default_factory=ConversationSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    studio: StudioSettings = Field(default_factory=StudioSettings)
    backup: BackupSettings = Field(default_factory=BackupSettings)
    voice_app: VoiceAppSettings = Field(default_factory=VoiceAppSettings)
    identity: IdentitySettings = Field(default_factory=IdentitySettings)
    app: AppSettings = Field(default_factory=AppSettings)
    system: SystemSettings = Field(default_factory=SystemSettings)

    @field_validator("timezone")
    @classmethod
    def known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            # ZoneInfoNotFoundError subclasses KeyError, which pydantic will not wrap,
            # so a bad zone would otherwise crash raw instead of reporting as config.
            msg = f"unknown timezone {value!r}"
            raise ValueError(msg) from exc
        return value

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def name_plate(self) -> str:
        """The name as titles show it: the window, its icons, the start-up banner."""
        return self.agent_name.upper()

    @property
    def is_live(self) -> bool:
        return self.environment == "live"

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        # Environment wins over the file, so a service definition can override
        # without editing machine state.
        return (
            init_settings,
            # The machine's own name, before an AOS_AGENT_NAME left over from an older set-up.
            InitSettingsSource(settings_cls, {"agent_name": assistant_name()}),
            env_settings,
            dotenv_settings,
            TomlConfigSettingsSource(settings_cls),
        )


def load_settings() -> Settings:
    return Settings()
