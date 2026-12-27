"""One model forced first for a whole evaluation run, so models can be compared case by case.

The forced model is called directly, never through the registry's ladder, so a live `/model`
override, a saved list and the shared health tracker play no part and are never changed. Its
attempts still go to the usage ledger under the `eval:` member label, like every eval row.
"""

from __future__ import annotations

from collections.abc import Callable

from aos.app.ai.images import has_image, without_images
from aos.app.ai.ladder import Build, ModelLadder, Talk
from aos.app.ai.registry import AiRegistry
from aos.app.ai.usage import UsageRecorder
from aos.app.eval.cases import EvalError
from aos.domain.ai.registry import Rung
from aos.ports.model import Completion, ModelUnavailable

ModelTalk = Callable[[str, str], Talk]
"""(member, model ref) -> a talk on that one model alone."""


def resolve(registry: AiRegistry, ref: str, *, need_key: bool = True) -> Rung:
    """The model behind `ref`, or an EvalError that names why it cannot be used."""
    models = {m.ref: m for m in registry.models()}
    model = models.get(ref)
    if model is None:
        valid = ", ".join(sorted(r for r, m in models.items() if m.chats and m.enabled))
        msg = f"unknown model '{ref}'. Valid refs: {valid or 'none'}"
        raise EvalError(msg)
    provider = next((p for p in registry.providers() if p.id == model.provider_id), None)
    if provider is None:
        msg = f"model '{ref}' has no provider '{model.provider_id}'"
        raise EvalError(msg)
    if not model.enabled:
        msg = f"model '{ref}' is disabled"
        raise EvalError(msg)
    if not provider.enabled:
        msg = f"model '{ref}': its provider '{provider.id}' is disabled"
        raise EvalError(msg)
    if not model.chats or not provider.kind.talks:
        msg = f"model '{ref}' has no chat capability"
        raise EvalError(msg)
    if need_key and not registry.key_of(provider):
        msg = f"model '{ref}': no key is stored for provider '{provider.id}'"
        raise EvalError(msg)
    return Rung(provider, model)


def _no_global(
    _messages: list[dict[str, object]], _system: str, _tools: list[dict[str, object]]
) -> Completion:
    raise ModelUnavailable("a forced model never falls back to the global model")


class ForcedLadder(ModelLadder):
    """A ladder of one rung: the forced model. No health tracker, so it is never skipped."""

    def __init__(
        self,
        member: str,
        registry: AiRegistry,
        build: Build,
        recorder: UsageRecorder | None,
        *,
        ref: str,
    ) -> None:
        super().__init__(member, registry, build, _no_global, recorder)
        self._ref = ref

    def __call__(
        self,
        messages: list[dict[str, object]],
        system: str = "",
        tools: list[dict[str, object]] | None = None,
        *,
        prefer: str = "",
    ) -> Completion:
        try:
            rung = resolve(self._registry, self._ref, need_key=False)
        except EvalError as gone:  # switched off or removed mid-run
            raise ModelUnavailable(str(gone)) from gone
        if has_image(messages) and not rung.model.sees:
            messages = without_images(messages)
        return self._walk([rung], messages, system, tools)


def forced(talk: Talk, then: Talk | None = None) -> Talk:
    """`talk` first; on its failure `then` when given, else the failure stands."""

    def call(
        messages: list[dict[str, object]], system: str, tools: list[dict[str, object]]
    ) -> Completion:
        try:
            return talk(messages, system, tools)
        except ModelUnavailable:
            if then is None:
                raise
            return then(messages, system, tools)

    return call
