"""What a first start puts in the empty AI tables: providers, models and the model lists."""

from __future__ import annotations

from aos.domain.ai.registry import (
    QUICK_LIST,
    VERIFY_LIST,
    VISION_LIST,
    Capability,
    Kind,
    ModelEntry,
    Provider,
)

NVIDIA_BASE = "https://integrate.api.nvidia.com/v1"
KIMI = "moonshotai/kimi-k3.1-pro"
LAGUNA = "poolside/laguna-xs-2.1"
VISION_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
VOICE_PROVIDER = Provider("elevenlabs", "ElevenLabs", Kind.ELEVENLABS, "elevenlabs_api_key")
_GENERAL = (VISION_MODEL, LAGUNA)
_SEED_LISTS = {
    "chief": _GENERAL,
    "assistant": _GENERAL,
    "engineer": (LAGUNA, VISION_MODEL, KIMI),
    "qa": _GENERAL,
    "manager": _GENERAL,
    "producer": _GENERAL,
    "growth": _GENERAL,
    VISION_LIST: (VISION_MODEL,),
    VERIFY_LIST: _GENERAL,
    QUICK_LIST: (LAGUNA, VISION_MODEL),
}


def seed_lists() -> dict[str, list[str]]:
    """Each employee's list and the shared lists, as model refs."""
    return {member: [f"nvidia:{i}" for i in ids] for member, ids in _SEED_LISTS.items()}


def seed_providers() -> list[Provider]:
    return [
        Provider("nvidia", "NVIDIA", Kind.OPENAI_COMPATIBLE, "nvidia_api_key", NVIDIA_BASE),
        Provider("anthropic", "Anthropic", Kind.ANTHROPIC, "anthropic_api_key"),
        VOICE_PROVIDER,
    ]


def seed_models() -> list[ModelEntry]:
    chat = (Capability.CHAT,)
    nvidia = [
        ModelEntry("nvidia", KIMI, "Kimi K3.1 Pro", chat, price_in=0.0, price_out=0.0),
        ModelEntry("nvidia", LAGUNA, "Laguna XS 2.1", chat, price_in=0.0, price_out=0.0),
        ModelEntry(
            "nvidia",
            VISION_MODEL,
            "Nemotron 3.5 VL",
            (Capability.CHAT, Capability.VISION),
            price_in=0.0,
            price_out=0.0,
            no_thinking=True,
        ),
    ]
    others = [
        ModelEntry(
            "anthropic", "claude-opus-5-5", "Claude Opus 5.5", (Capability.CHAT, Capability.VISION)
        ),
    ]
    return [*nvidia, *others]
