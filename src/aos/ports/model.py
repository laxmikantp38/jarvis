"""Model access, behind one interface (AD-10).

No provider SDK type appears outside its adapter, so switching provider is
configuration rather than a refactor.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from aos.domain.memory.classification import Confidentiality


@dataclass(frozen=True, slots=True)
class ContextItem:
    """A piece of context, carrying where it came from and who may see it."""

    source: str
    text: str
    confidentiality: Confidentiality


@dataclass(frozen=True, slots=True)
class Completion:
    text: str
    provider: str
    input_tokens: int = 0
    output_tokens: int = 0
    answered_by: str = ""
    """Label of the model that answered, set by the ladder."""
    fell_back_from: str = ""
    """Which earlier models did not answer and why, e.g. "Kimi K3.1 Pro timed out"."""


class ModelUnavailable(RuntimeError):
    """The call did not happen. Never confused with an empty answer."""


class ModelTimeout(ModelUnavailable):
    """The model did not answer within the time it was given."""


class ModelRetired(ModelUnavailable):
    """The provider answered 404 or 410 for this model."""


class ModelProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def runs_locally(self) -> bool:
        """True only when nothing leaves this machine."""
        ...

    def complete(self, prompt: str, context: list[ContextItem]) -> Completion: ...
