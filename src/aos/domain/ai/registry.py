"""Providers, models and who uses which: the records behind the AI Control Center."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

MAX_LADDER = 4
DEFAULT_TIMEOUT_S = 300
MIN_TIMEOUT_S = 10
MAX_TIMEOUT_S = 1800
SHORT_TIMEOUT_S = 45
"""The most a simple request waits on one model while another is left to try."""
DEFAULT_LIST = "default"
VISION_LIST = "task:vision"
VERIFY_LIST = "task:verify"
QUICK_LIST = "task:quick"
"""Tried first for a simple request (complexity level 1), before the employee's own list."""
SHARED_LISTS = (DEFAULT_LIST, VISION_LIST, VERIFY_LIST, QUICK_LIST)
"""List keys in `ai_assignment` that belong to no employee."""
DEFAULT_OVERRIDE_MINUTES = 240
MAX_OVERRIDE_MINUTES = 24 * 60
HISTORY_KEEP = 50
"""Earlier versions kept per model list."""


class Kind(StrEnum):
    OPENAI_COMPATIBLE = "openai-compatible"
    ANTHROPIC = "anthropic"
    ELEVENLABS = "elevenlabs"
    """A voice provider: it has a key and a connection test, and no chat models."""

    @property
    def talks(self) -> bool:
        """Whether this kind of provider can answer chat."""
        return self is not Kind.ELEVENLABS


class Capability(StrEnum):
    CHAT = "chat"
    VISION = "vision"
    IMAGE = "image"
    VIDEO = "video"
    TTS = "tts"
    STT = "stt"
    EMBED = "embed"


class AiError(ValueError):
    """A change to the registry that cannot be made as asked."""


@dataclass(frozen=True, slots=True)
class Provider:
    id: str
    name: str
    kind: Kind
    secret_name: str
    base_url: str = ""
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class ModelEntry:
    provider_id: str
    model_id: str
    label: str
    capabilities: tuple[Capability, ...]
    price_in: float | None = None
    """USD per 1M input tokens."""
    price_out: float | None = None
    """USD per 1M output tokens."""
    enabled: bool = True
    timeout_s: int | None = None
    """Seconds one call may take; None means the default."""
    context_tokens: int | None = None
    """The model's context limit in tokens; None means not recorded."""
    no_thinking: bool = False
    """Send the provider's switch that turns reasoning off (it can eat the whole budget)."""
    verified: dict[str, object] | None = None
    """The last model test: chat, tools, vision, latency_ms, checked_at."""

    @property
    def timeout(self) -> int:
        return self.timeout_s or DEFAULT_TIMEOUT_S

    @property
    def free(self) -> bool:
        """Priced at zero on purpose, which is not the same as unpriced."""
        return self.price_in == 0 and self.price_out == 0

    @property
    def pricing(self) -> str:
        if self.free:
            return "free"
        return "unpriced" if self.price_in is None and self.price_out is None else "priced"

    @property
    def ref(self) -> str:
        return f"{self.provider_id}:{self.model_id}"

    @property
    def sees(self) -> bool:
        return Capability.VISION in self.capabilities

    @property
    def chats(self) -> bool:
        return Capability.CHAT in self.capabilities


@dataclass(frozen=True, slots=True)
class Rung:
    """One step of an employee's ladder."""

    provider: Provider
    model: ModelEntry


@dataclass(frozen=True, slots=True)
class ProbeResult:
    """What a connection test found. Never carries the key."""

    ok: bool
    message: str
    models: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Override:
    """One model put first on an employee's list until `expires_at` (UTC)."""

    member: str
    model_ref: str
    expires_at: datetime
    set_at: datetime


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    """A model list as it was before a change."""

    id: int
    member: str
    refs: tuple[str, ...]
    changed_at: datetime
    source: str
    """"control center", "restore" or "seed"."""
