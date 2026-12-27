"""Two more free models and longer lists, so ladder tests have enough distinct rungs.

The seeded lists hold only models that work today; these tests are about how a
list is walked, so they build their own.
"""

from __future__ import annotations

from typing import Any

from aos.domain.ai.registry import Capability, ModelEntry

LIGHTNING = "nvidia/nemotron-3.5-lightning-30b-a3b"
STEADY = "sample/steady-70b"
_A = f"nvidia:{LIGHTNING}"
_B = f"nvidia:{STEADY}"
_KIMI = "nvidia:moonshotai/kimi-k3.1-pro"
_LAGUNA = "nvidia:poolside/laguna-xs-2.1"
_LISTS = {
    "chief": [_A, _B],
    "assistant": [_A, _B],
    "engineer": [_KIMI, _LAGUNA, _A],
    "qa": [_A, _KIMI],
    "manager": [_B, _A],
    "producer": [_B, _A],
    "growth": [_A, _KIMI],
    "task:verify": [_A, _B],
    "task:quick": [_A],
}


def add_sample_models(registry: Any) -> None:
    """Call after `seed()`: registers the two models and lays out the lists."""
    repo = registry._repo
    for model_id, label in ((LIGHTNING, "Nemotron 3.5 Lightning"), (STEADY, "Steady 70B")):
        repo.save_model(
            ModelEntry("nvidia", model_id, label, (Capability.CHAT,), price_in=0.0, price_out=0.0)
        )
    for member, refs in _LISTS.items():
        repo.set_assignments(member, list(refs))
