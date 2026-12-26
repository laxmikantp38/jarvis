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
ULTRA = "nvidia/nemotron-3-ultra-550b-a55b"
MISTRAL = "mistralai/mistral-large-4-1t-a52b"
KIMI = "moonshotai/kimi-k3.1-pro"
LAGUNA = "poolside/laguna-xs-2.1"
VISION_MODEL = "nvidia/nemotron-3.5-super-vl-120b-a12b"
VOICE_PROVIDER = Provider("elevenlabs", "ElevenLabs", Kind.ELEVENLABS, "elevenlabs_api_key")
_SEED_LISTS = {
    "chief": (ULTRA, MISTRAL),
    "assistant": (ULTRA, MISTRAL),
    "engineer": (KIMI, LAGUNA, ULTRA),
    "qa": (ULTRA, KIMI),
    "manager": (MISTRAL, ULTRA),
    "producer": (MISTRAL, ULTRA),
    "growth": (ULTRA, KIMI),
    VISION_LIST: (VISION_MODEL,),
    VERIFY_LIST: (ULTRA, MISTRAL),
    QUICK_LIST: (ULTRA,),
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
        ModelEntry("nvidia", ULTRA, "Nemotron 3 Ultra", chat, price_in=0.0, price_out=0.0),
        ModelEntry("nvidia", MISTRAL, "Mistral Large 4", chat, price_in=0.0, price_out=0.0),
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
